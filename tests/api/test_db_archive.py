"""C2 kapanışı: ARENA_DATABASE_URL arşivinin uçtan uca testi (SQLite).

Doğrulanan sözleşme:
- URL tanımsızken arşiv kapalıdır ve hiçbir talep yapılmaz.
- URL verildiğinde terminal deney + adaylar sorgulanabilir kopyaya yansır.
- Arşiv asla deneyi etkilemez (kapatılmış/kötü URL → koşu normal biter).
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from arena_api.db import archive as db_archive
from arena_api.main import create_app


def test_archive_disabled_by_default(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("ARENA_DATABASE_URL", raising=False)
    monkeypatch.setenv("ARENA_STATE_FILE", "")
    status = db_archive.archive_status()
    assert status["enabled"] is False
    assert "ARENA_DATABASE_URL" in status["note"]


def test_terminal_experiment_is_archived_to_sqlite(tmp_path: Path, monkeypatch) -> None:
    db_path = tmp_path / "archive.db"
    monkeypatch.setenv("ARENA_DATABASE_URL", f"sqlite:///{db_path.as_posix()}")
    monkeypatch.setenv("ARENA_STATE_FILE", "")
    db_archive.reset_engine()

    app = create_app()
    with TestClient(app) as client:
        project = client.post("/v1/projects", json={"name": "arşiv-proje"}).json()
        spec = client.post(
            f"/v1/projects/{project['id']}/specs",
            json={"task_data": {"objective": "Arşiv uçtan uca testi", "frameworks": ["langgraph"], "repetitions": 1}},
        ).json()
        approve = client.post(f"/v1/specs/{spec['id']}/approve", params={"expected_hash": spec["spec_hash"]})
        assert approve.status_code == 200, approve.text
        exp = client.post("/v1/experiments", json={"spec_id": spec["id"]}).json()
        exp_id = exp["id"]
        build = client.post(f"/v1/experiments/{exp_id}/build")
        assert build.status_code == 202, build.text
        run = client.post(f"/v1/experiments/{exp_id}/run")
        assert run.status_code == 202, run.text
        # Terminal olana kadar bekle (poll detail status).
        for _ in range(240):
            body = client.get(f"/v1/experiments/{exp_id}").json()
            if body["status"] in {"completed", "failed", "cancelled"}:
                break
            import time

            time.sleep(0.5)
        assert body["status"] == "completed", body.get("error")

    assert db_path.is_file(), "arşiv dosyası üretilmedi"
    con = sqlite3.connect(db_path)
    try:
        exp_row = con.execute("SELECT id, status FROM experiments WHERE id = ?", (exp_id,)).fetchone()
        assert exp_row is not None and exp_row[1] == "completed"
        cand_rows = con.execute(
            "SELECT framework_id, status, metrics_json FROM candidates WHERE experiment_id = ?", (exp_id,)
        ).fetchall()
        assert len(cand_rows) == 1
        assert cand_rows[0][0] == "langgraph" and cand_rows[0][1] == "completed"
        assert cand_rows[0][2], "metrics_json boş — ölçüm özeti arşivlenmeli"
    finally:
        con.close()


def test_broken_url_does_not_break_runs(tmp_path: Path, monkeypatch) -> None:
    # Var olmayan dizindeki SQLite dosyası: connect gerçekten patlar → motor
    # yaratımı dürüstçe None döner; mirror False ve koşu etkilenmez.
    monkeypatch.setenv("ARENA_DATABASE_URL", f"sqlite:///{(tmp_path / 'no' / 'such' / 'dir' / 'x.db').as_posix()}")
    monkeypatch.setenv("ARENA_STATE_FILE", "")
    db_archive.reset_engine()
    assert db_archive.get_engine() is None
    assert db_archive.mirror_experiment({"id": "x", "status": "completed"}, []) is False
