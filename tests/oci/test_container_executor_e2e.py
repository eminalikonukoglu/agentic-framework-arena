"""ADR-0004: worker'ın İZOLE OCI imajında PRODÜKSİYON YOLUYLA koşumu.

``sdk_executor.run_sdk_repetition`` ``ARENA_SDK_BACKEND=oci`` ile gerçek
konteynerde koşar; burada iki düzey kanıtlanır:

1. Doğrudan yürütücü düzeyi: ``execution_mode: "sdk-oci"``, imaj kimliği,
   izolasyon notu, dürüst mock usage.
2. API düzeyi: gerçek deney orkestratörü → runner → container yolu — aday
   kaydında ``execution_mode: "sdk-oci"`` görünür.

Dürüst önkoşullar: docker/imaj yoksa SKIP (sahte geçiş yok).
"""

from __future__ import annotations

import time

import pytest
from arena_api import container_executor, sdk_executor
from fastapi.testclient import TestClient

_FRAMEWORK = "langgraph"
_IMAGE = container_executor.IMAGES[_FRAMEWORK]
_INPUT_REF = "benchmarks/fixtures/doc-review/public/sample1.txt"

_OK = 200
_BUILD = 202
_RUN = 202

_SKIP_REASON = container_executor.environment_ready(_FRAMEWORK)
pytestmark = pytest.mark.skipif(
    _SKIP_REASON is not None, reason=f"OCI yolu hazır değil: {_SKIP_REASON}"
)


def test_run_sdk_repetition_executes_in_isolated_container(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(container_executor.BACKEND_ENV, "oci")
    outcome = sdk_executor.run_sdk_repetition(
        framework_id=_FRAMEWORK,
        run_id="oci_e2e_1",
        experiment_id="exp_oci_e2e",
        candidate_id="cand_oci_e2e",
        repetition=1,
        input_ref=_INPUT_REF,
        watchdog_seconds=300.0,
    )
    assert outcome["status"] == "done", outcome.get("reason")
    result = outcome["result"]
    # Dürüst etiket: bu koşum İZOLE imajda koştu — ayrı execution_mode.
    assert result["execution_mode"] == "sdk-oci"
    sdk_meta = result["sdk"]
    assert sdk_meta["backend"] == "oci"
    assert sdk_meta["network"] == "none"
    assert (sdk_meta["image_id"] or "").startswith("sha256:")
    assert "langgraph" in (sdk_meta["sdk_versions"] or {})
    assert result["output"]["status"] == "completed", result["output"]
    # İzolasyon → çevrimdışı: usage DÜRÜST mock olarak işaretlenir.
    assert result["usage"]["usage_source"] == "mock", result["usage"]


def test_experiment_runs_worker_inside_container_end_to_end(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ARENA_STATE_FILE", "")
    monkeypatch.setenv(container_executor.BACKEND_ENV, "oci")
    monkeypatch.delenv("ARENA_DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)

    from arena_api.main import create_app

    app = create_app()
    with TestClient(app) as client:
        project = client.post("/v1/projects", json={"name": "oci-e2e-proje"}).json()
        spec = client.post(
            f"/v1/projects/{project['id']}/specs",
            json={
                "task_data": {
                    "objective": "OCI izole worker uçtan uca testi",
                    "frameworks": [_FRAMEWORK],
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
        assert client.post(f"/v1/experiments/{exp_id}/build").status_code == _BUILD
        assert client.post(f"/v1/experiments/{exp_id}/run").status_code == _RUN
        for _ in range(240):
            body = client.get(f"/v1/experiments/{exp_id}").json()
            if body["status"] in {"completed", "failed", "cancelled"}:
                break
            time.sleep(0.5)
        assert body["status"] == "completed", body.get("error")

    candidates = list(body.get("candidate_details") or [])
    assert candidates, "aday detayı eksik"
    # Dürüstlük: aday kaydı koşumun GERÇEK yürütme modunu taşır.
    assert candidates[0]["execution_mode"] == "sdk-oci", candidates[0]["execution_mode"]
    assert candidates[0]["status"] == "completed", candidates[0].get("error")
