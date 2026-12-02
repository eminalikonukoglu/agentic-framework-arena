"""stdio taşıyıcısı: MCP stdio transport = satır-bazlı JSON-RPC (spec).

Bazı CLI istemcileri LSP-benzeri Content-Length çerçevesi de gönderir; iki
biçim de desteklenir (Claude Desktop satır bazlı gönderir).
"""

from __future__ import annotations

import json
import logging
import sys
from typing import Any

from arena_mcp.server import McpServer

logger = logging.getLogger("arena.mcp.stdio")

_MAX_MESSAGE_BYTES = 10 * 1024 * 1024  # tek istek üst sınırı (F-15 ruhunda)


def _read_message(stream: Any) -> str | None:
    """Bir mesaj oku: ya Content-Length çerçevesi ya da satır-bazlı JSON."""
    first = stream.readline()
    if not first:
        return None
    stripped = first.strip()
    if stripped[:15].lower() == b"content-length:":
        try:
            declared = int(stripped.split(b":", 1)[1].strip())
        except (IndexError, ValueError):
            return ""
        declared = min(declared, _MAX_MESSAGE_BYTES)
        while True:
            blank = stream.readline()
            if not blank or blank in (b"\r\n", b"\n", b"\r"):
                break
        body = stream.read(declared)
        return body.decode("utf-8", errors="replace")
    return stripped.decode("utf-8", errors="replace")


def run_stdio(server: McpServer) -> None:
    """Girişteki her JSON-RPC mesajını işleyip yanıtları stdout'a yazar."""
    input_stream = sys.stdin.buffer if hasattr(sys.stdin, "buffer") else sys.stdin
    output_stream = sys.stdout.buffer if hasattr(sys.stdout, "buffer") else sys.stdout
    try:
        while True:
            raw = _read_message(input_stream)
            if raw is None:
                break
            if not raw.strip():
                continue
            try:
                response = server.handle_message(raw)
            except Exception:  # noqa: BLE001 — tek mesaj tüm sunucuyu düşürmesin
                logger.exception("stdio mesajı işlenemedi")
                response = {"jsonrpc": "2.0", "id": None, "error": {"code": -32603, "message": "İç hata."}}
            if response is None:
                continue
            output_stream.write((json.dumps(response, ensure_ascii=False) + "\n").encode("utf-8"))
            output_stream.flush()
    finally:
        server.close()
