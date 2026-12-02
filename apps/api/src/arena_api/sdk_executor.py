"""Gerçek SDK koşumu (B kapanışı) — pilot bağlarının ana arenaya taşınması.

Dürüstlük sözleşmesi:
- Koşu GERÇEK framework orkestrasyonuyla yürütülür: langgraph ``StateGraph``,
  google-adk ``InMemoryRunner`` — pilot venv'inde (``uv.lock`` ile pinli gerçek
  sürümler) bir alt süreçte (``benchmarks/pilot/sdk_bridge.py``).
- Ortam hazır değilse koşum SESSİZCE "sdk" gibi GÖSTERİLMEZ: ``sdk.fallback``
  olayı + gerekçe kaydedilir ve referans işçi yoluyla devam edilir.
- Çalıştırılan pipeline adımları referans iskeletin doc-review akışının
  birebir aynısıdır; SDK'nın katkısı orkestrasyondur. Koşu kaydı
  ``execution_mode: "sdk"`` taşır — karışık grup UI'da dürüstçe bildirilir.
- Alt sürecin usage kayıtları ana süreç ledger'ına aynı run_id ile işlenir
  (kaynak etiketi child'dan gelir: mock/derived/provider_reported).
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from arena_api import container_executor
from arena_api import sdk_bridge_common as common

REPO_ROOT = Path(__file__).resolve().parents[4]
_BRIDGE_PACKAGE = "benchmarks.pilot.sdk_bridge"
_SUPPORTED_FRAMEWORKS = ("langgraph", "google-adk")

# Süreç ömrü boyunca probe sonucu önbelleği (SDK import'u pahalıdır).
_PROBE_LOCK = threading.Lock()
_PROBE_CACHE: dict[str, Any] | None = None
_PROBE_DONE = False

# Kapatma anahtarı: ARENA_SDK_EXECUTION=off → SDK yolu tamamen devre dışı
# (referans işçi davranışı), UI yine dürüst "reference-worker" gösterir.
_OFF_VALUES = {"off", "0", "false", "no"}


def _venv_python() -> Path | None:
    """Pilot venv yorumlayıcısı (uv sync ürünü); yoksa None."""
    return common.venv_python()


def _child_env(run_id: str) -> dict[str, str]:
    """Alt süreç env'i: repo paketleri PYTHONPATH'te, ledger izole dosyada."""
    return common.child_env(run_id)


def probe() -> dict[str, Any] | None:
    """SDK ortamı gerçekten kullanılabilir mi? (bir kez, sonra önbellek)."""
    global _PROBE_CACHE, _PROBE_DONE
    with _PROBE_LOCK:
        if _PROBE_DONE:
            return _PROBE_CACHE
        _PROBE_DONE = True
        python = _venv_python()
        if python is None:
            _PROBE_CACHE = None
            return None
        try:
            completed = subprocess.run(  # noqa: S603 — sabit argümanlar, repo yorumlayıcısı
                [str(python), "-c", "import langgraph.graph, google.adk.agents"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
                cwd=str(REPO_ROOT),
            )
        except (OSError, subprocess.TimeoutExpired):
            _PROBE_CACHE = None
            return None
        _PROBE_CACHE = {"python": str(python)} if completed.returncode == 0 else None
        return _PROBE_CACHE


def reset_probe_cache() -> None:
    """Probe önbelleğini sıfırlar (testler / uv sync sonrası)."""
    global _PROBE_CACHE, _PROBE_DONE
    with _PROBE_LOCK:
        _PROBE_CACHE = None
        _PROBE_DONE = False


def wants_sdk(framework_id: str, source: str | None = None) -> bool:
    """Bu aday SDK yolunda mı koşmalı?

    Koşullar: kapatma anahtarı aktif değil, framework köprüde destekleniyor,
    manifest ``simulation: sdk-integration`` diyor ve kod ajan zenginleştirmesi
    değil (ajan üretimi kod yalnız referans orkestrasyonla çalışır — SDK yolu
    iskelet davranışına bağlıdır).
    """
    if os.environ.get("ARENA_SDK_EXECUTION", "").strip().lower() in _OFF_VALUES:
        return False
    if framework_id not in _SUPPORTED_FRAMEWORKS or source is not None:
        return False
    from arena_api.runner import load_manifest

    try:
        manifest = load_manifest(framework_id)
    except (OSError, ValueError):
        return False
    return manifest.get("simulation") == "sdk-integration"


def run_sdk_repetition(
    framework_id: str,
    run_id: str,
    experiment_id: str,
    candidate_id: str,
    repetition: int,
    input_ref: str,
    watchdog_seconds: float = 600.0,
    on_event: Any = None,
) -> dict[str, Any]:
    """Bir tekrarı SDK alt sürecinde koşturur.

    Backend seçimi ``ARENA_SDK_BACKEND`` ile yapılır: ``venv`` (varsayılan;
    pilot venv alt süreci) ya da ``oci``/``container`` (izole imaj,
    ``container_executor``). OCI istenmiş ama ortam yoksa koşum SAHTE OCI gibi
    gösterilmez: dürüst gerekçeyle venv yoluyla DEVAM edilir ve not, sonucun
    ``sdk`` alanında taşınır; venv da yoksa ``unavailable`` döner (referans
    işçiye düşülür, nedeni ``sdk.fallback`` olayıyla raporlanır).

    Dönen şekil: {"status": "done", "result": <run_worker dönüş şekli>} ya da
    {"status": "unavailable", "reason": ...} (çağıran referans yoluna düşer).
    """
    oci_note: str | None = None
    if container_executor.selected_backend() in {"oci", "container"}:
        oci_outcome = container_executor.run_container_repetition(
            framework_id=framework_id,
            run_id=run_id,
            experiment_id=experiment_id,
            candidate_id=candidate_id,
            repetition=repetition,
            input_ref=input_ref,
            watchdog_seconds=watchdog_seconds,
            on_event=on_event,
        )
        if oci_outcome["status"] == "done":
            return oci_outcome
        oci_note = (
            "OCI istendi ancak kullanılamadı"
            f" ({oci_outcome.get('reason', '?')}); venv SDK yoluyla devam"
        )
    return _run_venv_repetition(
        framework_id=framework_id,
        run_id=run_id,
        experiment_id=experiment_id,
        candidate_id=candidate_id,
        repetition=repetition,
        input_ref=input_ref,
        watchdog_seconds=watchdog_seconds,
        on_event=on_event,
        oci_note=oci_note,
    )


def _run_venv_repetition(
    framework_id: str,
    run_id: str,
    experiment_id: str,
    candidate_id: str,
    repetition: int,
    input_ref: str,
    watchdog_seconds: float,
    on_event: Any,
    oci_note: str | None,
) -> dict[str, Any]:
    """Pilot venv alt sürecinde bir tekrar (``run_sdk_repetition`` venv bacağı)."""
    environment = probe()
    if environment is None:
        reason = "SDK ortamı hazır değil (benchmarks/pilot/.venv yok veya SDK import'u başarısız)"
        return common.unavailable(f"{oci_note} — {reason}" if oci_note else reason)
    python = Path(environment["python"])
    try:
        task = common.build_bridge_task(run_id, experiment_id, candidate_id, repetition, input_ref)
    except (OSError, RuntimeError) as exc:
        return common.unavailable(f"SDK girdi belgeleri okunamadı: {exc}")

    started = time.perf_counter()
    child_ledger = REPO_ROOT / "data" / f"sdk_child_ledger_{run_id}.jsonl"
    try:
        completed = subprocess.run(  # noqa: S603 — sabit argümanlar, pinli venv yorumlayıcısı
            [str(python), "-m", _BRIDGE_PACKAGE, "--framework", framework_id],
            input=json.dumps(task),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=watchdog_seconds,
            cwd=str(REPO_ROOT),
            env=_child_env(run_id),
        )
    except subprocess.TimeoutExpired:
        result = common.watchdog_result(watchdog_seconds, started, "sdk subprocess")
        if oci_note:
            result["result"]["sdk"]["note"] = oci_note
        return result
    except OSError as exc:
        return common.unavailable(f"SDK alt süreci başlatılamadı: {exc}")
    finally:
        try:
            child_ledger.unlink(missing_ok=True)
        except OSError:
            pass

    duration_ms = (time.perf_counter() - started) * 1000
    events, summary = common.parse_bridge_stream(completed.stdout, on_event)

    if summary is None:
        # Özet yok: ya bridge import'u patladı (ortam sorunu → dürüst fallback)
        # ya da beklenmedik bir çökme. Import hatalarını ayırt et.
        stderr_head = (completed.stderr or "")[-400:]
        if "ModuleNotFoundError" in stderr_head or "ImportError" in stderr_head:
            head_last = stderr_head.strip().splitlines()[-1] if stderr_head.strip() else "bilinmiyor"
            reason = f"SDK köprüsü import hatası: {head_last}"
            return common.unavailable(f"{oci_note} — {reason}" if oci_note else reason)
        tail = stderr_head.strip()[-200:] or "çıktı yok"
        error = f"sdk bridge failed (rc={completed.returncode}): {tail}"
        return _done_with_error(error, events, duration_ms, oci_note, stderr_head)

    # Alt süreç usage kayıtlarını kanonik ana ledger'a işle (kaynak dürüst etiketle).
    common.merge_child_usage(summary, run_id)

    return {
        "status": "done",
        "result": {
            "output": summary.get("output"),
            "events": events,
            "error": summary.get("error"),
            "duration_ms": duration_ms,
            "usage": common.run_usage(run_id),
            "execution_mode": "sdk",
            "sdk": {
                "backend": "venv",
                **({"note": oci_note} if oci_note else {}),
                "sdk_versions": summary.get("sdk_versions"),
                "sdk_import_ms": summary.get("sdk_import_ms"),
                "child_model_id": summary.get("model_id"),
            },
        },
    }


def _done_with_error(
    error: str,
    events: list[dict[str, Any]],
    duration_ms: float,
    oci_note: str | None,
    stderr_head: str,
) -> dict[str, Any]:
    return {
        "status": "done",
        "result": {
            "output": None,
            "events": events,
            "error": error,
            "duration_ms": duration_ms,
            "usage": {"requests_count": 0, "total_tokens": 0, "usage_source": "unknown"},
            "execution_mode": "sdk",
            "sdk": {
                "backend": "venv",
                **({"note": oci_note} if oci_note else {}),
                "stderr_tail": stderr_head.strip()[-200:],
            },
        },
    }
