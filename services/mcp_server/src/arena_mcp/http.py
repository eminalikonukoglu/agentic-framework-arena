"""Streamable HTTP taşıyıcısı (stdlib `http.server`; ek bağımlılık yok).

Basitleştirilmiş streamable-http: POST /mcp tek JSON-RPC yanıtı döndürür
(application/json). Sunucu push/SSE gerekmediği için SSE akışı açılmaz.
Kimlik doğrulama: ARENA_MCP_TOKEN set ise POST istekleri
`Authorization: Bearer <token>` ister; unset ise tamamen açıktır (yerel).
"""

from __future__ import annotations

import hmac
import json
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from arena_mcp import config
from arena_mcp.server import McpServer

logger = logging.getLogger("arena.mcp.http")

_MAX_BODY_BYTES = 1024 * 1024


def _make_handler(server: McpServer) -> type[BaseHTTPRequestHandler]:
    class _Handler(BaseHTTPRequestHandler):
        server_version = "arena-mcp"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:  # sessiz, temiz log
            logger.debug("http: " + fmt, *args)

        def _send_json(self, status_code: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status_code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802 — BaseHTTPRequestHandler adı
            if self.path.rstrip("/") == "/mcp":
                self._send_json(
                    405,
                    {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "GET desteklenmiyor; POST /mcp kullanın."}},
                )
                return
            self._send_json(404, {"error": "Bilinmeyen yol."})

        def do_POST(self) -> None:  # noqa: N802
            if self.path.rstrip("/") != "/mcp":
                self._send_json(404, {"error": "Bilinmeyen yol; POST /mcp kullanın."})
                return
            token = config.mcp_token()
            if token:
                provided = self.headers.get("authorization", "")
                if not hmac.compare_digest(provided, f"Bearer {token}"):
                    self._send_json(
                        401,
                        {"error": "Authorization: Bearer <ARENA_MCP_TOKEN> gerekli."},
                    )
                    return
            declared = self.headers.get("content-length", "")
            if declared.isdigit() and int(declared) > _MAX_BODY_BYTES:
                self._send_json(413, {"error": "İstek gövdesi çok büyük."})
                return
            length = int(declared) if declared.isdigit() else 0
            body = self.rfile.read(length) if length else b""
            try:
                response = server.handle_message(body.decode("utf-8", errors="replace"))
            except Exception:  # noqa: BLE001
                logger.exception("http mesajı işlenemedi")
                response = {"jsonrpc": "2.0", "id": None, "error": {"code": -32603, "message": "İç hata."}}
            if response is None:  # bildirim → kabul, yanıt yok
                self._send_json(202, {"accepted": True})
                return
            self._send_json(200, response)

    return _Handler


def run_http(server: McpServer, port: int | None = None) -> None:
    """Sunucuyu streamable HTTP modunda belirtilen limanda çalıştırır."""
    listen_port = port if port is not None else config.mcp_port()
    httpd = ThreadingHTTPServer(("127.0.0.1", listen_port), _make_handler(server))
    logger.info("arena-mcp HTTP taşıyıcısı http://127.0.0.1:%s/mcp", listen_port)
    print(f"arena-mcp: HTTP taşıyıcısı http://127.0.0.1:{listen_port}/mcp adresinde dinliyor", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
        server.close()
