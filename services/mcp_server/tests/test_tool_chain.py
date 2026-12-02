"""Uçtan uca araç zinciri: create_project → spec → approve → experiment → sonuçlar."""

from __future__ import annotations

import json

import pytest

from arena_mcp.rest import ArenaRestClient
from arena_mcp.server import McpServer
from arena_mcp.tools import ArenaTools

from fake_api import FakeArenaApi


@pytest.fixture()
def server() -> McpServer:
    fake = FakeArenaApi()
    return McpServer(tools=ArenaTools(client=ArenaRestClient(transport=fake.transport())))


def _call(server: McpServer, name: str, arguments: dict | None = None) -> dict:
    message = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": name, "arguments": arguments or {}},
    }
    response = server.handle_message(message)
    assert response is not None, "tools/call bildirim gibi değerlendirildi"
    assert "result" in response, response.get("error")
    return response["result"]


def _payload(result: dict) -> dict:
    assert result["isError"] is False
    block = result["content"][0]
    assert block["type"] == "text"
    return json.loads(block["text"])


def test_full_happy_path_chain(server: McpServer) -> None:
    server.handle_message({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}})

    # 1) list_frameworks
    frameworks = _payload(_call(server, "list_frameworks"))
    assert [fw["id"] for fw in frameworks] == ["crewai", "langgraph"]

    # 2) create_project (201)
    project = _payload(_call(server, "create_project", {"name": "MCP zincir testi"}))
    assert project["id"].startswith("prj_")
    project_id = project["id"]

    # 3) create_spec (201)
    spec = _payload(_call(server, "create_spec", {
        "project_id": project_id,
        "task_data": {"objective": "örnek amaç", "repetitions": 1, "threshold": 70},
    }))
    assert spec["status"] == "draft"
    spec_id, expected_hash = spec["id"], spec["spec_hash"]

    # 4) approve_spec (hash = QUERY parametresi)
    approved = _payload(_call(server, "approve_spec", {"spec_id": spec_id, "expected_hash": expected_hash}))
    assert approved["status"] == "approved"

    # 5) create_experiment (201)
    detail = _payload(_call(server, "create_experiment", {"spec_id": spec_id}))
    experiment_id = detail["id"]
    assert experiment_id.startswith("exp_")
    assert "candidate_details" in detail and "summary" in detail

    # 6) build_experiment (202) + 7) run_experiment (202)
    build = _payload(_call(server, "build_experiment", {"experiment_id": experiment_id}))
    assert build["status"] == "building"
    run = _payload(_call(server, "run_experiment", {"experiment_id": experiment_id}))
    assert run["status"] == "running"

    # 8) get_status
    status = _payload(_call(server, "get_status", {"experiment_id": experiment_id}))
    assert status["status"] in ("running", "completed")
    assert status["progress"]["total"] == 2

    # 9) get_events (after imleci)
    events = _payload(_call(server, "get_events", {"experiment_id": experiment_id, "after": 0}))
    assert len(events["events"]) == 2 and events["next_seq"] == 2
    events_after = _payload(_call(server, "get_events", {"experiment_id": experiment_id, "after": 2}))
    assert events_after["events"] == [] and events_after["next_seq"] == 2

    # 10) get_results — framework/durum/F1/token tablosu
    table = _call(server, "get_results", {"experiment_id": experiment_id})
    text = table["content"][0]["text"]
    assert "| Framework | Durum | F1 | Token |" in text
    assert "crewai" in text and "87.50" in text and "langgraph" in text
    assert "Toplam token: 340" in text

    # 11) export_report — markdown uç
    report = _call(server, "export_report", {"experiment_id": experiment_id})
    assert "# AFA reference experiment" in report["content"][0]["text"]
