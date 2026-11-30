"""F-04 zombie healing tests: a 'running' experiment without a live orchestrator
task must be recoverable through the normal verbs (cancel/pause/resume)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from arena_kernel.errors import ArenaError


def _inject_running_without_task(state, objective="zombi kurbanı"):
    exp_id = "exp_zombie_test"
    state.experiments[exp_id] = {
        "id": exp_id,
        "spec_id": "spc_ghost",
        "objective": objective,
        "model_snapshot": "mock-agent-model",
        "status": "running",
        "candidates": [],
        "repetitions": 1,
        "threshold": 0.9,
        "created_at": "2026-11-30T00:00:00+00:00",
        "started_at": "2026-11-30T00:00:01+00:00",
        "finished_at": None,
        "error": None,
        "events": [],
        "event_seq": 0,
    }
    # deliberately NOT registering a task in state._tasks
    return state.experiments[exp_id]


def test_zombie_healed_to_failed_on_cancel(app_and_state):
    _app, state = app_and_state
    exp = _inject_running_without_task(state)
    # cancel → heal → terminal failed (the endpoint surfaces a 409, but the STATE
    # is recovered, which is what the rev-2 plan acceptance asks for).
    with pytest.raises(ArenaError):
        state.cancel(exp)
    assert exp["status"] == "failed"
    assert "Orkestratör görevi bulunamadı" in (exp["error"] or "")
    assert exp.get("finished_at")


def test_zombie_healed_on_pause(app_and_state):
    _app, state = app_and_state
    exp = _inject_running_without_task(state)
    with pytest.raises(ArenaError):
        state.pause(exp)
    assert exp["status"] == "failed"


def test_zombie_endpoint_recovery_cycle(app_and_state):
    """Full API cycle: zombie running → any verb heals → explicit run() revives it."""
    app, state = app_and_state
    with TestClient(app) as client:
        exp = _inject_running_without_task(state)
        response = client.post(f"/v1/experiments/{exp['id']}/cancel")
        assert response.status_code == 409  # illegal transition AFTER healing
        assert state.experiments[exp["id"]]["status"] == "failed"
        # now the operator can restart the run through the normal state machine
        state.experiments[exp["id"]]["candidates"] = []
        state.experiments[exp["id"]]["status"] = "built"
        revived = client.post(f"/v1/experiments/{exp['id']}/run")
        assert revived.status_code == 202
