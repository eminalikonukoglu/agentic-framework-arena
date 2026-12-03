"""SDK köprü protokolünün venv ve OCI yollarının ORTAK parçaları.

Hem ``sdk_executor`` (pilot venv alt süreci) hem ``container_executor`` (izole
OCI imajı) aynı stdin→JSONL protokolünü kullanır; bu modül onların paylaştığı
görev üretimini, çıktı ayrıştırmayı ve usage birleştirmeyi tutar. Tek yönlü
bağımlılık: iki yürütücü de buradan import eder, burada kimseyi import etmez.
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[4]

# Probe önbelleği: süreç ömrü boyunca bir kez (SDK/docker keşfi pahalıdır).
_PROBE_LOCK = threading.Lock()


def documents_from_input(input_ref: str) -> list[dict[str, str]]:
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
    raise BridgeInputError(input_ref)


class BridgeInputError(RuntimeError):
    """Köprü girdi belgeleri okunamadı (input_ref ile birlikte)."""

    def __init__(self, input_ref: str) -> None:
        super().__init__(f"Benchmark girdi belgeleri okunamadı: {input_ref}")


def build_bridge_task(
    run_id: str,
    experiment_id: str,
    candidate_id: str,
    repetition: int,
    input_ref: str,
) -> dict[str, Any]:
    """Köprüye stdin'den verilecek görev nesnesi (iki yol için birebir aynı)."""
    return {
        "run_id": run_id,
        "candidate_id": candidate_id,
        "experiment_id": experiment_id,
        "repetition": repetition,
        "input_ref": input_ref,
        "documents": documents_from_input(input_ref),
        "gateway_base_url": os.getenv("ARENA_GATEWAY_BASE_URL", "http://127.0.0.1:8000/v1"),
    }


def parse_bridge_stream(
    stdout: str | None, on_event: Any = None
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Köprü stdout'unu ayrıştırır: (olay kayıtları, sdk_run_summary | None).

    Olaylar worker-sdk ArenaEvent satırlarıdır (``seq`` + ``type`` taşıyanlar);
    özet, akıştaki EN SON ``sdk_run_summary`` satırıdır.
    """
    events: list[dict[str, Any]] = []
    summary: dict[str, Any] | None = None
    for line in (stdout or "").splitlines():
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
            record = {
                "seq": payload["seq"],
                "type": payload["type"],
                "payload": payload.get("payload") or {},
            }
            events.append(record)
            if on_event is not None:
                with contextlib.suppress(Exception):
                    on_event(record)  # canlı akış hatası koşuyu düşürmez
    return events, summary


def merge_child_usage(summary: dict[str, Any], run_id: str) -> None:
    """Alt sürecin usage kayıtlarını kanonik ana ledger'a işler (kaynak dürüst etiketle)."""
    from arena_contracts import UsageRecord, UsageSource
    from arena_gateway.runtime import get_gateway

    gateway = get_gateway()
    for row in summary.get("usage_records") or []:
        try:
            source = UsageSource(str(row.get("usage_source", "unknown")))
        except ValueError:
            source = UsageSource.UNKNOWN
        prompt_tokens = int(row.get("prompt_tokens", 0))
        completion_tokens = int(row.get("completion_tokens", 0))
        gateway.ledger.record_request(
            run_id=run_id,
            phase=str(row.get("phase", "benchmark")),
            model=str(row.get("model", summary.get("model_id", "unknown"))),
            usage=UsageRecord(
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=prompt_tokens + completion_tokens,
                reasoning_tokens=row.get("reasoning_tokens"),
                cached_prompt_tokens=row.get("cached_prompt_tokens"),
                usage_source=source,
            ),
        )


def watchdog_result(watchdog_seconds: float, started: float, note: str) -> dict[str, Any]:
    """Watchdog süresi dolduğunda dürüst "done + error" şekli (iki yol için aynı)."""
    duration_ms = (time.perf_counter() - started) * 1000
    return {
        "status": "done",
        "result": {
            "output": None,
            "events": [],
            "error": f"watchdog timeout after {watchdog_seconds:g}s ({note})",
            "duration_ms": duration_ms,
            "usage": {"requests_count": 0, "total_tokens": 0, "usage_source": "unknown"},
            "execution_mode": "sdk",
            "sdk": {"note": f"{note} killed at watchdog"},
        },
    }


def unavailable(reason: str) -> dict[str, Any]:
    """Çağıranın referans yoluna dürüstçe düşmesi için tek şekil."""
    return {"status": "unavailable", "reason": reason}


def run_usage(run_id: str) -> dict[str, Any]:
    """Ana süreç ledger'ından run toplamları (iki yürütücü için ortak yüzey)."""
    from arena_gateway.runtime import get_gateway

    return get_gateway().run_usage(run_id)


def run_subprocess(
    argv: list[str], task_json: str, timeout: float
) -> subprocess.CompletedProcess[str]:
    """Ortak alt süreç koşumu (text, utf-8, hata toleranslı replace)."""
    return subprocess.run(  # noqa: S603 — argv çağıran tarafından sabitlenir
        argv,
        input=task_json,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


if sys.platform == "win32":  # pragma: no cover — platformdal sabit
    _VENV_PYTHON_CANDIDATES = (
        REPO_ROOT / "benchmarks" / "pilot" / ".venv" / "Scripts" / "python.exe",
        REPO_ROOT / "benchmarks" / "pilot" / ".venv" / "bin" / "python",
    )
else:  # pragma: no cover
    _VENV_PYTHON_CANDIDATES = (
        REPO_ROOT / "benchmarks" / "pilot" / ".venv" / "bin" / "python",
        REPO_ROOT / "benchmarks" / "pilot" / ".venv" / "Scripts" / "python.exe",
    )


if sys.platform == "win32":  # pragma: no cover — platformdal sabit
    _VENV_BIN = "Scripts"
    _VENV_PYTHON = "python.exe"
else:  # pragma: no cover
    _VENV_BIN = "bin"
    _VENV_PYTHON = "python"

# Pilot venv (langgraph + google-adk, uv.lock ile pinli) dışındaki framework'ler
# KENDİ izole köprü venv'lerinde koşar (benchmarks/bridges/<fw>): SDK'lar arası
# bağımlılık çakışması imkânsızlaşır, pilot venv bozulmadan kalır.
_BRIDGE_VENV_FRAMEWORKS = (
    "crewai",
    "agno",
    "llama-agents",
    "microsoft-af",
    "openai-agents",
    "pydantic-ai",
    "smolagents",
)


def venv_python() -> Path | None:
    """Pilot venv yorumlayıcısı (uv sync ürünü); yoksa None."""
    for candidate in _VENV_PYTHON_CANDIDATES:
        if candidate.is_file():
            return candidate
    return None


def bridge_python(framework: str) -> Path | None:
    """Framework'in KENDİ yorumlayıcısı (pilot venv ya da izole köprü venv)."""
    if framework == "mastra":
        # mastra TypeScript/Node.js'tir: Python yorumlayıcısı YOK; komut
        # bridge_node_command()'den gelir (dürüst None — sahte python koşumu yok).
        return None
    if framework not in _BRIDGE_VENV_FRAMEWORKS:
        return venv_python()
    root = REPO_ROOT / "benchmarks" / "bridges" / framework / ".venv"
    for candidate in (
        root / _VENV_BIN / _VENV_PYTHON,
        root / ("bin" if sys.platform == "win32" else "Scripts")
        / ("python" if sys.platform == "win32" else "python.exe"),
    ):
        if candidate.is_file():
            return candidate
    return None


# mastra (TypeScript/Node.js): yorumlayıcı python değil node; giriş dosyası
# sabit ve repo kökünden çözülür (REPO_ROOT yukarıdaki parents[4] çözümüyle aynı).
_NODE_BRIDGE_SCRIPT = REPO_ROOT / "benchmarks" / "bridges" / "mastra" / "node_bridge.mjs"


def node_exe() -> str | None:
    """Node yorumlayıcısı (PATH'ten); bulunamazsa None — sahte koşum üretilmez."""
    return shutil.which("node")


def bridge_node_command() -> list[str] | None:
    """mastra köprü komutu: [node, benchmarks/bridges/mastra/node_bridge.mjs].

    CLI semantiği Python köprüsüyle birebir aynıdır (stdin'e TEK JSON görev,
    stdout'a JSONL olay akışı + son ``sdk_run_summary``); node tarafında ek
    flag gerekmez. node bulunamazsa ya da köprü betiği henüz üretilmemişse
    None döner — çağıran (probe/run) dürüstçe kullanılamazlık yoluna düşer,
    sahte "sdk" koşumu üretilmez.
    """
    node = node_exe()
    if node is None or not _NODE_BRIDGE_SCRIPT.is_file():
        return None
    return [node, str(_NODE_BRIDGE_SCRIPT)]


def child_env(run_id: str) -> dict[str, str]:
    """Venv alt süreç env'i: repo paketleri PYTHONPATH'te, ledger izole dosyada."""
    env = os.environ.copy()
    repo_paths = [
        str(REPO_ROOT),
        str(REPO_ROOT / "packages" / "kernel" / "src"),
        str(REPO_ROOT / "packages" / "contracts" / "python" / "src"),
        str(REPO_ROOT / "packages" / "worker-sdk" / "python" / "src"),
        str(REPO_ROOT / "services" / "model_gateway" / "src"),
    ]
    existing = env.get("PYTHONPATH", "")
    joined = os.pathsep.join([*repo_paths, existing]) if existing else os.pathsep.join(repo_paths)
    env["PYTHONPATH"] = joined
    # Türkçe/emoji içeren olay satırları Windows cp1252 konsolunda bozulmasın;
    # bazı kütüphanelerin (crewai) kendi log Handler'ları UTF-8 varsayar.
    env["PYTHONUTF8"] = "1"
    # İki süreç aynı JSONL dosyasına yazamaz: child kendi izole sink'ine yazar;
    # satırlar ana ledger'a record_request ile işlenir.
    env["ARENA_USAGE_LEDGER"] = str(REPO_ROOT / "data" / f"sdk_child_ledger_{run_id}.jsonl")
    return env
