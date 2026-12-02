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
import sys
import threading
import time
from pathlib import Path
from typing import Any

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
    candidates = [
        REPO_ROOT / "benchmarks" / "pilot" / ".venv" / "Scripts" / "python.exe",
        REPO_ROOT / "benchmarks" / "pilot" / ".venv" / "bin" / "python",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def _child_env(run_id: str) -> dict[str, str]:
    """Alt süreç env'i: repo paketleri PYTHONPATH'te, ledger izole dosyada."""
    env = os.environ.copy()
    repo_paths = [
        str(REPO_ROOT),
        str(REPO_ROOT / "packages" / "kernel" / "src"),
        str(REPO_ROOT / "packages" / "contracts" / "python" / "src"),
        str(REPO_ROOT / "packages" / "worker-sdk" / "python" / "src"),
        str(REPO_ROOT / "services" / "model_gateway" / "src"),
    ]
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = os.pathsep.join([*repo_paths, existing]) if existing else os.pathsep.join(repo_paths)
    # İki süreç aynı JSONL dosyasına yazamaz: child kendi izole sink'ine yazar;
    # satırlar ana ledger'a record_request ile işlenir.
    env["ARENA_USAGE_LEDGER"] = str(REPO_ROOT / "data" / f"sdk_child_ledger_{run_id}.jsonl")
    return env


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


def _documents_from_input(input_ref: str) -> list[dict[str, str]]:
    """Iskeletin belge okuma mantığının aynısı (repo-göreli veya mutlak yol)."""
    path = Path(input_ref)
    if not path.is_absolute():
        path = REPO_ROOT / input_ref
    folder = path.parent
    if folder.is_dir():
        documents = [
            {"id": f"doc{i}", "text": file.read_text(encoding="utf-8")}
            for i, file in enumerate(sorted(folder.glob("*.txt")), 1)
        ]
        if documents:
            return documents
    raise RuntimeError(f"Benchmark girdi belgeleri okunamadı: {input_ref}")


def _unavailable(reason: str) -> dict[str, Any]:
    return {"status": "unavailable", "reason": reason}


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

    Dönen şekil: {"status": "done", "result": <run_worker dönüş şekli>} ya da
    {"status": "unavailable", "reason": ...} (çağıran referans yoluna düşer).
    """
    environment = probe()
    if environment is None:
        return _unavailable("SDK ortamı hazır değil (benchmarks/pilot/.venv yok veya SDK import'u başarısız)")
    python = Path(environment["python"])
    try:
        documents = _documents_from_input(input_ref)
    except (OSError, RuntimeError) as exc:
        return _unavailable(f"SDK girdi belgeleri okunamadı: {exc}")

    task = {
        "run_id": run_id,
        "candidate_id": candidate_id,
        "experiment_id": experiment_id,
        "repetition": repetition,
        "input_ref": input_ref,
        "documents": documents,
        "gateway_base_url": os.getenv("ARENA_GATEWAY_BASE_URL", "http://127.0.0.1:8000/v1"),
    }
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
        duration_ms = (time.perf_counter() - started) * 1000
        return {
            "status": "done",
            "result": {
                "output": None,
                "events": [],
                "error": f"watchdog timeout after {watchdog_seconds:g}s (sdk subprocess)",
                "duration_ms": duration_ms,
                "usage": {"requests_count": 0, "total_tokens": 0, "usage_source": "unknown"},
                "execution_mode": "sdk",
                "sdk": {"note": "subprocess killed at watchdog"},
            },
        }
    except OSError as exc:
        return _unavailable(f"SDK alt süreci başlatılamadı: {exc}")
    finally:
        try:
            child_ledger.unlink(missing_ok=True)
        except OSError:
            pass

    duration_ms = (time.perf_counter() - started) * 1000
    events: list[dict[str, Any]] = []
    summary: dict[str, Any] | None = None
    for line in (completed.stdout or "").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except ValueError:
            continue
        if isinstance(payload, dict) and payload.get("type") == "sdk_run_summary":
            summary = payload
        elif isinstance(payload, dict) and "seq" in payload and "type" in payload:
            record = {"seq": payload["seq"], "type": payload["type"], "payload": payload.get("payload") or {}}
            events.append(record)
            if on_event is not None:
                try:
                    on_event(record)
                except Exception:  # noqa: BLE001 — canlı akış hatası koşuyu düşürmez
                    pass

    if summary is None:
        # Özet yok: ya bridge import'u patladı (ortam sorunu → dürüst fallback)
        # ya da beklenmedik bir çökme. Import hatalarını ayırt et.
        stderr_head = (completed.stderr or "")[-400:]
        if "ModuleNotFoundError" in stderr_head or "ImportError" in stderr_head:
            return _unavailable(f"SDK köprüsü import hatası: {stderr_head.strip().splitlines()[-1] if stderr_head.strip() else 'bilinmiyor'}")
        return {
            "status": "done",
            "result": {
                "output": None,
                "events": events,
                "error": f"sdk bridge failed (rc={completed.returncode}): {stderr_head.strip()[-200:] or 'çıktı yok'}",
                "duration_ms": duration_ms,
                "usage": {"requests_count": 0, "total_tokens": 0, "usage_source": "unknown"},
                "execution_mode": "sdk",
                "sdk": {"stderr_tail": stderr_head.strip()[-200:]},
            },
        }

    # Alt süreç usage kayıtlarını kanonik ana ledger'a işle (kaynak dürüst etiketle).
    from arena_contracts import UsageRecord, UsageSource
    from arena_gateway.runtime import get_gateway

    gateway = get_gateway()
    for row in summary.get("usage_records") or []:
        try:
            source = UsageSource(str(row.get("usage_source", "unknown")))
        except ValueError:
            source = UsageSource.UNKNOWN
        gateway.ledger.record_request(
            run_id=run_id,
            phase=str(row.get("phase", "benchmark")),
            model=str(row.get("model", summary.get("model_id", "unknown"))),
            usage=UsageRecord(
                prompt_tokens=int(row.get("prompt_tokens", 0)),
                completion_tokens=int(row.get("completion_tokens", 0)),
                total_tokens=int(row.get("prompt_tokens", 0)) + int(row.get("completion_tokens", 0)),
                reasoning_tokens=row.get("reasoning_tokens"),
                cached_prompt_tokens=row.get("cached_prompt_tokens"),
                usage_source=source,
            ),
        )

    return {
        "status": "done",
        "result": {
            "output": summary.get("output"),
            "events": events,
            "error": summary.get("error"),
            "duration_ms": duration_ms,
            "usage": gateway.run_usage(run_id),
            "execution_mode": "sdk",
            "sdk": {
                "sdk_versions": summary.get("sdk_versions"),
                "sdk_import_ms": summary.get("sdk_import_ms"),
                "child_model_id": summary.get("model_id"),
            },
        },
    }
