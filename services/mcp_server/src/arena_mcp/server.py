"""MCP protokol çekirdeği: JSON-RPC 2.0 istek → yanıt dağıtıcısı.

Taşımadan bağımsız: stdio ve streamable HTTP taşıyıcıları aynı `McpServer`
üzerinden çalışır. Desteklenen metotlar: initialize, ping, tools/list,
tools/call, resources/list, resources/templates/list, resources/read.
`mcp` resmi SDK'sı ortamda kurulu olmadığından protokol elle uygulanır
(spec: JSON-RPC 2.0, stdio = satır-bazlı JSON mesajlar).
"""

from __future__ import annotations

import json
import logging
from typing import Any

from arena_mcp import __version__, resources
from arena_mcp.rest import ArenaRestClient, RestError
from arena_mcp.tools import ArenaTools

PROTOCOL_VERSION = "2025-06-18"
SERVER_NAME = "arena-mcp"

logger = logging.getLogger("arena.mcp")

# JSON-RPC hata kodları (spec).
PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603


class McpServer:
    """Tek JSON-RPC isteği işleyen taşıma-bağımsız MCP sunucusu."""

    def __init__(self, tools: ArenaTools | None = None) -> None:
        self._tools = tools or ArenaTools()
        self._client: ArenaRestClient = self._tools.client
        self._initialized = False

    # ---- yardımcılar ------------------------------------------------------

    def _result(self, request_id: Any, result: dict[str, Any]) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    def _error(self, request_id: Any, code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}

    def _text_content(self, text: str) -> dict[str, Any]:
        return {"content": [{"type": "text", "text": text}], "isError": False}

    def _error_content(self, message: str) -> dict[str, Any]:
        return {"content": [{"type": "text", "text": message}], "isError": True}

    # ---- metot işleyicileri ------------------------------------------------

    def _handle_initialize(self, request_id: Any, _params: dict[str, Any]) -> dict[str, Any]:
        self._initialized = True
        return self._result(
            request_id,
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {
                    "tools": {"listChanged": False},
                    "resources": {"subscribe": False, "listChanged": False},
                },
                "serverInfo": {"name": SERVER_NAME, "version": __version__},
                "instructions": (
                    "Agentic Arena MCP sunucusu. İş akışı: list_frameworks → create_project → "
                    "create_spec → approve_spec (spec_hash ile) → create_experiment → "
                    "build_experiment → run_experiment → get_status/get_events ile izleme → "
                    "get_results/export_report. API kapalıysa araçlar net hata döndürür."
                ),
            },
        )

    def _handle_tools_list(self, request_id: Any, _params: dict[str, Any]) -> dict[str, Any]:
        return self._result(request_id, {"tools": self._tools.definitions()})

    def _handle_tools_call(self, request_id: Any, params: dict[str, Any]) -> dict[str, Any]:
        name = params.get("name")
        if not isinstance(name, str) or not name:
            return self._result(request_id, self._error_content("tools/call: 'name' zorunludur."))
        arguments = params.get("arguments")
        if arguments is not None and not isinstance(arguments, dict):
            return self._result(request_id, self._error_content("tools/call: 'arguments' bir nesne olmalı."))
        try:
            text = self._tools.dispatch(name, arguments or {})
        except RestError as exc:
            logger.info("tool %s failed: %s", name, exc.message)
            return self._result(request_id, self._error_content(f"{exc.code}: {exc.message}"))
        except Exception as exc:  # noqa: BLE001 — araç hataları istemciye metin olarak gider
            logger.exception("tool %s crashed", name)
            return self._result(request_id, self._error_content(f"INTERNAL_ERROR: {type(exc).__name__}: {exc}"))
        return self._result(request_id, self._text_content(text))

    def _handle_resources_list(self, request_id: Any, _params: dict[str, Any]) -> dict[str, Any]:
        return self._result(request_id, {"resources": resources.list_resources()})

    def _handle_resources_templates(self, request_id: Any, _params: dict[str, Any]) -> dict[str, Any]:
        return self._result(request_id, {"resourceTemplates": resources.list_templates()})

    def _handle_resources_read(self, request_id: Any, params: dict[str, Any]) -> dict[str, Any]:
        uri = params.get("uri")
        if not isinstance(uri, str) or not uri:
            return self._error(request_id, INVALID_PARAMS, "resources/read: 'uri' zorunludur.")
        try:
            contents = [resources.read_resource(self._client, uri)]
        except ValueError as exc:
            return self._error(request_id, INVALID_PARAMS, str(exc))
        except Exception as exc:  # noqa: BLE001 — REST hatası okunabilir metne indirgenir
            logger.info("resource read %s failed: %s", uri, exc)
            return self._error(request_id, INTERNAL_ERROR, f"Kaynak okunamadı: {exc}")
        return self._result(request_id, {"contents": contents})

    # ---- JSON-RPC dağıtım ---------------------------------------------------

    def handle_message(self, message: Any) -> dict[str, Any] | None:
        """Tek JSON-RPC mesajını işler; bildirimlerde None döner."""
        if isinstance(message, str):
            try:
                message = json.loads(message)
            except ValueError as exc:
                return self._error(None, PARSE_ERROR, f"Ayrıştırma hatası: {exc}")
        if message is None:
            return self._error(None, PARSE_ERROR, "Boş mesaj.")
        if not isinstance(message, dict):
            return self._error(None, INVALID_REQUEST, "Mesaj bir JSON nesnesi olmalı.")

        method = message.get("method")
        request_id = message.get("id")
        is_notification = "id" not in message
        params = message.get("params") or {}
        if not isinstance(params, dict):
            params = {}

        if method == "initialize":
            return self._handle_initialize(request_id, params)
        if method == "notifications/initialized":
            return None
        if method == "ping":
            return None if is_notification else self._result(request_id, {})

        if not self._initialized and method not in ("tools/list", "tools/call", "resources/list", "resources/read", "resources/templates/list"):
            return None if is_notification else self._error(request_id, INVALID_REQUEST, f"Metot bilinmiyor veya initialize öncesi çağrılamaz: {method}")

        handlers = {
            "tools/list": self._handle_tools_list,
            "tools/call": self._handle_tools_call,
            "resources/list": self._handle_resources_list,
            "resources/templates/list": self._handle_resources_templates,
            "resources/read": self._handle_resources_read,
        }
        handler = handlers.get(method)  # type: ignore[assignment]
        if handler is None:
            if is_notification:
                return None
            return self._error(request_id, METHOD_NOT_FOUND, f"Bilinmeyen metot: {method}")
        if is_notification:
            return None
        return handler(request_id, params)

    def handle_line(self, line: str) -> dict[str, Any] | None:
        return self.handle_message(line)

    def close(self) -> None:
        self._client.close()
