# -*- coding: utf-8 -*-
"""Task-design endpoint tests (Paket C — C4/C5 davranış sözleşmesi)."""

import json
from typing import Any

import pytest

from arena_kernel.errors import ArenaError


class _FakeProvider:
    """Deterministic provider stub: sıradaki içerikleri sırayla döndürür."""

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
        self.calls.append(
            {"messages": messages, "max_tokens": max_tokens, "response_format": response_format}
        )
        item = self.contents.pop(0)
        if isinstance(item, Exception):
            raise item
        content = item
        return {"choices": [{"message": {"role": "assistant", "content": content}}], "usage": {}}


def _draft_json() -> str:
    """Geçerli bir DesignDraft üretir: 2 benzersiz düğüm + 10 benzersiz soru."""
    questions = [
        {"question": f"Soru {i} kapsam?", "options": [f"seçenek {i}-a", f"alternatif {i}-b"]}
        for i in range(1, 11)
    ]
    return json.dumps({"nodes": ["input:başla", "output:bitir"], "questions": questions}, ensure_ascii=False)


def _install_provider(monkeypatch: pytest.MonkeyPatch, provider: _FakeProvider) -> None:
    monkeypatch.setattr("arena_api.task_design.build_provider", lambda _prefix: provider)


def test_generate_design_success(client, monkeypatch: pytest.MonkeyPatch) -> None:
    provider = _FakeProvider([_draft_json()])
    _install_provider(monkeypatch, provider)

    response = client.post(
        "/v1/task-design",
        json={"mode": "scope", "objective": "Belge analizi ajanı kurgula"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["nodes"] == ["input:başla", "output:bitir"]
    assert len(body["questions"]) == 10
    # Task-design çağrısı üst token bandını ve response_format'ı taşır (C3/C4).
    assert provider.calls[0]["max_tokens"] == 8000
    assert provider.calls[0]["response_format"] == {"type": "json_object"}


def test_generate_design_recovers_with_single_nudge_retry(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """İlk yanıt bozuk → sistemine nudge eklenerek TEK otomatik retry; ikinci
    yanıt geçerli JSON olduğundan istek 200 döner (C4c)."""
    from arena_api.task_design import _NUDGE_SYSTEM_SUFFIX

    provider = _FakeProvider(["Maalesef burada JSON yok, özür dilerim.", _draft_json()])
    _install_provider(monkeypatch, provider)

    response = client.post(
        "/v1/task-design",
        json={"mode": "scope", "objective": "Belge analizi ajanı kurgula"},
    )

    assert response.status_code == 200
    assert len(provider.calls) == 2
    first_system = provider.calls[0]["messages"][0]["content"]
    second_system = provider.calls[1]["messages"][0]["content"]
    assert _NUDGE_SYSTEM_SUFFIX not in first_system
    assert _NUDGE_SYSTEM_SUFFIX in second_system


def test_generate_design_invalid_output_after_retry_is_coded_502(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider = _FakeProvider(["söz debisi bozuk çıktı 1", "yine bozuk çıktı 2"])
    _install_provider(monkeypatch, provider)

    response = client.post(
        "/v1/task-design", json={"mode": "scope", "objective": "Belge analizi ajanı kurgula"}
    )

    assert response.status_code == 502
    body = response.json()
    assert body["code"] == "DESIGN_INVALID_OUTPUT"
    assert body["message"]
    assert body["retryable"] is False
    assert "correlation_id" in body  # main.py zarfı dict detayı yayıyor


def test_generate_design_empty_content_is_distinct_code(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Boş içerik jenerik 502 değil, ayrık DESIGN_EMPTY_OUTPUT kodudur (C4d)."""
    provider = _FakeProvider(["   "])
    _install_provider(monkeypatch, provider)

    response = client.post(
        "/v1/task-design", json={"mode": "scope", "objective": "Belge analizi ajanı kurgula"}
    )

    assert response.status_code == 502
    assert response.json()["code"] == "DESIGN_EMPTY_OUTPUT"
    assert response.json()["retryable"] is True


def test_generate_design_null_content_is_safe(client, monkeypatch: pytest.MonkeyPatch) -> None:
    """content: null AttributeError yerine güvenli ayrık kodla biter (C4)."""
    provider = _FakeProvider([None])
    _install_provider(monkeypatch, provider)

    response = client.post(
        "/v1/task-design", json={"mode": "scope", "objective": "Belge analizi ajanı kurgula"}
    )

    assert response.status_code == 502
    assert response.json()["code"] == "DESIGN_EMPTY_OUTPUT"


def test_generate_design_truncated_output_maps_to_design_truncated(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider = _FakeProvider([ArenaError(code="TRUNCATED_OUTPUT", message="kesildi")])
    _install_provider(monkeypatch, provider)

    response = client.post(
        "/v1/task-design", json={"mode": "scope", "objective": "Belge analizi ajanı kurgula"}
    )

    assert response.status_code == 502
    body = response.json()
    assert body["code"] == "DESIGN_TRUNCATED"
    assert body["retryable"] is False


def test_generate_design_auth_failure_maps_to_design_auth_failed(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider = _FakeProvider(
        [ArenaError(code="GATEWAY_PROVIDER_ERROR", message="401", details={"status": 401})]
    )
    _install_provider(monkeypatch, provider)

    response = client.post(
        "/v1/task-design", json={"mode": "scope", "objective": "Belge analizi ajanı kurgula"}
    )

    assert response.status_code == 502
    assert response.json()["code"] == "DESIGN_AUTH_FAILED"


def test_generate_design_unconfigured_lists_env_names(client, monkeypatch: pytest.MonkeyPatch) -> None:
    """Yapılandırma yoksa 503 zarfı eksik env adlarını içerir (C4)."""
    monkeypatch.setattr("arena_api.task_design.build_provider", lambda _prefix: None)

    response = client.post(
        "/v1/task-design", json={"mode": "scope", "objective": "Belge analizi ajanı kurgula"}
    )

    assert response.status_code == 503
    body = response.json()
    assert body["code"] == "DESIGN_NOT_CONFIGURED"
    assert "ARENA_DESIGN_API_KEY" in body["message"]
    assert "ARENA_DESIGN_MODEL" in body["message"]


def test_generate_design_rejects_duplicate_nodes(client, monkeypatch: pytest.MonkeyPatch) -> None:
    """nodes benzersizlik kontrolü (C5): casefold düzeyinde tekrar edilen adımlar reddedilir."""
    payload = json.loads(_draft_json())
    payload["nodes"] = ["input:başla", "INPUT:BAŞLA"]
    provider = _FakeProvider([json.dumps(payload, ensure_ascii=False)])
    _install_provider(monkeypatch, provider)

    response = client.post(
        "/v1/task-design", json={"mode": "scope", "objective": "Belge analizi ajanı kurgula"}
    )

    assert response.status_code == 502
    assert response.json()["code"] == "DESIGN_INVALID_OUTPUT"


def test_generate_design_extracts_json_from_noisy_reply(client, monkeypatch: pytest.MonkeyPatch) -> None:
    """Fence + etrafında konuşma + kuyruk virgülleri tek denemede kurtarılır (C4a/b)."""
    questions = ", ".join(
        json.dumps(
            {"question": f"Soru {i} kapsam?", "options": ["seçenek a", "alternatif b"]},
            ensure_ascii=False,
        )
        for i in range(1, 11)
    )
    noisy = (
        "Tabii, işte tasarım:\n```json\n"
        '{"nodes": ["input:başla", "output:bitir",], "questions": ['
        + questions
        + ",],}\n```\nKolay gelsin!"
    )
    provider = _FakeProvider([noisy])
    _install_provider(monkeypatch, provider)

    response = client.post(
        "/v1/task-design", json={"mode": "scope", "objective": "Belge analizi ajanı kurgula"}
    )

    assert response.status_code == 200
    assert len(response.json()["questions"]) == 10


def test_extract_first_json_object_unit() -> None:
    """Extractor (C4a) string/escape duyarlıdır; kuyruk virgülü temizler (C4b)."""
    from arena_api.task_design import _extract_first_json_object

    noisy = 'op: {"a": "değer {suslu} ve } içinde", "b": [1, 2], } kuyruk'
    assert json.loads(_extract_first_json_object(noisy)) == {
        "a": "değer {suslu} ve } içinde",
        "b": [1, 2],
    }

    escaped = '{"m": "kaçış \\" tamam }", "n": 1}'
    assert json.loads(_extract_first_json_object(escaped)) == {"m": 'kaçış " tamam }', "n": 1}

    assert _extract_first_json_object("JSON yok burada") is None
    assert _extract_first_json_object('{"a": "kesildi') is None
