# -*- coding: utf-8 -*-
"""Görev-özgü heuristic soru üretimi (sağlayıcı yokken D8 fallback) testleri."""

import json

from arena_api.task_heuristics import heuristic_draft, salient_terms


def test_salient_terms_extracts_domain_words_and_quotes() -> None:
    objective = 'Sözleşmeleri analiz et, "teslim tarihi" ve bütçe çelişkilerini bul.'
    terms = salient_terms(objective)
    joined = " ".join(terms).casefold()
    assert "teslim tarihi" in joined  # alıntı önceliklidir
    assert "sözleşmeleri" in joined
    assert "bütçe" in joined
    # İşlev sözcükleri ve kısa simgeler sızmasın.
    assert "et" not in terms and "ve" not in terms


def test_heuristic_scope_questions_are_task_specific() -> None:
    objective = "Sözleşmeleri analiz et, teslim tarihi ve bütçe çelişkilerini bul."
    draft = heuristic_draft("scope", objective)
    assert len(draft["questions"]) == 10
    assert len(draft["nodes"]) >= 2
    blob = json.dumps(draft, ensure_ascii=False).casefold()
    # Sorular görevin sözlüğünü taşır — jenerik şablon değil.
    assert "sözleşmeleri" in blob
    assert len({q["question"].casefold() for q in draft["questions"]}) == 10
    for question in draft["questions"]:
        assert 2 <= len(question["options"]) <= 4
        assert len({o.casefold() for o in question["options"]}) == len(question["options"])


def test_heuristic_benchmark_questions_cover_numeric_slots() -> None:
    draft = heuristic_draft("benchmark", "REST API uç noktalarını sına.")
    assert len(draft["questions"]) == 10
    questions = [q["question"] for q in draft["questions"]]
    # Türkçe çekimlere dayanıklı gövde parçalarıyla ara ("eş" ↔ eşiği, "örne" ↔ örneği).
    assert any("eş" in q for q in questions)
    assert any("örne" in q for q in questions)


def test_heuristic_fallback_endpoint_returns_task_specific_draft(client, monkeypatch) -> None:
    """Sağlayıcı yok + allow_fallback: 503 yerine görev-özgü taslak (source=heuristic)."""
    monkeypatch.setattr("arena_api.task_design.build_provider", lambda _prefix: None)
    response = client.post(
        "/v1/task-design",
        json={
            "mode": "scope",
            "objective": "Sözleşmeleri analiz et, teslim tarihi ve bütçe çelişkilerini bul.",
            "allow_fallback": True,
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "heuristic"
    assert len(body["questions"]) == 10
    assert "sözleşmeleri" in json.dumps(body["questions"], ensure_ascii=False).casefold()


def test_fallback_flag_false_keeps_503_contract(client, monkeypatch) -> None:
    monkeypatch.setattr("arena_api.task_design.build_provider", lambda _prefix: None)
    response = client.post("/v1/task-design", json={"mode": "scope", "objective": "Amaç"})
    assert response.status_code == 503
    assert response.json()["code"] == "DESIGN_NOT_CONFIGURED"
