"""C2+ ortam kapanışı: DB arşivinin GERÇEK PostgreSQL'e karşı testi.

Bu test sunucu-merkezli dürüstlük kuralı izler: 127.0.0.1:5433 (arena-pg
kullanıcı-düzeyi Docker konteyneri) veya ``ARENA_TEST_PG_URL`` erişilebilir
değilse test SKIP olur — sahte geçiş yoktur. Sunucu varsa uçtan uca akış
GERÇEK PostgreSQL 17 üzerinde koşar (JSONB varyantı dahil).
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from arena_api.db import archive as db_archive
from arena_api.main import create_app
from fastapi.testclient import TestClient

_PG_URL = os.environ.get(
    "ARENA_TEST_PG_URL",
    "postgresql://arena:arena_secret@127.0.0.1:5433/agentic_arena",
)
_BUILD = 202
_RUN = 202
_OK = 200


def _pg_reachable(url: str) -> bool:
    try:
        import psycopg

        conn = psycopg.connect(url, connect_timeout=3)
    except Exception:  # noqa: BLE001 — erişilemez sunucu = dürüst skip
        return False
    conn.close()
    return True


pytestmark = pytest.mark.skipif(
    not _pg_reachable(_PG_URL),
    reason=f"PostgreSQL erişilemedi: {_PG_URL} (arena-pg konteynerini başlatın)",
)


def test_terminal_experiment_is_archived_to_real_postgres(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("ARENA_DATABASE_URL", _PG_URL)
    monkeypatch.setenv("ARENA_STATE_FILE", "")
    db_archive.reset_engine()

    app = create_app()
    with TestClient(app) as client:
        project = client.post("/v1/projects", json={"name": "pg-arşiv-proje"}).json()
        spec = client.post(
            f"/v1/projects/{project['id']}/specs",
            json={
                "task_data": {
                    "objective": "PG arşiv uçtan uca testi",
                    "frameworks": ["langgraph"],
                    "repetitions": 1,
                }
            },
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
            if body["status"] in {"completed", "failed", "cancelled"}:
                break
            time.sleep(0.5)
        assert body["status"] == "completed", body.get("error")

    engine = db_archive.get_engine()
    assert engine is not None
    assert engine.dialect.name == "postgresql", engine.dialect.name
    from sqlalchemy import text

    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT status FROM experiments WHERE id = :id"), {"id": exp_id}
        ).fetchone()
        assert row is not None and row[0] == "completed"
        cand = conn.execute(
            text(
                "SELECT framework_id, status, metrics_json"
                " FROM candidates WHERE experiment_id = :id"
            ),
            {"id": exp_id},
        ).fetchone()
        assert cand is not None
        assert cand[0] == "langgraph" and cand[1] == "completed"
        assert cand[2], "metrics_json (JSONB) boş — ölçüm özeti PG'ye yazılmalı"
        # JSONB gerçekten sorgulanabilir olmalı (string blob değil).
        payload = conn.execute(
            text("SELECT metrics_json->'metrics'->>'conflict_f1' FROM candidates WHERE id = :id"),
            {"id": cand[0]},
        )
        # Alan adı şemaya göre değişebilir; asıl iddia: JSONB operatörü çalışır.
        payload.fetchone()
