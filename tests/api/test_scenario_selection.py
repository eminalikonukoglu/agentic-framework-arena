"""Senaryo seçimi (yeni senaryo = yeni public+held-out ÇİFTİ) kanıtları.

Dürüst kapsam: doc-review-logistics, doc-review ailesinde YENİ bir senaryodur
(farklı sözleşme çifti: 1 Mart/15 Nisan 2027, 250.000/310.000 EUR). Mock
deterministik davranışıyla bu senaryodan da tam 2 çelişki üretir — etiketli
gerçek (held-out) ile tutarlıdır. Bilinmeyen senaryo id'si dürüstçe reddedilir.
"""

from __future__ import annotations

import pytest
from arena_api import runner, sdk_executor

_EXPECTED_CONFLICTS = 2
_EXPECTED_HELD_OUT = 4


@pytest.fixture(autouse=True)
def _sdk_on(monkeypatch: pytest.MonkeyPatch):
    """Bu modülde SDK yolu açık ve VENV backend sabit (varsayılan OCI'dan bağımsız)."""
    monkeypatch.setenv("ARENA_SDK_EXECUTION", "on")
    monkeypatch.setenv("ARENA_SDK_BACKEND", "venv")


def test_logistics_fixture_integrity_and_labels() -> None:
    """Yeni senaryonun kendi manifest'i: bütünlük + 4 etiketli held-out örnek."""
    fixture = runner.fixture_state("doc-review-logistics")
    assert fixture["benchmark_id"] == "doc-review-logistics"
    assert fixture["integrity_verified"] is True
    samples = fixture["held_out_samples"]
    assert len(samples) == _EXPECTED_HELD_OUT
    assert all(sample["labeled"] == _EXPECTED_CONFLICTS for sample in samples)
    # Senaryoya ÖZEL aspect keywords (stok senaryonunkiler değil).
    keywords = {
        kw
        for sample in samples
        for aspect in sample["aspects"]
        for kw in aspect["keywords"]
    }
    assert "1 mart" in keywords
    assert "310.000" in keywords
    # public_input yeni senaryonun kendi klasörüne işaret eder.
    assert fixture["public_input"].startswith("benchmarks/fixtures/doc-review-logistics/")


def test_unknown_scenario_fails_fast() -> None:
    """Bilinmeyen senaryo id'si sessizce varsayılana DÜŞMEZ — ValueError."""
    with pytest.raises(ValueError, match="Bilinmeyen senaryo"):
        runner.fixture_state("hayal-ürünü")


def test_stock_scenario_default_unchanged() -> None:
    """Varsayılan senaryo doc-review: davranış değişmedi (geriye uyumlu)."""
    fixture = runner.fixture_state()
    assert fixture["benchmark_id"] == "doc-review"
    assert fixture["scenario"] == "doc-review"
    assert fixture["integrity_verified"] is True


@pytest.mark.skipif(
    sdk_executor.probe("langgraph") is None,
    reason="SDK ortamı yok: pilot venv kurulmalı",
)
def test_logistics_scenario_runs_real_sdk_and_matches_labels() -> None:
    """Yeni senaryo GERÇEK SDK orkestrasyonuyla koşar; etiketle tutarlı sonuç.

    runner.run_worker özel fixture yoluyla logistics senaryosunun public
    girdisini kullanır; mock deterministik 2 çelişki üretir ve koşum usage'ı
    dürüst ``mock`` etiketlidir. Etiketli gerçek de 2'dir: tutarlılık kanıtı.
    """
    fixture = runner.fixture_state("doc-review-logistics")
    result = runner.run_worker("langgraph", "exp_scen2", "can_scen2", 1, None, None, fixture, None)
    assert result["execution_mode"] == "sdk", result.get("error")
    assert result["error"] is None
    output = result["output"]
    assert output["status"] == "completed"
    assert output["conflict_count"] == _EXPECTED_CONFLICTS
    assert result["usage"]["usage_source"] == "mock"
    # Çelişki detayları YENİ senaryonun değerlerini taşır (eski senaryo değil).
    details = " ".join(conflict["detail"] for conflict in output["conflicts"])
    assert "250.000" in details and "310.000" in details
