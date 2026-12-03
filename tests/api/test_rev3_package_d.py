"""REV-3 Paket D kabul testleri (D1, D2-kısmi, D3, D4, D5, D6).

Kapsam:
- D1: watchdog zaman aşımı yalnız koşu düzeyi event'i set eder; deney düzeyi
  kullanıcı iptal event'ine dokunmaz, kullanıcı iptali içeri doğru yayılmaya devam eder.
- D3: 10 manifest'te dürüst konumlandırma alanları (simulation/implementation,
  capabilities=declared).
- D4/D5: acceptanceRule doğrulama + kayıt + mandatoryFailure teriminin o tekrarı
  FAIL yapması.
- D6: SPEC_HASH_MISMATCH Türk zarfı (hash ilk 8 karakter), 422 "loc: msg" listesi,
  fixture bozulduğunda /readyz 503 degraded.
"""

from __future__ import annotations

import threading
import time
import types

import pytest
import yaml
from fastapi.testclient import TestClient

from arena_api import runner
from arena_api.main import create_app


# --------------------------------------------------------------------------- D1


def test_watchdog_timeout_does_not_poison_experiment_cancel(monkeypatch):
    """D1: watchdog yalnız KOŞU event'ini set eder; deney event'i temiz kalır."""
    real_spec = runner.RunSpec

    def fast_watchdog_spec(**kwargs):
        spec = real_spec(**kwargs)
        object.__setattr__(spec, "watchdog_seconds", 0.2)
        return spec

    def hung_pipeline(spec, protocol):
        protocol.emit_event("node.start", {"node": "hang"})
        for _ in range(100):
            if protocol.is_cancelled:  # kooperatif duruş: koşu event'i set olunca çık
                return {"status": "stopped-at-boundary"}
            time.sleep(0.05)
        return {"status": "completed"}

    fake_module = types.SimpleNamespace(run_hung_pipeline=hung_pipeline)
    monkeypatch.setattr(runner, "RunSpec", fast_watchdog_spec)
    monkeypatch.setattr(runner, "_load_module", lambda fw, source=None: (fake_module, "run_hung_pipeline"))

    experiment_cancel = threading.Event()
    result = runner.run_worker("langgraph", "exp_d1", "can_d1", 1, cancel_flag=experiment_cancel)
    assert "watchdog timeout" in (result["error"] or "")
    assert not experiment_cancel.is_set(), "watchdog deney düzeyi iptal event'ini bozmuş"


def test_experiment_cancel_propagates_inward(monkeypatch):
    """D1: deney düzeyi kullanıcı iptali içeri doğru yayılır (kooperatif)."""
    flag = threading.Event()
    flag.set()
    result = runner.run_worker("langgraph", "exp_d1b", "can_d1b", 1, cancel_flag=flag)
    assert result["error"] == "cancelled"


# --------------------------------------------------------------------------- D3


def test_all_manifests_declare_simulation_not_verification():
    """D3: 10 manifest'te simulation/implementation alanları var, iddialar declared.

    B kapanışı + 9-framework genişletmesi (2026-12-03): langgraph, google-adk ve
    diğer 7 Python framework'ü KENDİ izole venv'inde GERÇEK SDK orkestrasyonuyla
    koşulduğu için `sdk-integration/native-worker` beyan eder
    (tests/api/test_pilot_sdk_bridge.py bunu gerçekten doğrular); mastra
    (TypeScript) dürüstçe `reference-worker/embedded-sim` kalır. Her iki
    durumda da capability iddiası `declared` (doğrulanmamış) olmalı.
    """
    assert len(runner.DEFAULT_FRAMEWORKS) == 10
    sdk_integrated = {
        "langgraph",
        "google-adk",
        "crewai",
        "agno",
        "llama-agents",
        "microsoft-af",
        "openai-agents",
        "pydantic-ai",
        "smolagents",
        # mastra: tek TypeScript/Node framework — Node köprüsü
        # (benchmarks/bridges/mastra/node_bridge.mjs) gerçek mastra Workflow
        # orkestrasyonuyla koşar (createWorkflow/createStep; parite testleri
        # Python köprüsüyle bayt düzeyi çıktı eşliğini sabitler).
        "mastra",
    }
    for framework_id in runner.DEFAULT_FRAMEWORKS:
        manifest = runner.load_manifest(framework_id)
        if framework_id in sdk_integrated:
            assert manifest.get("simulation") == "sdk-integration", framework_id
            assert manifest.get("implementation") == "native-worker", framework_id
        else:
            assert manifest.get("simulation") == "reference-worker", framework_id
            assert manifest.get("implementation") == "embedded-sim", framework_id
        caps = manifest.get("capabilities") or {}
        assert caps, framework_id
        for name, level in caps.items():
            assert level == "declared", (framework_id, name, level)
        errors = runner.validate_manifest(manifest, framework_id)
        assert errors == [], (framework_id, errors)


# --------------------------------------------------------------------------- D4 / D5


def test_acceptance_rule_validation_rejects_bad_values(client):
    """D4: geçersiz acceptanceRule şartname anında temiz 400 olur."""
    project = client.post("/v1/projects", json={"name": "t-d4"}).json()
    for bad_rule in [
        {"minimumPercent": 0},
        {"minimumPercent": 101},
        {"minimumPercent": "abc"},
        {"sampleCount": 0},
        {"sampleCount": 2.5},
        {"repetitions": -1},
        {"mandatoryFailure": 42},
        "metin-değil-nesne",
    ]:
        response = client.post(
            f"/v1/projects/{project['id']}/specs",
            json={"task_data": {"objective": "d4", "acceptanceRule": bad_rule}},
        )
        assert response.status_code == 400, (bad_rule, response.text)
        body = response.json()
        assert body["code"] == "TASK_DATA_INVALID"
        assert body["details"]["field"] == "acceptanceRule"


def test_acceptance_rule_recorded_and_mandatory_failure_enforced(client, api):
    """D5: kural experiment'a kaydedilir; terim çıktıda göründüğünde aday FAIL olur."""
    term = "Tutarlar çelişiyor"  # mock işçinin deterministik çıktısında gerçekten geçer
    project = client.post("/v1/projects", json={"name": "t-d5"}).json()
    task_data = {
        "objective": "kabul kuralı uçtan uca",
        "repetitions": 1,
        "frameworks": ["langgraph"],
        "acceptanceRule": {"mandatoryFailure": term},
    }
    spec = client.post(f"/v1/projects/{project['id']}/specs", json={"task_data": task_data}).json()
    client.post(f"/v1/specs/{spec['id']}/approve", params={"expected_hash": spec["spec_hash"]})
    exp = client.post("/v1/experiments", json={"spec_id": spec["id"]}).json()
    # kural normalize edilip experiment kaydına konmuş olmalı
    assert exp["acceptance_rule"] == {"mandatoryFailure": term}

    assert client.post(f"/v1/experiments/{exp['id']}/build").status_code == 202
    assert client.post(f"/v1/experiments/{exp['id']}/run").status_code == 202
    deadline = time.time() + 60
    body = None
    while time.time() < deadline:
        body = client.get(f"/v1/experiments/{exp['id']}").json()
        if body["status"] in {"completed", "failed", "cancelled"}:
            break
        time.sleep(0.2)
    assert body is not None and body["status"] == "completed"  # deney tamamlanır; aday düzeyinde FAIL
    hit = next(c for c in body["candidate_details"] if c["framework_id"] == "langgraph")
    assert hit["status"] == "failed"
    assert "Kabul kuralı ihlali" in (hit["error"] or "")
    # tekrar FAIL sayıldı: başarı sayısı 0 → güvenilirlik 0, hard-gate düşer
    assert hit["measured"]["successes"] == 0
    assert hit["evaluation"]["eligible"] is False
    assert any(c["criterion_id"] == "mandatory_failure" for c in hit["evaluation"]["criteria"])


def test_acceptance_rule_multi_term_matches_any(client, api):
    """Gece döngüsü: frontend çoklu hard-gate seçimini ", " ile birleştirip gönderir;
    backend terimleri ayrı ayrı aramalı — herhangi biri çıkarsa aday FAIL olmalı."""
    term = "hic-bu-terim-cikmadi, Tutarlar çelişiyor"  # ikinci terim mock çıktıda gerçekten geçer
    project = client.post("/v1/projects", json={"name": "t-d5c"}).json()
    task_data = {
        "objective": "çok terimli kabul kuralı",
        "repetitions": 1,
        "frameworks": ["langgraph"],
        "acceptanceRule": {"mandatoryFailure": term},
    }
    spec = client.post(f"/v1/projects/{project['id']}/specs", json={"task_data": task_data}).json()
    client.post(f"/v1/specs/{spec['id']}/approve", params={"expected_hash": spec["spec_hash"]})
    exp = client.post("/v1/experiments", json={"spec_id": spec["id"]}).json()
    assert client.post(f"/v1/experiments/{exp['id']}/build").status_code == 202
    assert client.post(f"/v1/experiments/{exp['id']}/run").status_code == 202
    deadline = time.time() + 60
    body = None
    while time.time() < deadline:
        body = client.get(f"/v1/experiments/{exp['id']}").json()
        if body["status"] in {"completed", "failed", "cancelled"}:
            break
        time.sleep(0.2)
    assert body is not None and body["status"] == "completed"  # deney tamamlanır; aday FAIL
    hit = next(c for c in body["candidate_details"] if c["framework_id"] == "langgraph")
    assert hit["status"] == "failed"
    # yalnız isabet eden terim mesaja girer; ilk terim raporlanmaz
    assert "Tutarlar çelişiyor" in (hit["error"] or "")
    assert "hic-bu-terim-cikmadi" not in (hit["error"] or "")
    assert hit["evaluation"]["mandatory_failure_hit"] is True


def test_acceptance_rule_no_match_keeps_candidate_completed(client):
    """D5 kontrol: terim çıktıda yoksa aday normal biçimde tamamlanır."""
    project = client.post("/v1/projects", json={"name": "t-d5b"}).json()
    task_data = {
        "objective": "kabul kuralı eşleşmez",
        "repetitions": 1,
        "frameworks": ["langgraph"],
        "acceptanceRule": {"mandatoryFailure": "bu-terim-çıktıda-yok-xyz"},
    }
    spec = client.post(f"/v1/projects/{project['id']}/specs", json={"task_data": task_data}).json()
    client.post(f"/v1/specs/{spec['id']}/approve", params={"expected_hash": spec["spec_hash"]})
    exp = client.post("/v1/experiments", json={"spec_id": spec["id"]}).json()
    assert client.post(f"/v1/experiments/{exp['id']}/build").status_code == 202
    assert client.post(f"/v1/experiments/{exp['id']}/run").status_code == 202
    deadline = time.time() + 60
    body = None
    while time.time() < deadline:
        body = client.get(f"/v1/experiments/{exp['id']}").json()
        if body["status"] in {"completed", "failed", "cancelled"}:
            break
        time.sleep(0.2)
    assert body is not None and body["status"] == "completed"
    cand = next(c for c in body["candidate_details"] if c["framework_id"] == "langgraph")
    assert cand["status"] == "completed"
    assert cand["error"] is None


# --------------------------------------------------------------------------- D6


def test_spec_hash_mismatch_turkish_envelope_truncates_hashes(client, api):
    """D6: hash uyuşmazlığı Türk zarfla döner, hash'ler ilk 8 karakterle özetlenir."""
    _project, spec, _exp = api.make_experiment()
    wrong = "0123456789abcdef" + "!" * 40
    response = client.post(f"/v1/specs/{spec['id']}/approve", params={"expected_hash": wrong})
    assert response.status_code == 400
    body = response.json()
    assert body["code"] == "SPEC_HASH_MISMATCH"
    assert wrong[:8] in body["message"]
    assert spec["spec_hash"][:8] in body["message"]
    assert wrong not in body["message"], "tam hash zarfta aynen yankılanmamalı"
    assert body["details"]["provided"] == wrong and body["details"]["expected"] == spec["spec_hash"]


def test_validation_error_envelope_lists_loc_msg(client):
    """D6: 422 zarfı hataları 'loc: msg' string listesi olarak verir."""
    response = client.post("/v1/projects", json={"name": ""})
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "VALIDATION_ERROR"
    errors = body["details"]["errors"]
    assert isinstance(errors, list) and all(isinstance(e, str) for e in errors)
    assert any(": " in e for e in errors), errors


def test_readyz_degrades_when_fixture_broken(app_and_state, monkeypatch):
    """D6: fixture okunamazsa /readyz 500 değil 503 degraded döner."""

    def broken():
        raise FileNotFoundError("manifest.json yok (test simülasyonu)")

    app, _state = app_and_state
    monkeypatch.setattr(runner, "fixture_state", broken)
    with TestClient(app) as test_client:
        response = test_client.get("/readyz")
        assert response.status_code == 503
        body = response.json()
        assert body["status"] == "degraded"
        assert body["fixture_verified"] is False
        assert "fixture durumu okunamadı" in (body.get("detail") or "") or body.get("last_persist_error") is None
        status_body = test_client.get("/v1/system/status").json()
        assert status_body["fixture"]["integrity_verified"] is False
        assert "fixture durumu okunamadı" in status_body["fixture"]["error"]


# --------------------------------------------------------------------------- yardımcı: yaml sözdizimi


@pytest.mark.parametrize("framework_id", runner.DEFAULT_FRAMEWORKS)
def test_manifest_yaml_parses(framework_id: str) -> None:
    data = yaml.safe_load((runner.runtime_dir(framework_id) / "manifest.yaml").read_text(encoding="utf-8"))
    assert isinstance(data, dict) and data["id"] == framework_id
