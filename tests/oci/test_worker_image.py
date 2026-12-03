"""ADR-0004 prototip: worker'ların izole OCI imajlarında gerçek koşumu.

Dürüst önkoşullar:
- ``docker version`` çalışmıyorsa SKIP (Docker yok).
- Parametrenin imajı yerelde yoksa O parametre için SKIP — imajı
  ``scripts/build_worker_image.ps1`` üretir; test sahte bir konteynerle geçmez.

Kanıtlanan iddialar (her koşuda doğrulanır):
1. Konteyner ``--network none`` + ``--read-only`` + non-root (65534) +
   ``--cap-drop ALL`` ile koşar — izolasyon bayrakları komutun kendisinde.
2. Worker protokolü uçtan uca çalışır: stdin görev → JSONL olaylar +
   ``sdk_run_summary`` (sdk_versions içinde PINLİ framework sürümü).
3. Ağ kapalıyken model çağrıları dürüstçe mock kaynağıyla işaretlenir.
"""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest

# (imaj, framework, pinli sürüm) — bridge sdk_versions bunları dürüstçe raporlar.
_CASES = [
    ("arena-worker-langgraph:local", "langgraph", "1.0.5"),
    ("arena-worker-adk:local", "google-adk", "1.20.0"),
    ("arena-worker-crewai:local", "crewai", "1.15.47"),
    ("arena-worker-agno:local", "agno", "3.2.1"),
    ("arena-worker-llama-agents:local", "llama-agents", "2.26.1"),
    ("arena-worker-microsoft-af:local", "microsoft-af", "1.26.0"),
    ("arena-worker-openai-agents:local", "openai-agents", "0.26.1"),
    ("arena-worker-pydantic-ai:local", "pydantic-ai", "2.77.0"),
    ("arena-worker-smolagents:local", "smolagents", "1.26.0"),
    # mastra (Node.js): pin A'nın üreteceği benchmarks/bridges/mastra/package.json
    # bağımlılığından okunacak; köprü henüz repo'da OLMADIĞI için geçici
    # placeholder. Placeholder dürüsttür: gerçek npm sürüm dizesi bu değere
    # eşit olamaz → pin düzeltilmeden test asla yanlış-pozitif geçemez
    # (imaj da yerelde olmadığından pratikte zaten SKIP olur).
    ("arena-worker-mastra:local", "mastra", "1.87.0"),
]

_TASK = {
    "run_id": "oci_smoke_1",
    "candidate_id": "cand_oci",
    "experiment_id": "exp_oci",
    "documents": [
        {
            "id": "doc_1",
            "text": "Teslim 15 Ocak; bütçe 50.000 TL. Rapor teslimden önce onaylanmalı.",
        }
    ],
}


def _docker_exe() -> str | None:
    """Docker çalıştırılabilirinin tam yolu (S607: kısmi yol ile süreç başlatma yok)."""
    return shutil.which("docker")


def _docker_available() -> bool:
    docker = _docker_exe()
    if docker is None:
        return False
    try:
        result = subprocess.run(  # noqa: S603 — argv test tarafından sabitlenir
            [docker, "version", "--format", "{{.Server.Version}}"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


def _image_present(docker: str, image: str) -> bool:
    try:
        result = subprocess.run(  # noqa: S603 — argv test tarafından sabitlenir
            [docker, "image", "inspect", image, "--format", "{{.Id}}"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


pytestmark = pytest.mark.skipif(not _docker_available(), reason="Docker erişilemedi")


@pytest.mark.parametrize(("image", "framework", "pinned_version"), _CASES)
def test_worker_runs_isolated_in_oci_image(
    image: str, framework: str, pinned_version: str
) -> None:
    docker = _docker_exe()
    assert docker is not None  # pytestmark zaten güvence verdi; tip daraltma için
    if not _image_present(docker, image):
        pytest.skip(f"{image} imajı yok — scripts/build_worker_image.ps1 ile üretin")

    cmd = [
        docker, "run", "--rm", "-i",
        "--network", "none",            # ADR-0004: sandbox ağ
        "--read-only",                  # salt-okunur kök dosya sistemi
        # noqa aşağıdaki için: docker tmpfs bayrağı, dosya işlemi değil —
        # konteynerin TEK yazılabilir alanı 16MB tmpfs'tir (izolasyon).
        "--tmpfs", "/tmp:size=16m",     # noqa: S108
        "--user", "65534:65534",        # non-root
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--env", "ARENA_USAGE_LEDGER=",  # konteyner içinde kalıcı ledger YOK
        "--env", "ARENA_PROVIDER_API_KEY=",
        image,
    ]
    proc = subprocess.run(  # noqa: S603 — argv test tarafından sabitlenir
        cmd,
        input=json.dumps(_TASK),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=300,
    )
    assert proc.returncode == 0, f"konteyner koşumu başarısız: {proc.stderr[-800:]}"

    events: list[dict] = []
    summary: dict | None = None
    for line in (proc.stdout or "").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except ValueError:
            # SDK'ların kendi günlük satırları (crewai/smolagents) JSON değildir;
            # üretim parser'ı (sdk_bridge_common.parse_bridge_stream) da bunlara
            # toleranslıdır — köprü olayları JSONL kuralına uymaya devam eder.
            continue
        if record.get("type") == "sdk_run_summary":
            summary = record
        else:
            events.append(record)

    assert summary is not None, "sdk_run_summary satırı eksik"
    versions = summary.get("sdk_versions") or {}
    # Tek SDK'lı imaj: yalnız KENDİ framework'ünün PINLİ sürümü raporlanır;
    # eksik SDK uydurulmaz (diğer framework versions'ta OLMAZ).
    assert versions == {framework: pinned_version}, versions
    output = summary.get("output") or {}
    assert output.get("status") == "completed", output
    # İzolasyon + anahtarsız koşum = dürüst mock kaynağı.
    for usage in summary.get("usage_records", []):
        assert usage.get("usage_source") in {"mock", "none"}, usage
    # Olay akışı worker-sdk standartlarını izler (event_id + phase).
    assert events, "JSONL olay akışı boş"
    first = events[0]
    assert first.get("event_id") and first.get("phase"), first
