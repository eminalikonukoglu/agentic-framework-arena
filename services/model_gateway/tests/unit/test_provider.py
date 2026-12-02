"""Unit tests for LiveProviderAdapter."""

import json
from typing import Any

import httpx
import pytest

from arena_gateway.adapters.litellm_provider import LiveProviderAdapter
from arena_contracts import CapabilityStatus
from arena_kernel.errors import ArenaError


def _patch_client(monkeypatch: pytest.MonkeyPatch, handler: Any) -> None:
    """Route every adapter request through an in-memory httpx.MockTransport."""
    real_client = httpx.AsyncClient

    def factory(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        kwargs.pop("transport", None)
        return real_client(transport=httpx.MockTransport(handler), *args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", factory)


def _patch_sleep(monkeypatch: pytest.MonkeyPatch, log: list[float]) -> None:
    """Record retry backoff delays instead of actually sleeping."""

    async def fake_sleep(seconds: float) -> None:
        log.append(seconds)

    monkeypatch.setattr("asyncio.sleep", fake_sleep)


def _adapter() -> LiveProviderAdapter:
    return LiveProviderAdapter(base_url="http://provider.test/v1", api_key="sk-test", model_id="m")


def _ok_body() -> dict[str, Any]:
    return {
        "id": "resp_ok",
        "choices": [{"message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 5, "completion_tokens": 2},
    }


@pytest.mark.asyncio
async def test_live_provider_probe_unreachable(monkeypatch: pytest.MonkeyPatch) -> None:
    """Probe against an unreachable provider reports pending, never fake-verified."""
    adapter = LiveProviderAdapter(base_url="http://127.0.0.1:9/v1", model_id="test-model")
    caps = await adapter.probe()
    assert all(status == CapabilityStatus.PENDING_PROVIDER_PROBE for status in caps.values())


@pytest.mark.asyncio
async def test_live_provider_probe_reports_all_capabilities() -> None:
    """Probe always returns a status for every known capability."""
    adapter = LiveProviderAdapter(base_url="http://127.0.0.1:9/v1", model_id="test-model")
    caps = await adapter.probe()
    assert set(caps) == {"tool_calling", "streaming", "structured_output", "usage_reporting"}


@pytest.mark.asyncio
async def test_live_provider_missing_usage_without_bpe_is_estimated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Denetim düzeltmesi ([4-06] litellm tarafı): BPE tokenlaştırıcı hazır
    DEĞİLKEN provider usage da raporlamıyorsa chars/4 sayımı 'derived (kesin)'
    etiketi giymemeli — dürüst etiket 'estimated'."""
    import arena_gateway.adapters.litellm_provider as mod

    monkeypatch.setattr(mod, "token_counter_available", lambda: False)
    body = {
        "id": "resp_no_usage",
        "choices": [{"message": {"role": "assistant", "content": "tamam"}, "finish_reason": "stop"}],
        # usage yok
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=body)

    _patch_client(monkeypatch, handler)
    result = await _adapter().complete([{"role": "user", "content": "selam"}], max_tokens=8000)
    usage = result["usage"]
    assert usage.usage_source == "estimated"  # UsageRecord nesnesi
    assert usage.total_tokens > 0


@pytest.mark.asyncio
async def test_live_provider_retries_429_and_honors_retry_after(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A 429 with a numeric Retry-After header is retried once and succeeds;
    the header takes precedence over the exponential backoff schedule."""
    sleeps: list[float] = []
    attempts: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        if len(attempts) == 1:
            return httpx.Response(429, headers={"Retry-After": "3"}, text="rate limited")
        return httpx.Response(200, json=_ok_body())

    _patch_sleep(monkeypatch, sleeps)
    _patch_client(monkeypatch, handler)

    result = await _adapter().complete([{"role": "user", "content": "hi"}], max_tokens=8000)

    assert result["choices"][0]["message"]["content"] == "ok"
    assert sleeps == [3.0]  # Retry-After'a saygı (takvimdeki 1.0 yerine)
    assert len(attempts) == 2


@pytest.mark.asyncio
async def test_live_provider_gives_up_after_two_extra_attempts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """429/5xx rates: at most 2 EXTRA attempts with exponential backoff (1-2s),
    then a retryable ArenaError carrying the failing status."""
    sleeps: list[float] = []
    attempts: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        return httpx.Response(503, text="overloaded")

    _patch_sleep(monkeypatch, sleeps)
    _patch_client(monkeypatch, handler)

    with pytest.raises(ArenaError) as exc_info:
        await _adapter().complete([{"role": "user", "content": "hi"}])

    assert exc_info.value.code == "GATEWAY_PROVIDER_ERROR"
    assert exc_info.value.retryable is True
    assert exc_info.value.details["status"] == 503
    assert len(attempts) == 3  # 1 ilk istek + 2 ek deneme
    assert sleeps == [1.0, 2.0]  # üstel backoff takviminin ilk iki adımı


@pytest.mark.asyncio
async def test_live_provider_length_finish_reason_raises_truncated_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """finish_reason == "length" surfaces as the distinct TRUNCATED_OUTPUT error
    instead of silently returning cut-off content."""

    def handler(request: httpx.Request) -> httpx.Response:
        body = _ok_body()
        body["choices"][0]["finish_reason"] = "length"
        return httpx.Response(200, json=body)

    _patch_client(monkeypatch, handler)

    with pytest.raises(ArenaError) as exc_info:
        await _adapter().complete([{"role": "user", "content": "hi"}], max_tokens=8000)

    assert exc_info.value.code == "TRUNCATED_OUTPUT"
    assert exc_info.value.retryable is False


@pytest.mark.asyncio
async def test_live_provider_silently_drops_unsupported_response_format(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A 400 on the response_format-bearing body retries once with the plain body
    (C4: the field is silently skipped when the provider rejects it)."""
    seen_formats: list[Any] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else {}
        seen_formats.append(body.get("response_format"))
        if body.get("response_format") is not None:
            return httpx.Response(400, text="response_format not supported")
        return httpx.Response(200, json=_ok_body())

    _patch_client(monkeypatch, handler)

    result = await _adapter().complete(
        [{"role": "user", "content": "hi"}], response_format={"type": "json_object"}
    )

    assert seen_formats == [{"type": "json_object"}, None]  # ikinci istekte alan yok
    assert result["choices"][0]["message"]["content"] == "ok"
