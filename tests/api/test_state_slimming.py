"""rev-2 gate-finding acceptance tests: terminal candidate offload keeps reads intact.

The release gate (5 parallel clients × 10 min load) exposed that the main state
file grows with every completed run — each candidate record carries generated
source code, so 447 experiments meant a 15 MB JSON re-encoded (GIL held) every
save, stalling the event loop. Terminal candidates now move to
data/candidates/{exp_id}.json (sibling of the Faz-1.3 event offload); these
tests pin the write-once/lazy-read contract.
"""

from __future__ import annotations

import json
import time

import pytest
from fastapi.testclient import TestClient

from arena_api.main import create_app


@pytest.fixture()
def persistent_client(tmp_path, monkeypatch):
    """TestClient with a REAL state file — the default fixture disables persistence."""
    monkeypatch.setenv("ARENA_STATE_FILE", str(tmp_path / "arena_state.json"))
    app = create_app()
    with TestClient(app) as test_client:
        yield test_client, app.state.arena_state, tmp_path


def _make_experiment(client: TestClient, frameworks: list[str], repetitions: int = 1) -> dict:
    project = client.post("/v1/projects", json={"name": "t-slim-proje"}).json()
    task_data = {"objective": "slim test", "repetitions": repetitions, "frameworks": frameworks}
    spec = client.post(f"/v1/projects/{project['id']}/specs", json={"task_data": task_data}).json()
    client.post(f"/v1/specs/{spec['id']}/approve", params={"expected_hash": spec["spec_hash"]})
    return client.post("/v1/experiments", json={"spec_id": spec["id"]}).json()


def _run_to_terminal(client: TestClient, exp_id: str, timeout: float = 60.0) -> str:
    assert client.post(f"/v1/experiments/{exp_id}/build").status_code == 202
    assert client.post(f"/v1/experiments/{exp_id}/run").status_code == 202
    deadline = time.time() + timeout
    while time.time() < deadline:
        status = client.get(f"/v1/experiments/{exp_id}").json()["status"]
        if status in {"completed", "cancelled", "failed"}:
            return status
        time.sleep(0.1)
    raise AssertionError("deney terminal duruma ulaşmadı")


def _await_offloaded(client: TestClient, exp_id: str, timeout: float = 10.0) -> None:
    """status=completed observes BEFORE the finally-block offload → wait for the flag."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if client.get(f"/v1/experiments/{exp_id}").json().get("candidates_offloaded"):
            return
        time.sleep(0.05)
    raise AssertionError("aday kayıtları yan dosyaya taşınmadı")


def test_terminal_candidates_offload_and_reads_still_work(persistent_client):
    client, state, tmp_path = persistent_client
    exp = _make_experiment(client, ["langgraph", "crewai"])
    assert _run_to_terminal(client, exp["id"]) == "completed"
    _await_offloaded(client, exp["id"])

    detail = client.get(f"/v1/experiments/{exp['id']}").json()
    cids = detail["candidates"]
    assert len(cids) == 2
    # 1) main state no longer carries these candidates
    for cid in cids:
        assert cid not in state.candidates
    assert detail["candidates_offloaded"] is True
    assert detail["usage_totals_snapshot"]["candidates_counted"] == 2

    # 2) sidecar file written once and complete (incl. generated source)
    sidecar = tmp_path / "candidates" / f"{exp['id']}.json"
    assert sidecar.exists()
    blob = json.loads(sidecar.read_text(encoding="utf-8"))["candidates"]
    assert set(blob) == set(cids)
    assert all(c["code"] for c in blob.values())

    # 3) read paths hydrate transparently
    assert len(detail["candidate_details"]) == 2
    summary = client.get(f"/v1/experiments/{exp['id']}").json()["summary"]
    assert summary["frameworks"] == ["langgraph", "crewai"]
    assert summary["total_count"] == 2
    comparison = client.get(f"/v1/experiments/{exp['id']}/comparison")
    assert comparison.status_code == 200
    assert len(comparison.json()["comparisons"]) == 2
    ranking = client.post(f"/v1/experiments/{exp['id']}/rankings", json={})
    assert ranking.status_code == 200
    body = ranking.json()
    assert body["status"] == "RECOMMENDED" and body["winner"]

    # 4) export flows work through hydration (they need the source code)
    winner_cand = next(c for c in blob.values() if c["framework_id"] == body["winner"])
    export = client.post(f"/v1/candidates/{winner_cand['id']}/exports", params={"format": "zip"})
    assert export.status_code == 200
    assert len(export.json()["sha256"]) == 64

    # 5) list summary is snapshot-driven (no per-item file reads)
    listed = client.get("/v1/experiments").json()
    entry = next(e for e in listed if e["id"] == exp["id"])
    assert entry["total_count"] == 2
    assert entry["frameworks"] == ["langgraph", "crewai"]
    assert entry["usage_totals"]["candidates_counted"] == 2


def test_offload_survives_restart(tmp_path, monkeypatch):
    monkeypatch.setenv("ARENA_STATE_FILE", str(tmp_path / "arena_state.json"))
    app = create_app()
    with TestClient(app) as client:
        exp = _make_experiment(client, ["langgraph"])
        assert _run_to_terminal(client, exp["id"]) == "completed"
        _await_offloaded(client, exp["id"])

    # "restart": fresh app on the same state file (lifespan flushed on exit)
    app2 = create_app()
    with TestClient(app2) as client2:
        state2 = app2.state.arena_state
        # startup migration keeps the main state slim
        for cid in state2.experiments[exp["id"]]["candidates"]:
            assert cid not in state2.candidates
        assert state2.experiments[exp["id"]]["candidates_offloaded"] is True
        detail = client2.get(f"/v1/experiments/{exp['id']}").json()
        assert len(detail["candidate_details"]) == 1
        ranking = client2.post(f"/v1/experiments/{exp['id']}/rankings", json={})
        assert ranking.status_code == 200
        assert ranking.json()["status"] == "RECOMMENDED"
        winner = ranking.json()["winner"]
        blob = json.loads((tmp_path / "candidates" / f"{exp['id']}.json").read_text(encoding="utf-8"))["candidates"]
        winner_cand = next(c for c in blob.values() if c["framework_id"] == winner)
        export = client2.post(f"/v1/candidates/{winner_cand['id']}/exports", params={"format": "docker"})
        assert export.status_code == 200
        assert export.json()["format"] == "docker"


def test_rerun_after_terminal_hydrates_candidates(persistent_client):
    client, state, tmp_path = persistent_client
    exp = _make_experiment(client, ["langgraph"])
    assert _run_to_terminal(client, exp["id"]) == "completed"
    _await_offloaded(client, exp["id"])
    sidecar = tmp_path / "candidates" / f"{exp['id']}.json"
    assert sidecar.exists()

    # re-run of a terminal experiment (RUNNABLE includes completed): the records
    # come back to live state and the stale sidecar is removed so the next
    # finalize writes a fresh one instead of skipping (path.exists() guard).
    assert client.post(f"/v1/experiments/{exp['id']}/run").status_code == 202
    assert not sidecar.exists()
    assert state.experiments[exp["id"]].get("candidates_offloaded") is None
    cids = client.get(f"/v1/experiments/{exp['id']}").json()["candidates"]
    assert cids, "build sonrası aday listesi boş olamaz"
    assert all(cid in state.candidates for cid in cids)

    deadline = time.time() + 60
    body = None
    while time.time() < deadline:
        body = client.get(f"/v1/experiments/{exp['id']}").json()
        if body["status"] in {"completed", "cancelled", "failed"}:
            break
        time.sleep(0.1)
    assert body is not None and body["status"] == "completed"
    _await_offloaded(client, exp["id"])
    fresh = json.loads(sidecar.read_text(encoding="utf-8"))["candidates"]
    assert set(fresh) == set(cids)


def _wait_disk_state(state_file, predicate, timeout: float = 15.0) -> dict:
    """[10-03] Sabit sleep yerine durum-bazlı bekleme: debounced sweeper'ın adaptif
    gecikmesi (log'da 2.3 sn'ye kadar görüldü) flaky kırılmaların kök nedeniydi."""
    import json as _json

    deadline = time.time() + timeout
    last: dict = {}
    while time.time() < deadline:
        try:
            last = _json.loads(state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            time.sleep(0.1)
            continue
        if predicate(last):
            return last
        time.sleep(0.1)
    raise AssertionError(f"disk state {timeout} sn'de beklenen hâle gelmedi; son snapshot anahtarları: {sorted(last)}")


def test_state_file_payload_no_longer_caries_terminal_code(persistent_client):
    """The actual gate failure: the main state must not embed generated source of
    finished runs (candidate 'code' fields were ~87% of a 15 MB dump)."""
    client, state, tmp_path = persistent_client
    exp = _make_experiment(client, ["langgraph", "crewai", "agno"])
    assert _run_to_terminal(client, exp["id"]) == "completed"
    _await_offloaded(client, exp["id"])
    client.get("/healthz")  # trigger a save cycle
    on_disk = _wait_disk_state(
        tmp_path / "arena_state.json",
        lambda data: data.get("experiments", {}).get(exp["id"], {}).get("candidates_offloaded") is True
        and all(cid not in data.get("candidates", {}) for cid in exp["candidates"]),
    )
    for cid in exp["candidates"]:
        assert cid not in on_disk["candidates"]
    assert on_disk["experiments"][exp["id"]]["candidates_offloaded"] is True
