"""ADR-012 kapanışı: orkestratörün JobQueue tabanlı zamanlayıcı modu.

``ARENA_EXPERIMENT_SCHEDULER=queue``: aday koşumları gerçek JobQueue üzerinden
dağıtılır (kalıcı PostgreSQL varsa o, yoksa InMemory). Varsayılan semaphore
davranışı değişmez; bu testler yalnız opt-in yolu kanıtlar.
"""

from __future__ import annotations

import os
import time

import pytest
from arena_api.db import archive as db_archive
from arena_api.main import create_app
from fastapi.testclient import TestClient

_PG_TEST_URL = os.environ.get(
    "ARENA_TEST_PG_URL",
    "postgresql+psycopg://arena:arena_secret@127.0.0.1:5433/agentic_arena",
)
_OK = 200
_BUILD = 202
_RUN = 202
_MIN_JOBS = 2
_TERMINAL = {"completed", "failed", "cancelled"}


def _pg_reachable() -> bool:
    try:
        import psycopg

        conn = psycopg.connect(_PG_TEST_URL.replace("+psycopg", ""), connect_timeout=3)
    except Exception:  # noqa: BLE001 — erişilemez sunucu = dürüst skip
        return False
    conn.close()
    return True


def _run_experiment(
    client: TestClient, objective: str, frameworks: list[str]
) -> tuple[dict, list[dict]]:
    project = client.post("/v1/projects", json={"name": "kuyruk-modu-proje"}).json()
    spec = client.post(
        f"/v1/projects/{project['id']}/specs",
        json={"task_data": {"objective": objective, "frameworks": frameworks, "repetitions": 1}},
    ).json()
    approve = client.post(
        f"/v1/specs/{spec['id']}/approve",
        params={"expected_hash": spec["spec_hash"]},
    )
    assert approve.status_code == _OK, approve.text
    exp = client.post("/v1/experiments", json={"spec_id": spec["id"]}).json()
    exp_id = exp["id"]
    build = client.post(f"/v1/experiments/{exp_id}/build")
    assert build.status_code == _BUILD, build.text
    run = client.post(f"/v1/experiments/{exp_id}/run")
    assert run.status_code == _RUN, run.text
    for _ in range(240):
        body = client.get(f"/v1/experiments/{exp_id}").json()
        if body["status"] in _TERMINAL:
            # Terminal deneylerde olay logu sidecar dosyaya taşınır — olayları
            # gerçek olay ucundan oku (dürüst okuma yolu budur).
            events = client.get(f"/v1/experiments/{exp_id}/events").json().get("events", [])
            return body, events
        time.sleep(0.5)
    pytest.fail("deney terminal duruma ulaşmadı")


def test_queue_scheduler_in_memory_backend(monkeypatch) -> None:
    monkeypatch.setenv("ARENA_STATE_FILE", "")
    monkeypatch.setenv("ARENA_EXPERIMENT_SCHEDULER", "queue")
    monkeypatch.delenv("ARENA_DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)

    app = create_app()
    with TestClient(app) as client:
        body, events = _run_experiment(
            client, "Kuyruk modu InMemory testi", ["langgraph", "crewai"]
        )
    assert body["status"] == "completed", body.get("error")
    modes = [e for e in events if e.get("type") == "run.scheduler_mode"]
    assert modes, "run.scheduler_mode olayı eksik — arka plan dürüst raporlanmalı"
    assert modes[0]["payload"]["backend"] == "in-memory"
    assert modes[0]["payload"]["jobs"] >= _MIN_JOBS


def test_queue_scheduler_postgres_backend(monkeypatch) -> None:
    if not _pg_reachable():
        pytest.skip(f"PostgreSQL erişilemedi: {_PG_TEST_URL}")
    monkeypatch.setenv("ARENA_STATE_FILE", "")
    monkeypatch.setenv("ARENA_EXPERIMENT_SCHEDULER", "queue")
    monkeypatch.setenv("ARENA_DATABASE_URL", _PG_TEST_URL)
    db_archive.reset_engine()

    app = create_app()
    with TestClient(app) as client:
        body, events = _run_experiment(client, "Kuyruk modu PostgreSQL testi", ["langgraph"])
    assert body["status"] == "completed", body.get("error")
    modes = [e for e in events if e.get("type") == "run.scheduler_mode"]
    assert modes and modes[0]["payload"]["backend"] == "postgres-persistent"

    from sqlalchemy import create_engine, text

    with create_engine(_PG_TEST_URL, future=True).connect() as conn:
        rows = conn.execute(
            text(
                "SELECT state, COUNT(*) FROM jobs"
                " WHERE job_type = 'run_candidate' GROUP BY state"
            )
        ).fetchall()
        states = dict(rows)
        assert states.get("completed", 0) >= 1, "kuyruk işleri kalıcı olarak tamamlanmalı"
        assert states.get("failed", 0) == 0
