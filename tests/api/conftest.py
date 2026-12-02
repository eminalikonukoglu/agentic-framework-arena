"""Shared fixtures for API-layer tests (rev-2 Faz 1 acceptance criteria)."""

from __future__ import annotations

import os

# Persist nothing between tests unless a test explicitly opts in via tmp_path.
# _state_file() reads this at create_app() time, so it must be set before that.
os.environ.setdefault("ARENA_STATE_FILE", "")
# B kapanışı: SDK alt-süreç koşumları (SDK import'u ~14 s) yalnız özel
# integration testinde gerçekten koşulur; hızlı API testleri referans yolu
# kullanır (SDK yolu test_pilot_sdk_bridge.py'de ayrıca ve gerçekten test edilir).
os.environ.setdefault("ARENA_SDK_EXECUTION", "off")

import pytest
from fastapi.testclient import TestClient

from arena_api.main import create_app


@pytest.fixture()
def app_and_state():
    app = create_app()
    state = app.state.arena_state
    return app, state


@pytest.fixture()
def client(app_and_state):
    app, _state = app_and_state
    with TestClient(app) as test_client:  # lifespan runs (startup + shutdown flush)
        yield test_client


@pytest.fixture()
def api(client):
    """Small helper namespace: create an approved spec and an experiment in one call."""

    class _Api:
        def make_experiment(self, frameworks=None, repetitions=1, objective="deneme amaçlı görev"):
            project = client.post("/v1/projects", json={"name": "t-test-proje"}).json()
            task_data: dict = {"objective": objective}
            if repetitions is not None:
                task_data["repetitions"] = repetitions
            if frameworks is not None:
                task_data["frameworks"] = frameworks
            spec = client.post(f"/v1/projects/{project['id']}/specs", json={"task_data": task_data}).json()
            client.post(f"/v1/specs/{spec['id']}/approve", params={"expected_hash": spec["spec_hash"]})
            exp = client.post("/v1/experiments", json={"spec_id": spec["id"]}).json()
            return project, spec, exp

    return _Api()
