# -*- coding: utf-8 -*-
"""Build aşaması: ajan üretimi + alan-uzmanı incelemesi testleri (D8).

Ajan çağrıları sahte sağlayıcılarla değil, doğrudan modül fonksiyonları
monkeypatch edilerek sahteleshir: test, akışın kendisini (bağlam teslimi,
düzeltme turu, olay ve özet raporlaması) doğrular.
"""

from typing import Any

import pytest

from arena_api import expert_agent


_ENTRYPOINT_SKELETON = (
    "import json\n"
    "\n"
    "def run_testfw_pipeline(spec, protocol):\n"
    "    return {\"status\": \"completed\", \"conflicts\": []}\n"
)


@pytest.fixture()
def built_experiment(api):
    project, spec, exp = api.make_experiment(frameworks=["langgraph"], repetitions=1)
    return spec, exp


def _patch_pipeline(monkeypatch: pytest.MonkeyPatch, refine_results: list[Any], enabled: bool = True) -> dict[str, Any]:
    """refine_candidate'ı sıradaki sonuçlarla sahteleyip çağrıları kaydeder."""
    calls: dict[str, Any] = {"refine": [], "review": []}

    async def fake_refine(framework_id, entrypoint, objective, skeleton_source, task_context=None, feedback=None):
        calls["refine"].append(
            {"framework_id": framework_id, "entrypoint": entrypoint, "objective": objective,
             "task_context": task_context, "feedback": feedback}
        )
        item = refine_results.pop(0)
        if isinstance(item, Exception):
            raise item
        return item  # (code | None, reason)

    from arena_api import pipeline_agent

    monkeypatch.setattr(pipeline_agent, "refinement_enabled", lambda: enabled)
    monkeypatch.setattr(pipeline_agent, "refine_candidate", fake_refine)
    return calls


def _patch_review(monkeypatch: pytest.MonkeyPatch, reviews: list[Any]) -> dict[str, Any]:
    calls: dict[str, Any] = {"review": []}

    async def fake_review(framework_id, requirements, source_code):
        calls["review"].append({"framework_id": framework_id, "requirements": requirements, "source": source_code})
        item = reviews.pop(0)
        if isinstance(item, Exception):
            raise item
        return item  # (review | None, reason)

    monkeypatch.setattr(expert_agent, "review_candidate", fake_review)
    return calls


def _build(client, exp_id: str) -> dict[str, Any]:
    response = client.post(f"/v1/experiments/{exp_id}/build")
    assert response.status_code == 202, response.text
    return response.json()


def _candidate(client, exp: dict[str, Any]) -> dict[str, Any]:
    detail = client.get(f"/v1/experiments/{exp['id']}").json()
    return detail["candidate_details"][0]


def test_build_refines_and_reviews_against_requirements(client, built_experiment, monkeypatch) -> None:
    spec, exp = built_experiment
    calls = _patch_pipeline(monkeypatch, [(_ENTRYPOINT_SKELETON, "ok")])
    _patch_review(
        monkeypatch,
        [({"verdict": "approved", "summary": "Görev gereksinimlerini karşılıyor.", "findings": [], "coverage": []}, "ok")],
    )
    body = _build(client, exp["id"])

    # Üretim TAM gereksinim bağlamıyla beslenir: amaç + kapsam + kabul kuralı.
    refine_call = calls["refine"][0]
    assert refine_call["entrypoint"].startswith("run_")  # giriş noktası korunur
    assert refine_call["task_context"]["objective"] == exp["objective"]
    assert "acceptanceRule" in refine_call["task_context"]
    assert "scope" in refine_call["task_context"]

    cand = _candidate(client, exp)
    assert cand["code_source"] == "agent-refined"
    assert cand["expert_review"]["verdict"] == "approved"
    assert cand["expert_review"]["repair_rounds"] == 0

    events = client.get(f"/v1/experiments/{exp['id']}/events").json()["events"]
    types = [e["type"] for e in events]
    assert "build.agent_refined" in types
    assert "build.expert_review" in types

    summary = body["agent_refinement"]
    assert summary["mode"] == "agent"
    assert summary["refined"] == 1
    assert summary["expert_reviewed"] == 1
    assert summary["expert_approved"] == 1


def test_build_repairs_once_on_blocker_findings(client, built_experiment, monkeypatch) -> None:
    spec, exp = built_experiment
    calls = _patch_pipeline(
        monkeypatch,
        [
            (_ENTRYPOINT_SKELETON.replace("conflicts\": []", "conflicts\": null"), "ok"),
            (_ENTRYPOINT_SKELETON, "ok"),
        ],
    )
    _patch_review(
        monkeypatch,
        [
            (
                {
                    "verdict": "needs_revision",
                    "summary": "Çıktı sözleşmesi bozulmuş.",
                    "findings": [{"severity": "blocker", "area": "çıkış", "note": "conflicts listesi olmalı"}],
                    "coverage": [],
                },
                "ok",
            ),
            ({"verdict": "approved", "summary": "Düzeltme sonrası uygun.", "findings": [], "coverage": []}, "ok"),
        ],
    )
    body = _build(client, exp["id"])

    # Düzeltme turu: bulgular üretim isteğine geri beslendi.
    assert len(calls["refine"]) == 2
    assert calls["refine"][1]["feedback"] == ["conflicts listesi olmalı"]

    cand = _candidate(client, exp)
    assert cand["expert_review"]["verdict"] == "approved"
    assert cand["expert_review"]["repair_rounds"] == 1
    summary = body["agent_refinement"]
    assert summary["expert_repaired"] == 1


def test_build_without_provider_is_honest_reference_only(client, built_experiment, monkeypatch) -> None:
    spec, exp = built_experiment
    calls = _patch_pipeline(monkeypatch, [], enabled=False)  # hiç çağrılmamalı
    _patch_review(monkeypatch, [])

    body = _build(client, exp["id"])
    summary = body["agent_refinement"]
    assert summary["mode"] == "reference-only"
    assert summary["expert_reviewed"] == 0
    assert summary["expert_unavailable"] == 1
    assert not calls["refine"] and not calls["review"]

    cand = _candidate(client, exp)
    assert cand["code_source"] == "reference-skeleton"
    assert "expert_review" not in cand


def test_build_reports_unavailable_review_when_reviewer_fails(client, built_experiment, monkeypatch) -> None:
    spec, exp = built_experiment
    _patch_pipeline(monkeypatch, [(_ENTRYPOINT_SKELETON, "ok")])
    _patch_review(monkeypatch, [(None, "reviewer output was not a valid review JSON")])

    body = _build(client, exp["id"])
    summary = body["agent_refinement"]
    assert summary["expert_reviewed"] == 0
    assert summary["expert_unavailable"] == 1

    events = client.get(f"/v1/experiments/{exp['id']}/events").json()["events"]
    review_events = [e for e in events if e["type"] == "build.expert_review"]
    assert review_events[0]["payload"]["mode"] == "unavailable"


def test_parse_review_rejects_unjustified_needs_revision() -> None:
    content = '{"verdict": "needs_revision", "summary": "kötü", "findings": [], "coverage": []}'
    assert expert_agent.parse_review(content) is None
    good = '{"verdict": "approved", "summary": "uygun", "findings": [], "coverage": [{"requirement": "F1 eşiği", "covered": true}]}'
    parsed = expert_agent.parse_review(good)
    assert parsed is not None
    assert parsed["verdict"] == "approved"
    assert parsed["coverage"][0]["covered"] is True
    assert expert_agent.parse_review("burada JSON yok") is None
