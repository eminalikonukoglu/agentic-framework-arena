"""Unit tests for the Google Generative Language API (Gemini) adapter.

All HTTP traffic is served by an in-memory ``httpx.MockTransport`` — no real
network calls.
"""

import json
from typing import Any

import httpx
import pytest

from arena_contracts import CapabilityStatus, UsageSource
from arena_gateway.adapters.gemini_provider import GeminiProviderAdapter
from arena_kernel.errors import ArenaError


def _patch_client(monkeypatch: pytest.MonkeyPatch, handler: Any) -> None:
    """Route every adapter request through an in-memory httpx.MockTransport."""
    real_client = httpx.AsyncClient

    def factory(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        kwargs.pop("transport", None)
        return real_client(transport=httpx.MockTransport(handler), *args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", factory)


def _adapter() -> GeminiProviderAdapter:
    return GeminiProviderAdapter(base_url="http://gemini.test/v1beta", api_key="g-key", model_id="gemini-2.5-pro")


def _ok_body() -> dict[str, Any]:
    return {
        "responseId": "resp_gemini",
        "modelVersion": "gemini-2.5-pro",
        "candidates": [
            {
                "content": {"role": "model", "parts": [{"text": "merhaba"}]},
                "finishReason": "STOP",
            }
        ],
        "usageMetadata": {
            "promptTokenCount": 9,
            "candidatesTokenCount": 3,
            "thoughtsTokenCount": 5,
            "cachedContentTokenCount": 2,
        },
    }


@pytest.mark.asyncio
async def test_complete_converts_messages_and_reports_usage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """System → systemInstruction, assistant → model role, x-goog-api-key header,
    usageMetadata → provider_reported UsageRecord."""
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

    assert seen["url"].endswith("/v1beta/models/gemini-2.5-pro:generateContent")
    assert seen["headers"]["x-goog-api-key"] == "g-key"
    body = seen["body"]
    assert body["systemInstruction"] == {"parts": [{"text": "Kısa cevap ver."}]}
    assert [c["role"] for c in body["contents"]] == ["user", "model", "user"]
    assert body["generationConfig"] == {"temperature": 0.2, "maxOutputTokens": 4096}

    assert result["choices"][0]["message"]["content"] == "merhaba"
    usage = result["usage"]
    assert usage.usage_source == UsageSource.PROVIDER_REPORTED
    assert usage.prompt_tokens == 9
    assert usage.completion_tokens == 3
    assert usage.total_tokens == 12  # strict: prompt + completion, çift sayım yok
    assert usage.reasoning_tokens == 5
    assert usage.cached_prompt_tokens == 2


@pytest.mark.asyncio
async def test_auth_error_fails_fast_without_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    """400/401 style provider rejection → non-retryable ArenaError, tek deneme."""
    attempts: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        return httpx.Response(400, text='{"error": {"message": "API key not valid"}}')

    _patch_client(monkeypatch, handler)

    with pytest.raises(ArenaError) as exc_info:
        await _adapter().complete([{"role": "user", "content": "hi"}])

    assert exc_info.value.code == "GATEWAY_PROVIDER_ERROR"
    assert exc_info.value.retryable is False
    assert exc_info.value.details["status"] == 400
    assert len(attempts) == 1


@pytest.mark.asyncio
async def test_max_tokens_finish_reason_raises_truncated_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """finishReason == "MAX_TOKENS" surfaces as the distinct TRUNCATED_OUTPUT error."""

    def handler(request: httpx.Request) -> httpx.Response:
        body = _ok_body()
        body["candidates"][0]["finishReason"] = "MAX_TOKENS"
        return httpx.Response(200, json=body)

    _patch_client(monkeypatch, handler)

    with pytest.raises(ArenaError) as exc_info:
        await _adapter().complete([{"role": "user", "content": "hi"}])

    assert exc_info.value.code == "TRUNCATED_OUTPUT"
    assert exc_info.value.retryable is False


@pytest.mark.asyncio
async def test_probe_unreachable_reports_pending_not_fake_verified() -> None:
    """Unreachable endpoint: honest PENDING_PROVIDER_PROBE, never fake-verified."""
    adapter = GeminiProviderAdapter(base_url="http://127.0.0.1:9/v1beta", api_key="k", model_id="m")
    caps = await adapter.probe()
    assert all(status == CapabilityStatus.PENDING_PROVIDER_PROBE for status in caps.values())
