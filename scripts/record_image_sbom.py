"""ADR-0004: izole worker imajlarının SBOM + imaj manifest kaydı.

    python scripts/record_image_sbom.py            # tüm imajlar
    python scripts/record_image_sbom.py --only langgraph

Ne üretir (artifacts/oci altına):
- ``<framework>.sbom.json`` — imaj ID'si, oluşturma zamanı, çalışma zamanı
  sürümü (Python ya da Node) ve imaj İÇİNDE koşan paket yöneticisinin
  GERÇEK envanteri (tahmin değil).
- Python imajları: ``pip list --format json`` çıktısı (mevcut davranış).
- Node imajı (mastra): ``npm ls --depth=0 --json`` çıktısı.
- ``inventory_source``: envanteri üreten komutun kimliği —
  ``"pip list --format=json"`` | ``"npm ls --depth=0 --json"``. Alan
  opsiyoneldir; onu okuyan eski kod pip varsayar.
- ``pinned_match``: beklenen pinli SDK sürümü envanterde birebir var mı?
  (mastra: package.json'daki @mastra/core pini ↔ npm envanteri; pin CANLI
  okunur, package.json yoksa pinned_match dürüstçe False'tur.)

Dürüstlük notları:
- ``image_id`` YEREL config özetidir (sha256:...); kayıt defteri (registry)
  digest'i DEĞİLDİR — push edilene dek ``manifest.yaml`` ``image_digest``
  boş kalır (ADR-0004).
- Bu bir SPDX/CycloneDX şeması DEĞİLDİR; dürüst, doğrulanabilir minimal
  envanterdir (her koşuda yeniden üretilebilir). Tam SBOM araç zinciri
  (syft/docker scout) ayrı karardır.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "artifacts" / "oci"

# Envanter kaynağı kimlikleri — kayıttaki ``inventory_source`` alanına yazılır
# (sözleşme kararı: alan opsiyoneldir; onu okuyan eski kod pip varsayar).
PIP_SOURCE = "pip list --format=json"
NPM_SOURCE = "npm ls --depth=0 --json"
SEMVER_PART_COUNT = 3

# framework → envanter komutu. Python satırları varsayılan olarak pip'tir;
# mastra Python DEĞİLDİR: envanter imaj içindeki npm'in kendisinden gelir.
_INVENTORY_SOURCES: dict[str, str] = {"mastra": NPM_SOURCE}


def _mastra_core_pin() -> str | None:
    """benchmarks/bridges/mastra/package.json'daki @mastra/core pini (CANLI okuma).

    Dosya ya da bağımlılık alanı henüz yoksa (Ajan A üretiyor) None döner —
    bu dürüst boşluktur: pinned_expectation boş kalır, pinned_match False
    yazılır, uydurma sürüm beyan edilmez.
    """
    path = ROOT / "benchmarks" / "bridges" / "mastra" / "package.json"
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    pin = (manifest.get("dependencies") or {}).get("@mastra/core")
    return str(pin) if pin else None


# (framework, imaj, pinli paket, beklenen sürüm)
TARGETS = [
    ("langgraph", "arena-worker-langgraph:local", "langgraph", "1.0.5"),
    ("google-adk", "arena-worker-adk:local", "google-adk", "1.20.0"),
    ("crewai", "arena-worker-crewai:local", "crewai", "1.15.47"),
    ("agno", "arena-worker-agno:local", "agno", "3.2.1"),
    ("llama-agents", "arena-worker-llama-agents:local", "llama-index-workflows", "2.26.1"),
    ("microsoft-af", "arena-worker-microsoft-af:local", "agent-framework", "1.26.0"),
    ("openai-agents", "arena-worker-openai-agents:local", "openai-agents", "0.26.1"),
    ("pydantic-ai", "arena-worker-pydantic-ai:local", "pydantic-ai", "2.77.0"),
    ("smolagents", "arena-worker-smolagents:local", "smolagents", "1.26.0"),
    # mastra Python DEĞİL (Node.js): beklenen sürüm package.json'daki pin
    # ARALIĞIDIR (örn. "^0.10.0") ve CANLI okunur; dosya yoksa None —
    # pinned_match dürüstçe False kalır. Envanter komutu npm ls'tir
    # (bkz. _INVENTORY_SOURCES); karşılaştırma _npm_spec_satisfied ile yapılır.
    ("mastra", "arena-worker-mastra:local", "@mastra/core", _mastra_core_pin()),
]


def docker_path() -> str | None:
    import shutil

    return shutil.which("docker")


def image_identity(docker: str, image: str) -> tuple[str, str] | None:
    completed = subprocess.run(  # noqa: S603 — sabit argüman
        [docker, "image", "inspect", image, "--format", "{{.Id}}|{{.Created}}"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )
    if completed.returncode != 0:
        return None
    image_id, _, created = (completed.stdout or "").strip().partition("|")
    return image_id, created


def pip_inventory(docker: str, image: str) -> list[dict] | None:
    """İmaj İÇİNDE çalışan pip'in kendi envanteri (gerçek, tahmin değil)."""
    completed = subprocess.run(  # noqa: S603 — sabit argüman
        [docker, "run", "--rm", "--entrypoint", "pip", image, "list", "--format", "json"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    if completed.returncode != 0:
        return None
    try:
        return json.loads(completed.stdout or "[]")
    except ValueError:
        return None


def python_version_in(docker: str, image: str) -> str | None:
    completed = subprocess.run(  # noqa: S603 — sabit argüman
        [docker, "run", "--rm", "--entrypoint", "python", image, "-V"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    if completed.returncode != 0:
        return None
    return (completed.stdout or completed.stderr or "").strip() or None


def npm_inventory(docker: str, image: str) -> tuple[list[dict], list[str]] | None:
    """İmaj İÇİNDE koşan npm'in kendi envanteri (pip_inventory'nin Node karşılığı).

    ``npm ls --depth=0 --json`` WORKDIR /app'te koşar; /app/package.json'ın
    doğrudan bağımlılıklarını KURULU sürümleriyle raporlar. Beklenti dışı
    ağaç durumunda (örn. devDependencies --omit=dev ile kurulmadığı için
    "missing") npm ls çıkış kodu 1 döndürebilir AMA JSON ağacı yine basılır:
    envanter bertaraf edilmez, sorunlar dürüst not olarak kaydedilir.
    Yalnız KURULU paketler listelenir (missing/extraneous-olmayanlar); npm'in
    kendi "invalid" işareti (pin aralığına uymayan kurulum) korunur.
    """
    completed = subprocess.run(  # noqa: S603 — sabit argüman
        [docker, "run", "--rm", "--entrypoint", "npm", image, "ls", "--depth=0", "--json"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    try:
        doc = json.loads(completed.stdout or "{}")
    except ValueError:
        return None
    if not isinstance(doc, dict):
        return None
    problems = [str(p) for p in (doc.get("problems") or [])]
    packages: list[dict] = []
    for name, info in sorted((doc.get("dependencies") or {}).items()):
        if not isinstance(info, dict):
            continue
        version = str(info.get("version", "")).strip()
        if not version or version == "MISSING" or info.get("missing"):
            continue  # kurulu değil — envanter SADECE kurulu olanı sayar
        entry = {"name": str(name), "version": version}
        for flag in ("invalid", "extraneous", "dev"):
            if info.get(flag):
                entry[flag] = True
        packages.append(entry)
    if completed.returncode != 0 and not packages:
        return None
    return packages, problems


def node_version_in(docker: str, image: str) -> str | None:
    completed = subprocess.run(  # noqa: S603 — sabit argüman
        [docker, "run", "--rm", "--entrypoint", "node", image, "--version"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    if completed.returncode != 0:
        return None
    return (completed.stdout or completed.stderr or "").strip() or None


def _npm_spec_satisfied(installed: str, spec: str) -> bool:
    """Pin aralığı ↔ kurulu sürüm karşılaştırması (küçük semver alt kümesi).

    Repo pin stilleri kapsanır: tam sürüm (``1.2.3``), caret (``^1.2.3``),
    tilde (``~1.2.3``) ve baştaki ``=``/``v`` süsleri. Tanınamayan aralık
    türlerinde sonuç DÜRÜSTÇE False'tur — yanlış "eşleşti" uydurulmaz.
    Ön-sürüm etiketleri (``-beta.1`` gibi) karşılaştırmada yoksayılır;
    asıl aralık denetimini zaten npm'in kendi ``invalid`` işareti yapar.
    """

    def semver(text: str) -> tuple[int, int, int] | None:
        core = text.strip().lstrip("v=").split("-", 1)[0].split("+", 1)[0]
        bits = core.split(".")
        # SEMVER_PART_COUNT: major.minor.patch — magic-sayı denetimine takılmasın.
        if not 1 <= len(bits) <= SEMVER_PART_COUNT or not all(b.isdigit() for b in bits):
            return None
        bits += ["0"] * (SEMVER_PART_COUNT - len(bits))
        return int(bits[0]), int(bits[1]), int(bits[2])

    inst = semver(installed)
    if inst is None:
        return False
    raw = (spec or "").strip().lstrip("v").lstrip("=").strip()
    if raw.startswith("^") or raw.startswith("~"):
        base = semver(raw[1:])
        if base is None:
            return False
        if inst < base:
            return False
        if raw.startswith("^"):
            if base[0] > 0:
                return inst[0] == base[0]
            if base[1] > 0:  # ^0.y.z: major=0 iken caret minor'u da kilitler
                return inst[0] == 0 and inst[1] == base[1]
            return inst == base  # ^0.0.z: yalnız o yama
        return inst[0] == base[0] and inst[1] == base[1]  # ~x.y.z
    base = semver(raw)
    return base is not None and inst == base


def record(
    framework: str,
    image: str,
    pinned_package: str,
    pinned_version: str | None,
) -> Path | None:
    """Tek imajın kaydını üretir; imaj yoksa None (dürüst atlama)."""
    inventory_source = _INVENTORY_SOURCES.get(framework, PIP_SOURCE)
    docker = docker_path()
    if docker is None:
        print("docker CLI bulunamadı — kayıt üretilmedi")
        return None
    inspected = image_identity(docker, image)
    if inspected is None:
        print(f"{image}: imaj yerelde yok — kayıt üretilmedi (dürüst boşluk olarak kalır)")
        return None
    image_id, created = inspected
    honest_notes = [
        "image_id yerel config özetidir; registry digest'i değildir",
        "SBOM şeması SPDX/CycloneDX değildir — minimal doğrulanabilir envanter",
    ]
    if inventory_source == NPM_SOURCE:
        # Node imajı (mastra): pip yerine imaj İÇİNDE koşan npm'in envanteri.
        inventory = npm_inventory(docker, image)
        if inventory is None:
            print(f"{image}: npm envanteri alınamadı")
            return None
        packages, problems = inventory
        if problems:
            honest_notes.append(
                "npm ls ağaç sorunu bildirdi (örn. kurulmamış dev bağımlılıkları): "
                + " | ".join(problems[:5])
            )
        honest_notes.extend(
            [
                "npm ls --depth=0 yalnız kök manifestin DOĞRUDAN bağımlılıklarını "
                "sayar; pip list'in 'tüm kurulu paketler' kapsamıyla birebir eş "
                "anlamlı değildir — package_count iki kaynak arasında "
                "karşılaştırma amaçlı DEĞİLDİR",
                "pin karşılaştırması: package.json'daki aralık (^/~/tam) kurulu "
                "sürüme küçük semver alt kümesiyle doğrulanır; npm'in kendi "
                "'invalid' işareti de uyumsuzluğu bağımsız olarak işaretler",
            ]
        )
        if pinned_version is None:
            pinned_match = False
            honest_notes.append(
                "benchmarks/bridges/mastra/package.json okunamadı / @mastra/core "
                "pini yok — pinned_match dürüstçe False"
            )
        else:
            entry = next(
                (pkg for pkg in packages if str(pkg.get("name")) == pinned_package),
                None,
            )
            if entry is None:
                pinned_match = False
                honest_notes.append("pinli paket npm envanterinde bulunamadı")
            elif entry.get("invalid"):
                pinned_match = False
                honest_notes.append(
                    "npm, kurulu sürümün pin aralığına uymadığını işaretledi (invalid)"
                )
            else:
                pinned_match = _npm_spec_satisfied(
                    str(entry.get("version", "")), pinned_version
                )
        record_doc = {
            "framework": framework,
            "image": image,
            "image_id": image_id,
            "image_created": created,
            "python": None,  # Node imajı — alan şema tutarlılığı için korunur
            "node": node_version_in(docker, image),
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "inventory_method": "npm ls --depth=0 --json (imaj içinde koştu)",
            "inventory_source": inventory_source,
            "package_count": len(packages),
            "packages": packages,
            "pinned_expectation": {"package": pinned_package, "version": pinned_version},
            "pinned_spec_source": (
                "benchmarks/bridges/mastra/package.json "
                "dependencies['@mastra/core'] (canlı okundu)"
            ),
            "pinned_match": pinned_match,
            "honest_notes": honest_notes,
        }
    else:
        packages = pip_inventory(docker, image)
        if packages is None:
            print(f"{image}: pip envanteri alınamadı")
            return None
        pinned_match = any(
            str(pkg.get("name", "")).lower() == pinned_package
            and str(pkg.get("version", "")) == pinned_version
            for pkg in packages
        )
        record_doc = {
            "framework": framework,
            "image": image,
            "image_id": image_id,
            "image_created": created,
            "python": python_version_in(docker, image),
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "inventory_method": "pip list --format json (imaj içinde koştu)",
            "inventory_source": inventory_source,
            "package_count": len(packages),
            "packages": packages,
            "pinned_expectation": {"package": pinned_package, "version": pinned_version},
            "pinned_match": pinned_match,
            "honest_notes": honest_notes,
        }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUT_DIR / f"{framework}.sbom.json"
    out_path.write_text(json.dumps(record_doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"kayıt yazıldı: {out_path} (pinned_match={pinned_match})")
    return out_path


def main() -> int:
    parser = argparse.ArgumentParser(description="İzole worker imaj SBOM kaydı")
    parser.add_argument("--only", choices=[t[0] for t in TARGETS], default=None)
    args = parser.parse_args()
    wrote = 0
    for framework, image, package, version in TARGETS:
        if args.only and framework != args.only:
            continue
        if record(framework, image, package, version) is not None:
            wrote += 1
    print(f"özet: {wrote} imaj kaydı üretildi")
    return 0 if wrote else 1


if __name__ == "__main__":
    raise SystemExit(main())
