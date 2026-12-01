"""Faz 1 acceptance tests: persistence failures must never poison a healthy run.

Covers the rev-2 plan §3 Faz-1 criteria:
- os.replace PermissionError bursts (external holder / AV / reader) → the
  experiment still completes and state eventually lands on disk (F-03/F-03b).
- A parallel create/pause/read burst produces zero bare 500s (F-02/F-03 blast).
"""

from __future__ import annotations

import json
import os
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

import arena_api.experiments as experiments_module
from arena_api.main import create_app


@pytest.fixture()
def isolated_state_file(tmp_path, monkeypatch):
    monkeypatch.setenv("ARENA_STATE_FILE", str(tmp_path / "arena_state.json"))
    app = create_app()
    with TestClient(app) as test_client:
        yield test_client, app.state.arena_state, tmp_path / "arena_state.json"


def test_completed_despite_replace_permission_errors(isolated_state_file, monkeypatch):
    """3× PermissionError on os.replace → experiment still completes, state still lands."""
    test_client, state, state_path = isolated_state_file

    real_replace = experiments_module.os.replace
    calls = {"count": 0}

    def flaky_replace(src, dst):
        if calls["count"] < 3:
            calls["count"] += 1
            raise PermissionError(5, "Erişim engellendi (winerror 5 simülasyonu)")
        return real_replace(src, dst)

    monkeypatch.setattr(experiments_module.os, "replace", flaky_replace)

    project = test_client.post("/v1/projects", json={"name": "t-persist"}).json()
    spec = test_client.post(
        f"/v1/projects/{project['id']}/specs",
        json={"task_data": {"objective": "kalıcılık dayanıklılığı", "repetitions": 1, "frameworks": ["langgraph"]}},
    ).json()
    test_client.post(f"/v1/specs/{spec['id']}/approve", params={"expected_hash": spec["spec_hash"]})
    exp = test_client.post("/v1/experiments", json={"spec_id": spec["id"]}).json()

    test_client.post(f"/v1/experiments/{exp['id']}/build")
    run_response = test_client.post(f"/v1/experiments/{exp['id']}/run")
    assert run_response.status_code == 202, run_response.text

    deadline = time.time() + 120
    terminal = None
    while time.time() < deadline:
        body = test_client.get(f"/v1/experiments/{exp['id']}").json()
        if body["status"] in {"completed", "failed", "cancelled"}:
            terminal = body
            break
        time.sleep(0.5)
    assert terminal is not None, "deney zamanında terminal duruma gelmedi"
    assert terminal["status"] == "completed", terminal.get("error")
    assert calls["count"] >= 3, "PermissionError simülasyonu hiç tetiklenmedi"
    assert state.persist_healthy is True

    state.flush_now()
    persisted = json.loads(state_path.read_text(encoding="utf-8"))
    assert persisted["experiments"][exp["id"]]["status"] == "completed"


def test_parallel_burst_has_zero_bare_500s(app_and_state):
    """A 200-call concurrent burst (create/spec/pause/events) → no bare-text 500s."""
    _app, _state = app_and_state
    clients = [TestClient(_app) for _ in range(8)]  # TestClient per thread

    def _one(index: int) -> int:
        worker = clients[index % len(clients)]
        try:
            project = worker.post("/v1/projects", json={"name": f"t-burst-{index}"}).json()
            if "id" not in project:
                return 1
            spec = worker.post(
                f"/v1/projects/{project['id']}/specs",
                json={"task_data": {"objective": f"paralel yük {index}", "repetitions": 1, "frameworks": ["langgraph"]}},
            ).json()
            if "id" not in spec:
                return 1
            worker.post(f"/v1/specs/{spec['id']}/approve", params={"expected_hash": spec["spec_hash"]})
            exp = worker.post("/v1/experiments", json={"spec_id": spec["id"]}).json()
            if "id" not in exp:
                return 1
            worker.post(f"/v1/experiments/{exp['id']}/pause")
            worker.get(f"/v1/experiments/{exp['id']}/events")
            worker.get(f"/v1/experiments/{exp['id']}")
            return 0
        except Exception:
            return 1

    with ThreadPoolExecutor(max_workers=16) as pool:
        failures = sum(pool.map(_one, range(200)))
    assert failures == 0, f"{failures} istek hata döndürdü (beklenen: 0)"


def test_state_file_grows_no_more_via_terminal_events(tmp_path, monkeypatch):
    """Faz 1.3: a finished experiment's events live in data/events/, not in main state."""
    monkeypatch.setenv("ARENA_STATE_FILE", str(tmp_path / "arena_state.json"))
    app = create_app()
    state = app.state.arena_state
    with TestClient(app) as test_client:
        project = test_client.post("/v1/projects", json={"name": "t-offload"}).json()
        spec = test_client.post(
            f"/v1/projects/{project['id']}/specs",
            json={"task_data": {"objective": "olay taşıma", "repetitions": 1, "frameworks": ["langgraph"]}},
        ).json()
        test_client.post(f"/v1/specs/{spec['id']}/approve", params={"expected_hash": spec["spec_hash"]})
        exp = test_client.post("/v1/experiments", json={"spec_id": spec["id"]}).json()
        test_client.post(f"/v1/experiments/{exp['id']}/build")
        test_client.post(f"/v1/experiments/{exp['id']}/run")
        deadline = time.time() + 120
        while time.time() < deadline:
            body = test_client.get(f"/v1/experiments/{exp['id']}").json()
            # terminal status may be observed BEFORE the async finalize sets the
            # offload flag (sidecar write happens off the lock) → wait for both
            if body["status"] == "completed" and body.get("events_offloaded"):
                break
            time.sleep(0.5)
        state.flush_now()
        # [10-03] flush_now ile finalize arasındaki yarış durumunda tek okuma
        # kırılgandı (koşu-1'de girmişti); disk durumuna kadar bekleyen okuma.
        deadline = time.time() + 15
        persisted: dict = {}
        while time.time() < deadline:
            try:
                persisted = json.loads((tmp_path / "arena_state.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                time.sleep(0.1)
                continue
            stored_candidate = persisted.get("experiments", {}).get(exp["id"], {})
            if stored_candidate.get("events_offloaded") is True and stored_candidate.get("events") == []:
                break
            time.sleep(0.1)
        stored = persisted["experiments"][exp["id"]]
        assert stored.get("events_offloaded") is True
        assert stored["events"] == []
        events_file = tmp_path / "events" / f"{exp['id']}.json"
        assert events_file.exists()
        offloaded = json.loads(events_file.read_text(encoding="utf-8"))
        assert offloaded["experiment_id"] == exp["id"]
        assert any(evt["type"] == "experiment.completed" for evt in offloaded["events"])
