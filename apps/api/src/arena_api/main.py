"""FastAPI application factory, full REST API endpoints, and middlewares (GP §14.2)."""

import hashlib
import io
import math
import os
import zipfile
from pathlib import Path
from typing import Any, Literal

import yaml
from fastapi import FastAPI, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, Field, StrictFloat, StrictInt, field_validator
from starlette.exceptions import HTTPException as StarletteHTTPException

from arena_api import runner
from arena_api.experiments import (
    DEFAULT_THRESHOLD,
    MAX_REPETITIONS,
    ArenaState,
    now_iso,
)
from arena_api.task_design import router as task_design_router
from arena_artifact_exporter.domain.exporter import ArtifactExporter
from arena_gateway.runtime import get_gateway
from arena_gateway.domain.policy import PolicyEngine
from arena_kernel.errors import (
    ArenaError,
    IllegalStateTransitionError,
    ModelOverrideDeniedError,
    ResourceNotFoundError,
    SpecNotApprovedError,
)
from arena_kernel.hashing import canonical_json_hash
from arena_kernel.ids import generate_id
from arena_kernel.logging import configure_logging, get_logger
from arena_recommendation.domain.ranking import CandidateBenchmarkData, RankingEngine

logger = get_logger("arena.api")

ROOT = runner.ROOT
MAX_BODY_BYTES = 256 * 1024  # F-15: hard cap for request bodies (specs carry task_data)
WEIGHT_KEYS = ("quality", "speed", "token", "reliability")
# UI-accepted sentinels that mean "use the platform's single locked model" (F-06).
MODEL_SENTINELS = {"", "selected-model", "selected-model-v1"}
EXPORT_FORMATS = {
    "zip": ("README.md", "Dockerfile", "pyproject.toml", "main.py", ".env.example"),
    "docker": ("README.md", "Dockerfile", "docker-compose.yml", ".dockerignore", "pyproject.toml", "main.py", ".env.example"),
    "poetry": ("README.md", "pyproject.toml", "main.py", ".env.example"),
}


def _state_file() -> Path | None:
    configured = os.getenv("ARENA_STATE_FILE")
    if configured == "":
        return None  # explicitly disabled (tests)
    return Path(configured) if configured else ROOT / "data" / "arena_state.json"


def create_app() -> FastAPI:
    """Create and configure the main FastAPI control plane application."""
    configure_logging()
    app = FastAPI(
        title="Agentic Arena API",
        version="0.1.0",
        description="REST Control Plane for Agentic Framework Arena",
    )
    app.include_router(task_design_router)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Correlation-ID", "X-Content-SHA256", "Content-Disposition"],
    )

    @app.middleware("http")
    async def payload_guard_middleware(request: Request, call_next: Any) -> Response:
        """F-15: refuse oversized request bodies with a clean 413 envelope."""
        raw_len = request.headers.get("content-length", "")
        if raw_len.isdigit() and int(raw_len) > MAX_BODY_BYTES:
            return JSONResponse(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                content={
                    "code": "PAYLOAD_TOO_LARGE",
                    "message": f"İstek gövdesi {MAX_BODY_BYTES // 1024} KB sınırını aşıyor.",
                    "detail": f"İstek gövdesi {MAX_BODY_BYTES // 1024} KB sınırını aşıyor.",
                    "correlation_id": request.headers.get("X-Correlation-ID", "unknown"),
                    "retryable": False,
                },
            )
        return await call_next(request)

    @app.middleware("http")
    async def correlation_id_middleware(request: Request, call_next: Any) -> Response:
        corr_id = request.headers.get("X-Correlation-ID") or generate_id("req")
        request.state.correlation_id = corr_id
        response: Response = await call_next(request)
        response.headers["X-Correlation-ID"] = corr_id
        return response

    # F-09: the kernel raises with English messages; the API surface speaks Turkish.
    # The original message is preserved in `detail` for tooling and logs.
    def _tr_messages(code: str, details: Any) -> str | None:
        if not isinstance(details, dict):
            return None
        if code == "ILLEGAL_STATE_TRANSITION":
            return f"Bu işlem mevcut deney durumunda yapılamaz ({details.get('current')} → {details.get('target')})."
        if code == "SPEC_NOT_APPROVED":
            return "Görev şartnamesi henüz onaylanmadı; önce 'Kriterleri Onayla' adımını tamamlayın."
        if code == "RESOURCE_NOT_FOUND":
            return f"İstenen kaynak bulunamadı: {details.get('resource_type', 'kayıt')}."
        if code == "GATEWAY_MODEL_OVERRIDE_DENIED":
            return "Model seçimi kilitli; farklı bir model isteği reddedildi."
        if code == "BUDGET_EXCEEDED":
            return f"Token bütçesi aşıldı ({details.get('resource')}): {details.get('current')} > {details.get('limit')}."
        return None

    # F-43: never echo attacker-controlled identifiers verbatim into responses.
    def _cap(value: Any) -> Any:
        if isinstance(value, str):
            return value if len(value) <= 200 else value[:200] + "…"
        if isinstance(value, dict):
            return {str(key): _cap(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [_cap(item) for item in value]
        return value

    def _error_envelope(request: Request, exc: ArenaError, status_code: int) -> JSONResponse:
        corr_id = getattr(request.state, "correlation_id", "unknown")
        details = _cap(exc.details)
        message = _tr_messages(exc.code, details) or exc.message
        return JSONResponse(
            status_code=status_code,
            content={
                "code": exc.code,
                "message": message,
                "detail": _cap(exc.message),
                "details": details,
                "correlation_id": corr_id,
                "retryable": exc.retryable,
            },
        )

    @app.exception_handler(ArenaError)
    async def arena_error_handler(request: Request, exc: ArenaError) -> JSONResponse:
        status_code = status.HTTP_400_BAD_REQUEST
        if isinstance(exc, ResourceNotFoundError):
            status_code = status.HTTP_404_NOT_FOUND
        elif isinstance(exc, ModelOverrideDeniedError):
            status_code = status.HTTP_403_FORBIDDEN
        elif isinstance(exc, (IllegalStateTransitionError, SpecNotApprovedError)):
            status_code = status.HTTP_409_CONFLICT
        elif exc.code == "CANCEL_PENDING":  # Faz 3.7: cancel wins over pause/resume
            status_code = status.HTTP_409_CONFLICT
        return _error_envelope(request, exc, status_code)

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        """Uniform Turkish envelope for 422s (field limits, bad weights, ...)."""
        corr_id = getattr(request.state, "correlation_id", "unknown")
        first = exc.errors()[0] if exc.errors() else {}
        loc = ".".join(str(p) for p in first.get("loc", []) if p != "body")
        msg = first.get("msg", "geçersiz istek")
        message = f"Doğrulama hatası{f' ({loc})' if loc else ''}: {msg}"

        def _sanitize(value: Any) -> Any:
            # starlette's JSONResponse forbids NaN/Infinity and non-primitives (pydantic
            # embeds raw ValueError objects in `ctx`), so everything must be flattened.
            if isinstance(value, bool) or value is None or isinstance(value, (str, int)):
                return value
            if isinstance(value, float):
                if math.isfinite(value):
                    return value
                return "NaN" if math.isnan(value) else ("Infinity" if value > 0 else "-Infinity")
            if isinstance(value, dict):
                return {str(key): _sanitize(item) for key, item in value.items()}
            if isinstance(value, (list, tuple)):
                return [_sanitize(item) for item in value]
            return str(value)  # ValueError and friends → readable text

        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={
                "code": "VALIDATION_ERROR",
                "message": message,
                "detail": message,
                "details": {"errors": _sanitize(exc.errors()[:5])},
                "correlation_id": corr_id,
                "retryable": False,
            },
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        """RC-5/F-03a: no bare-text 500s — every unhandled error gets the envelope,
        a correlation id and a server-side traceback log."""
        corr_id = getattr(request.state, "correlation_id", "unknown")
        logger.exception("unhandled error on %s %s [corr=%s]", request.method, request.url.path, corr_id)
        message = f"Beklenmeyen sunucu hatası: {type(exc).__name__}"
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "code": "INTERNAL_ERROR",
                "message": message,
                "detail": message,
                "details": {},
                "correlation_id": corr_id,
                "retryable": False,
            },
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> Response:
        """F-43: route-level HTTP errors (404 Not Found etc.) use the same envelope
        as everything else; structured dict details (task-design 502/503) survive."""
        corr_id = getattr(request.state, "correlation_id", "unknown")
        if isinstance(exc.detail, dict):
            return JSONResponse(
                status_code=exc.status_code,
                content={**exc.detail, "correlation_id": corr_id},
                headers=getattr(exc, "headers", None),
            )
        code_map = {
            status.HTTP_400_BAD_REQUEST: "BAD_REQUEST",
            status.HTTP_401_UNAUTHORIZED: "UNAUTHORIZED",
            status.HTTP_403_FORBIDDEN: "FORBIDDEN",
            status.HTTP_404_NOT_FOUND: "NOT_FOUND",
            status.HTTP_405_METHOD_NOT_ALLOWED: "METHOD_NOT_ALLOWED",
        }
        message_map = {
            status.HTTP_404_NOT_FOUND: "İstenen kaynak ya da sayfa bulunamadı.",
            status.HTTP_405_METHOD_NOT_ALLOWED: "Bu adres bu HTTP metodunu desteklemiyor.",
        }
        code = code_map.get(exc.status_code, f"HTTP_{exc.status_code}")
        raw_detail = exc.detail if isinstance(exc.detail, str) else ""
        message = message_map.get(exc.status_code) or raw_detail or "İstek işlenemedi."
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "code": code,
                "message": message,
                "detail": raw_detail or message,
                "details": {},
                "correlation_id": corr_id,
                "retryable": False,
            },
            headers=getattr(exc, "headers", None),
        )

    # Health & Readiness
    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "healthy"}

    @app.get("/readyz")
    async def readyz() -> Response:
        """Real readiness: persistence health + benchmark fixture integrity (Faz 2.2)."""
        fixture = runner.fixture_state()
        persist_ok = bool(state.persist_healthy)
        fixture_ok = bool(fixture.get("integrity_verified"))
        healthy = persist_ok and fixture_ok
        return JSONResponse(
            status_code=status.HTTP_200_OK if healthy else status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "status": "ready" if healthy else "degraded",
                "persist_healthy": persist_ok,
                "fixture_verified": fixture_ok,
                "last_persist_error": state.last_persist_error,
            },
        )

    state = ArenaState(_state_file())
    app.state.arena_state = state  # tests access the live state via app.state
    ranking_engine = RankingEngine()
    exporter = ArtifactExporter()

    @app.on_event("shutdown")
    async def _flush_state_on_shutdown() -> None:
        # Faz 1.1: make sure the final state lands on disk before the process exits.
        state.flush_now()

    # Single-model lock (F-06): the platform's one configured model is authoritative.
    gateway = get_gateway()
    locked_model_id = getattr(gateway, "model_id", "") or "mock-agent-model"
    policy_engine = PolicyEngine(locked_model_id=locked_model_id, locked_connection_ref="stdio-worker")

    # DTOs
    class CreateProjectRequest(BaseModel):
        name: str = Field(min_length=1, max_length=200)
        owner: str | None = None

        @field_validator("name")
        @classmethod
        def _name_not_blank(cls, v: str) -> str:
            stripped = v.strip()
            if not stripped:  # F-27: whitespace-only names are rejected
                raise ValueError("Proje adı boş olamaz (yalnızca boşluk geçersiz).")
            return stripped

    class CreateSpecRequest(BaseModel):
        task_data: dict[str, Any]

    class CreateExperimentRequest(BaseModel):
        spec_id: str
        model_snapshot: str = "selected-model-v1"

    class RankingRequest(BaseModel):
        weights: dict[str, StrictInt | StrictFloat] | None = None
        min_quality: float = Field(default=0.0, ge=0.0, le=100.0, allow_inf_nan=False)

        @field_validator("weights")
        @classmethod
        def _weights_valid(cls, v: dict[str, float] | None) -> dict[str, float] | None:
            # F-13/F-22/F-30: known keys only, numeric, finite, non-negative.
            if v is None:
                return None
            if not isinstance(v, dict):
                raise ValueError("weights bir nesne olmalı.")
            unknown = sorted(set(v) - set(WEIGHT_KEYS))
            if unknown:
                raise ValueError(f"Geçersiz ağırlık anahtar(lar)ı: {', '.join(unknown)}. Geçerli anahtarlar: {', '.join(WEIGHT_KEYS)}")
            cleaned: dict[str, float] = {}
            for key, value in v.items():
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    raise ValueError(f"weights['{key}'] sayısal olmalı.")
                number = float(value)
                if not math.isfinite(number):
                    raise ValueError(f"weights['{key}'] sonlu (finite) bir sayı olmalı; NaN/Infinity geçersiz.")
                if number < 0:
                    raise ValueError(f"weights['{key}'] negatif olamaz.")
                if number > 100:  # F-30: UI slider 0-100; API aynı üst sınıra tabi
                    raise ValueError(f"weights['{key}'] 100'ü aşamaz (girilen: {number}).")
                cleaned[key] = number
            return cleaned

    # System status
    @app.get("/v1/system/status")
    async def system_status() -> dict[str, Any]:
        fixture = runner.fixture_state()
        with state.lock:
            usage_totals = state.global_usage_totals()
        return {
            "api": "healthy",
            "frameworks": len(runner.DEFAULT_FRAMEWORKS),
            "fixture": fixture,
            "design_model_configured": bool(os.getenv("ARENA_DESIGN_MODEL") and os.getenv("ARENA_DESIGN_API_KEY")),
            "experiments": len(state.experiments),
            "executor": "native-worker-skeleton",
            "token_usage": usage_totals,
            # F-06: the REAL model id every pipeline runs on (UI reads this, not model_snapshot).
            "model_id": locked_model_id,
            # Faz 1.1 observability: persistence layer health, surfaced to /readyz too.
            "persist_healthy": bool(state.persist_healthy),
            "last_persist_error": state.last_persist_error,
            "last_persist_at": state.last_persist_at,
        }

    # Projects & Specs
    @app.post("/v1/projects", status_code=status.HTTP_201_CREATED)
    async def create_project(req: CreateProjectRequest) -> dict[str, Any]:
        prj_id = generate_id("prj")
        project = {
            "id": prj_id,
            "name": req.name,
            "owner": req.owner,
            "archived": False,
            "created_at": now_iso(),
        }
        state.projects[prj_id] = project
        state.save()
        return project

    @app.get("/v1/projects")
    async def list_projects() -> list[dict[str, Any]]:
        return list(state.projects.values())

    @app.post("/v1/projects/{project_id}/specs", status_code=status.HTTP_201_CREATED)
    async def create_spec(project_id: str, req: CreateSpecRequest) -> dict[str, Any]:
        if project_id not in state.projects:
            raise ResourceNotFoundError("Project", project_id)
        _validate_task_data(req.task_data)  # F-05/F-15: validate at spec time, not at run time
        spec_id = generate_id("spc")
        spec = {
            "id": spec_id,
            "project_id": project_id,
            "revision": 1,
            "spec_hash": canonical_json_hash(req.task_data),
            "status": "draft",
            "task_data": req.task_data,
            "approved_at": None,
        }
        state.specs[spec_id] = spec
        state.save()
        return spec

    @app.get("/v1/specs/{spec_id}")
    async def get_spec(spec_id: str) -> dict[str, Any]:
        spec = state.specs.get(spec_id)
        if not spec:
            raise ResourceNotFoundError("TaskSpec", spec_id)
        return spec

    @app.post("/v1/specs/{spec_id}/approve")
    async def approve_spec(spec_id: str, expected_hash: str) -> dict[str, Any]:
        spec = state.specs.get(spec_id)
        if not spec:
            raise ResourceNotFoundError("TaskSpec", spec_id)
        if spec["spec_hash"] != expected_hash:
            raise ArenaError(
                code="SPEC_HASH_MISMATCH",
                message=f"Provided hash '{expected_hash}' does not match spec hash '{spec['spec_hash']}'",
                retryable=False,
            )
        spec["status"] = "approved"
        spec["approved_at"] = now_iso()
        state.save()
        return spec

    # Frameworks Registry (GP §14.2)
    @app.get("/v1/frameworks")
    async def list_frameworks() -> dict[str, Any]:
        catalog_path = ROOT / "registry" / "framework-catalog.yaml"
        data: dict[str, Any] = {"frameworks": []}
        if catalog_path.exists():
            with open(catalog_path, encoding="utf-8") as f:
                data = yaml.safe_load(f) or data
        by_id = {v: k for k, v in runner.FRAMEWORK_IDS.items()}
        for fw in data.get("frameworks", []):
            fw["display_name"] = by_id.get(fw["id"], fw.get("name", fw["id"]))
            try:
                fw["manifest_errors"] = runner.validate_manifest(runner.load_manifest(fw["id"]), fw["id"])
            except FileNotFoundError:
                fw["manifest_errors"] = ["manifest not found"]
        return data

    @app.get("/v1/frameworks/{framework_id}/runtime")
    async def framework_runtime(framework_id: str) -> dict[str, Any]:
        try:
            manifest_dir = runner.runtime_dir(framework_id)
        except FileNotFoundError:
            raise ResourceNotFoundError("Framework", framework_id) from None
        manifest_text = (manifest_dir / "manifest.yaml").read_text(encoding="utf-8")
        manifest = yaml.safe_load(manifest_text) or {}
        files = exporter.export_project(framework_id, runner.standalone_source(framework_id), f"arena-export-{framework_id}")
        return {
            "framework_id": framework_id,
            "manifest": manifest_text,
            "source": runner.load_skeleton_source(framework_id),
            "dockerfile": files["Dockerfile"],
            "version": manifest.get("release_version"),
            "capabilities": manifest.get("capabilities", {}),
            "manifest_errors": runner.validate_manifest(manifest, framework_id),
        }

    @app.post("/v1/frameworks/{framework_id}/verify")
    async def verify_framework(framework_id: str) -> dict[str, Any]:
        try:
            manifest = runner.load_manifest(framework_id)
        except FileNotFoundError:
            raise ResourceNotFoundError("Framework", framework_id) from None
        errors = runner.validate_manifest(manifest, framework_id)
        smoke = runner.smoke_test(framework_id)
        verified = not errors and smoke["passed"]
        return {
            "framework_id": framework_id,
            "verification_status": "verified" if verified else "failed",
            "manifest_valid": not errors,
            "manifest_errors": errors,
            "smoke_test": smoke,
            "timestamp": now_iso(),
        }

    # Experiments Lifecycle
    # Projects & Specs
    def _validate_task_data(task_data: Any) -> None:
        """F-05/F-15: light structural validation so malformed task_data becomes a
        clean 400 at spec time instead of a bare 500 deep inside run paths."""
        if not isinstance(task_data, dict):
            raise ArenaError(
                code="TASK_DATA_INVALID",
                message="task_data bir JSON nesnesi olmalı.",
                details={"field": "task_data"},
            )
        objective = task_data.get("objective")
        if objective is not None and (not isinstance(objective, str) or len(objective) > 8000):
            raise ArenaError(
                code="TASK_DATA_INVALID",
                message="objective en fazla 8000 karakter olmalı.",
                details={"field": "objective", "max_length": 8000},
            )
        if "repetitions" in task_data:
            raw = task_data["repetitions"]
            if isinstance(raw, bool) or not isinstance(raw, int) or not (1 <= raw <= MAX_REPETITIONS):
                raise ArenaError(
                    code="TASK_DATA_INVALID",
                    message=f"repetitions 1-{MAX_REPETITIONS} aralığında bir tamsayı olmalı.",
                    details={"field": "repetitions", "received": raw},
                )
        if "threshold" in task_data:
            raw = task_data["threshold"]
            if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not math.isfinite(float(raw)) or not (0 <= float(raw) <= 100):
                raise ArenaError(
                    code="TASK_DATA_INVALID",
                    message="threshold 0-100 aralığında sonlu (finite) bir sayı olmalı.",
                    details={"field": "threshold", "received": raw},
                )
        if "frameworks" in task_data:
            frameworks = task_data["frameworks"]
            if not isinstance(frameworks, list) or not all(isinstance(fw, str) for fw in frameworks):
                raise ArenaError(
                    code="TASK_DATA_INVALID",
                    message="frameworks bir metin listesi olmalı.",
                    details={"field": "frameworks"},
                )

    @app.post("/v1/experiments", status_code=status.HTTP_201_CREATED)
    async def create_experiment(req: CreateExperimentRequest) -> dict[str, Any]:
        spec = state.specs.get(req.spec_id)
        if not spec:
            raise ResourceNotFoundError("TaskSpec", req.spec_id)
        if spec["status"] != "approved":
            raise SpecNotApprovedError(req.spec_id)

        # F-06: enforce the single-model lock. The UI's default sentinel is accepted
        # and normalized to the locked model; any explicit override is a 403.
        requested_model = (req.model_snapshot or "").strip()
        if requested_model in MODEL_SENTINELS:
            requested_model = locked_model_id
        policy_engine.enforce_model_lock(requested_model)

        task = spec["task_data"]
        try:
            repetitions = max(1, min(MAX_REPETITIONS, int(task.get("repetitions") or 1)))
        except (TypeError, ValueError) as exc:
            raise ArenaError(
                code="TASK_DATA_INVALID",
                message="repetitions tamsayı olmalı.",
                details={"field": "repetitions", "received": task.get("repetitions")},
            ) from exc
        raw_threshold = task.get("threshold")
        try:
            threshold = float(raw_threshold) if raw_threshold is not None else DEFAULT_THRESHOLD
            if not math.isfinite(threshold):
                raise ValueError("threshold NaN/Infinity olamaz")
        except (TypeError, ValueError) as exc:
            raise ArenaError(
                code="TASK_DATA_INVALID",
                message="threshold sonlu bir sayı olmalı.",
                details={"field": "threshold", "received": raw_threshold},
            ) from exc
        if threshold > 1:
            threshold /= 100
        exp_id = generate_id("exp")
        experiment = {
            "id": exp_id,
            "spec_id": req.spec_id,
            "objective": str(task.get("objective", ""))[:2000],
            # The locked, actually-executed model — verifiable "one model" (F-06).
            "model_snapshot": locked_model_id,
            "status": "created",
            "candidates": [],
            "repetitions": repetitions,
            "threshold": min(1.0, max(0.0, threshold)),
            "created_at": now_iso(),
            "started_at": None,
            "finished_at": None,
            "error": None,
            "events": [],
            "event_seq": 0,
        }
        state.experiments[exp_id] = experiment
        state.save()
        return state.detail(experiment)

    @app.get("/v1/experiments")
    async def list_experiments() -> list[dict[str, Any]]:
        items = [state.summary(e) for e in state.experiments.values()]
        return sorted(items, key=lambda e: e["created_at"], reverse=True)

    @app.post("/v1/experiments/{exp_id}/build", status_code=status.HTTP_202_ACCEPTED)
    async def build_experiment(exp_id: str) -> dict[str, Any]:
        exp = state.experiment(exp_id)
        spec_data = state.specs[exp["spec_id"]]["task_data"]
        # F-19: "key absent" means the platform default list; an explicit empty list
        # is a client mistake and must fail loudly instead of silently expanding to
        # all ten frameworks.
        raw = spec_data.get("frameworks")
        if raw is None:
            frameworks = list(runner.DEFAULT_FRAMEWORKS)
        elif isinstance(raw, list) and all(isinstance(fw, str) for fw in raw):
            frameworks = raw
        else:
            raise ArenaError(
                code="UNKNOWN_FRAMEWORK",
                message="frameworks bir metin listesi olmalı.",
                details={"received": raw},
            )
        unknown = [fw for fw in frameworks if fw not in runner.DEFAULT_FRAMEWORKS]
        if unknown or not frameworks:
            raise ArenaError(
                code="UNKNOWN_FRAMEWORK",
                message=f"Bilinmeyen framework: {', '.join(unknown) or '(boş liste)'}",
                details={"unknown": unknown},
            )
        ids = state.build(exp, list(dict.fromkeys(frameworks)))
        return {"experiment_id": exp_id, "status": "built", "candidates_count": len(ids)}

    @app.post("/v1/experiments/{exp_id}/run", status_code=status.HTTP_202_ACCEPTED)
    async def run_experiment(exp_id: str) -> dict[str, Any]:
        exp = state.experiment(exp_id)
        state.start(exp)
        return {"experiment_id": exp_id, "status": exp["status"]}

    @app.post("/v1/experiments/{exp_id}/pause")
    async def pause_experiment(exp_id: str) -> dict[str, Any]:
        exp = state.experiment(exp_id)
        state.pause(exp)
        return {"experiment_id": exp_id, "status": exp["status"]}

    @app.post("/v1/experiments/{exp_id}/resume")
    async def resume_experiment(exp_id: str) -> dict[str, Any]:
        exp = state.experiment(exp_id)
        state.resume(exp)
        return {"experiment_id": exp_id, "status": exp["status"]}

    @app.post("/v1/experiments/{exp_id}/cancel")
    async def cancel_experiment(exp_id: str) -> dict[str, Any]:
        exp = state.experiment(exp_id)
        state.cancel(exp)
        return {"experiment_id": exp_id, "status": exp["status"]}

    @app.get("/v1/experiments/{exp_id}")
    async def get_experiment(exp_id: str) -> dict[str, Any]:
        return state.detail(state.experiment(exp_id))

    @app.get("/v1/experiments/{exp_id}/events")
    async def get_experiment_events(exp_id: str, after: int = Query(default=0, ge=0)) -> dict[str, Any]:
        return state.events_after(state.experiment(exp_id), after)

    @app.get("/v1/experiments/{exp_id}/comparison")
    async def get_experiment_comparison(exp_id: str) -> dict[str, Any]:
        exp = state.experiment(exp_id)
        cands_map = state.candidates_of(exp)  # terminal-offloaded experiments hydrate lazily
        comparisons = []
        for cid in exp["candidates"]:
            can = cands_map[cid]
            comparisons.append({
                "candidate_id": can["id"],
                "framework_id": can["framework_id"],
                "status": can["status"],
                "metrics": can["metrics"],
                "evaluation": can["evaluation"],
                "usage": can["usage"],
                "duration_ms": can.get("duration_ms"),
                "telemetry": can["telemetry"],
            })
        return {
            "experiment_id": exp_id,
            "status": exp["status"],
            "objective": exp.get("objective", ""),
            "threshold": exp["threshold"],
            "repetitions": exp["repetitions"],
            "fixture": exp.get("fixture"),
            "usage_totals": state.usage_totals_for(exp),
            "comparisons": comparisons,
        }

    @app.post("/v1/experiments/{exp_id}/rankings")
    async def calculate_rankings(exp_id: str, req: RankingRequest) -> dict[str, Any]:
        exp = state.experiment(exp_id)
        cands_map = state.candidates_of(exp)  # terminal-offloaded experiments hydrate lazily
        data: list[CandidateBenchmarkData] = []
        below_quality: list[str] = []
        unmeasured: list[str] = []  # F-32: cancelled/failed candidates must stay visible
        for cid in exp["candidates"]:
            can = cands_map[cid]
            m = can["metrics"]
            ev = can["evaluation"]
            if not m or not ev:
                unmeasured.append(can["framework_id"])
                continue  # not measured (cancelled / failed before scoring)
            if m["quality"] < req.min_quality:
                below_quality.append(can["framework_id"])
            data.append(
                CandidateBenchmarkData(
                    candidate_id=can["id"],
                    framework_id=can["framework_id"],
                    is_eligible=bool(ev["eligible"]) and m["quality"] >= req.min_quality,
                    quality_score=m["quality"],
                    speed_score=m["speed"],
                    token_efficiency_score=m["token"],
                    reliability_score=m["reliability"],
                )
            )
        result = ranking_engine.rank_candidates(data, req.weights)
        return {**result, "min_quality": req.min_quality, "below_quality": below_quality, "unmeasured": unmeasured}

    # Artifact Export (GP §14.2, ADR-009)
    def _docker_extras(candidate: dict[str, Any]) -> dict[str, str]:
        """F-20: give the 'docker' format its own artifacts instead of duplicating zip."""
        fw = candidate["framework_id"]
        compose = (
            "services:\n"
            f"  {fw}-worker:\n"
            f"    build: .\n"
            f"    image: arena-export-{fw}\n"
            "    environment:\n"
            "      - ARENA_PROVIDER_API_KEY=${ARENA_PROVIDER_API_KEY:-}\n"
            "      - ARENA_PROVIDER_BASE_URL=${ARENA_PROVIDER_BASE_URL:-}\n"
            "      - ARENA_MODEL_ID=${ARENA_MODEL_ID:-}\n"
            "    stdin_open: true\n"
            "    tty: false\n"
        )
        dockerignore = ".venv/\n__pycache__/\n*.py[cod]\n.git/\ndata/\nlogs/\n*.tmp\n"
        return {"docker-compose.yml": compose, ".dockerignore": dockerignore}

    def _export_files(candidate: dict[str, Any], fmt: str) -> dict[str, str]:
        files = exporter.export_project(
            framework_id=candidate["framework_id"],
            pipeline_code=runner.standalone_source(candidate["framework_id"]),
            project_name=f"arena-export-{candidate['framework_id']}",
        )
        selected = {name: files[name] for name in EXPORT_FORMATS[fmt] if name in files}
        if fmt == "docker":
            selected.update(_docker_extras(candidate))
        return selected

    def _build_zip(files: dict[str, str]) -> bytes:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for name in sorted(files):
                info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info, files[name])
        return buffer.getvalue()

    @app.post("/v1/candidates/{candidate_id}/exports")
    async def export_candidate(
        candidate_id: str, format: Literal["zip", "docker", "poetry"] = "zip"
    ) -> dict[str, Any]:
        candidate = state.candidate(candidate_id)
        files = _export_files(candidate, format)
        blob = _build_zip(files)
        export_id = generate_id("exp_pkg")
        record = {
            "id": export_id,
            "candidate_id": candidate_id,
            "experiment_id": candidate["experiment_id"],
            "framework_id": candidate["framework_id"],
            "format": format,
            "filename": f"arena-export-{candidate['framework_id']}{'' if format == 'zip' else '-' + format}.zip",
            "files": list(files.keys()),
            "size_bytes": len(blob),
            "sha256": hashlib.sha256(blob).hexdigest(),
            "secrets_found": 0,
            "status": "ready_for_download",
            "created_at": now_iso(),
        }
        state.exports[export_id] = record
        state.save()
        return record

    @app.get("/v1/exports")
    async def list_exports() -> list[dict[str, Any]]:
        return sorted(state.exports.values(), key=lambda e: e["created_at"], reverse=True)

    @app.get("/v1/exports/{export_id}/download")
    async def download_export(export_id: str) -> Response:
        record = state.exports.get(export_id)
        if not record:
            raise ResourceNotFoundError("Export", export_id)
        candidate = state.candidate(record["candidate_id"])
        blob = _build_zip(_export_files(candidate, record["format"]))
        digest = hashlib.sha256(blob).hexdigest()
        if digest != record["sha256"]:
            raise ArenaError(code="EXPORT_INTEGRITY_FAILED", message="Paket özeti kayıtlı SHA-256 ile uyuşmuyor.")
        return Response(
            content=blob,
            media_type="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="{record["filename"]}"',
                "X-Content-SHA256": digest,
            },
        )

    # F-16: declare the real error contract on every route — previously 400/403/404/409
    # responses existed in code but were absent from /openapi.json, so strict clients
    # silently mismatched.
    common_responses = {
        code: {"description": description}
        for code, description in {
            400: "ArenaError zarfı (code/message/details/correlation_id)",
            403: "Politika reddi (ör. GATEWAY_MODEL_OVERRIDE_DENIED)",
            404: "Kaynak bulunamadı (RESOURCE_NOT_FOUND / NOT_FOUND)",
            409: "Durum çatışması (ILLEGAL_STATE_TRANSITION / SPEC_NOT_APPROVED / CANCEL_PENDING)",
            413: "Gövde 256 KB sınırını aşıyor (PAYLOAD_TOO_LARGE)",
            422: "Doğrulama hatası (VALIDATION_ERROR zarfı)",
            500: "Beklenmeyen hata (INTERNAL_ERROR zarfı)",
        }.items()
    }
    for route in app.routes:
        if isinstance(route, APIRoute):
            merged = dict(common_responses)
            merged.update(route.responses or {})
            route.responses = merged

    return app
