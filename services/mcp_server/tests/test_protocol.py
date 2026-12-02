"""Protokol seviyesi testler: initialize, tools/list, resources/*, ping, hatalar."""

from __future__ import annotations

import json

import pytest

from arena_mcp.rest import ArenaRestClient
from arena_mcp.server import METHOD_NOT_FOUND, INVALID_PARAMS, PARSE_ERROR
from arena_mcp.tools import ArenaTools
from arena_mcp.server import McpServer

from fake_api import FakeArenaApi


@pytest.fixture()
def server() -> McpServer:
    fake = FakeArenaApi()
    return McpServer(tools=ArenaTools(client=ArenaRestClient(transport=fake.transport())))


def _request(server: McpServer, method: str, params: dict | None = None, request_id: int = 1) -> dict:
    message = {"jsonrpc": "2.0", "id": request_id, "method": method}
    if params is not None:
        message["params"] = params
    response = server.handle_message(message)
    assert response is not None
    return response


def test_initialize_returns_protocol_version_and_capabilities(server: McpServer) -> None:
    response = _request(server, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}})
    result = response["result"]
    assert result["protocolVersion"] == "2025-06-18"
    assert result["serverInfo"]["name"] == "arena-mcp"
    assert "tools" in result["capabilities"] and "resources" in result["capabilities"]


def test_ping_and_notifications(server: McpServer) -> None:
    assert _request(server, "ping")["result"] == {}
    # Bildirimler yanıt DÖNDÜRMEZ (JSON-RPC spec).
    assert server.handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None


def test_tools_list_shape_and_all_eleven_tools(server: McpServer) -> None:
    _request(server, "initialize", {})
    response = _request(server, "tools/list")
    tools = response["result"]["tools"]
    names = [tool["name"] for tool in tools]
    assert names == [
        "list_frameworks",
        "create_project",
        "create_spec",
        "approve_spec",
        "create_experiment",
        "build_experiment",
        "run_experiment",
        "get_status",
        "get_events",
        "get_results",
        "export_report",
    ]
    for tool in tools:
        assert tool["description"], tool["name"]
        schema = tool["inputSchema"]
        assert schema["type"] == "object"
        assert isinstance(schema["properties"], dict)
        for required_key in schema["required"]:
            assert required_key in schema["properties"], tool["name"]


def test_tools_list_via_raw_json_line(server: McpServer) -> None:
    # Taşıma bağımsızlık: satır-bazlı JSON metni de işlenir.
    response = server.handle_line(json.dumps({"jsonrpc": "2.0", "id": 7, "method": "initialize", "params": {}}))
    assert response is not None and response["id"] == 7
    response = server.handle_line(json.dumps({"jsonrpc": "2.0", "id": 8, "method": "tools/list"}))
    assert response is not None
    assert len(response["result"]["tools"]) == 11


def test_resources_list_and_templates(server: McpServer) -> None:
    _request(server, "initialize", {})
    uris = [r["uri"] for r in _request(server, "resources/list")["result"]["resources"]]
    assert "arena://system/health" in uris and "arena://experiments" in uris
    templates = _request(server, "resources/templates/list")["result"]["resourceTemplates"]
    assert templates[0]["uriTemplate"] == "arena://experiments/{id}"


def test_resources_read_experiment_detail(server: McpServer) -> None:
    _request(server, "initialize", {})
    response = _request(server, "resources/read", {"uri": "arena://experiments/exp_001"})
    contents = response["result"]["contents"]
    assert contents[0]["uri"] == "arena://experiments/exp_001"
    detail = json.loads(contents[0]["text"])
    assert detail["id"] == "exp_001"
    assert "candidate_details" in detail


def test_resources_read_unknown_uri_is_jsonrpc_error(server: McpServer) -> None:
    _request(server, "initialize", {})
    response = _request(server, "resources/read", {"uri": "arena://bogus/x"})
    assert response["error"]["code"] == INVALID_PARAMS
    response = _request(server, "resources/read", {"uri": "arena://experiments/x/y"})
    assert response["error"]["code"] == INVALID_PARAMS


def test_unknown_method_is_method_not_found(server: McpServer) -> None:
    _request(server, "initialize", {})
    response = _request(server, "sampling/createMessage")
    assert response["error"]["code"] == METHOD_NOT_FOUND


def test_parse_error_for_invalid_json(server: McpServer) -> None:
    response = server.handle_line("{geçersiz")
    assert response is not None and response["error"]["code"] == PARSE_ERROR


def test_batch_of_two_messages(server: McpServer) -> None:
    server.handle_line(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}))
    batch = json.dumps([
        {"jsonrpc": "2.0", "id": 2, "method": "ping"},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
    ])
    response = server.handle_line(batch)
    # Tek mesaj bekliyoruz: dizi desteği yok; parse hatası net raporlanır.
    assert response is not None and "error" in response
