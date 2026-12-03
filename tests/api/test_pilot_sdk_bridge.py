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
    """Bu modülde SDK yolu bilinçli olarak AÇIK ve VENV backend sabit.

    2026-12-03'te varsayılan backend OCI oldu; bu dosya VENV köprü yolunun
    kanıtıdır — varsayılanın çevrilmesi bu kanıtı değiştirmemesi için backend
    burada açıkça sabitlenir (konteyner yolu tests/oci'da ayrıca kanıtlanır).
    """
    monkeypatch.setenv("ARENA_SDK_EXECUTION", "on")
    monkeypatch.setenv("ARENA_SDK_BACKEND", "venv")


def test_wants_sdk_gating() -> None:
    """Kapı mantığı: kapatma anahtarı, manifest beyanı, ajan kodu, destek listesi."""
    assert sdk_executor.wants_sdk("langgraph", None) is True
    assert sdk_executor.wants_sdk("google-adk", None) is True
    # Ajan zenginleştirilmiş kod yalnız referans orkestrasyonla koşar.
    assert sdk_executor.wants_sdk("langgraph", "def run_pipeline(...)") is False
    # 10 framework köprüde destekleniyor: 9 Python + mastra (TypeScript,
    # Node köprüsüyle — aynı protokol sözleşmesi, C _SUPPORTED_FRAMEWORKS'a
    # eklediğinde bu iddia kanıtlanır).
    assert sdk_executor.wants_sdk("crewai", None) is True
    assert sdk_executor.wants_sdk("smolagents", None) is True
    assert sdk_executor.wants_sdk("mastra", None) is True


_EXPECTED_CONFLICTS = 2  # mock deterministik: teslim tarihi + bütçe çelişkisi


@pytest.mark.parametrize(
    "framework",
    [
        "langgraph",
        "google-adk",
        "crewai",
        "agno",
        "llama-agents",
        "microsoft-af",
        "openai-agents",
        "pydantic-ai",
        "smolagents",
        # mastra: tek TypeScript/Node framework — Node köprüsü
        # (benchmarks/bridges/mastra/node_bridge.mjs) Python köprüsüyle birebir
        # aynı protokolde koşar (stdin JSON → JSONL + sdk_run_summary).
        "mastra",
    ],
)
def test_sdk_repetition_real_per_framework(framework: str) -> None:
    """Uçtan uca: runner.run_worker → sdk_executor → framework'ün KENDİ venv'i.

    Her framework kendi izole köprü venv'inde (mastra: Node ortamında) GERÇEK
    SDK orkestrasyonuyla koşar; mock sağlayıcı deterministik 2 çelişki üretir
    ve kullanım dürüstçe ``mock`` etiketlidir. Ortam yoksa test dürüstçe
    atlanır.
    """
    if sdk_executor.probe(framework) is None:
        if framework == "mastra":
            pytest.skip("Node ortamı yok: benchmarks/bridges/mastra kurulmalı (node/npm)")
        pytest.skip(f"SDK ortamı yok: benchmarks/bridges/{framework} venv'i kurulmalı")
    result = runner.run_worker(framework, "exp_sdktest", "can_sdktest", 1)
    assert result["execution_mode"] == "sdk", result.get("error")
    assert result["error"] is None
    output = result["output"]
    assert output["status"] == "completed"
    assert output["conflict_count"] == _EXPECTED_CONFLICTS
    # Alt süreç usage'ı ana ledger'a işlendi: kaynak dürüst etiketle.
    assert result["usage"]["requests_count"] == 2
    assert result["usage"]["usage_source"] == "mock"
    assert result["sdk"]["sdk_versions"][framework]
    # Olaylar gerçek SDK düğüm olaylarıdır (node.start/finish).
    event_types = {event["type"] for event in result["events"]}
    assert "node.start" in event_types


def test_langgraph_sdk_repetition_real() -> None:
    result = runner.run_worker("langgraph", "exp_sdktest", "can_sdktest", 1)
    assert result["execution_mode"] == "sdk", result.get("error")
    assert result["error"] is None
    output = result["output"]
    assert output["status"] == "completed"
    assert output["conflict_count"] == _EXPECTED_CONFLICTS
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
