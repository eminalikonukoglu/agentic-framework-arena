# -*- coding: utf-8 -*-
"""Tasarım/Kriter ajanı (/v1/task-design/assist) testleri (D8)."""

import json
from typing import Any

import pytest


class _FakeProvider:
    def __init__(self, contents: list[Any]) -> None:
        self.contents = list(contents)
        self.calls: list[dict[str, Any]] = []

    async def complete(
        self,
        messages: list[dict[str, Any]],
        temperature: float = 0.2,
        max_tokens: int = 4096,
        tools: list[dict[str, Any]] | None = None,
        response_format: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self.calls.append({"messages": messages, "max_tokens": max_tokens})
        item = self.contents.pop(0)
        if isinstance(item, Exception):
            raise item
        return {"choices": [{"message": {"role": "assistant", "content": item}}], "usage": {}}


def _assist_payload() -> str:
    questions = [
        {
            "question": f"«Sözleşmeleri» {i}. kritik sorusu nedir?",
            "options": ["Kesin bulgular", "Şüpheli bulgular"],
        }
        for i in range(1, 11)
    ]
    return json.dumps(
        {
            "verdict": "improve",
            "summary": "Akış doğrulama adımından önce deduplikasyon eksik.",
            "critique": ["Eşik ölçülebilir değil", "Soru 3 görevden kopuk"],
            "draft": {"nodes": ["input:Başla", "output:Bitir"], "questions": questions},
        },
        ensure_ascii=False,
    )


def _install(monkeypatch: pytest.MonkeyPatch, provider: _FakeProvider) -> None:
    monkeypatch.setattr("arena_api.design_assist._build_provider", lambda: provider)


def _post(client) -> Any:
    return client.post(
        "/v1/task-design/assist",
        json={
            "mode": "scope",
            "objective": "Sözleşmeleri analiz et ve çelişkileri bul.",
            "nodes": ["input:Başla", "output:Bitir"],
            "questions": [{"question": "Kapsam?", "options": ["A", "B"]}],
            "answers": [["A"]],
        },
    )


def test_assist_returns_verdict_critique_and_draft(client, monkeypatch) -> None:
    provider = _FakeProvider([_assist_payload()])
    _install(monkeypatch, provider)
    response = _post(client)
    assert response.status_code == 200
    body = response.json()
    assert body["verdict"] == "improve"
    assert len(body["critique"]) == 2
    assert body["draft"]["nodes"] == ["input:Başla", "output:Bitir"]
    assert len(body["draft"]["questions"]) == 10
    # Tek model kilidi: response_format taşınır, token bandı uygulanır.
    assert provider.calls[0]["max_tokens"] == 8000


def test_assist_good_verdict_has_no_draft(client, monkeypatch) -> None:
    payload = json.dumps(
        {"verdict": "good", "summary": "Tasarım görevle uyumlu ve ölçülebilir.", "critique": []},
        ensure_ascii=False,
    )
    _install(monkeypatch, _FakeProvider([payload]))
    response = _post(client)
    assert response.status_code == 200
    body = response.json()
    assert body["verdict"] == "good"
    assert body["draft"] is None


def test_assist_unconfigured_returns_503_envelope(client, monkeypatch) -> None:
    monkeypatch.setattr("arena_api.design_assist._build_provider", lambda: None)
    response = _post(client)
    assert response.status_code == 503
    body = response.json()
    assert body["code"] == "DESIGN_NOT_CONFIGURED"
    assert "ARENA_DESIGN_API_KEY" in body["message"]


def test_assist_invalid_output_maps_to_502(client, monkeypatch) -> None:
    _install(monkeypatch, _FakeProvider(["bu bir JSON değil", "bu da değil"]))
    response = _post(client)
    assert response.status_code == 502
    assert response.json()["code"] == "DESIGN_INVALID_OUTPUT"


def test_assist_recovers_with_single_nudge_retry(client, monkeypatch) -> None:
    _install(monkeypatch, _FakeProvider(["kirlı çıktı", _assist_payload()]))
    response = _post(client)
    assert response.status_code == 200
    assert response.json()["verdict"] == "improve"
