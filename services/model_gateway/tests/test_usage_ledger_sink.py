"""Halka B [6-03]: usage ledger diske kalıcı — JSONL sink birim testi."""

import json

from arena_contracts import UsageRecord, UsageSource
from arena_gateway.domain.usage_ledger import UsageLedger


def test_ledger_appends_jsonl_sink(tmp_path):
    ledger = UsageLedger(sink_path=str(tmp_path / "ledger.jsonl"))
    ledger.record_request(
        "run-1",
        "phase-plan",
        "genel",
        UsageRecord(
            prompt_tokens=3,
            completion_tokens=5,
            total_tokens=8,
            usage_source=UsageSource.PROVIDER_REPORTED,
        ),
    )
    text = (tmp_path / "ledger.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(text) == 1
    row = json.loads(text[0])
    assert row["run_id"] == "run-1"
    assert row["usage_source"] == "provider_reported"
    assert row["total_tokens"] == 8


def test_ledger_without_sink_stays_memory_only(tmp_path):
    ledger = UsageLedger()
    ledger.record_request(
        "run-2",
        "phase-x",
        "genel",
        UsageRecord(prompt_tokens=1, completion_tokens=1, total_tokens=2, usage_source=UsageSource.MEASURED),
    )
    assert ledger.get_run_totals("run-2")["total_tokens"] == 2
