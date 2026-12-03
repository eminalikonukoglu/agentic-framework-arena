"""ADR-0004: worker'ın İZOLE OCI imajında koşturulması (opt-in backend).

Dürüstlük sözleşmesi:
- Yalnız ``ARENA_SDK_BACKEND=oci`` verildiğinde kullanılır; varsayılan venv
  yolu değişmez.
- Docker ya da ilgili imaj yoksa koşum SAHTE ``sdk`` gibi gösterilmez:
  ``unavailable`` döner ve çağıran dürüst bir notla (gerçek) venv yoluyla
  devam eder ya da referans işçiye düşer.
- Konteyner ``--network none`` + salt-okunur kök dosya sistemi + non-root
  (65534) + ``--cap-drop ALL`` + ``no-new-privileges`` ile koşar — model
  çağrıları çevrimdışı olduğundan ``usage_source`` DÜRÜST ``mock`` olur.
  Gerçek sağlayıcı çağrısı için ayrı izole-ağ tasarımı gereklidir; bu modül
  sessizce ağ açmaz.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from typing import Any

from arena_api import sdk_bridge_common as common

# Framework → izole imaj etiketi (scripts/build_worker_image.ps1 üretir).
IMAGES: dict[str, str] = {
    "langgraph": "arena-worker-langgraph:local",
    "google-adk": "arena-worker-adk:local",
    "crewai": "arena-worker-crewai:local",
    "agno": "arena-worker-agno:local",
    "llama-agents": "arena-worker-llama-agents:local",
    "microsoft-af": "arena-worker-microsoft-af:local",
    "openai-agents": "arena-worker-openai-agents:local",
    "pydantic-ai": "arena-worker-pydantic-ai:local",
    "smolagents": "arena-worker-smolagents:local",
    # mastra (Node.js): etiket sözleşmede sabit; imaj scripts/build_worker_image.ps1
    # + docker/worker-mastra.Dockerfile ile üretilir. Yerelde build edilmemişken
    # environment_ready() dürüstçe "izole imaj yerelde yok" der (sahte koşum yok).
    "mastra": "arena-worker-mastra:local",
}

BACKEND_ENV = "ARENA_SDK_BACKEND"
BACKEND_VALUES = {"venv", "oci", "container"}

_ISOLATION_NOTE = (
    "izolasyon: --network none, read-only rootfs, non-root (65534),"
    " --cap-drop ALL, no-new-privileges"
)


def docker_exe() -> str | None:
    """Docker CLI tam yolu (S607: kısmi yolla süreç başlatma yok)."""
    return shutil.which("docker")


def docker_available(docker: str | None = None) -> bool:
    """Docker daemon gerçekten erişilebilir mi? (``docker version``)."""
    docker = docker or docker_exe()
    if docker is None:
        return False
    try:
        completed = subprocess.run(  # noqa: S603 — sabit argüman
            [docker, "version", "--format", "{{.Server.Version}}"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return completed.returncode == 0


def image_for(framework_id: str) -> str | None:
    """Framework'ün izole imajı (köprüde desteklenmiyorsa None)."""
    return IMAGES.get(framework_id)


def image_available(image: str, docker: str | None = None) -> bool:
    """İmaj yerelde gerçekten var mı? (``docker image inspect``; çekim YOK)."""
    docker = docker or docker_exe()
    if docker is None:
        return False
    try:
        completed = subprocess.run(  # noqa: S603 — sabit argüman
            [docker, "image", "inspect", image, "--format", "{{.Id}}"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return completed.returncode == 0


def image_id(image: str, docker: str | None = None) -> str | None:
    """İmajın yerel config özeti (``sha256:...``); yoksa None.

    Dürüstlük notu: bu bir KAYIT DEFTERİ özeti DEĞİLDİR — ``manifest.yaml``
    ``image_digest`` yalnız imaj push edildiğinde doldurulur (ADR-0004).
    """
    docker = docker or docker_exe()
    if docker is None:
        return None
    try:
        completed = subprocess.run(  # noqa: S603 — sabit argüman
            [docker, "image", "inspect", image, "--format", "{{.Id}}"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if completed.returncode != 0:
        return None
    digest = (completed.stdout or "").strip()
    return digest or None


def build_container_command(
    docker_exe_path: str,
    image: str,
    *,
    network: str = "none",
    tmpfs_size: str = "64m",
    user: str = "65534:65534",
) -> list[str]:
    """İzole koşum argv'si — SAF fonksiyon (birim testler bunu doğrular).

    Sözleşme (ADR-0004): sandbox ağ, salt-okunur kök dosya sistemi, tek yazma
    alanı boyut sınırı tmpfs, non-root kullanıcı, tüm yetenekler düşük,
    ayrıcalık yükseltme kapalı. Görev stdin'den girer (``-i``), konteyner
    bittikten sonra silinir (``--rm``).
    """
    return [
        docker_exe_path,
        "run",
        "--rm",
        "-i",
        "--network",
        network,
        "--read-only",
        # noqa aşağıdaki için: docker tmpfs bayrağı, dosya işlemi değil —
        # konteynerin TEK yazma alanı boyut sınırı tmpfs'tir (izolasyon).
        "--tmpfs",
        f"/tmp:size={tmpfs_size}",  # noqa: S108
        "--user",
        user,
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        # Konteyner içinde kalıcı ledger/anahtar YOK: model çağrıları
        # çevrimdışı mock kaynağıyla yürür (dürüst usage_source: mock).
        "--env",
        "ARENA_USAGE_LEDGER=",
        "--env",
        "ARENA_PROVIDER_API_KEY=",
        image,
    ]


def environment_ready(framework_id: str, docker: str | None = None) -> str | None:
    """OCI yolu hazırsa None, değilse DÜRÜST gerekçe döndürür."""
    docker = docker or docker_exe()
    if docker is None:
        return "docker CLI bulunamadı"
    if not docker_available(docker):
        return "docker daemon erişilemedi"
    image = image_for(framework_id)
    if image is None:
        return f"framework için izole imaj tanımlı değil: {framework_id}"
    if not image_available(image, docker):
        return f"izole imaj yerelde yok: {image} (scripts/build_worker_image.ps1)"
    return None


def run_container_repetition(
    framework_id: str,
    run_id: str,
    experiment_id: str,
    candidate_id: str,
    repetition: int,
    input_ref: str,
    watchdog_seconds: float = 600.0,
    on_event: Any = None,
) -> dict[str, Any]:
    """Bir tekrarı izole OCI imajında koşturur (run_sdk_repetition ile aynı şekil).

    Dönen şekil: {"status": "done", "result": {...execution_mode: "sdk-oci"...}}
    ya da {"status": "unavailable", "reason": ...} (çağıran dürüstçe devam eder).
    """
    ready_reason = environment_ready(framework_id)
    if ready_reason is not None:
        return common.unavailable(f"OCI yolu hazır değil: {ready_reason}")
    docker = docker_exe()
    image = image_for(framework_id)
    assert docker is not None and image is not None  # environment_ready güvence verdi
    try:
        task = common.build_bridge_task(run_id, experiment_id, candidate_id, repetition, input_ref)
    except (OSError, RuntimeError) as exc:
        return common.unavailable(f"OCI girdi belgeleri okunamadı: {exc}")

    started = time.perf_counter()
    try:
        completed = common.run_subprocess(
            build_container_command(docker, image),
            json.dumps(task),
            watchdog_seconds,
        )
    except subprocess.TimeoutExpired:
        return common.watchdog_result(watchdog_seconds, started, "oci subprocess")
    except OSError as exc:
        return common.unavailable(f"OCI konteyneri başlatılamadı: {exc}")

    duration_ms = (time.perf_counter() - started) * 1000
    events, summary = common.parse_bridge_stream(completed.stdout, on_event)
    if summary is None:
        stderr_head = (completed.stderr or "")[-400:]
        if "ModuleNotFoundError" in stderr_head or "ImportError" in stderr_head:
            # Bozuk imaj: dürüstçe unavailable — çağıran venv/reference'a düşebilir.
            reason = f"OCI imajında köprü import hatası: {_stderr_last(stderr_head)}"
            return common.unavailable(reason)
        tail = _stderr_tail(stderr_head)
        return {
            "status": "done",
            "result": {
                "output": None,
                "events": events,
                "error": f"oci bridge failed (rc={completed.returncode}): {tail}",
                "duration_ms": duration_ms,
                "usage": {"requests_count": 0, "total_tokens": 0, "usage_source": "unknown"},
                "execution_mode": "sdk-oci",
                "sdk": {"image": image, "stderr_tail": tail},
            },
        }

    common.merge_child_usage(summary, run_id)
    return {
        "status": "done",
        "result": {
            "output": summary.get("output"),
            "events": events,
            "error": summary.get("error"),
            "duration_ms": duration_ms,
            "usage": common.run_usage(run_id),
            "execution_mode": "sdk-oci",
            "sdk": {
                "backend": "oci",
                "image": image,
                "image_id": image_id(image, docker),
                "isolation": _ISOLATION_NOTE,
                "network": "none",
                "sdk_versions": summary.get("sdk_versions"),
                "sdk_import_ms": summary.get("sdk_import_ms"),
                "child_model_id": summary.get("model_id"),
            },
        },
    }


DEFAULT_BACKEND = "oci"


def selected_backend() -> str:
    """Çözümlenen backend: env değeri (bilinmiyorsa dengeli ``DEFAULT_BACKEND``).

    2026-12-03 kararı (ADR-0004 ek bölümü): varsayılan ``oci`` — 9 Python
    framework imajı yerelde hazır ve yerel registry'de push'lu; ölçüm koşum
    gecikmesi cezası göstermedi (medyan venv ~17s vs oci ~4.7s, tek makine
    göstergelik). Docker/imaj yoksa koşum SAHTE ``sdk-oci`` OLMADAN dürüst
    gerekçeyle venv yoluyla devam eder — bu yüzden varsayılanın çevirisi
    güvenlidir. ``venv`` isteyen ARENA_SDK_BACKEND=venv ile sabitleyebilir.
    (mastra imajı henüz üretilmedi; o framework için de aynı dürüst düşüş
    mekanizması geçerlidir.)
    """
    raw = (os.environ.get(BACKEND_ENV) or DEFAULT_BACKEND).strip().lower()
    return raw if raw in BACKEND_VALUES else DEFAULT_BACKEND


def _stderr_last(text: str) -> str:
    stripped = text.strip()
    return stripped.splitlines()[-1] if stripped else "bilinmiyor"


def _stderr_tail(text: str) -> str:
    return text.strip()[-200:] or "çıktı yok"
