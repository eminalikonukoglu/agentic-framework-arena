"""Unit tests for the provider factory's unconfigured/legacy policies (C1)."""

import pytest

from arena_gateway.adapters.litellm_provider import LiveProviderAdapter
from arena_gateway.adapters.opencode_provider import OpenCodeServerAdapter
from arena_gateway.factory import build_provider


def test_no_api_key_returns_none(monkeypatch) -> None:
    """Without an API key nothing is built; the caller picks the fallback."""
    monkeypatch.delenv("ARENA_DESIGN_API_KEY", raising=False)
    assert build_provider("ARENA_DESIGN") is None


def test_design_key_without_model_is_unconfigured(monkeypatch) -> None:
    """API_KEY var + MODEL yok (ARENA_DESIGN) → None: dashboard'ın
    ``design_model_configured`` koşuluyla (MODEL ve API_KEY ikisi de) aynı davranış."""
    monkeypatch.setenv("ARENA_DESIGN_API_KEY", "sk-test")
    monkeypatch.delenv("ARENA_DESIGN_MODEL", raising=False)
    assert build_provider("ARENA_DESIGN") is None


def test_design_key_with_model_builds_live_adapter(monkeypatch) -> None:
    monkeypatch.setenv("ARENA_DESIGN_API_KEY", "sk-test")
    monkeypatch.setenv("ARENA_DESIGN_MODEL", "gpt-x")
    provider = build_provider("ARENA_DESIGN")
    assert isinstance(provider, LiveProviderAdapter)
    assert provider.model_id == "gpt-x"
    assert provider.base_url == "https://api.openai.com/v1"  # openai transport default
    assert provider.timeout == 60.0  # varsayılan (env verilmezse)


def test_request_timeout_env_is_real(monkeypatch) -> None:
    """Denetim düzeltmesi: plan dokümanında vaat edilen istek zaman aşımı artık
    GERÇEK bir env'dir — `ARENA_<PREFIX>_REQUEST_TIMEOUT_MS` adaptör bütçesini
    ayarlar; geçersiz değer sessizce yutulmak yerine patlar."""
    monkeypatch.setenv("ARENA_DESIGN_API_KEY", "sk-test")
    monkeypatch.setenv("ARENA_DESIGN_MODEL", "gpt-x")
    monkeypatch.setenv("ARENA_DESIGN_REQUEST_TIMEOUT_MS", "5000")
    provider = build_provider("ARENA_DESIGN")
    assert isinstance(provider, LiveProviderAdapter)
    assert provider.timeout == 5.0

    monkeypatch.setenv("ARENA_DESIGN_REQUEST_TIMEOUT_MS", "abc")
    with pytest.raises(ValueError, match="REQUEST_TIMEOUT_MS"):
        build_provider("ARENA_DESIGN")

    monkeypatch.setenv("ARENA_DESIGN_REQUEST_TIMEOUT_MS", "10")
    with pytest.raises(ValueError, match="1000"):
        build_provider("ARENA_DESIGN")

    monkeypatch.setenv("ARENA_DESIGN_TRANSPORT", "opencode")
    monkeypatch.setenv("ARENA_DESIGN_REQUEST_TIMEOUT_MS", "30000")
    opencode_provider = build_provider("ARENA_DESIGN")
    assert isinstance(opencode_provider, OpenCodeServerAdapter)
    assert opencode_provider.timeout == 30.0


def test_opencode_transport_defaults_to_local_base_url(monkeypatch) -> None:
    """opencode transportta ``<PREFIX>_BASE_URL`` verilmezse yerel varsayılan kullanılır."""
    monkeypatch.setenv("ARENA_DESIGN_API_KEY", "sk-test")
    monkeypatch.setenv("ARENA_DESIGN_MODEL", "genel")
    monkeypatch.setenv("ARENA_DESIGN_TRANSPORT", "opencode")
    monkeypatch.delenv("ARENA_DESIGN_BASE_URL", raising=False)
    provider = build_provider("ARENA_DESIGN")
    assert isinstance(provider, OpenCodeServerAdapter)
    assert provider.base_url == "http://127.0.0.1:4096"


def test_explicit_base_url_beats_transport_default(monkeypatch) -> None:
    monkeypatch.setenv("ARENA_DESIGN_API_KEY", "sk-test")
    monkeypatch.setenv("ARENA_DESIGN_MODEL", "genel")
    monkeypatch.setenv("ARENA_DESIGN_TRANSPORT", "opencode")
    monkeypatch.setenv("ARENA_DESIGN_BASE_URL", "http://opencode.test:9999")
    provider = build_provider("ARENA_DESIGN")
    assert isinstance(provider, OpenCodeServerAdapter)
    assert provider.base_url == "http://opencode.test:9999"


def test_unknown_transport_fails_fast_instead_of_openai_fallback(monkeypatch) -> None:
    """[4-01] Bilinmeyen transport ("grpc", yazım hatası…) sessizce api.openai.com'a
    düşüp API anahtarını yanlış sunucuya gönderemez — fail-fast ValueError."""
    monkeypatch.setenv("ARENA_PROVIDER_API_KEY", "k")
    monkeypatch.setenv("ARENA_PROVIDER_MODEL", "m")
    monkeypatch.setenv("ARENA_PROVIDER_TRANSPORT", "grpc")
    with pytest.raises(ValueError, match="grpc"):
        build_provider("ARENA_PROVIDER")


def test_selected_model_placeholder_survives_only_on_legacy_provider_path(monkeypatch) -> None:
    """ARENA_PROVIDER'da MODEL ve legacy ARENA_MODEL_ID boşsa legacy 'selected-model'
    placeholder'ı devreye girer; başka prefix'lerde bu placeholder kullanılmaz."""
    monkeypatch.setenv("ARENA_PROVIDER_API_KEY", "sk-test")
    monkeypatch.delenv("ARENA_PROVIDER_MODEL", raising=False)
    monkeypatch.delenv("ARENA_MODEL_ID", raising=False)
    provider = build_provider("ARENA_PROVIDER")
    assert isinstance(provider, LiveProviderAdapter)
    assert provider.model_id == "selected-model"


def test_provider_model_id_falls_back_to_legacy_variable(monkeypatch) -> None:
    monkeypatch.setenv("ARENA_PROVIDER_API_KEY", "sk-test")
    monkeypatch.delenv("ARENA_PROVIDER_MODEL", raising=False)
    monkeypatch.setenv("ARENA_MODEL_ID", "legacy-model")
    provider = build_provider("ARENA_PROVIDER")
    assert isinstance(provider, LiveProviderAdapter)
    assert provider.model_id == "legacy-model"
