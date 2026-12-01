"""Unit tests for the OpenCode server adapter's usage-reporting flow.

Contract (ADR-0006): the adapter first tries a temporary session whose assistant
message carries the provider-reported exact token usage. When the session flow is
unavailable it uses the stateless one-shot generate endpoint; a model ref that the
server cannot resolve (404) is retried with the same ref (the server occasionally
reloads its model registry) and then fails loudly — there is NO silent fallback to
the server-default model (single-model lock, C2).
"""

import asyncio
import json
from typing import Any

import httpx
import pytest

from arena_gateway.adapters.opencode_provider import OpenCodeServerAdapter
from arena_kernel.errors import ArenaError


def _patch_client(monkeypatch: pytest.MonkeyPatch, handler: Any) -> None:
    """Route every adapter request through an in-memory httpx.MockTransport."""
    real_client = httpx.AsyncClient

    def factory(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        kwargs.pop("transport", None)
        return real_client(transport=httpx.MockTransport(handler), *args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", factory)


def _adapter() -> OpenCodeServerAdapter:
    return OpenCodeServerAdapter(
        base_url="http://opencode.test",
        username="opencode",
        password="secret",
        model_id="genel",
        provider_id="genel",
    )


def _patch_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the transient-404 retry backoff instantaneous in tests."""

    async def instant_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr("asyncio.sleep", instant_sleep)


@pytest.mark.asyncio
async def test_complete_reports_provider_usage_via_session(monkeypatch: pytest.MonkeyPatch) -> None:
    """The session path yields exact provider-reported usage and cleans the session up."""
    deleted: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/session" and request.method == "POST":
            return httpx.Response(200, json={"data": {"id": "ses_test"}})
        if path == "/api/session/ses_test/prompt":
            return httpx.Response(200, json={"data": {"id": "msg_user"}})
        if path == "/api/experimental/session/ses_test/wait":
            return httpx.Response(204)
        if path == "/api/session/ses_test/message":
            return httpx.Response(200, json={"data": [
                {"type": "user", "content": []},
                {
                    "type": "assistant",
                    "id": "msg_asst",
                    "model": {"id": "genel", "providerID": "genel"},
                    "cost": 0.0123,
                    "tokens": {"input": 1842, "output": 56, "reasoning": 38, "cache": {"read": 9216, "write": 0}},
                    "content": [{"type": "reasoning", "text": "think"}, {"type": "text", "text": "ok"}],
                },
            ]})
        if path == "/api/session/ses_test" and request.method == "DELETE":
            deleted.append(path)
            return httpx.Response(204)
        return httpx.Response(500, text=f"unexpected {request.method} {path}")

    _patch_client(monkeypatch, handler)

    result = await _adapter().complete([{"role": "user", "content": "hi"}])

    usage = result["usage"]
    assert str(usage.usage_source) == "provider_reported"  # exact, not derived
    assert usage.prompt_tokens == 1842
    assert usage.completion_tokens == 56
    assert usage.total_tokens == 1898  # input + output, never double-counted
    assert usage.reasoning_tokens == 38
    assert usage.cached_prompt_tokens == 9216
    assert usage.cost == 0.0123
    assert result["model"] == "genel/genel"
    assert result["choices"][0]["message"]["content"] == "ok"
    assert deleted == ["/api/session/ses_test"]  # temporary session cleaned up
    # Session prompt gövdesi şemada yalnız "text" taşıdığından model/temperature
    # iletilmez; bu sessiz düşüş bayrakla raporlanır.
    assert result["forwarded_parameters"] == {"model": False, "temperature": False}


@pytest.mark.asyncio
async def test_complete_raises_when_model_ref_unresolved(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without a working session flow the stateless endpoint answers; a model ref
    that stays 404 across the retries fails loudly with GATEWAY_MODEL_UNRESOLVED —
    the server-default model is NEVER used silently (single-model lock, C2)."""
    calls: list[dict[str, Any] | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/session":
            return httpx.Response(500, text="session unavailable")  # session flow down
        body: dict[str, Any] = json.loads(request.content) if request.content else {}
        calls.append(body.get("model"))
        if path == "/api/experimental/generate/text" and body.get("model") is not None:
            return httpx.Response(404, json={"_tag": "ModelNotFoundError"})
        return httpx.Response(200, json={"data": {"text": "unused"}})

    _patch_sleep(monkeypatch)
    _patch_client(monkeypatch, handler)

    with pytest.raises(ArenaError) as exc_info:
        await _adapter().complete([{"role": "user", "content": "hi"}])

    assert exc_info.value.code == "GATEWAY_MODEL_UNRESOLVED"
    assert exc_info.value.retryable is False
    # 1 initial + 2 same-ref retries; NO server-default fallback call happened
    assert len(calls) == 3
    assert calls.count(None) == 0


@pytest.mark.asyncio
async def test_complete_retries_same_model_ref_on_transient_404(monkeypatch: pytest.MonkeyPatch) -> None:
    """A 404 right after a server restart (registry reload) is retried with the
    exact same model ref and resolves without dropping to the server default."""
    calls: list[dict[str, Any] | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/session":
            return httpx.Response(500, text="session unavailable")  # session flow down
        body: dict[str, Any] = json.loads(request.content) if request.content else {}
        calls.append(body.get("model"))
        if path == "/api/experimental/generate/text" and body.get("model") is not None and len(calls) == 1:
            return httpx.Response(404, json={"_tag": "ModelNotFoundError"})  # registry reload window
        return httpx.Response(200, json={"data": {"text": "ok"}})

    _patch_sleep(monkeypatch)
    _patch_client(monkeypatch, handler)

    result = await _adapter().complete([{"role": "user", "content": "hi"}])

    assert result["model"] == "genel"  # stayed on the requested ref, never fell back
    assert result["choices"][0]["message"]["content"] == "ok"
    assert calls.count(None) == 0  # no server-default fallback call happened
    assert len(calls) == 2  # 1 initial attempt + 1 successful retry
    # Stateless gövde model ref'i taşır; temperature şemada yer almadığından iletilmez.
    assert result["forwarded_parameters"] == {"model": True, "temperature": False}


@pytest.mark.asyncio
async def test_session_cleanup_failure_does_not_break_completion(monkeypatch: pytest.MonkeyPatch) -> None:
    """A failing session DELETE must not fail or degrade the completion result."""

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/session" and request.method == "POST":
            return httpx.Response(200, json={"data": {"id": "ses_stuck"}})
        if path == "/api/session/ses_stuck/prompt":
            return httpx.Response(200, json={"data": {"id": "msg_user"}})
        if path == "/api/experimental/session/ses_stuck/wait":
            return httpx.Response(204)
        if path == "/api/session/ses_stuck/message":
            return httpx.Response(200, json={"data": [{
                "type": "assistant",
                "id": "msg_asst",
                "model": {"id": "genel", "providerID": "genel"},
                "tokens": {"input": 10, "output": 5, "reasoning": 0, "cache": {"read": 0, "write": 0}},
                "content": [{"type": "text", "text": "fine"}],
            }]})
        if path == "/api/session/ses_stuck" and request.method == "DELETE":
            raise httpx.ConnectError("cleanup connection reset")
        return httpx.Response(500, text=f"unexpected {request.method} {path}")

    _patch_client(monkeypatch, handler)

    result = await _adapter().complete([{"role": "user", "content": "hi"}])

    assert result["choices"][0]["message"]["content"] == "fine"
    assert str(result["usage"].usage_source) == "provider_reported"


@pytest.mark.asyncio
async def test_session_wait_timeout_deletes_session_and_raises_within_deadline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A wait that outlives the session deadline aborts the chain, deletes the
    temporary session (stopping server-side generation) and raises
    GATEWAY_DEADLINE_EXCEEDED: the exhausted budget leaves no room for the
    stateless fallback attempt, so the call fails fast instead of hanging."""
    deleted: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/session" and request.method == "POST":
            return httpx.Response(200, json={"data": {"id": "ses_slow"}})
        if path == "/api/session/ses_slow/prompt":
            return httpx.Response(200, json={"data": {"id": "msg_user"}})
        if path == "/api/experimental/session/ses_slow/wait":
            await asyncio.sleep(1.0)  # overruns the (short) deadline budget
            return httpx.Response(204)
        if path == "/api/session/ses_slow" and request.method == "DELETE":
            deleted.append(path)
            return httpx.Response(204)
        return httpx.Response(500, text=f"unexpected {request.method} {path}")

    _patch_client(monkeypatch, handler)
    adapter = OpenCodeServerAdapter(
        base_url="http://opencode.test",
        model_id="genel",
        provider_id="genel",
        session_deadline_seconds=0.3,
    )

    with pytest.raises(ArenaError) as exc_info:
        await adapter.complete([{"role": "user", "content": "hi"}])

    assert exc_info.value.code == "GATEWAY_DEADLINE_EXCEEDED"
    assert deleted == ["/api/session/ses_slow"]  # generation stopped server-side


@pytest.mark.asyncio
async def test_stateless_attempt_consumes_remaining_deadline_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A stateless call that drags past the deadline is cut off at the budget
    boundary and surfaces as GATEWAY_DEADLINE_EXCEEDED (total time stays bounded)."""

    async def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/session":
            return httpx.Response(500, text="session unavailable")  # fails fast
        if path == "/api/experimental/generate/text":
            await asyncio.sleep(1.0)  # overruns the remaining budget
            return httpx.Response(200, json={"data": {"text": "too late"}})
        return httpx.Response(500, text=f"unexpected {request.method} {path}")

    _patch_client(monkeypatch, handler)
    adapter = OpenCodeServerAdapter(
        base_url="http://opencode.test",
        model_id="genel",
        provider_id="genel",
        session_deadline_seconds=0.3,
    )

    with pytest.raises(ArenaError) as exc_info:
        await adapter.complete([{"role": "user", "content": "hi"}])

    assert exc_info.value.code == "GATEWAY_DEADLINE_EXCEEDED"
    assert exc_info.value.retryable is True
