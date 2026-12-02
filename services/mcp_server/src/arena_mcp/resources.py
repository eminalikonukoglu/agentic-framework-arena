"""MCP kaynakları (`resources/*`): salt-okunur arena durum görünümleri.

URI şemaları:
- arena://system/health            → API sağlık/hazırlık durumu
- arena://experiments              → deney listesi (özet)
- arena://experiments/{id}         → deney detayı (tam JSON)
"""

from __future__ import annotations

import json
from typing import Any

from arena_mcp.rest import ArenaRestClient

RESOURCE_MIME = "application/json"

STATIC_RESOURCES: list[dict[str, Any]] = [
    {
        "uri": "arena://system/health",
        "name": "System health",
        "description": "Arena REST API sağlık ve hazırlık durumu.",
        "mimeType": RESOURCE_MIME,
    },
    {
        "uri": "arena://experiments",
        "name": "Experiments",
        "description": "Tüm deneylerin özet listesi.",
        "mimeType": RESOURCE_MIME,
    },
]

RESOURCE_TEMPLATES: list[dict[str, Any]] = [
    {
        "uriTemplate": "arena://experiments/{id}",
        "name": "Experiment detail",
        "description": "Tek deneyin tam detayı (adaylar, ölçümler, değerlendirme).",
        "mimeType": RESOURCE_MIME,
    },
]


def list_resources() -> list[dict[str, Any]]:
    return [dict(resource) for resource in STATIC_RESOURCES]


def list_templates() -> list[dict[str, Any]]:
    return [dict(template) for template in RESOURCE_TEMPLATES]


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, default=str)


def read_resource(client: ArenaRestClient, uri: str) -> dict[str, Any]:
    """URI'yi REST çağrısına çevirir; MCP `resources/read` sonuç zarfı döndürür."""
    if uri == "arena://system/health":
        health: dict[str, Any] = {}
        try:
            health["healthz"] = client.get("/healthz")
        except Exception as exc:  # noqa: BLE001 — kaynak okuma teşhisi bozulmasın
            health["healthz"] = {"error": str(exc)}
        try:
            health["readyz"] = client.get("/readyz")
        except Exception as exc:  # noqa: BLE001
            health["readyz"] = {"error": str(exc)}
        return {"uri": uri, "mimeType": RESOURCE_MIME, "text": _json(health)}
    if uri == "arena://experiments":
        experiments = client.get("/v1/experiments")
        return {"uri": uri, "mimeType": RESOURCE_MIME, "text": _json(experiments)}
    if uri.startswith("arena://experiments/"):
        experiment_id = uri.removeprefix("arena://experiments/").strip("/")
        if not experiment_id or "/" in experiment_id:
            raise ValueError(f"Geçersiz kaynak URI: {uri}")
        detail = client.get(f"/v1/experiments/{experiment_id}")
        return {"uri": uri, "mimeType": RESOURCE_MIME, "text": _json(detail)}
    raise ValueError(f"Bilinmeyen kaynak URI: {uri}")
