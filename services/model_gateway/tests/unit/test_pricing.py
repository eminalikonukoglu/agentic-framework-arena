"""A1 kapanışı: katalog bazlı USD maliyet tahmini (usage.json ``cost`` alanı).

Dürüstlük sözleşmesi: maliyet yalnız GÜVENİLİR token kaynağında (provider_reported
/ derived) hesaplanır; mock/estimated token ile maliyet ÜRETİLMEZ ve bilinmeyen
model için uydurma fiyat verilmez.
"""

import pytest

from arena_contracts import UsageRecord, UsageSource
from arena_gateway.domain import pricing
from arena_gateway.domain.usage_ledger import UsageLedger


def _usage(prompt: int, completion: int, source: UsageSource) -> UsageRecord:
    return UsageRecord(
        prompt_tokens=prompt,
        completion_tokens=completion,
        total_tokens=prompt + completion,
        usage_source=source,
    )


def test_known_model_matches_longest_prefix() -> None:
    matched = pricing.price_for("openai/gpt-4o-mini-2024-07-18")
    assert matched is not None
    assert matched["model"] == "gpt-4o-mini"


def test_unknown_model_gets_no_fabricated_price() -> None:
    assert pricing.price_for("totally-unknown-model") is None
    assert pricing.estimate_cost_usd("totally-unknown-model", 100, 100) is None


def test_estimate_math_uses_per_million_rates() -> None:
    # gpt-4o: 2.50 USD/1M giriş + 10.00 USD/1M çıkış
    assert pricing.estimate_cost_usd("gpt-4o", 1_000_000, 500_000) == 7.5


def test_cost_only_for_exact_sources() -> None:
    assert pricing.cost_allowed_for_source("provider_reported")
    assert pricing.cost_allowed_for_source("derived")
    assert not pricing.cost_allowed_for_source("mock")
    assert not pricing.cost_allowed_for_source("estimated")


def test_ledger_fills_cost_for_derived_but_not_mock() -> None:
    ledger = UsageLedger()
    derived = ledger.record_request(
        "run_a", "benchmark", "gpt-4o", _usage(1_000_000, 0, UsageSource.DERIVED)
    )
    mock = ledger.record_request(
        "run_b", "benchmark", "gpt-4o", _usage(1_000, 0, UsageSource.MOCK)
    )
    assert derived.cost == 2.5
    assert mock.cost is None
    totals = ledger.get_run_totals("run_a")
    assert totals["cost_usd_estimate"] == 2.5
    assert totals["cost_source"] == "catalog_estimate"
    assert totals["currency"] == "USD"
    mock_totals = ledger.get_run_totals("run_b")
    assert mock_totals["cost_usd_estimate"] is None
    assert mock_totals["cost_source"] == "unavailable"


def test_partial_cost_coverage_is_reported_honestly() -> None:
    ledger = UsageLedger()
    ledger.record_request("run_c", "benchmark", "gpt-4o", _usage(100, 10, UsageSource.PROVIDER_REPORTED))
    ledger.record_request("run_c", "benchmark", "bilmem-ne-model", _usage(100, 10, UsageSource.PROVIDER_REPORTED))
    totals = ledger.get_run_totals("run_c")
    assert totals["cost_usd_estimate"] is None
    assert totals["cost_source"] == "partial_coverage"


def test_empty_ledger_has_no_cost_claim() -> None:
    totals = UsageLedger().snapshot_totals()
    assert totals["requests_count"] == 0
    assert totals["cost_usd_estimate"] is None
    assert totals["cost_source"] is None


def test_override_file_wins_over_builtin(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    price_file = tmp_path / "prices.json"
    price_file.write_text(
        '{"as_of": "2026-02-01", "prices": {"custom-model": {"input_per_1m": 9.0, "output_per_1m": 1.0}}}',
        encoding="utf-8",
    )
    monkeypatch.setenv("ARENA_MODEL_PRICES", str(price_file))
    pricing.reset_override_cache()
    try:
        matched = pricing.price_for("custom-model")
        assert matched is not None
        assert matched["source"] == "override_file"
        assert matched["as_of"] == "2026-02-01"
        assert pricing.estimate_cost_usd("custom-model", 1_000_000, 0) == 9.0
        # Yerleşik katalog modelleri override'da yokken de çalışmaya devam eder
        # (override + yerleşik birleşik tablo).
        assert pricing.price_for("gpt-4o") is not None
    finally:
        pricing.reset_override_cache()
