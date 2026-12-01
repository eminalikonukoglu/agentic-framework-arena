"""Halka A düzeltmelerinin regresyon testleri (gece döngüsü, 2026-12-01).

Kapsam: 00-OZET bulguları [2-01/2-02] (NaN/Infinity savunması) ve [6-01]
(negatif sayımın şema ihlali sayılması).
"""

from arena_api import runner


def test_non_finite_task_data_rejected_cleanly(client):
    """[2-01/2-02] NaN/Infinity: 500 patlamaz, ham "NaN" state'e yazılmaz — 400 zarfı.

    Not: httpx/JSON.stringify NaN'ı SERİLEŞTİREMEZ (allow_nan=False / null'a düşürür);
    gerçek saldırı vektörü ham gövdedeki standart-dışı "NaN"/"Infinity" literalidir —
    test de bu yüzden content=b"..." yoluyla gönderir (json.loads bunları kabul eder).
    """
    project = client.post("/v1/projects", json={"name": "t-nan"}).json()
    cases = (
        (b'{"task_data": {"objective": "x", "threshold": NaN}}', "task_data.threshold"),
        (b'{"task_data": {"objective": "x", "notlar": NaN}}', "task_data.notlar"),
        (b'{"task_data": {"objective": "x", "liste": [1.0, Infinity]}}', "task_data.liste[1]"),
    )
    for raw, field in cases:
        r = client.post(
            f"/v1/projects/{project['id']}/specs",
            content=raw,
            headers={"content-type": "application/json"},
        )
        assert r.status_code == 400, (raw, r.text)
        body = r.json()
        assert body["code"] == "TASK_DATA_INVALID", body
        assert body["details"]["field"] == field, body


def test_negative_conflict_count_is_invalid_schema():
    """[6-01] negatif sayım şema ihlalidir: F1 1'i aşamaz, eligible False kalır."""
    out = {"status": "completed", "conflict_count": -5}
    assert runner.valid_report_schema(out) is False
    score = runner.score_output(out, 2, 0.7)
    assert score["schema_pass"] is False
    assert score["eligible"] is False
    assert score["conflict_f1"] == 0.0
