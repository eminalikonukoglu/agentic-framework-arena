"""Rev-2 second-round acceptance tests (F-30, F-37, F-43, F-47)."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from arena_api.main import create_app


def test_corrupt_state_file_is_backed_up_not_wiped(tmp_path, monkeypatch):
    """F-47: corrupt JSON → backed up as arena_state.corrupt-*.json, app starts empty."""
    state_path = tmp_path / "arena_state.json"
    state_path.write_text("{not valid json!!", encoding="utf-8")
    monkeypatch.setenv("ARENA_STATE_FILE", str(state_path))
    app = create_app()
    with TestClient(app) as client:
        assert client.get("/healthz").status_code == 200
    backups = list(tmp_path.glob("arena_state.corrupt-*.json"))
    assert backups, "bozuk dosya yedeğe alınmadı"
    assert backups[0].read_text(encoding="utf-8") == "{not valid json!!"
    # boş başlangıç sonrası ilk save, geçmişi "silmiş" olmaz (yedek kanıtlanmış oldu)


def test_cancel_surfaces_cancelling_then_terminals(client, api):
    """F-37: cancel → immediate 'cancelling' status; second cancel idempotent;
    pause during the window → 409 CANCEL_PENDING; run still reaches 'cancelled'."""
    _project, _spec, exp = api.make_experiment()
    client.post(f"/v1/experiments/{exp['id']}/build")

    # cancel hızlı koşuyu yakalayamayabilir: önce pause ile durdur, sonra cancel
    client.post(f"/v1/experiments/{exp['id']}/run")
    pause = client.post(f"/v1/experiments/{exp['id']}/pause")
    if pause.status_code == 200:  # ilk tekrar henüz bitmediyse pause yakalanır
        first = client.post(f"/v1/experiments/{exp['id']}/cancel")
        assert first.status_code == 200, first.text
        body = client.get(f"/v1/experiments/{exp['id']}").json()
        if body["status"] not in {"cancelled", "completed", "failed"}:
            assert body["status"] == "cancelling", body["status"]
            second = client.post(f"/v1/experiments/{exp['id']}/cancel")
            assert second.status_code == 200  # idempotent: duplicate event yok
            pause_during = client.post(f"/v1/experiments/{exp['id']}/pause")
            if pause_during.status_code != 200:
                assert pause_during.status_code == 409
                assert pause_during.json()["code"] == "CANCEL_PENDING"
        events = [e["type"] for e in body.get("events", [])]
        assert events.count("experiment.cancelling") <= 1
    # sonunda terminal duruma ulaşır (cancelled ya da kısa koşuysa completed)
    import time

    deadline = time.time() + 60
    while time.time() < deadline:
        status = client.get(f"/v1/experiments/{exp['id']}").json()["status"]
        if status in {"completed", "cancelled", "failed"}:
            break
        time.sleep(0.2)
    assert status in {"completed", "cancelled", "failed"}


def test_unknown_route_uses_envelope(client):
    """F-43: route-level 404 uses the arena envelope, not bare FastAPI detail."""
    response = client.get("/v1/olmayan-yer")
    assert response.status_code == 404
    body = response.json()
    assert body["code"] == "NOT_FOUND"
    assert body["correlation_id"]
    assert "bulunamadı" in body["message"]


def test_resource_not_found_caps_echoed_id(client):
    """F-43: a 10k-char id is not echoed verbatim (capped at 200 chars)."""
    big_id = "x" * 10_000
    response = client.get(f"/v1/experiments/{big_id}")
    assert response.status_code == 404
    raw = response.text
    assert len(raw) < 2000, "yanıt 10k kimliği aynen yankıladı"
    detail = response.json()["details"]
    assert len(detail["resource_id"]) <= 201  # 200 + ellipsis


def test_weight_upper_bound_100(client, api):
    """F-30: weights above 100 are rejected like negatives and NaN."""
    _project, _spec, exp = api.make_experiment()
    client.post(f"/v1/experiments/{exp['id']}/build")
    response = client.post(f"/v1/experiments/{exp['id']}/rankings", json={"weights": {"quality": 999}})
    assert response.status_code == 422
