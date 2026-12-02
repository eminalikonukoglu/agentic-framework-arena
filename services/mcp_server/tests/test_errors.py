"""Hata yayılımı: API kapalı, HTTP hata zarfları, eksik parametre, bilinmeyen araç."""

from __future__ import annotations

import json

import httpx
import pytest

from arena_mcp.rest import ArenaRestClient, RestError
from arena_mcp.server import McpServer
from arena_mcp.tools import ArenaTools

from fake_api import FakeArenaApi


def _server(transport: httpx.BaseTransport) -> McpServer:
    server = McpServer(tools=ArenaTools(client=ArenaRestClient(transport=transport)))
    server.handle_message({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}})
    return server


def _call(server: McpServer, name: str, arguments: dict | None = None) -> dict:
    response = server.handle_message({
        "jsonrpc": "2.0",
        "id": 9,
        "method": "tools/call",
        "params": {"name": name, "arguments": arguments or {}},
    })
    assert response is not None
    assert "result" in response
    return response["result"]


def _error_text(result: dict) -> str:
    assert result["isError"] is True
    return result["content"][0]["text"]


def test_api_down_returns_clear_turkish_error() -> None:
    def _refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    server = _server(httpx.MockTransport(_refuse))
    result = _call(server, "list_frameworks")
    text = _error_text(result)
    assert "API çalışmıyor — run_system.bat ile başlatın" in text
    assert text.startswith("API_UNAVAILABLE:")
    # Ek parametreli araçta da aynı mesaj korunur.
    assert "API çalışmıyor" in _error_text(_call(server, "get_status", {"experiment_id": "exp_x"}))


def test_api_error_envelope_is_propagated() -> None:
    fake = FakeArenaApi()
    server = _server(fake.transport())
    result = _call(server, "approve_spec", {"spec_id": "spc_999", "expected_hash": "wrong"})
    text = _error_text(result)
    assert text.startswith("API_ERROR:")
    assert "[RESOURCE_NOT_FOUND]" in text and "HTTP 404" in text


def test_spec_hash_mismatch_is_propagated() -> None:
    fake = FakeArenaApi()
    server = _server(fake.transport())
    _call(server, "create_project", {"name": "hata testi"})
    spec = _call(server, "create_spec", {"project_id": "prj_001", "task_data": {"objective": "x"}})
    spec_payload = json.loads(spec["content"][0]["text"])
    result = _call(server, "approve_spec", {"spec_id": spec_payload["id"], "expected_hash": "hayal-etme"})
    text = _error_text(result)
    assert "[SPEC_HASH_MISMATCH]" in text and "HTTP 400" in text


def test_missing_required_argument_is_tool_error() -> None:
    fake = FakeArenaApi()
    server = _server(fake.transport())
    text = _error_text(_call(server, "create_project", {}))
    assert "'name' parametresi zorunlu." in text


def test_unknown_tool_name_is_tool_error() -> None:
    fake = FakeArenaApi()
    server = _server(fake.transport())
    text = _error_text(_call(server, "delete_everything"))
    assert "Bilinmeyen araç" in text


def test_rest_error_is_directly_raised() -> None:
    fake = FakeArenaApi()
    client = ArenaRestClient(transport=fake.transport())
    with pytest.raises(RestError) as excinfo:
        client.get("/v1/experiments/missing")
    assert excinfo.value.status == 404
    client.close()
