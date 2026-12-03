"""ADR-0004: izole worker imajlarının SBOM + imaj manifest kaydı.

    python scripts/record_image_sbom.py            # tüm imajlar
    python scripts/record_image_sbom.py --only langgraph

Ne üretir (artifacts/oci altına):
- ``<framework>.sbom.json`` — imaj ID'si, oluşturma zamanı, Python sürümü ve
  imaj İÇİNDEKİ gerçek pip envanteri (``pip list --format json`` çıktısı).
- ``pinned_match``: beklenen pinli SDK sürümü envanterde birebir var mı?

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


def record(framework: str, image: str, pinned_package: str, pinned_version: str) -> Path | None:
    """Tek imajın kaydını üretir; imaj yoksa None (dürüst atlama)."""
    docker = docker_path()
    if docker is None:
        print("docker CLI bulunamadı — kayıt üretilmedi")
        return None
    inspected = image_identity(docker, image)
    if inspected is None:
        print(f"{image}: imaj yerelde yok — kayıt üretilmedi (dürüst boşluk olarak kalır)")
        return None
    image_id, created = inspected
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
        "package_count": len(packages),
        "packages": packages,
        "pinned_expectation": {"package": pinned_package, "version": pinned_version},
        "pinned_match": pinned_match,
        "honest_notes": [
            "image_id yerel config özetidir; registry digest'i değildir",
            "SBOM şeması SPDX/CycloneDX değildir — minimal doğrulanabilir envanter",
        ],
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
