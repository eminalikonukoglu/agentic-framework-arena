"""Halka D [10-02]: opt-in Bearer token + CORS kısıtı regresyon testleri."""

from __future__ import annotations

from fastapi.testclient import TestClient

from arena_api.main import create_app


def test_auth_off_by_default(monkeypatch):
    """ARENA_API_TOKEN unset → her şey eskisi gibi açık (geriye-dönük uyum)."""
    monkeypatch.delenv("ARENA_API_TOKEN", raising=False)
    app = create_app()
    with TestClient(app) as client:
        assert client.get("/healthz").status_code == 200
        assert client.get("/v1/system/status").status_code in (200, 503)  # auth'suz erişim


def test_auth_required_when_token_set(monkeypatch):
    monkeypatch.setenv("ARENA_API_TOKEN", "gece-gizli-token")
    app = create_app()
    with TestClient(app) as client:
        # sağlık/teşhis uçları muaf
        assert client.get("/healthz").status_code == 200
        assert client.get("/readyz").status_code in (200, 503)
        # iş ucu token'sız → 401 AUTH_REQUIRED
        r = client.get("/v1/system/status")
        assert r.status_code == 401
        assert r.json()["code"] == "AUTH_REQUIRED"
        # yanlış token → 401; doğru token → geçer
        assert client.get("/v1/system/status", headers={"Authorization": "Bearer yanlis"}).status_code == 401
        ok = client.get("/v1/system/status", headers={"Authorization": "Bearer gece-gizli-token"})
        assert ok.status_code in (200, 503)


def test_cors_defaults_to_localhost(monkeypatch):
    """[10-02] `*` yerine yerel kökenler: yabancı origin'den gelen POST'un yanıtı
    tarayıcıya açılmaz (drive-by okuma/PUT zinciri kırılır)."""
    monkeypatch.delenv("ARENA_CORS_ORIGINS", raising=False)
    app = create_app()
    with TestClient(app) as client:
        r = client.options(
            "/v1/projects",
            headers={
                "Origin": "https://evil.example",
                "Access-Control-Request-Method": "POST",
            },
        )
        allow = r.headers.get("access-control-allow-origin")
        assert allow is None or allow == "null", f"yabancı origin'e allow-origin verildi: {allow}"
        r2 = client.options(
            "/v1/projects",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert r2.headers.get("access-control-allow-origin") == "http://localhost:3000"


def test_cors_env_override(monkeypatch):
    monkeypatch.setenv("ARENA_CORS_ORIGINS", "https://panel.example, http://127.0.0.1:3000")
    app = create_app()
    with TestClient(app) as client:
        r = client.options(
            "/v1/projects",
            headers={"Origin": "https://panel.example", "Access-Control-Request-Method": "GET"},
        )
        assert r.headers.get("access-control-allow-origin") == "https://panel.example"
