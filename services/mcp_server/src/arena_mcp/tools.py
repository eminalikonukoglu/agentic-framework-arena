"""MCP araçları: arena REST uçlarını saran 11 araç.

Her araç `(args: dict) -> str` döner (istemciye metin içerik olarak gider).
Hatalar RestError olarak yükseltilir; tools/call bunu isError=true içeriğine
çevirir — MCP istemcisi Türkçe açıklamayı doğrudan görür.
"""

from __future__ import annotations

import json
from typing import Any, Callable

from arena_mcp.rest import ArenaRestClient, RestError


def _schema(properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {"type": "object", "properties": properties, "required": required}


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, default=str)


def _require(args: dict[str, Any], key: str) -> Any:
    value = (args or {}).get(key)
    if value is None or (isinstance(value, str) and not value.strip()):
        raise RestError(f"'{key}' parametresi zorunlu.", code="INVALID_PARAMS")
    return value


def _opt_str(args: dict[str, Any], key: str) -> str | None:
    value = (args or {}).get(key)
    if value is None:
        return None
    return str(value)


TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "list_frameworks",
        "description": "Arena'daki hazır agent framework kataloğunu listeler (id, ad, manifest durumu).",
        "inputSchema": _schema({}, []),
    },
    {
        "name": "create_project",
        "description": "Yeni bir proje açar ve proje kimliğini döndürür.",
        "inputSchema": _schema({"name": {"type": "string", "minLength": 1}}, ["name"]),
    },
    {
        "name": "create_spec",
        "description": "Projeye görev şartnamesi ekler (task_data: objective, frameworks, repetitions, threshold ...).",
        "inputSchema": _schema(
            {
                "project_id": {"type": "string"},
                "task_data": {"type": "object", "additionalProperties": True},
            },
            ["project_id", "task_data"],
        ),
    },
    {
        "name": "approve_spec",
        "description": "Şartname özetini (spec_hash) göndererek kabul kriterlerini onaylar.",
        "inputSchema": _schema(
            {"spec_id": {"type": "string"}, "expected_hash": {"type": "string"}},
            ["spec_id", "expected_hash"],
        ),
    },
    {
        "name": "create_experiment",
        "description": "Onaylı şartnameden deney (experiment) açar.",
        "inputSchema": _schema({"spec_id": {"type": "string"}}, ["spec_id"]),
    },
    {
        "name": "build_experiment",
        "description": "Deneyin adaylarını (framework worker'larını) üretir; asenkron (202).",
        "inputSchema": _schema({"experiment_id": {"type": "string"}}, ["experiment_id"]),
    },
    {
        "name": "run_experiment",
        "description": "Deneyi başlatır; asenkron (202). Durumu get_status ile izleyin.",
        "inputSchema": _schema({"experiment_id": {"type": "string"}}, ["experiment_id"]),
    },
    {
        "name": "get_status",
        "description": "Deneyin güncel durumunu (aday sayıları, kullanım toplamları) döndürür.",
        "inputSchema": _schema({"experiment_id": {"type": "string"}}, ["experiment_id"]),
    },
    {
        "name": "get_events",
        "description": "Deney olay akışını seq imlecinden itibaren döndürür (get_status ile yoklama döngüsü).",
        "inputSchema": _schema(
            {
                "experiment_id": {"type": "string"},
                "after": {"type": "integer", "default": 0, "minimum": 0},
            },
            ["experiment_id"],
        ),
    },
    {
        "name": "get_results",
        "description": "Deney karşılaştırma tablosunu özetler: framework / durum / F1 / token.",
        "inputSchema": _schema({"experiment_id": {"type": "string"}}, ["experiment_id"]),
    },
    {
        "name": "export_report",
        "description": "Deneyin Markdown raporunu (/report.md) döndürür.",
        "inputSchema": _schema({"experiment_id": {"type": "string"}}, ["experiment_id"]),
    },
]


def _status_summary(detail: dict[str, Any]) -> dict[str, Any]:
    """Deney detayını kompakt durum özetine indirger (candidate_details hariç)."""
    summary = detail.get("summary") or {}
    candidates = detail.get("candidate_details") or []
    return {
        "id": detail.get("id") or summary.get("id"),
        "status": detail.get("status") or summary.get("status"),
        "objective": detail.get("objective") or summary.get("objective"),
        "model_snapshot": detail.get("model_snapshot") or summary.get("model_snapshot"),
        "repetitions": detail.get("repetitions") or summary.get("repetitions"),
        "threshold": detail.get("threshold") or summary.get("threshold"),
        "progress": {
            "total": summary.get("total_count"),
            "completed": summary.get("completed_count"),
            "failed": summary.get("failed_count"),
            "cancelled": summary.get("cancelled_count"),
        },
        "candidates": [
            {
                "id": c.get("id"),
                "framework_id": c.get("framework_id"),
                "status": c.get("status"),
                "f1": (c.get("evaluation") or {}).get("conflict_f1"),
            }
            for c in candidates
        ],
        "usage_totals": summary.get("usage_totals"),
        "error": detail.get("error"),
        "started_at": detail.get("started_at") or summary.get("started_at"),
        "finished_at": detail.get("finished_at") or summary.get("finished_at"),
    }


def _results_table(comparison: dict[str, Any]) -> str:
    """Karşılaştırma yanıtını markdown özet tablosuna çevirir."""
    lines = [
        f"# Deney {comparison.get('experiment_id', '?')} — {comparison.get('status', '?')}",
        "",
        f"Yürütme modu: {comparison.get('execution', 'reference_worker')} · "
        f"Tekrar: {comparison.get('repetitions')} · Eşik: {comparison.get('threshold')}",
        "",
        "| Framework | Durum | F1 | Token |",
        "| --- | --- | --- | --- |",
    ]
    rows = comparison.get("comparisons") or []
    total_tokens = 0
    for row in rows:
        metrics = row.get("metrics") or {}
        usage = row.get("usage") or {}
        f1 = metrics.get("quality")
        f1_text = "–" if f1 is None else f"{f1:.2f}"
        tokens = usage.get("total_tokens") or 0
        if isinstance(tokens, int):
            total_tokens += tokens
        lines.append(f"| {row.get('framework_id')} | {row.get('status')} | {f1_text} | {tokens} |")
    if not rows:
        lines.append("| (aday yok) | – | – | – |")
    usage_totals = comparison.get("usage_totals") or {}
    total_display = usage_totals.get("total_tokens") if usage_totals else None
    if not isinstance(total_display, int):
        total_display = total_tokens
    lines.extend(["", f"Toplam token: {total_display}"])
    return "\n".join(lines) + "\n"


class ArenaTools:
    """Araç kaydı + dağıtıcı; testler kendi ArenaRestClient'ını enjekte eder."""

    def __init__(self, client: ArenaRestClient | None = None) -> None:
        self._client = client or ArenaRestClient()

    @property
    def client(self) -> ArenaRestClient:
        return self._client

    def definitions(self) -> list[dict[str, Any]]:
        return [dict(tool) for tool in TOOL_DEFINITIONS]

    # ---- araç gövdeleri --------------------------------------------------

    def list_frameworks(self, args: dict[str, Any]) -> str:
        data = self._client.get("/v1/frameworks")
        frameworks = data.get("frameworks", []) if isinstance(data, dict) else data
        return _json(frameworks)

    def create_project(self, args: dict[str, Any]) -> str:
        name = _require(args, "name")
        project = self._client.post("/v1/projects", json_body={"name": name})
        return _json(project)

    def create_spec(self, args: dict[str, Any]) -> str:
        project_id = _require(args, "project_id")
        task_data = _require(args, "task_data")
        if not isinstance(task_data, dict):
            raise RestError("'task_data' bir nesne (obje) olmalı.", code="INVALID_PARAMS")
        spec = self._client.post(f"/v1/projects/{project_id}/specs", json_body={"task_data": task_data})
        return _json(spec)

    def approve_spec(self, args: dict[str, Any]) -> str:
        spec_id = _require(args, "spec_id")
        expected_hash = _require(args, "expected_hash")
        # API sözleşmesi: expected_hash QUERY parametresidir (main.approve_spec).
        spec = self._client.post(f"/v1/specs/{spec_id}/approve", params={"expected_hash": expected_hash})
        return _json(spec)

    def create_experiment(self, args: dict[str, Any]) -> str:
        spec_id = _require(args, "spec_id")
        detail = self._client.post("/v1/experiments", json_body={"spec_id": spec_id})
        return _json(detail)

    def build_experiment(self, args: dict[str, Any]) -> str:
        experiment_id = _require(args, "experiment_id")
        response = self._client.post(f"/v1/experiments/{experiment_id}/build")
        return _json(response)

    def run_experiment(self, args: dict[str, Any]) -> str:
        experiment_id = _require(args, "experiment_id")
        response = self._client.post(f"/v1/experiments/{experiment_id}/run")
        return _json(response)

    def get_status(self, args: dict[str, Any]) -> str:
        experiment_id = _require(args, "experiment_id")
        detail = self._client.get(f"/v1/experiments/{experiment_id}")
        return _json(_status_summary(detail) if isinstance(detail, dict) else detail)

    def get_events(self, args: dict[str, Any]) -> str:
        experiment_id = _require(args, "experiment_id")
        after_raw = (args or {}).get("after", 0)
        try:
            after = int(after_raw)
        except (TypeError, ValueError) as exc:
            raise RestError("'after' bir tamsayı olmalı.", code="INVALID_PARAMS") from exc
        data = self._client.get(f"/v1/experiments/{experiment_id}/events", params={"after": max(0, after)})
        return _json(data)

    def get_results(self, args: dict[str, Any]) -> str:
        experiment_id = _require(args, "experiment_id")
        comparison = self._client.get(f"/v1/experiments/{experiment_id}/comparison")
        return _results_table(comparison) if isinstance(comparison, dict) else _json(comparison)

    def export_report(self, args: dict[str, Any]) -> str:
        experiment_id = _require(args, "experiment_id")
        return self._client.get_text(f"/v1/experiments/{experiment_id}/report.md")

    # ---- dağıtım ----------------------------------------------------------

    def dispatch(self, name: str, args: dict[str, Any]) -> str:
        handler: Callable[[dict[str, Any]], str] | None = {
            "list_frameworks": self.list_frameworks,
            "create_project": self.create_project,
            "create_spec": self.create_spec,
            "approve_spec": self.approve_spec,
            "create_experiment": self.create_experiment,
            "build_experiment": self.build_experiment,
            "run_experiment": self.run_experiment,
            "get_status": self.get_status,
            "get_events": self.get_events,
            "get_results": self.get_results,
            "export_report": self.export_report,
        }.get(name)
        if handler is None:
            raise RestError(f"Bilinmeyen araç: {name}", code="UNKNOWN_TOOL")
        return handler(args or {})
