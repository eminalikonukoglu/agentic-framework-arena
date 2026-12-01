"""F-feature testleri: görev verisi yükleme, özel fixture staging, 5 slotlu yuvarlanan zamanlayıcı."""

from __future__ import annotations

import asyncio
import threading

import pytest

from arena_api.experiments import ArenaState
from arena_api import runner


# ------------------------------------------------------------------ uploads API


@pytest.fixture()
def isolated_upload_root(tmp_path, app_and_state, monkeypatch):
    """Disk dokunan yükleme testlerinde depoyu tmp_path altına taşır (gerçek data/ kirletilmez)."""
    _app, state = app_and_state
    monkeypatch.setattr(state, "upload_root", lambda: tmp_path / "uploads")
    return tmp_path / "uploads"


def test_upload_roundtrip_and_delete(client, isolated_upload_root):
    response = client.post(
        "/v1/uploads",
        content="deneme belge içeriği".encode("utf-8"),
        headers={"X-Filename": "sozlesme.txt"},
    )
    assert response.status_code == 201, response.text
    record = response.json()
    assert record["filename"] == "sozlesme.txt"
    assert record["size"] > 0
    assert len(record["sha256"]) == 64
    # dosya gerçekten izole depoya yazıldı
    assert (isolated_upload_root / record["stored_path"]).is_file()

    listed = client.get("/v1/uploads").json()
    assert any(item["id"] == record["id"] for item in listed)

    deleted = client.delete(f"/v1/uploads/{record['id']}")
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True
    assert client.get("/v1/uploads").json() == []
    assert not (isolated_upload_root / record["stored_path"]).exists()


def test_upload_rejects_bad_name_type_and_empty_body(client):
    # dosya adı yok
    missing = client.post("/v1/uploads", content=b"abc")
    assert missing.status_code == 400
    assert missing.json()["code"] == "UPLOAD_FILENAME_INVALID"
    # uzantı desteklenmiyor
    bad_type = client.post("/v1/uploads", content=b"abc", headers={"X-Filename": "ikili.bin"})
    assert bad_type.status_code == 400
    assert bad_type.json()["code"] == "UPLOAD_TYPE_UNSUPPORTED"
    # boş gövde
    empty = client.post("/v1/uploads", content=b"", headers={"X-Filename": "bos.txt"})
    assert empty.status_code == 400
    assert empty.json()["code"] == "UPLOAD_EMPTY"
    # yol gezinme girişimi: basename çıkarımıyla etkisizleşir, içerik güvenli depoya yazılır
    traversal = client.post("/v1/uploads", content=b"x", headers={"X-Filename": "..\\evil.txt"})
    assert traversal.status_code == 201
    assert traversal.json()["filename"] == "evil.txt"
    # çıplak ".." reddedilir
    dotdot = client.post("/v1/uploads", content=b"x", headers={"X-Filename": ".."})
    assert dotdot.status_code == 400


def test_upload_persists_utf8_content(tmp_path, client, isolated_upload_root):
    from urllib.parse import quote

    encoded = quote("karşılaştırma.md")
    response = client.post(
        "/v1/uploads",
        content="çelişki sayısı: 3\nBudget: 100.000 USD".encode("utf-8"),
        headers={"X-Filename": encoded},
    )
    assert response.status_code == 201
    record = response.json()
    assert record["filename"] == "karşılaştırma.md"  # percent-encoded ad çözüldü
    # stored_path kayda göre çözülür; içerik bayt-baytına okunabilir olmalı
    state = client.app.state.arena_state
    path = state.upload_path(record)
    assert path.is_file()
    assert "çelişki sayısı: 3" in path.read_text(encoding="utf-8")


def test_spec_rejects_unknown_upload_id(client):
    project = client.post("/v1/projects", json={"name": "t-up"}).json()
    spec = client.post(
        f"/v1/projects/{project['id']}/specs",
        json={"task_data": {"objective": "görev", "uploads": ["upl_YOK"]}},
    )
    assert spec.status_code == 400
    assert spec.json()["code"] == "UPLOAD_NOT_FOUND"


def test_spec_accepts_upload_ids_and_validates_fields(client):
    upload = client.post("/v1/uploads", content=b"veri", headers={"X-Filename": "veri.csv"}).json()
    project = client.post("/v1/projects", json={"name": "t-up2"}).json()

    bad_concurrency = client.post(
        f"/v1/projects/{project['id']}/specs",
        json={"task_data": {"objective": "görev", "concurrency": 11}},
    )
    assert bad_concurrency.status_code == 400

    bad_expected = client.post(
        f"/v1/projects/{project['id']}/specs",
        json={"task_data": {"objective": "görev", "expectedConflicts": -1}},
    )
    assert bad_expected.status_code == 400

    ok = client.post(
        f"/v1/projects/{project['id']}/specs",
        json={
            "task_data": {
                "objective": "görev",
                "uploads": [upload["id"]],
                "expectedConflicts": 4,
                "concurrency": 3,
            }
        },
    )
    assert ok.status_code == 201, ok.text


def test_experiment_carries_uploads_snapshot_and_concurrency(client):
    upload = client.post("/v1/uploads", content=b"belge", headers={"X-Filename": "belge.txt"}).json()
    project = client.post("/v1/projects", json={"name": "t-up3"}).json()
    spec = client.post(
        f"/v1/projects/{project['id']}/specs",
        json={
            "task_data": {
                "objective": "yüklenen belgeyi denetle",
                "uploads": [upload["id"]],
                "expectedConflicts": 2,
                "concurrency": 4,
            }
        },
    ).json()
    client.post(f"/v1/specs/{spec['id']}/approve", params={"expected_hash": spec["spec_hash"]})
    exp = client.post("/v1/experiments", json={"spec_id": spec["id"]}).json()
    detail = client.get(f"/v1/experiments/{exp['id']}").json()
    assert detail["uploads"] == [
        {"id": upload["id"], "filename": "belge.txt", "sha256": upload["sha256"], "size": 5}
    ]
    assert detail["expected_conflicts"] == 2
    assert detail["concurrency"] == 4


# ------------------------------------------------------------------ staging + custom fixture


def test_stage_input_files_normalizes_to_txt(tmp_path):
    import hashlib

    state = ArenaState(tmp_path / "state.json")
    upload_dir = state.upload_root() / "upl_TEST"
    upload_dir.mkdir(parents=True)
    md_path = upload_dir / "rapor.md"
    json_path = upload_dir / "veri.json"
    md_path.write_text("# başlık\niçerik", encoding="utf-8")
    json_path.write_text('{"k": 1}', encoding="utf-8")
    md_hash = hashlib.sha256(md_path.read_bytes()).hexdigest()
    json_hash = hashlib.sha256(json_path.read_bytes()).hexdigest()
    state.uploads["upl_TEST"] = {
        "id": "upl_TEST",
        "filename": "rapor.md",
        "size": md_path.stat().st_size,
        "sha256": md_hash,
        "stored_path": str(md_path),
        "created_at": "t",
    }
    state.uploads["upl_TEST2"] = {
        "id": "upl_TEST2",
        "filename": "veri.json",
        "size": json_path.stat().st_size,
        "sha256": json_hash,
        "stored_path": str(json_path),
        "created_at": "t",
    }
    exp = {"id": "exp_TEST", "uploads": [
        {"id": "upl_TEST", "filename": "rapor.md", "sha256": md_hash, "size": md_path.stat().st_size},
        {"id": "upl_TEST2", "filename": "veri.json", "sha256": json_hash, "size": json_path.stat().st_size},
    ]}
    staged = state._stage_input_files(exp)
    assert staged is not None
    files = sorted(p.name for p in staged.glob("*.txt"))
    assert files == ["rapor.txt", "veri.txt"]  # uzantılar .txt ikizine normalize edildi
    fixture = runner.custom_fixture_state(staged, 5)
    assert fixture["benchmark_id"] == "custom-upload"
    assert fixture["labeled_conflicts"] == 5
    assert fixture["label_source"] == "declared"
    assert fixture["integrity_verified"] is True


def test_custom_fixture_without_label_is_unlabeled(tmp_path):
    import hashlib

    state = ArenaState(tmp_path / "state.json")
    upload_dir = state.upload_root() / "upl_U"
    upload_dir.mkdir(parents=True)
    doc = upload_dir / "a.txt"
    doc.write_text("içerik", encoding="utf-8")
    digest = hashlib.sha256(doc.read_bytes()).hexdigest()
    state.uploads["upl_U"] = {
        "id": "upl_U",
        "filename": "a.txt",
        "size": doc.stat().st_size,
        "sha256": digest,
        "stored_path": str(doc),
        "created_at": "t",
    }
    exp = {"id": "exp_U", "uploads": [{"id": "upl_U", "filename": "a.txt", "sha256": digest, "size": doc.stat().st_size}]}
    staged = state._stage_input_files(exp)
    fixture = runner.custom_fixture_state(staged, None)
    assert fixture["labeled_conflicts"] is None
    assert fixture["label_source"] == "none"


def test_stage_without_any_files_raises(tmp_path):
    state = ArenaState(tmp_path / "state.json")
    exp = {"id": "exp_EMPTY", "uploads": [{"id": "upl_X", "filename": "x.txt", "sha256": "3" * 64, "size": 1}]}
    with pytest.raises(RuntimeError):
        state._stage_input_files(exp)


# ------------------------------------------------------------------ unlabeled scoring


def test_score_output_unlabeled_mode():
    good = {"status": "completed", "conflicts": [{"aspect": "a", "detail": "b"}]}
    score = runner.score_output(good, None, 0.9)
    assert score["label_mode"] == "unlabeled"
    assert score["conflict_f1"] is None
    assert score["eligible"] is True  # şema geçerli: tek kapı şema

    bad = {"status": "failed"}
    score_bad = runner.score_output(bad, None, 0.9)
    assert score_bad["schema_pass"] is False
    assert score_bad["eligible"] is False


def test_score_output_labeled_mode_unchanged():
    labeled = 2
    output = {"status": "completed", "conflicts": [{"aspect": "a", "detail": "x"}, {"aspect": "b", "detail": "y"}]}
    score = runner.score_output(output, labeled, 0.9)
    assert score["label_mode"] == "declared"
    assert score["conflict_f1"] == 1.0
    assert score["eligible"] is True


# ------------------------------------------------------------------ rolling scheduler


@pytest.mark.asyncio
async def test_orchestrate_runs_candidates_bounded_and_rolling(tmp_path, monkeypatch):
    """10 adaylık deneyde en fazla 5 aday eşzamanlı çalışır; biten slot anında dolur."""
    state = ArenaState(tmp_path / "state.json")
    exp_id = "exp_SCHED"
    state.experiments[exp_id] = {
        "id": exp_id,
        "spec_id": "spc_SCHED",
        "objective": "zamanlayıcı testi",
        "model_snapshot": "m",
        "status": "running",
        "candidates": [],
        "repetitions": 1,
        "threshold": 0.9,
        "acceptance_rule": None,
        "uploads": [],
        "expected_conflicts": None,
        "concurrency": 5,
        "created_at": "t",
        "started_at": "t",
        "finished_at": None,
        "error": None,
        "events": [],
        "event_seq": 0,
    }
    exp = state.experiments[exp_id]
    # start() normalde bu event'leri üretir; doğrudan _orchestrate çağrısında elle kurulur.
    state._pause[exp_id] = threading.Event()
    state._cancel[exp_id] = threading.Event()
    for index in range(10):
        cid = f"can_{index:02d}"
        state.candidates[cid] = {
            "id": cid,
            "experiment_id": exp_id,
            "framework_id": f"fw-{index}",
            "status": "queued",
            "code": "x",
            "code_source": "reference-skeleton",
            "metrics": None,
            "evaluation": None,
            "usage": None,
            "progress": {"repetitions_done": 0, "repetitions_total": 1},
            "measured": None,
            "telemetry": {"agents": [], "links": []},
            "event_count": 0,
            "error": None,
        }
        exp["candidates"].append(cid)

    in_flight = 0
    peak = 0
    completed_order: list[str] = []
    guard = threading.Lock()
    started: list[str] = []

    async def fake_run_candidate(self, exp, cand, fixture, cancel, pause):
        nonlocal in_flight, peak
        with guard:
            in_flight += 1
            started.append(cand["id"])
            peak = max(peak, in_flight)
        await asyncio.sleep(0.05)
        with guard:
            in_flight -= 1
            completed_order.append(cand["id"])

    monkeypatch.setattr(ArenaState, "_run_candidate", fake_run_candidate)

    await state._orchestrate(exp_id)

    assert peak <= 5, f"eşzamanlılık sınırı aşıldı: peak={peak}"
    assert len(completed_order) == 10
    assert exp["status"] == "completed"
    # Yuvarlama kanıtı: başlangıç sırası tamamlanma sırasıyla kesişir — ilk 5
    # başladıktan sonra 6. aday, ilk biten adayın slotunu devralır.
    assert started[5] in set(completed_order[:6]), "6. aday ilk dalga bitmeden başlamadı"


@pytest.mark.asyncio
async def test_orchestrate_single_candidate_failure_does_not_sink_experiment(tmp_path, monkeypatch):
    """Tek adayın beklenmeyen hatası deneyi düşürmez; diğer adaylar tamamlanır."""
    state = ArenaState(tmp_path / "state.json")
    exp_id = "exp_FAILONE"
    state.experiments[exp_id] = {
        "id": exp_id, "spec_id": "spc_F", "objective": "hata testi", "model_snapshot": "m",
        "status": "running", "candidates": [], "repetitions": 1, "threshold": 0.9,
        "acceptance_rule": None, "uploads": [], "expected_conflicts": None, "concurrency": 5,
        "created_at": "t", "started_at": "t", "finished_at": None, "error": None,
        "events": [], "event_seq": 0,
    }
    exp = state.experiments[exp_id]
    # start() normalde bu event'leri üretir; doğrudan _orchestrate çağrısında elle kurulur.
    state._pause[exp_id] = threading.Event()
    state._cancel[exp_id] = threading.Event()
    for index in range(3):
        cid = f"can_F{index}"
        state.candidates[cid] = {
            "id": cid, "experiment_id": exp_id, "framework_id": f"fw-{index}",
            "status": "queued", "code": "x", "code_source": "reference-skeleton",
            "metrics": None, "evaluation": None, "usage": None,
            "progress": {"repetitions_done": 0, "repetitions_total": 1},
            "measured": None, "telemetry": {"agents": [], "links": []},
            "event_count": 0, "error": None,
        }
        exp["candidates"].append(cid)

    async def fake_run_candidate(self, exp, cand, fixture, cancel, pause):
        if cand["id"] == "can_F1":
            raise RuntimeError("patlayan aday")
        cand["status"] = "completed"

    monkeypatch.setattr(ArenaState, "_run_candidate", fake_run_candidate)
    await state._orchestrate(exp_id)

    assert exp["status"] == "completed"
    # Terminal offload adayları sidecar'a taşıdı — candidates_of() lazily hidrate eder.
    final = state.candidates_of(exp)
    statuses = {cid: final[cid]["status"] for cid in exp["candidates"]}
    assert statuses["can_F1"] == "failed"
    assert statuses["can_F0"] == "completed"
    assert statuses["can_F2"] == "completed"
    assert "patlayan aday" in (final["can_F1"]["error"] or "")
