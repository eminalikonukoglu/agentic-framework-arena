"""Factory routing unit tests for the new multi-provider transports (A1).

Kanonik env sözleşmesi (multi-provider plan): ``<PREFIX>_TRANSPORT`` değerleri
``openai | anthropic | gemini | opencode | chatgpt-subscription |
codex-subscription | claude-subscription``; abonelik transportlarında
``<PREFIX>_API_KEY`` OAuth token dosyasının yoludur. Ağ çağrısı YOKTUR —
yalnız yapılandırma/kurulum davranışı sınanır.
"""

import pytest

from arena_gateway.adapters.anthropic_provider import AnthropicProviderAdapter
from arena_gateway.adapters.gemini_provider import GeminiProviderAdapter
from arena_gateway.adapters.subscription_providers import (
    ChatGPTSubscriptionAdapter,
    ClaudeSubscriptionAdapter,
    CodexSubscriptionAdapter,
)
from arena_gateway.factory import build_provider


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Her test kendi env setini kurar; sızan değişkenler routing'i bozmasın."""
    for prefix in ("ARENA_PROVIDER", "ARENA_DESIGN"):
        for suffix in (
            "_API_KEY",
            "_MODEL",
            "_TRANSPORT",
            "_BASE_URL",
            "_OAUTH_FILE",
            "_REQUEST_TIMEOUT_MS",
            "_OPENCODE_USER",
            "_OPENCODE_PROVIDER_ID",
        ):
            monkeypatch.delenv(f"{prefix}{suffix}", raising=False)


def test_anthropic_transport_routes_to_anthropic_adapter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ARENA_PROVIDER_API_KEY", "sk-ant")
    monkeypatch.setenv("ARENA_PROVIDER_MODEL", "claude-sonnet-4-5")
    monkeypatch.setenv("ARENA_PROVIDER_TRANSPORT", "anthropic")
    provider = build_provider("ARENA_PROVIDER")
    assert isinstance(provider, AnthropicProviderAdapter)
    assert provider.base_url == "https://api.anthropic.com/v1"  # transport default
    assert provider.model_id == "claude-sonnet-4-5"
    assert provider.timeout == 60.0


def test_gemini_transport_routes_to_gemini_adapter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ARENA_DESIGN_API_KEY", "g-key")
    monkeypatch.setenv("ARENA_DESIGN_MODEL", "gemini-2.5-pro")
    monkeypatch.setenv("ARENA_DESIGN_TRANSPORT", "gemini")
    provider = build_provider("ARENA_DESIGN")
    assert isinstance(provider, GeminiProviderAdapter)
    assert provider.base_url == "https://generativelanguage.googleapis.com/v1beta"
    assert provider.model_id == "gemini-2.5-pro"


def test_explicit_base_url_and_timeout_apply_to_new_transports(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """<PREFIX>_BASE_URL override + REQUEST_TIMEOUT_MS bütçesi tüm transportlarda geçerli."""
    monkeypatch.setenv("ARENA_PROVIDER_API_KEY", "sk-ant")
    monkeypatch.setenv("ARENA_PROVIDER_MODEL", "claude-sonnet-4-5")
    monkeypatch.setenv("ARENA_PROVIDER_TRANSPORT", "anthropic")
    monkeypatch.setenv("ARENA_PROVIDER_BASE_URL", "http://proxy.test/anthropic")
    monkeypatch.setenv("ARENA_PROVIDER_REQUEST_TIMEOUT_MS", "45000")
    provider = build_provider("ARENA_PROVIDER")
    assert isinstance(provider, AnthropicProviderAdapter)
    assert provider.base_url == "http://proxy.test/anthropic"
    assert provider.timeout == 45.0


def test_subscription_transports_build_without_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Abonelik transportlarında API_KEY ZORUNLU DEĞİL: kimlik yerel CLI dosyasıdır;
    adaptör yine kurulur (hata yalnız ilk kullanımda, [4-01])."""
    monkeypatch.setenv("ARENA_PROVIDER_MODEL", "gpt-5")
    monkeypatch.setenv("ARENA_PROVIDER_TRANSPORT", "codex-subscription")
    provider = build_provider("ARENA_PROVIDER")
    assert isinstance(provider, CodexSubscriptionAdapter)
    assert provider.base_url == "https://chatgpt.com/backend-api"


def test_subscription_api_key_is_treated_as_token_file_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    """Kanonik sözleşme: abonelik transportlarında API_KEY = OAuth dosya yolu;
    <PREFIX>_OAUTH_FILE verilirse o kazanır."""
    monkeypatch.setenv("ARENA_PROVIDER_MODEL", "gpt-5")
    monkeypatch.setenv("ARENA_PROVIDER_TRANSPORT", "codex-subscription")
    monkeypatch.setenv("ARENA_PROVIDER_API_KEY", str(tmp_path / "auth.json"))
    provider = build_provider("ARENA_PROVIDER")
    assert isinstance(provider, CodexSubscriptionAdapter)
    assert str(provider._oauth_file) == str(tmp_path / "auth.json")

    monkeypatch.setenv("ARENA_PROVIDER_OAUTH_FILE", str(tmp_path / "override.json"))
    provider = build_provider("ARENA_PROVIDER")
    assert isinstance(provider, CodexSubscriptionAdapter)
    assert str(provider._oauth_file) == str(tmp_path / "override.json")


def test_chatgpt_and_claude_subscription_routing(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    monkeypatch.setenv("ARENA_PROVIDER_MODEL", "claude-sonnet-4-5")
    monkeypatch.setenv("ARENA_PROVIDER_OAUTH_FILE", str(tmp_path / "creds.json"))

    monkeypatch.setenv("ARENA_PROVIDER_TRANSPORT", "chatgpt-subscription")
    chatgpt = build_provider("ARENA_PROVIDER")
    assert isinstance(chatgpt, ChatGPTSubscriptionAdapter)
    assert chatgpt.base_url == "https://chatgpt.com/backend-api"

    monkeypatch.setenv("ARENA_PROVIDER_TRANSPORT", "claude-subscription")
    claude = build_provider("ARENA_PROVIDER")
    assert isinstance(claude, ClaudeSubscriptionAdapter)
    assert claude.base_url == "https://api.anthropic.com"

    monkeypatch.setenv("ARENA_PROVIDER_TRANSPORT", "codex-subscription")
    codex = build_provider("ARENA_PROVIDER")
    assert isinstance(codex, CodexSubscriptionAdapter)


def test_subscription_timeout_env_is_respected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ARENA_PROVIDER_MODEL", "gpt-5")
    monkeypatch.setenv("ARENA_PROVIDER_TRANSPORT", "codex-subscription")
    monkeypatch.setenv("ARENA_PROVIDER_REQUEST_TIMEOUT_MS", "90000")
    provider = build_provider("ARENA_PROVIDER")
    assert isinstance(provider, CodexSubscriptionAdapter)
    assert provider.timeout == 90.0


def test_every_documented_transport_is_known() -> None:
    """Plan dokümanındaki 7 transportun tamamı factory'de tanımlıdır."""
    from arena_gateway.factory import _KNOWN_TRANSPORTS

    assert _KNOWN_TRANSPORTS == frozenset(
        {
            "openai",
            "anthropic",
            "gemini",
            "opencode",
            "chatgpt-subscription",
            "codex-subscription",
            "claude-subscription",
        }
    )


def test_unknown_transport_still_fails_fast_with_full_value_list(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[4-01] hâlâ geçerli: bilinmeyen transport fail-fast ValueError, liste mesajda."""
    monkeypatch.setenv("ARENA_PROVIDER_API_KEY", "k")
    monkeypatch.setenv("ARENA_PROVIDER_MODEL", "m")
    monkeypatch.setenv("ARENA_PROVIDER_TRANSPORT", "bedrock")
    with pytest.raises(ValueError, match="bedrock"):
        build_provider("ARENA_PROVIDER")
