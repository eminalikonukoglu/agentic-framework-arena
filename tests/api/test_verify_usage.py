"""Halka D (K3/[5-05]): verify'in LLM kullanım şeffaflığı + event-loop dışı koşum.

Mock provider ile koşar — gerçek LLM çağrısı yapmaz (bütçe dostu).
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from arena_api.main import create_app


def test_verify_reports_llm_usage_transparently():
    """[5-05] /verify yanıtında llm_usage alanı: kaç istek/kaç token harcandı
    (mock'ta 0 istek + 'gerçek LLM çağırmadı' notu dürüst etiket)."""
    app = create_app()
    with TestClient(app) as client:
        r = client.post("/v1/frameworks/langgraph/verify")
        assert r.status_code == 200, r.text
        body = r.json()
        usage = body["llm_usage"]
        assert set(usage) >= {"requests", "total_tokens", "usage_source", "note"}
        if usage["requests"] == 0:
            assert "gerçek LLM çağırmadı" in usage["note"]
        assert body["manifest_valid"] is True
        assert body["smoke_test"]["passed"] is True


def test_verify_unknown_framework_404():
    app = create_app()
    with TestClient(app) as client:
        r = client.post("/v1/frameworks/hayal-ürünü-fw/verify")
        assert r.status_code == 404
