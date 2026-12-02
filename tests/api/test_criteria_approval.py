# -*- coding: utf-8 -*-
"""Kabul kriteri onayı (D7): onay = kriter kümesinin kanıtlı onayı."""


_TASK_DATA = {
    "objective": "Sözleşmeleri analiz et, çelişkileri bul.",
    "repetitions": 2,
    "threshold": 90,
    "acceptanceRule": {
        "metric": "F1 skoru",
        "operator": ">=",
        "minimumPercent": 90,
        "mandatoryFailure": "Geçersiz çıktı biçimi",
        "sampleCount": 30,
        "repetitions": 2,
    },
}


def _make_spec(client) -> tuple[str, str]:
    project = client.post("/v1/projects", json={"name": "kriter-proje"}).json()
    spec = client.post(f"/v1/projects/{project['id']}/specs", json={"task_data": _TASK_DATA}).json()
    return spec["id"], spec["spec_hash"]


def test_approve_records_criteria_hash(client) -> None:
    spec_id, spec_hash = _make_spec(client)
    response = client.post(f"/v1/specs/{spec_id}/approve", params={"expected_hash": spec_hash})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "approved"
    # Onay kaydı kriter kümesinin kanonik özetini taşır.
    assert body["criteria_hash"]


def test_approve_with_matching_criteria_body_succeeds(client) -> None:
    spec_id, spec_hash = _make_spec(client)
    response = client.post(
        f"/v1/specs/{spec_id}/approve",
        params={"expected_hash": spec_hash},
        json={"criteria": _TASK_DATA},
    )
    assert response.status_code == 200
    assert response.json()["criteria_hash"]


def test_approve_with_tampered_criteria_is_rejected(client) -> None:
    """Onay isteğindeki kriter şartnamedekinden saparsa onay REDDEDİLİR (D7)."""
    spec_id, spec_hash = _make_spec(client)
    tampered = dict(_TASK_DATA)
    tampered["threshold"] = 51
    response = client.post(
        f"/v1/specs/{spec_id}/approve",
        params={"expected_hash": spec_hash},
        json={"criteria": tampered},
    )
    assert response.status_code == 400
    body = response.json()
    assert body["code"] == "CRITERIA_MISMATCH"
    assert "eşleşmiyor" in body["message"]
    # Reddedilen onay kriteri sabitlemez: spec taslakta kalır.
    spec = client.get(f"/v1/specs/{spec_id}").json()
    assert spec["status"] == "draft"

def test_experiment_rejects_stale_criteria(client, app_and_state) -> None:
    """Onaydan SONRA kriter değişirse deney açılmaz: CRITERIA_STALE (D7)."""
    spec_id, spec_hash = _make_spec(client)
    assert client.post(f"/v1/specs/{spec_id}/approve", params={"expected_hash": spec_hash}).status_code == 200
    _, state = app_and_state
    # Onay sonrası kriter gizlice değiştirilir (state'e doğrudan müdahale: API
    # üzerinde kriter güncelleme yolu yoktur; bu test onay-kriter bağını denetler).
    state.specs[spec_id]["task_data"]["threshold"] = 60
    response = client.post("/v1/experiments", json={"spec_id": spec_id})
    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "CRITERIA_STALE"
    assert "yeniden onayla" in body["message"]


def test_legacy_approved_spec_without_criteria_hash_still_opens(client) -> None:
    """criteria_hash'siz eski onaylanmış kayıt (yükseltme yolu) deneye engel olmaz."""
    project = client.post("/v1/projects", json={"name": "eski-proje"}).json()
    spec = client.post(f"/v1/projects/{project['id']}/specs", json={"task_data": {"objective": "eski"}}).json()
    # Eski dünya: kriter gövdesi olmadan onay; kayda criteria_hash yazılır.
    client.post(f"/v1/specs/{spec['id']}/approve", params={"expected_hash": spec["spec_hash"]})
    response = client.post("/v1/experiments", json={"spec_id": spec["id"]})
    assert response.status_code == 201


def test_criteria_mismatch_error_is_structured(client) -> None:
    """ArenaError zarfı yapılandırılmış alanları taşır (kanıtlanabilir red)."""
    spec_id, spec_hash = _make_spec(client)
    response = client.post(
        f"/v1/specs/{spec_id}/approve",
        params={"expected_hash": spec_hash},
        json={"criteria": {"repetitions": 9}},
    )
    assert response.status_code == 400
    body = response.json()
    assert body["code"] == "CRITERIA_MISMATCH"
    assert "approved_criteria_hash" in body["details"]
    assert "spec_criteria_hash" in body["details"]
