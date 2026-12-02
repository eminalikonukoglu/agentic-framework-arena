"""Unit tests for the subscription (CLI OAuth) adapters (multi-provider plan, A1).

Codex / ChatGPT (``~/.codex/auth.json`` → chatgpt.com backend Responses API)
and Claude Pro/Max (``~/.claude/.credentials.json`` → Messages API + OAuth
beta). Token files live in ``tmp_path``; all HTTP traffic is served by an
in-memory ``httpx.MockTransport`` — no real network calls. [4-01]: missing /
unreadable / expired credentials fail loudly with the exact ``login`` command
in the (Turkish) message — no silent fallback.
"""

import base64
import json
import time
from pathlib import Path
from typing import Any

import httpx
import pytest

from arena_contracts import CapabilityStatus, UsageSource
from arena_gateway.adapters.subscription_providers import (
    ChatGPTSubscriptionAdapter,
    ClaudeSubscriptionAdapter,
    CodexSubscriptionAdapter,
    SubscriptionAuthError,
)
from arena_kernel.errors import ArenaError


def _patch_client(monkeypatch: pytest.MonkeyPatch, handler: Any) -> None:
    """Route every adapter request through an in-memory httpx.MockTransport."""
    real_client = httpx.AsyncClient

    def factory(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        kwargs.pop("transport", None)
        return real_client(transport=httpx.MockTransport(handler), *args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", factory)


def _make_jwt(exp_epoch: float | None) -> str:
    """Unsigned test JWT whose ``exp`` claim is ``exp_epoch``."""
    header = base64.urlsafe_b64encode(json.dumps({"alg": "none"}).encode()).rstrip(b"=").decode()
    payload_claims = {"exp": exp_epoch} if exp_epoch is not None else {}
    payload = base64.urlsafe_b64encode(json.dumps(payload_claims).encode()).rstrip(b"=").decode()
    return f"{header}.{payload}.sig"


def _codex_file(tmp_path: Path, *, token: str | None = None, api_key: str | None = None) -> str:
    data: dict[str, Any] = {}
    if api_key is not None:
        data["OPENAI_API_KEY"] = api_key
    if token is not None:
        data["tokens"] = {"access_token": token, "account_id": "acct_123"}
    path = tmp_path / "auth.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


def _responses_ok_body() -> dict[str, Any]:
    return {
        "id": "resp_sub_ok",
        "model": "gpt-5",
        "status": "completed",
        "output": [
            {
                "type": "message",
                "content": [{"type": "output_text", "text": "tamam"}],
            }
        ],
        "usage": {
            "input_tokens": 7,
            "output_tokens": 2,
            "output_tokens_details": {"reasoning_tokens": 0},
            "input_tokens_details": {"cached_tokens": 4},
        },
    }


# --- CodexSubscriptionAdapter ---


@pytest.mark.asyncio
async def test_codex_happy_path_posts_responses_api_with_jwt_token(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """JWT access token flows as Bearer + account header to the codex endpoint."""
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["headers"] = dict(request.headers)
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=_responses_ok_body())

    _patch_client(monkeypatch, handler)
    oauth_file = _codex_file(tmp_path, token=_make_jwt(time.time() + 3600))
    adapter = CodexSubscriptionAdapter(
        base_url="http://chatgpt.test/backend-api", oauth_file=oauth_file, model_id="gpt-5"
    )
    result = await adapter.complete(
        [
            {"role": "system", "content": "Kısa cevap ver."},
            {"role": "user", "content": "Merhaba"},
        ]
    )

    assert seen["url"].endswith("/backend-api/codex/responses")
    assert seen["headers"]["authorization"].startswith("Bearer ")
    assert seen["headers"]["chatgpt-account-id"] == "acct_123"
    body = seen["body"]
    assert body["model"] == "gpt-5"
    assert body["instructions"] == "Kısa cevap ver."  # sistem iletisi instructions'a ayrıldı
    assert body["input"] == [{"role": "user", "content": [{"type": "input_text", "text": "Merhaba"}]}]
    assert body["max_output_tokens"] == 4096

    usage = result["usage"]
    assert usage.usage_source == UsageSource.PROVIDER_REPORTED
    assert usage.prompt_tokens == 7
    assert usage.completion_tokens == 2
    assert usage.cached_prompt_tokens == 4
    assert result["choices"][0]["message"]["content"] == "tamam"


@pytest.mark.asyncio
async def test_codex_opaque_api_key_in_auth_file_is_used(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """auth.json with only OPENAI_API_KEY: the opaque key is sent as Bearer."""
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["headers"] = dict(request.headers)
        return httpx.Response(200, json=_responses_ok_body())

    _patch_client(monkeypatch, handler)
    oauth_file = _codex_file(tmp_path, api_key="sk-opaque")
    adapter = CodexSubscriptionAdapter(
        base_url="http://chatgpt.test/backend-api", oauth_file=oauth_file, model_id="gpt-5"
    )
    await adapter.complete([{"role": "user", "content": "hi"}])
    assert seen["headers"]["authorization"] == "Bearer sk-opaque"


@pytest.mark.asyncio
async def test_codex_missing_token_file_fails_fast_with_login_hint(tmp_path: Path) -> None:
    """Missing auth.json → clear Turkish error pointing at `codex login`."""
    adapter = CodexSubscriptionAdapter(oauth_file=str(tmp_path / "yok.json"), model_id="gpt-5")
    with pytest.raises(SubscriptionAuthError) as exc_info:
        await adapter.complete([{"role": "user", "content": "hi"}])
    assert exc_info.value.code == "GATEWAY_SUBSCRIPTION_AUTH"
    assert "bulunamadı" in exc_info.value.message
    assert "codex login" in exc_info.value.message


@pytest.mark.asyncio
async def test_codex_expired_jwt_fails_fast_with_login_hint(tmp_path: Path) -> None:
    """Expired JWT → clear Turkish error pointing at `codex login`, no silent retry."""
    oauth_file = _codex_file(tmp_path, token=_make_jwt(time.time() - 60))
    adapter = CodexSubscriptionAdapter(oauth_file=oauth_file, model_id="gpt-5")
    with pytest.raises(SubscriptionAuthError) as exc_info:
        await adapter.complete([{"role": "user", "content": "hi"}])
    assert "süresi dolmuş" in exc_info.value.message
    assert "codex login" in exc_info.value.message


@pytest.mark.asyncio
async def test_codex_provider_401_maps_to_login_hint(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Server-side 401 (revoked token) → SubscriptionAuthError, not generic error."""
    oauth_file = _codex_file(tmp_path, token=_make_jwt(None))  # exp iddiası yok: sunucu karar verir

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text="unauthorized")

    _patch_client(monkeypatch, handler)
    adapter = CodexSubscriptionAdapter(oauth_file=oauth_file, model_id="gpt-5")
    with pytest.raises(SubscriptionAuthError) as exc_info:
        await adapter.complete([{"role": "user", "content": "hi"}])
    assert "codex login" in exc_info.value.message


# --- ChatGPTSubscriptionAdapter ---


@pytest.mark.asyncio
async def test_chatgpt_happy_path_uses_plain_responses_endpoint(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """ChatGPT subscription variant posts to /responses (without /codex)."""
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        return httpx.Response(200, json=_responses_ok_body())

    _patch_client(monkeypatch, handler)
    oauth_file = _codex_file(tmp_path, token=_make_jwt(time.time() + 3600))
    adapter = ChatGPTSubscriptionAdapter(
        base_url="http://chatgpt.test/backend-api", oauth_file=oauth_file, model_id="gpt-5"
    )
    result = await adapter.complete([{"role": "user", "content": "hi"}])

    assert seen["url"].endswith("/backend-api/responses")
    assert seen["url"].endswith("codex/responses") is False
    assert result["usage"].usage_source == UsageSource.PROVIDER_REPORTED


@pytest.mark.asyncio
async def test_chatgpt_missing_token_file_fails_fast_with_login_hint(tmp_path: Path) -> None:
    adapter = ChatGPTSubscriptionAdapter(oauth_file=str(tmp_path / "yok.json"), model_id="gpt-5")
    with pytest.raises(SubscriptionAuthError) as exc_info:
        await adapter.complete([{"role": "user", "content": "hi"}])
    assert "codex login" in exc_info.value.message


@pytest.mark.asyncio
async def test_chatgpt_expired_jwt_fails_fast_with_login_hint(tmp_path: Path) -> None:
    oauth_file = _codex_file(tmp_path, token=_make_jwt(time.time() - 60))
    adapter = ChatGPTSubscriptionAdapter(oauth_file=oauth_file, model_id="gpt-5")
    with pytest.raises(SubscriptionAuthError) as exc_info:
        await adapter.complete([{"role": "user", "content": "hi"}])
    assert "süresi dolmuş" in exc_info.value.message
    assert "codex login" in exc_info.value.message


# --- ClaudeSubscriptionAdapter ---


def _claude_file(
    tmp_path: Path,
    *,
    token: str,
    expires_at_ms: float | None = None,
    nested: bool = True,
) -> str:
    entry: dict[str, Any] = {"accessToken": token, "subscriptionType": "max"}
    if expires_at_ms is not None:
        entry["expiresAt"] = expires_at_ms
    data: dict[str, Any] = (
        {"claudeAiOauth": entry, "oauthAccount": {"accountUuid": "u-1"}} if nested else {**entry, "oauthAccount": {"accountUuid": "u-1"}}
    )
    path = tmp_path / ".credentials.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


def _messages_ok_body() -> dict[str, Any]:
    return {
        "id": "msg_claude_sub",
        "model": "claude-sonnet-4-5",
        "content": [{"type": "text", "text": "tamam"}],
        "stop_reason": "end_turn",
        "usage": {"input_tokens": 6, "output_tokens": 3},
    }


@pytest.mark.asyncio
async def test_claude_happy_path_posts_messages_with_oauth_headers(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Nested claudeAiOauth shape: Bearer token + anthropic-beta oauth header."""
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["headers"] = dict(request.headers)
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=_messages_ok_body())

    _patch_client(monkeypatch, handler)
    oauth_file = _claude_file(
        tmp_path, token=_make_jwt(time.time() + 3600), expires_at_ms=(time.time() + 3600) * 1000
    )
    adapter = ClaudeSubscriptionAdapter(
        base_url="http://anthropic.test", oauth_file=oauth_file, model_id="claude-sonnet-4-5"
    )
    result = await adapter.complete(
        [
            {"role": "system", "content": "Kısa cevap ver."},
            {"role": "user", "content": "Merhaba"},
        ]
    )

    assert seen["url"].endswith("/v1/messages")
    assert seen["headers"]["authorization"].startswith("Bearer ")
    assert seen["headers"]["anthropic-version"] == "2023-06-01"
    assert seen["headers"]["anthropic-beta"] == "oauth-2025-04-20"
    body = seen["body"]
    assert body["system"] == "Kısa cevap ver."
    assert body["messages"] == [{"role": "user", "content": "Merhaba"}]

    usage = result["usage"]
    assert usage.usage_source == UsageSource.PROVIDER_REPORTED
    assert usage.prompt_tokens == 6
    assert usage.completion_tokens == 3
    assert result["choices"][0]["message"]["content"] == "tamam"


@pytest.mark.asyncio
async def test_claude_flat_credentials_shape_is_tolerated(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Flat {"accessToken", "expiresAt"} shape (no claudeAiOauth wrapper) works."""
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["headers"] = dict(request.headers)
        return httpx.Response(200, json=_messages_ok_body())

    _patch_client(monkeypatch, handler)
    oauth_file = _claude_file(
        tmp_path, token=_make_jwt(time.time() + 3600), expires_at_ms=(time.time() + 3600) * 1000, nested=False
    )
    adapter = ClaudeSubscriptionAdapter(oauth_file=oauth_file, model_id="claude-sonnet-4-5")
    await adapter.complete([{"role": "user", "content": "hi"}])
    assert seen["headers"]["authorization"].startswith("Bearer ")


@pytest.mark.asyncio
async def test_claude_missing_token_file_fails_fast_with_login_hint(tmp_path: Path) -> None:
    """Missing credentials file → clear Turkish error pointing at `claude login`."""
    adapter = ClaudeSubscriptionAdapter(oauth_file=str(tmp_path / "yok.json"), model_id="m")
    with pytest.raises(SubscriptionAuthError) as exc_info:
        await adapter.complete([{"role": "user", "content": "hi"}])
    assert exc_info.value.code == "GATEWAY_SUBSCRIPTION_AUTH"
    assert "bulunamadı" in exc_info.value.message
    assert "claude login" in exc_info.value.message


@pytest.mark.asyncio
async def test_claude_expired_token_fails_fast_with_login_hint(tmp_path: Path) -> None:
    """Expired expiresAt (epoch ms) → clear Turkish error pointing at `claude login`."""
    oauth_file = _claude_file(
        tmp_path, token=_make_jwt(time.time() + 3600), expires_at_ms=(time.time() - 60) * 1000
    )
    adapter = ClaudeSubscriptionAdapter(oauth_file=oauth_file, model_id="m")
    with pytest.raises(SubscriptionAuthError) as exc_info:
        await adapter.complete([{"role": "user", "content": "hi"}])
    assert "süresi dolmuş" in exc_info.value.message
    assert "claude login" in exc_info.value.message


@pytest.mark.asyncio
async def test_claude_token_without_expiry_field_still_attempts_call(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Some credential shapes omit expiresAt: the call proceeds honestly and a
    server-side rejection still surfaces with the login hint."""
    oauth_file = _claude_file(tmp_path, token=_make_jwt(None), expires_at_ms=None)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, text="oauth expired")

    _patch_client(monkeypatch, handler)
    adapter = ClaudeSubscriptionAdapter(oauth_file=oauth_file, model_id="m")
    with pytest.raises(SubscriptionAuthError) as exc_info:
        await adapter.complete([{"role": "user", "content": "hi"}])
    assert "claude login" in exc_info.value.message


# --- Honest local probes (no network) ---


@pytest.mark.asyncio
async def test_subscription_probe_reports_failed_when_credentials_missing(tmp_path: Path) -> None:
    """Probe is honest (ADR-0005) and network-free: unreadable token file → "failed".

    ``CapabilityStatus`` enum'unda "failed" üyesi yoktur; StrEnum sözleşmesiyle
    düz dize değeri karşılaştırılır.
    """
    codex = CodexSubscriptionAdapter(oauth_file=str(tmp_path / "yok.json"), model_id="m")
    chatgpt = ChatGPTSubscriptionAdapter(oauth_file=str(tmp_path / "yok.json"), model_id="m")
    claude = ClaudeSubscriptionAdapter(oauth_file=str(tmp_path / "yok.json"), model_id="m")
    for adapter in (codex, chatgpt, claude):
        caps = await adapter.probe()
        assert all(status == "failed" for status in caps.values())


@pytest.mark.asyncio
async def test_subscription_probe_reports_pending_when_credentials_readable(tmp_path: Path) -> None:
    oauth_file = _codex_file(tmp_path, token=_make_jwt(time.time() + 3600))
    codex = CodexSubscriptionAdapter(oauth_file=oauth_file, model_id="m")
    caps = await codex.probe()
    assert all(status == CapabilityStatus.PENDING_PROVIDER_PROBE for status in caps.values())

@pytest.mark.asyncio
async def test_responses_incomplete_status_raises_truncated_output(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """status == "incomplete" surfaces as the distinct TRUNCATED_OUTPUT error."""
    oauth_file = _codex_file(tmp_path, token=_make_jwt(time.time() + 3600))
    body = {
        "id": "resp_trunc",
        "status": "incomplete",
        "incomplete_details": {"reason": "max_output_tokens"},
        "output": [],
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=body)

    _patch_client(monkeypatch, handler)
    adapter = CodexSubscriptionAdapter(oauth_file=oauth_file, model_id="gpt-5")
    with pytest.raises(ArenaError) as exc_info:
        await adapter.complete([{"role": "user", "content": "hi"}])
    assert exc_info.value.code == "TRUNCATED_OUTPUT"
    assert "max_output_tokens" in exc_info.value.message
