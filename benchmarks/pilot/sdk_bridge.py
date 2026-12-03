"""SDK köprüsü: gerçek framework orkestrasyonuyla doc-review pipeline'ını koşturur.

B kapanışı — pilot'ta (benchmarks/pilot) kanıtlanan bağların ana arenaya
taşınması. Arena API bu modülü pilot venv'inde (uv.lock ile pinli gerçek SDK
sürümleri) bir ALT SÜREÇTE çalıştırır:

    python -m benchmarks.pilot.sdk_bridge --framework langgraph

Protokol:
- Girdi: stdin'den TEK JSON satırı: {"run_id", "candidate_id", "experiment_id",
  "documents": [{"id", "text"}...]}.
- Çıktı: stdout'a JSONL — önce ArenaEvent satırları (worker-sdk standart akışı),
  EN SONDA tek ``sdk_run_summary`` satırı: {"output", "usage_records",
  "sdk_versions", "sdk_import_ms"}.
- Model çağrıları bu sürecin KENDİ ModelGateway'i üzerinden yapılır: ortam
  değişkenleri (ARENA_PROVIDER_* / ARENA_USAGE_LEDGER) parent tarafından
  aktarılır. Anahtar varsa gerçek sağlayıcı, yoksa MockProvider — hangisi
  olduğu usage kayıtlarının ``usage_source`` alanında dürüstçe görünür.

Dürüstlük notu: köprüdeki adımlar referans iskeletin doc-review pipeline'ının
BIREBİR aynısıdır (aynı prompt, aynı ayrıştırma, aynı çıktı şeması); SDK'nın
katkısı orkestrasyonudur (gerçek StateGraph / InMemoryRunner yürütmesi). Bu
nitelemeyi koşu kaydı (execution_mode="sdk") taşıır — referans işçi koşusu
asla "sdk" olarak raporlanmaz.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

# Alt süreç PIL venv'inde açılır: repo paketleri (arena_contracts, worker-sdk,
# kernel, model_gateway) PYTHONPATH ile gelmeli; köprü kendi başına da güvence
# olarak repo kökünü path'e ekler.
_REPO_ROOT = Path(__file__).resolve().parents[2]
for _path in (
    _REPO_ROOT / "packages" / "kernel" / "src",
    _REPO_ROOT / "packages" / "contracts" / "python" / "src",
    _REPO_ROOT / "packages" / "worker-sdk" / "python" / "src",
    _REPO_ROOT / "services" / "model_gateway" / "src",
):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from arena_contracts import RunSpec  # noqa: E402
from arena_worker_sdk.protocol import WorkerProtocol  # noqa: E402

Step = Any

_SYSTEM = (
    "You are a precise document conflict auditor. Compare the given contract documents"
    " and report every genuine factual contradiction (same subject, different stated values)."
    ' Respond ONLY with JSON: {"conflicts": [{"aspect": "<topic>", "detail": "<short description>"}]}.'
)

_EMBEDDED_DOCUMENTS = [
    {"id": "doc1", "text": "Bölüm A: Proje Teslim Tarihi. Proje Faz 1 teslim tarihi 15 Ocak 2027 olarak kararlaştırılmıştır. Bütçe tavanı: 100.000 USD."},
    {"id": "doc2", "text": "Bölüm B: Takvim Güncellemesi ve Bütçe. Revizyon gereği Faz 1 teslim tarihi 28 Şubat 2027 olarak ertelenmiştir. Bütçe tavanı: 120.000 USD olarak güncellenmiştir."},
]


def _parse_conflict_list(content: str) -> list[dict[str, Any]]:
    """Referans iskeletin ayrıştırıcısının birebir aynısı (deterministik)."""
    text = content.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    try:
        data = json.loads(text)
    except ValueError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            return []
        try:
            data = json.loads(text[start : end + 1])
        except ValueError:
            return []
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if isinstance(data, dict):
        for key in ("conflicts", "discrepancies", "contradictions"):
            value = data.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
    return []


def build_steps(protocol: WorkerProtocol, documents: list[dict[str, str]]) -> dict[str, Step]:
    """doc-review pipeline'ının paylaşılan adımları (iskelet davranışının aynısı)."""

    def read_documents(values: dict[str, Any]) -> None:
        protocol.emit_event("node.start", {"node": "read_documents"})
        values["documents"] = documents
        protocol.emit_event("node.finish", {"node": "read_documents", "doc_count": len(documents)})

    def identify_conflicts(values: dict[str, Any]) -> None:
        protocol.emit_event("node.start", {"node": "identify_conflicts"})
        response = protocol.complete(
            "identify_conflicts",
            {"documents": [d["text"] for d in documents]},
            system=_SYSTEM,
            agent="identify_conflicts",
        )
        values["conflicts"] = _parse_conflict_list(str(response.get("content", "")))
        protocol.emit_event("node.finish", {"node": "identify_conflicts", "found": len(values["conflicts"])})

    def generate_report(values: dict[str, Any]) -> None:
        protocol.emit_event("node.start", {"node": "generate_report"})
        review = protocol.complete(
            "generate_report",
            {"documents": [d["text"] for d in documents], "conflicts": values["conflicts"]},
            agent="generate_report",
        )
        values["output"] = {
            "task": "doc-review",
            "conflict_count": len(values["conflicts"]),
            "conflicts": values["conflicts"],
            "review": review["content"],
            "status": "completed",
        }
        protocol.emit_event("node.finish", {"node": "generate_report"})

    return {"read_documents": read_documents, "identify_conflicts": identify_conflicts, "generate_report": generate_report}


def _neutralize_library_dotenv() -> None:
    """Kütüphane auto-.env yüklemesini nötrle (dürüstlük koruması).

    crewai ve smolagents import anında ``load_dotenv()`` çağırır: repo kökündeki
    ``.env`` parent'a DANİŞMEDEN sürece sızar (ör. anahtarsız bir çevrimdışı
    koşum, kütüphane yüzünden aniden GERÇEK sağlayıcıya geçebilir — crewai
    koşumlarında gözlemlendi). Köprü sözleşmesi nettir: sağlayıcı
    yapılandırması yalnızca parent'ın açıkça geçirdiği ortam değişkenlerinden
    gelir; bu yüzden dotenv auto-load köprü sürecinde bilinçli olarak kapatılır.
    """
    try:
        import dotenv
    except ImportError:
        return
    dotenv.load_dotenv = lambda *args, **kwargs: False  # type: ignore[method-assign, assignment]
    dotenv.find_dotenv = lambda *args, **kwargs: ""  # type: ignore[method-assign, assignment]


def main() -> int:
    _neutralize_library_dotenv()
    parser = argparse.ArgumentParser(description="Arena SDK bridge (subprocess worker)")
    parser.add_argument(
        "--framework",
        required=True,
        choices=(
            "langgraph",
            "google-adk",
            "crewai",
            "agno",
            "llama-agents",
            "microsoft-af",
            "openai-agents",
            "pydantic-ai",
            "smolagents",
        ),
    )
    args = parser.parse_args()

    try:
        task = json.loads(sys.stdin.readline())
    except ValueError:
        print(json.dumps({"type": "sdk_run_summary", "error": "invalid stdin task JSON"}))
        return 2

    from benchmarks.pilot.adapters import preload_sdks, run_adapter, sdk_versions

    spec = RunSpec(
        run_id=str(task["run_id"]),
        candidate_id=str(task.get("candidate_id", "can_bridge")),
        experiment_id=str(task.get("experiment_id", "exp_bridge")),
        input_ref=str(task.get("input_ref", "sdk-bridge-stdin")),
        repetition=int(task.get("repetition", 1)),
        gateway_base_url=str(task.get("gateway_base_url", "http://127.0.0.1:8000/v1")),
        tool_broker_url=str(task.get("tool_broker_url", "http://127.0.0.1:8001/v1")),
        max_tokens=100000,
        max_calls=40,
        watchdog_seconds=600,
    )
    # event_sink=None → WorkerProtocol olayları stdout'a JSONL yazar (F2.1).
    protocol = WorkerProtocol(spec)
    documents = [dict(doc) for doc in task.get("documents") or _EMBEDDED_DOCUMENTS]

    started = time.perf_counter()
    # Yalnız İSTENEN framework ısıtılır: izole imajda diğer SDK kurulu olmayabilir
    # ve import süresi framework'e dürüst şekilde ölçülür (her ikisinin toplamı değil).
    preload_sdks(args.framework)
    sdk_import_ms = round((time.perf_counter() - started) * 1000, 3)

    output: Any = None
    error: str | None = None
    try:
        values = run_adapter(args.framework, build_steps(protocol, documents))
        output = values["output"]
    except Exception as exc:  # noqa: BLE001 — başarısızlık ölçülen sonuçtur, çökertme yok
        error = f"{type(exc).__name__}: {exc}"

    from arena_gateway.runtime import get_gateway

    gateway = get_gateway()
    summary = {
        "type": "sdk_run_summary",
        "output": output,
        "error": error,
        # Yalnız İSTENEN framework'ün sürümü raporlanır (kurulu olmayan SDK
        # uydurulmaz — izole imajda tek SDK vardır).
        "sdk_versions": sdk_versions(args.framework),
        "sdk_import_ms": sdk_import_ms,
        "model_id": gateway.model_id,
        "usage_records": gateway.ledger.export_records(spec.run_id),
        "usage_totals": gateway.run_usage(spec.run_id),
    }
    sys.stdout.write(json.dumps(summary, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    return 0 if error is None else 1


if __name__ == "__main__":
    raise SystemExit(main())
