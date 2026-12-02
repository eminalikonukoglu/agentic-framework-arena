"""B kapanışı: gerçek SDK koşumunun (langgraph + google-adk) entegrasyon testi.

KOŞUL DÜRÜSTLÜĞÜ: pilot venv'i (``benchmarks/pilot/.venv`` — ``uv sync
--project benchmarks/pilot`` ile kurulur) ve SDK import'u mevcutken bu testler
GERÇEK SDK orkestrasyonunu alt süreçte koşturur. Ortam yoksa test atlanır —
sahte geçiş üretilmez.

Hızlı API testleri (conftest) SDK yolunu kapatır (``ARENA_SDK_EXECUTION=off``);
bu dosya onu bilinçli olarak açar.
"""

from __future__ import annotations

import pytest

from arena_api import runner, sdk_executor

_PROBE = sdk_executor.probe()
pytestmark = pytest.mark.skipif(
    _PROBE is None,
    reason="SDK ortamı yok: `python -m uv sync --project benchmarks/pilot --frozen` ile kurulmalı",
)


@pytest.fixture(autouse=True)
def _sdk_on(monkeypatch: pytest.MonkeyPatch):
    """Bu modülde SDK yolu bilinçli olarak AÇIK (gerçek entegrasyon testi)."""
    monkeypatch.setenv("ARENA_SDK_EXECUTION", "on")


def test_wants_sdk_gating() -> None:
    """Kapı mantığı: kapatma anahtarı, manifest beyanı, ajan kodu, destek listesi."""
    assert sdk_executor.wants_sdk("langgraph", None) is True
    assert sdk_executor.wants_sdk("google-adk", None) is True
    # Ajan zenginleştirilmiş kod yalnız referans orkestrasyonla koşar.
    assert sdk_executor.wants_sdk("langgraph", "def run_pipeline(...)") is False
    # Köprü yalnız pilot'ta kanıtlanmış bağları destekler.
    assert sdk_executor.wants_sdk("crewai", None) is False


def test_langgraph_sdk_repetition_real() -> None:
    result = runner.run_worker("langgraph", "exp_sdktest", "can_sdktest", 1)
    assert result["execution_mode"] == "sdk", result.get("error")
    assert result["error"] is None
    output = result["output"]
    assert output["status"] == "completed"
    assert output["conflict_count"] == 2
    # Alt süreç usage'ı ana ledger'a işlendi: kaynak dürüst etiketle.
    assert result["usage"]["requests_count"] == 2
    assert result["usage"]["usage_source"] == "mock"
    assert result["sdk"]["sdk_versions"]["langgraph"]
    # Olaylar gerçek SDK düğüm olaylarıdır (node.start/finish).
    event_types = {event["type"] for event in result["events"]}
    assert "node.start" in event_types


def test_google_adk_sdk_repetition_real() -> None:
    result = runner.run_worker("google-adk", "exp_sdktest", "can_sdktest", 1)
    assert result["execution_mode"] == "sdk", result.get("error")
    assert result["error"] is None
    assert result["output"]["status"] == "completed"
    assert result["output"]["conflict_count"] == 2
    assert result["usage"]["usage_source"] == "mock"
    assert result["sdk"]["sdk_versions"]["google-adk"]


def test_env_off_keeps_reference_path_and_no_fake_sdk_claim(monkeypatch: pytest.MonkeyPatch) -> None:
    """Kapatma anahtarı: referans yol dürüst 'reference' etiketli kalır."""
    monkeypatch.setenv("ARENA_SDK_EXECUTION", "off")
    result = runner.run_worker("langgraph", "exp_sdktest", "can_sdktest", 1)
    assert result["execution_mode"] == "reference"
    assert result["error"] is None
    # Kapalıyken SDK hiç denenmedi → sahte fallback olayı da ÜRETİLMEZ.
    assert not any(event["type"] == "sdk.fallback" for event in result["events"])
