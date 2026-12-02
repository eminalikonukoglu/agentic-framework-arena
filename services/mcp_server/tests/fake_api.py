"""Sahte Arena REST API: httpx.MockTransport için durumlu test dublörü.

Gerçek API'nin yanıt sözleşmesini taklit eder: POST → 201/202, hata zarfı
{"code","message","detail","correlation_id","retryable"}, approve query
parametresiyle hash kontrolü, comparison tablo satırları.
"""

from __future__ import annotations

import json
from typing import Any

import httpx


def _json_response(status_code: int, payload: Any) -> httpx.Response:
    return httpx.Response(status_code, json=payload, request=httpx.Request("GET", "http://fake"))


class FakeArenaApi:
    """Bellek-içi arena durumu; create→spec→approve→experiment→run akışı."""

    def __init__(self) -> None:
        self.projects: dict[str, dict[str, Any]] = {}
        self.specs: dict[str, dict[str, Any]] = {}
        self.experiments: dict[str, dict[str, Any]] = {}
        self.counters = {"prj": 0, "spc": 0, "exp": 0}
        # resources/read testleri için önceden var olan bir deney.
        self.experiments["exp_001"] = {"status": "completed", "candidates": []}

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)

    # ---- davranış ---------------------------------------------------------

    def _handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        method = request.method
        try:
            body = json.loads(request.content) if request.content else {}
        except ValueError:
            body = {}

        if path == "/healthz":
            return _json_response(200, {"status": "healthy"})
        if path == "/readyz":
            return _json_response(200, {"status": "ready", "persist_healthy": True, "fixture_verified": True})
        if path == "/v1/frameworks" and method == "GET":
            return _json_response(200, {"frameworks": [
                {"id": "crewai", "name": "CrewAI", "display_name": "CrewAI", "manifest_errors": []},
                {"id": "langgraph", "name": "LangGraph", "display_name": "LangGraph", "manifest_errors": []},
            ]})
        if path == "/v1/projects" and method == "POST":
            if not str(body.get("name", "")).strip():
                return _json_response(422, {"code": "VALIDATION_ERROR", "message": "Doğrulama hatası: Proje adı boş olamaz.", "detail": "x"})
            self.counters["prj"] += 1
            project = {"id": f"prj_{self.counters['prj']:03d}", "name": body["name"], "owner": body.get("owner"), "archived": False, "created_at": "2026-12-02T00:00:00Z"}
            self.projects[project["id"]] = project
            return _json_response(201, project)
        if path.startswith("/v1/projects/") and path.endswith("/specs") and method == "POST":
            project_id = path.split("/")[3]
            if project_id not in self.projects:
                return _json_response(404, {"code": "RESOURCE_NOT_FOUND", "message": "İstenen kaynak bulunamadı: proje.", "detail": "x"})
            self.counters["spc"] += 1
            spec = {"id": f"spc_{self.counters['spc']:03d}", "project_id": project_id, "revision": 1, "spec_hash": f"hash-{self.counters['spc']:03d}", "status": "draft", "task_data": body.get("task_data", {}), "approved_at": None}
            self.specs[spec["id"]] = spec
            return _json_response(201, spec)
        if path.startswith("/v1/specs/") and path.endswith("/approve") and method == "POST":
            spec_id = path.split("/")[3]
            spec = self.specs.get(spec_id)
            if spec is None:
                return _json_response(404, {"code": "RESOURCE_NOT_FOUND", "message": "İstenen kaynak bulunamadı: şartname.", "detail": "x"})
            if request.url.params.get("expected_hash") != spec["spec_hash"]:
                return _json_response(400, {"code": "SPEC_HASH_MISMATCH", "message": "Gönderilen özet kayıtlı şartname özetiyle uyuşmuyor.", "detail": "hash mismatch", "details": {"provided": "?", "expected": spec["spec_hash"]}})
            spec["status"] = "approved"
            spec["approved_at"] = "2026-12-02T00:01:00Z"
            spec["criteria_hash"] = "crit-" + spec["spec_hash"]
            return _json_response(200, spec)
        if path == "/v1/experiments" and method == "POST":
            spec = self.specs.get(body.get("spec_id", ""))
            if spec is None:
                return _json_response(404, {"code": "RESOURCE_NOT_FOUND", "message": "İstenen kaynak bulunamadı: şartname.", "detail": "x"})
            if spec["status"] != "approved":
                return _json_response(409, {"code": "SPEC_NOT_APPROVED", "message": "Şartname onaylanmadı.", "detail": "x"})
            self.counters["exp"] += 1
            exp_id = f"exp_{self.counters['exp']:03d}"
            detail = self._detail(exp_id, "created")
            self.experiments[exp_id] = {"status": "created", "candidates": []}
            return _json_response(201, detail)
        if path.startswith("/v1/experiments/"):
            parts = path.split("/")
            exp_id = parts[3]
            tail = parts[4] if len(parts) > 4 else ""
            record = self.experiments.get(exp_id)
            if record is None and tail != "report.md":
                return _json_response(404, {"code": "RESOURCE_NOT_FOUND", "message": "İstenen kaynak bulunamadı: deney.", "detail": "x"})
            if tail == "build" and method == "POST":
                record["status"] = "building"
                return _json_response(202, {"experiment_id": exp_id, "status": "building", "queued": True})
            if tail == "run" and method == "POST":
                record["status"] = "running"
                return _json_response(202, {"experiment_id": exp_id, "status": "running"})
            if tail == "events" and method == "GET":
                after = int(request.url.params.get("after", "0"))
                events = [{"seq": seq, "ts": "2026-12-02T00:02:00Z", "framework_id": fw, "type": "run_started", "payload": {}} for seq, fw in [(1, "crewai"), (2, "langgraph")] if seq > after]
                return _json_response(200, {"events": events, "last_seq": 2, "next_seq": events[-1]["seq"] if events else after})
            if tail == "comparison" and method == "GET":
                return _json_response(200, {
                    "experiment_id": exp_id,
                    "status": "completed",
                    "objective": "örnek amaç",
                    "threshold": 0.7,
                    "repetitions": 1,
                    "execution": "reference_worker",
                    "usage_totals": {"total_tokens": 340},
                    "comparisons": [
                        {"candidate_id": "cnd_1", "framework_id": "crewai", "status": "completed", "metrics": {"quality": 87.5, "speed": 60.0, "token": 70.0, "reliability": 90.0}, "evaluation": {"eligible": True, "conflict_f1": 0.875}, "usage": {"total_tokens": 180, "source": "provider_reported"}, "execution_mode": "reference"},
                        {"candidate_id": "cnd_2", "framework_id": "langgraph", "status": "failed", "metrics": {}, "evaluation": {}, "usage": {"total_tokens": 160, "source": "provider_reported"}, "execution_mode": "reference"},
                    ],
                })
            if tail == "report.md" and method == "GET":
                return httpx.Response(200, text="# AFA reference experiment\n\nrapor", request=httpx.Request("GET", "http://fake"))
            if tail == "":
                return _json_response(200, self._detail(exp_id, record["status"]))
        return _json_response(404, {"code": "NOT_FOUND", "message": "İstenen kaynak ya da sayfa bulunamadı.", "detail": path})

    def _detail(self, exp_id: str, status: str) -> dict[str, Any]:
        candidates = [
            {"id": "cnd_1", "experiment_id": exp_id, "framework_id": "crewai", "status": "completed", "metrics": {"quality": 87.5}, "evaluation": {"conflict_f1": 0.875, "eligible": True}, "usage": {"total_tokens": 180}},
            {"id": "cnd_2", "experiment_id": exp_id, "framework_id": "langgraph", "status": "failed", "metrics": {}, "evaluation": {}, "usage": {"total_tokens": 160}},
        ] if status in ("running", "completed") else []
        return {
            "id": exp_id,
            "spec_id": "spc_001",
            "status": status,
            "objective": "örnek amaç",
            "model_snapshot": "mock-agent-model",
            "repetitions": 1,
            "threshold": 0.7,
            "created_at": "2026-12-02T00:00:30Z",
            "started_at": None if status == "created" else "2026-12-02T00:02:00Z",
            "finished_at": "2026-12-02T00:03:00Z" if status == "completed" else None,
            "error": None,
            "event_count": 2,
            "candidate_details": candidates,
            "summary": {"id": exp_id, "spec_id": "spc_001", "status": status, "objective": "örnek amaç", "created_at": "2026-12-02T00:00:30Z", "frameworks": [c["framework_id"] for c in candidates], "completed_count": sum(1 for c in candidates if c["status"] == "completed"), "failed_count": sum(1 for c in candidates if c["status"] == "failed"), "cancelled_count": 0, "finished_count": len(candidates), "total_count": len(candidates), "model_snapshot": "mock-agent-model", "usage_totals": {"total_tokens": 340}},
        }
