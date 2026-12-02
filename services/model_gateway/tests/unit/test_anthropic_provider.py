"""Unit tests for the Anthropic Messages API adapter (multi-provider plan, A1).

All HTTP traffic is served by an in-memory ``httpx.MockTransport`` — no real
network calls.
"""

import json
from typing import Any

import httpx
import pytest

from arena_contracts import CapabilityStatus, UsageSource
from arena_gateway.adapters.anthropic_provider import AnthropicProviderAdapter
from arena_kernel.errors import ArenaError


def _patch_client(monkeypatch: pytest.MonkeyPatch, handler: Any) -> None:
    """Route every adapter request through an in-memory httpx.MockTransport."""
    real_client = httpx.AsyncClient

    def factory(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        kwargs.pop("transport", None)
        return real_client(transport=httpx.MockTransport(handler), *args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", factory)


def _adapter() -> AnthropicProviderAdapter:
    return AnthropicProviderAdapter(base_url="http://anthropic.test/v1", api_key="sk-ant", model_id="claude-sonnet-4-5")


def _ok_body() -> dict[str, Any]:
    return {
        "id": "msg_ok",
        "model": "claude-sonnet-4-5",
        "content": [{"type": "text", "text": "merhaba"}],
        "stop_reason": "end_turn",
        "usage": {"input_tokens": 11, "output_tokens": 4, "cache_read_input_tokens": 3},
    }


@pytest.mark.asyncio
async def test_complete_sends_messages_api_shape_and_reports_usage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """System message is extracted to ``system``, headers carry x-api-key +
    anthropic-version, and provider-reported usage maps into UsageRecord."""
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["headers"] = dict(request.headers)
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=_ok_body())

    _patch_client(monkeypatch, handler)
    result = await _adapter().complete(
        [
            {"role": "system", "content": "Kısa cevap ver."},
            {"role": "user", "content": "Merhaba"},
            {"role": "assistant", "content": "Selam"},
            {"role": "user", "content": "Nasılsın?"},
        ]
    )

    assert seen["url"].endswith("/v1/messages")
    assert seen["headers"]["x-api-key"] == "sk-ant"
    assert seen["headers"]["anthropic-version"] == "2023-06-01"
    body = seen["body"]
    assert body["system"] == "Kısa cevap ver."  # sistem iletisi messages listesinden ayrıldı
    assert [m["role"] for m in body["messages"]] == ["user", "assistant", "user"]
    assert body["max_tokens"] == 4096

    assert result["choices"][0]["message"]["content"] == "merhaba"
    usage = result["usage"]
    assert usage.usage_source == UsageSource.PROVIDER_REPORTED
    assert usage.prompt_tokens == 11
    assert usage.completion_tokens == 4
    assert usage.total_tokens == 15  # strict, çift sayım yok
    assert usage.cached_prompt_tokens == 3


@pytest.mark.asyncio
async def test_auth_error_fails_fast_without_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    """401 → retryable olmayan ArenaError; yanlış anahtar yeniden deneme hakkı harcamaz."""
    attempts: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        return httpx.Response(401, text='{"error": "invalid api key"}')

    _patch_client(monkeypatch, handler)

    with pytest.raises(ArenaError) as exc_info:
        await _adapter().complete([{"role": "user", "content": "hi"}])

    assert exc_info.value.code == "GATEWAY_PROVIDER_ERROR"
    assert exc_info.value.retryable is False
    assert exc_info.value.details["status"] == 401
    assert len(attempts) == 1  # 401 yeniden denenmez


@pytest.mark.asyncio
async def test_max_tokens_stop_reason_raises_truncated_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """stop_reason == "max_tokens" surfaces as the distinct TRUNCATED_OUTPUT error."""

    def handler(request: httpx.Request) -> httpx.Response:
        body = _ok_body()
        body["stop_reason"] = "max_tokens"
        return httpx.Response(200, json=body)

    _patch_client(monkeypatch, handler)

    with pytest.raises(ArenaError) as exc_info:
        await _adapter().complete([{"role": "user", "content": "hi"}])

    assert exc_info.value.code == "TRUNCATED_OUTPUT"
    assert exc_info.value.retryable is False


@pytest.mark.asyncio
async def test_probe_unreachable_reports_pending_not_fake_verified() -> None:
    """Unreachable endpoint: honest PENDING_PROVIDER_PROBE, never fake-verified."""
    adapter = AnthropicProviderAdapter(base_url="http://127.0.0.1:9/v1", api_key="k", model_id="m")
    caps = await adapter.probe()
    assert all(status == CapabilityStatus.PENDING_PROVIDER_PROBE for status in caps.values())


@pytest.mark.asyncio
async def test_missing_usage_falls_back_to_derived_or_estimated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No usage in the response: honest derived/estimated labelling, never zeros
    dressed up as provider-reported."""
    body = {
        "id": "msg_no_usage",
        "model": "claude-sonnet-4-5",
        "content": [{"type": "text", "text": "tamam"}],
        "stop_reason": "end_turn",
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=body)

    _patch_client(monkeypatch, handler)
    result = await _adapter().complete([{"role": "user", "content": "selam"}])
    usage = result["usage"]
    assert usage.usage_source in (UsageSource.DERIVED, UsageSource.ESTIMATED)
    assert usage.total_tokens > 0
