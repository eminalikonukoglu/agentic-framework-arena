"""Usage Ledger for recording canonical physical model requests (F1.9, AC12, ADR-006)."""

import json
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from arena_contracts import UsageRecord, UsageSource
from arena_kernel.ids import generate_id


@dataclass
class PhysicalRequestRecord:
    request_id: str
    run_id: str
    phase: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    reasoning_tokens: int | None
    cached_prompt_tokens: int | None
    usage_source: UsageSource
    cost: float | None
    timestamp: datetime


class UsageLedger:
    """Canonical usage ledger recording immutable physical LLM requests.

    Gece döngüsü [6-03]: kayıtlar isteğe bağlı bir JSONL sink'e de eklenir;
    restart'ta "canonical ledger" RAM ile birlikte yok olmaz ve istek-düzeyi
    denetim izi oluşur. Yazım best-effort'tur — ledger asla bir koşuyu düşürmez.
    """

    def __init__(self, sink_path: str | None = None) -> None:
        self._records: list[PhysicalRequestRecord] = []
        self._sink_path = Path(sink_path) if sink_path else None
        self._sink_lock = threading.Lock()

    def record_request(
        self,
        run_id: str,
        phase: str,
        model: str,
        usage: UsageRecord,
    ) -> PhysicalRequestRecord:
        """Record physical request ensuring cached and reasoning tokens are not double-counted."""
        # Total is strictly prompt + completion tokens
        calculated_total = usage.prompt_tokens + usage.completion_tokens

        record = PhysicalRequestRecord(
            request_id=generate_id("req"),
            run_id=run_id,
            phase=phase,
            model=model,
            prompt_tokens=usage.prompt_tokens,
            completion_tokens=usage.completion_tokens,
            total_tokens=calculated_total,
            reasoning_tokens=usage.reasoning_tokens,
            cached_prompt_tokens=usage.cached_prompt_tokens,
            usage_source=usage.usage_source,
            cost=usage.cost,
            timestamp=datetime.now(timezone.utc),
        )
        self._records.append(record)
        self._append_sink(record)
        return record

    def _append_sink(self, record: PhysicalRequestRecord) -> None:
        """[6-03] Kaydı JSONL dosyasına ekle (best-effort; hata koşuyu etkilemez)."""
        if self._sink_path is None:
            return
        payload = {
            "request_id": record.request_id,
            "run_id": record.run_id,
            "phase": record.phase,
            "model": record.model,
            "prompt_tokens": record.prompt_tokens,
            "completion_tokens": record.completion_tokens,
            "total_tokens": record.total_tokens,
            "reasoning_tokens": record.reasoning_tokens,
            "cached_prompt_tokens": record.cached_prompt_tokens,
            "usage_source": (
                record.usage_source.value
                if isinstance(record.usage_source, UsageSource)
                else str(record.usage_source)
            ),
            "cost": record.cost,
            "timestamp": record.timestamp.isoformat(),
        }
        try:
            with self._sink_lock:
                self._sink_path.parent.mkdir(parents=True, exist_ok=True)
                with self._sink_path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
        except OSError:
            pass  # disk/kota yok: RAM'deki ledger zaten doğru, koşu devam etsin

    def get_run_totals(self, run_id: str) -> dict[str, Any]:
        """Aggregate total tokens for a specific run without double counting."""
        return self._aggregate([r for r in self._records if r.run_id == run_id])

    def snapshot_totals(self) -> dict[str, Any]:
        """[5-05] LEDGER GENELİ toplam (run filtresi yok) — verify gibi serbest
        koşuların gerçek LLM maliyetini ölçmek için önce/sonra kamera kullanılır."""
        return self._aggregate(self._records)

    @staticmethod
    def _aggregate(records: list[PhysicalRequestRecord]) -> dict[str, Any]:
        run_records = records
        total_prompt = sum(r.prompt_tokens for r in run_records)
        total_completion = sum(r.completion_tokens for r in run_records)
        total_tokens = sum(r.total_tokens for r in run_records)
        total_reasoning = sum(r.reasoning_tokens or 0 for r in run_records)
        total_cached = sum(r.cached_prompt_tokens or 0 for r in run_records)
        sources = {r.usage_source for r in run_records}
        if not sources:
            usage_source = UsageSource.UNKNOWN.value
        elif len(sources) == 1:
            usage_source = sources.pop().value
        else:
            usage_source = "mixed"

        return {
            "requests_count": len(run_records),
            "prompt_tokens": total_prompt,
            "completion_tokens": total_completion,
            "total_tokens": total_tokens,
            "reasoning_tokens": total_reasoning,
            "cached_prompt_tokens": total_cached,
            "usage_source": usage_source,
        }
