"""Ortam değişkenleri tek doğruluk kaynağı; değerler ÇAĞRI anında okunur.

Testler monkeypatch ile env'i değiştirebilsin diye modül seviyesinde sabite
değil, fonksiyonla okumaya zorlanır.
"""

from __future__ import annotations

import os

DEFAULT_API_URL = "http://127.0.0.1:8080"
DEFAULT_MCP_PORT = 8081
DEFAULT_TIMEOUT_SECONDS = 120.0
API_UNAVAILABLE_TR = "API çalışmıyor — run_system.bat ile başlatın"


def api_base_url() -> str:
    """Arena REST API taban adresi (ARENA_API_URL, vars. http://127.0.0.1:8080)."""
    raw = (os.environ.get("ARENA_API_URL") or "").strip().rstrip("/")
    return raw or DEFAULT_API_URL


def mcp_port() -> int:
    """Streamable HTTP dinleme limanı (ARENA_MCP_PORT, vars. 8081)."""
    raw = (os.environ.get("ARENA_MCP_PORT") or "").strip()
    if raw.isdigit():
        return int(raw)
    return DEFAULT_MCP_PORT


def mcp_token() -> str:
    """MCP taşıyıcısı için opsiyonel bearer token (ARENA_MCP_TOKEN).

    Set edilmemişse kimlik doğrulama tamamen kapalıdır (yerel kullanım).
    """
    return (os.environ.get("ARENA_MCP_TOKEN") or "").strip()


def api_token() -> str:
    """REST API'nin opt-in bearer token'ı (ARENA_API_TOKEN) — set ise iletilir."""
    return (os.environ.get("ARENA_API_TOKEN") or "").strip()


def timeout_seconds() -> float:
    """REST çağrı zaman aşımı (ARENA_MCP_TIMEOUT saniye, vars. 120)."""
    raw = (os.environ.get("ARENA_MCP_TIMEOUT") or "").strip()
    if raw:
        try:
            value = float(raw)
        except ValueError:
            return DEFAULT_TIMEOUT_SECONDS
        if value > 0:
            return value
    return DEFAULT_TIMEOUT_SECONDS
