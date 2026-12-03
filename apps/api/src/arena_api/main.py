"""FastAPI application factory, full REST API endpoints, and middlewares (GP §14.2)."""

import asyncio
import hashlib
import hmac
import io
import math
import os
import zipfile
from pathlib import Path
from typing import Any, Literal
from urllib.parse import unquote

import yaml
from fastapi import FastAPI, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, Field, StrictFloat, StrictInt, field_validator
from starlette.exceptions import HTTPException as StarletteHTTPException

from arena_api import runner
from arena_api import pipeline_agent
from arena_api import expert_agent
from arena_api.experiments import (
    DEFAULT_THRESHOLD,
    MAX_REPETITIONS,
    ArenaState,
    _mask_paths,
    now_iso,
)
from arena_api.task_design import router as task_design_router
from arena_api.design_assist import router as design_assist_router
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
# D8: build aşamasında TEK adayın (üretim + inceleme + düzeltme turu) toplam
# ajan bütçesi. Sağlayıcı yavaşsa da zincir sonsuz sürmez; kalan aşamalar
# dürüst "budget" gerekçesiyle atlanır.
_CANDIDATE_STAGE_BUDGET_SECONDS = 300.0

# [10-02] Opt-in Bearer token: unset/boş = kapalı (geriye-dönük uyumlu);
# set edildiğinde tüm iş uçları Authorization: Bearer ister. Değer create_app
# anında okunur (testler monkeypatch edebilsin diye).
# Token olsa bile token'sız erişilebilen telemetri/hazırlık uçları:
_OPEN_PATHS = frozenset({"/healthz", "/readyz", "/openapi.json", "/docs", "/redoc"})

# [10-02] CORS varsayılanı yerel kökenler; `*` davranışı yalnız açıkça istenirse
# ARENA_CORS_ORIGINS ile geri gelir.
_DEFAULT_CORS_ORIGINS = (
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
)


def _cors_origins() -> list[str]:
    raw = os.environ.get("ARENA_CORS_ORIGINS", "").strip()
    if not raw:
        return list(_DEFAULT_CORS_ORIGINS)
    origins = [origin.strip() for origin in raw.split(",") if origin.strip()]
    return origins or list(_DEFAULT_CORS_ORIGINS)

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


def _fixture_state_safe() -> dict[str, Any]:
    """REV-3 D6: fixture durumu asla hazırlik ucunu 500'e düşürmesin.

    Fixture manifest'i okunamıyorsa (dosya yok/bozuk JSON) şema uyumlu bir
    "degraded" kaydı döner: integrity_verified=False → /readyz 503 döner,
    /v1/system/status ise bayrağı ve maskelenmiş hata metnini raporlar.
    """
    try:
        return runner.fixture_state()
    except Exception as exc:  # fixture yok/bozuk: ölçülebilir durum, çökme değil
        return {
            "benchmark_id": None,
            "integrity_verified": False,
            "labeled_conflicts": None,
            "public_input": None,
            "error": f"fixture durumu okunamadı: {type(exc).__name__}: {_mask_paths(str(exc))}",
        }


def _smoke_note(delta: dict[str, Any]) -> str:
    """Smoke testinin kullanım kaynağına göre dürüst not metni.

    Mock çağrılar da ledger'a yazılır; bu yüzden not "istek oldu mu" değil
    "hangi tür model çağrısı yapıldı" sorusunu yanıtlamalı — aksi halde
    anahtarsız sistemde "gerçek LLM çağrısı yaptı" yalanı üretilir.
    """
    if delta["requests_count"] <= 0:
        return "Bu doğrulama model çağrısı yapmadı."
    source = delta.get("usage_source", "unknown")
    if source == "mock":
        return "Bu doğrulama mock model ile koştu — gerçek LLM çağrısı yapılmadı."
    if source in ("provider_reported", "derived", "estimated"):
        return "Bu doğrulama gerçek LLM çağrıları yaptı (smoke testi) — maliyet yukarıda."
    if source == "mixed":
        return "Bu doğrulama model çağrıları yaptı; kaynaklar karışık (gerçek ve/veya mock) — ayrıntı yukarıda."
    return f"Bu doğrulama model çağrıları yaptı (kaynak: {source})."


def resolve_scenario_or_raise(raw: Any) -> str:
    """Stok senaryo id'sini doğrular; bilinmeyen id ArenaError ile reddedilir.

    Yeni senaryo = yeni public+held-out ÇİFTİ (SCENARIOS kataloğu); bilinmeyen
    id oluşturma anında patlar — sessizce varsayılana düşmez (dürüst fail-fast).
    """
    scenario = str(raw or runner.DEFAULT_SCENARIO).strip()
    if scenario not in runner.SCENARIOS:
        raise ArenaError(
            code="TASK_DATA_INVALID",
            message=f"Bilinmeyen senaryo: {scenario!r} — bilinenler: {sorted(runner.SCENARIOS)}",
            details={"field": "scenario", "known": sorted(runner.SCENARIOS)},
        )
    return scenario


def create_app() -> FastAPI:
    """Create and configure the main FastAPI control plane application."""
    configure_logging()
    app = FastAPI(
        title="Agentic Arena API",
        version="0.1.0",
        description="REST Control Plane for Agentic Framework Arena",
    )
    app.include_router(task_design_router)
    app.include_router(design_assist_router)

    app.add_middleware(
        CORSMiddleware,
        # [10-02] CORS artık yerel kökenlere kısıtlı: `*` herhangi bir web sitesinin
        # kullanıcının makinesindeki API'ye drive-by istek atmasını mümkün kılıyordu
        # (okuma uçları auth'suz 200 döndüğü için spec/usage sızma vektörü).
        # Açık genişletme gerekirse ARENA_CORS_ORIGINS ile virgüllü liste verilir.
        allow_origins=_cors_origins(),
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Correlation-ID", "X-Content-SHA256", "Content-Disposition"],
    )

    @app.middleware("http")
    async def bearer_auth_middleware(request: Request, call_next: Any) -> Response:
        """[10-02] Opt-in Bearer token katmanı (ARENA_API_TOKEN).

        Varsayılan KAPALI — unset/boşken davranış hiç değişmez (tek-kullanıcılı
        yerel kullanım). Değer set edildiğinde sağlık/teşhis uçları dışındaki TÜM
        istekler `Authorization: Bearer <token>` ister; karşılaştırma
        sabit-zamanlıdır (hmac.compare_digest) → zamanlama sızıntısı yok.
        """
        api_token = os.environ.get("ARENA_API_TOKEN", "").strip()
        if api_token and request.method != "OPTIONS" and request.url.path not in _OPEN_PATHS:
            provided = request.headers.get("authorization", "")
            if not hmac.compare_digest(provided, f"Bearer {api_token}"):
                return JSONResponse(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    content={
                        "code": "AUTH_REQUIRED",
                        "message": "Bu uç için Authorization: Bearer <ARENA_API_TOKEN> gerekli.",
                        "detail": "Bu uç için Authorization: Bearer <ARENA_API_TOKEN> gerekli.",
                        "correlation_id": getattr(request.state, "correlation_id", "unknown"),
                        "retryable": False,
                    },
                )
        return await call_next(request)

    @app.middleware("http")
    async def payload_guard_middleware(request: Request, call_next: Any) -> Response:
        """F-15 + gece döngüsü [10-01]: gövde sınırı.

        Content-Length bildirimli istekler hızlı yoldan geçer; bildirimsiz/chunked
        gövdelerde gerçek boyut AKARKEN sayılır ve sınır aşılırsa 413 döner
        (uvicorn'un varsayılan gövde limiti yok — auth'suz bellek-DoS kapısıydı).
        Okunan gövde request._body önbelleğine yazılır; downstream yeniden okur.
        """
        declared = request.headers.get("content-length", "")

        def _too_large() -> JSONResponse:
            corr_id = getattr(request.state, "correlation_id", "unknown")
            return JSONResponse(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                content={
                    "code": "PAYLOAD_TOO_LARGE",
                    "message": f"İstek gövdesi {MAX_BODY_BYTES // 1024} KB sınırını aşıyor.",
                    "detail": f"İstek gövdesi {MAX_BODY_BYTES // 1024} KB sınırını aşıyor.",
                    "correlation_id": corr_id,
                    "retryable": False,
                },
            )

        if declared.isdigit() and int(declared) > MAX_BODY_BYTES:
            return _too_large()
        if not declared or "chunked" in request.headers.get("transfer-encoding", "").lower():
            buffered: list[bytes] = []
            total = 0
            async for chunk in request.stream():
                total += len(chunk)
                if total > MAX_BODY_BYTES:
                    return _too_large()
                buffered.append(chunk)
            request._body = b"".join(buffered)  # noqa: SLF001 — Starlette gövde önbelleği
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
        if code == "SPEC_HASH_MISMATCH":
            # REV-3 D6: hash'ler tam değeriyle değil ilk 8 karakterle özetlenir.
            provided = str(details.get("provided") or "")
            expected = str(details.get("expected") or "")
            return (
                f"Gönderilen özet ({provided[:8]}…) kayıtlı şartname özetiyle ({expected[:8]}…) uyuşmuyor;"
                " şartname siz başladıktan sonra değişmiş olabilir."
            )
        return None

    # F-43: never echo attacker-controlled identifiers verbatim into responses.
    def _cap(value: Any) -> Any:
        if isinstance(value, float):
            # [2-01] Zarf üretimi JSON-safe kalsın: NaN/Infinity ham değeri
            # JSONResponse(allow_nan=False)'ta 500 patlatır; okunabilir etikete indirger.
            if not math.isfinite(value):
                return "NaN" if value != value else ("Infinity" if value > 0 else "-Infinity")
            return value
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
        elif exc.code == "CRITERIA_STALE":  # D7: onay kriterleri artık güncel değil → çelişki
            status_code = status.HTTP_409_CONFLICT
        return _error_envelope(request, exc, status_code)

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        """Uniform Turkish envelope for 422s (field limits, bad weights, ...)."""
        corr_id = getattr(request.state, "correlation_id", "unknown")
        errors = exc.errors()
        first = errors[0] if errors else {}
        loc = ".".join(str(p) for p in first.get("loc", []) if p != "body")
        msg = first.get("msg", "geçersiz istek")
        message = f"Doğrulama hatası{f' ({loc})' if loc else ''}: {msg}"

        # REV-3 D6: ilk 3 pydantic hatası tek bakışta okunabilir "loc: msg" listesi olarak
        # birleştirilir (ham pydantic ctx/ValueError nesneleri zarfa girmez).
        summary: list[str] = []
        for err in errors[:3]:
            err_loc = ".".join(str(p) for p in err.get("loc", []) if p != "body")
            summary.append(f"{err_loc or '(gövde)'}: {err.get('msg', 'geçersiz istek')}")

        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={
                "code": "VALIDATION_ERROR",
                "message": message,
                "detail": message,
                "details": {"errors": _cap(summary)},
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
        # REV-3 D6: fixture okunamasa bile uç hazırlik raporu üretir (500 değil).
        fixture = _fixture_state_safe()
        persist_ok = bool(state.persist_healthy)
        fixture_ok = bool(fixture.get("integrity_verified"))
        healthy = persist_ok and fixture_ok
        # C2 kapanışı: DB arşivi dürüst durumu (kapalıysa nedeni açıkça yazar;
        # arşiv hazırlik kararına ETKİ ETMEZ — doğruluk kaynağı dosya state'tir).
        try:
            from arena_api.db.archive import archive_status

            db_archive = archive_status()
        except Exception:  # noqa: BLE001 — teşhis alanı asla hazırliği bozmasın
            db_archive = {"enabled": False, "note": "arşiv durumu okunamadı"}
        return JSONResponse(
            status_code=status.HTTP_200_OK if healthy else status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "status": "ready" if healthy else "degraded",
                "persist_healthy": persist_ok,
                "fixture_verified": fixture_ok,
                "last_persist_error": state.last_persist_error,
                "db_archive": db_archive,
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

    class ApproveSpecRequest(BaseModel):
        # Onay = KABUL KRİTERLERİ onayı: istemci, kullanıcıya gösterilen kriter
        # kümesini onay isteğiyle geri gönderir; şartnamedeki kümeyle birebir
        # eşleşmezse onay reddedilir (görselden bağımsız, kanıtlanabilir bağ).
        criteria: dict[str, Any] | None = None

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
        # REV-3 D6: fixture okunamazsa 500 yerine degraded bayrağı raporlanır.
        fixture = _fixture_state_safe()
        with state.lock:
            usage_totals = state.global_usage_totals()
        return {
            "api": "healthy",
            "frameworks": len(runner.DEFAULT_FRAMEWORKS),
            "fixture": fixture,
            "design_model_configured": bool(os.getenv("ARENA_DESIGN_MODEL") and os.getenv("ARENA_DESIGN_API_KEY")),
            "experiments": len(state.experiments),
            # Dürüst etiket (denetim bulgusu): "native-worker" iması taşıyordu;
            # koşular referans işçi simülasyonuyla yürütülür (manifest'lerle tutarlı).
            "executor": "reference-worker-simulation",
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
        # REV-3 D6: şartname kritik eşik — debounced persist penceresini kapat.
        state.flush_now()
        return spec

    @app.get("/v1/specs/{spec_id}")
    async def get_spec(spec_id: str) -> dict[str, Any]:
        spec = state.specs.get(spec_id)
        if not spec:
            raise ResourceNotFoundError("TaskSpec", spec_id)
        return spec

    # ---- Kabul kriteri onayı (D7) -------------------------------------------------
    # Onayın ANLAMI "bu kabul kriterleriyle çalış": şartnamedeki kriter taşıyıcı
    # alanlar tek kanonik kümede toplanır; onay anında özeti saklanır, deney
    # açılışında kümenin hâlâ aynı olduğu kanıtlanır. Kriter onaydan sonra
    # değişirse deney açılmaz — yeniden onay zorunludur.
    _CRITERIA_KEYS = (
        "acceptanceRule",
        "successCriteria",
        "benchmarkPlan",
        "repetitions",
        "threshold",
        "expectedConflicts",
        "uploads",
    )

    def _criteria_subset(task_data: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(task_data, dict):
            return {}
        return {key: task_data[key] for key in _CRITERIA_KEYS if key in task_data and task_data[key] is not None}

    @app.post("/v1/specs/{spec_id}/approve")
    async def approve_spec(spec_id: str, expected_hash: str, body: ApproveSpecRequest | None = None) -> dict[str, Any]:
        spec = state.specs.get(spec_id)
        if not spec:
            raise ResourceNotFoundError("TaskSpec", spec_id)
        if spec["spec_hash"] != expected_hash:
            raise ArenaError(
                code="SPEC_HASH_MISMATCH",
                message=f"Provided hash '{expected_hash}' does not match spec hash '{spec['spec_hash']}'",
                # REV-3 D6: Türkçe zarf bu yapılandırılmış alanlardan özet üretir.
                details={"provided": expected_hash, "expected": spec["spec_hash"]},
                retryable=False,
            )
        subset = _criteria_subset(spec["task_data"])
        if body is not None and body.criteria is not None:
            provided = _criteria_subset(body.criteria if isinstance(body.criteria, dict) else {})
            provided_hash = canonical_json_hash(provided)
            subset_hash = canonical_json_hash(subset)
            if provided_hash != subset_hash:
                raise ArenaError(
                    code="CRITERIA_MISMATCH",
                    message=(
                        "Onaylanan kabul kriterleri şartnamedeki kriterlerle eşleşmiyor; "
                        "kriter adımına dönüp güncel kriterleri onaylayın."
                    ),
                    details={"approved_criteria_hash": provided_hash, "spec_criteria_hash": subset_hash},
                    retryable=False,
                )
        spec["status"] = "approved"
        spec["approved_at"] = now_iso()
        # Kriter kanıtı: onay anındaki kriter kümesinin kanonik özeti. Eski
        # onaylanmış kayıtlarda alan yoksa da burada doldurulur (idempotent onay).
        spec["criteria_hash"] = canonical_json_hash(subset)
        # REV-3 D6: onay kritik eşik — debounced persist penceresini kapat.
        state.flush_now()
        return spec

    # ---------------------------------------------------------- Uploads (F-feature)
    # Görev testleri için veri yükleme: metadata state'te, içerik diskte
    # data/uploads/<id>/ altında. Gövde ham dosya baytlarıdır; dosya adı
    # X-Filename başlığından gelir (python-multipart bağımlılığı gerekmez).
    _UPLOAD_SUFFIXES = frozenset({".txt", ".md", ".json", ".csv"})
    _UPLOAD_FORBIDDEN_NAMES = frozenset({"", ".", "..", "con", "nul", "prn"})

    @app.post("/v1/uploads", status_code=status.HTTP_201_CREATED)
    async def create_upload(request: Request) -> dict[str, Any]:
        # Dosya adı percent-encoded gelir (HTTP başlıkları ASCII'dir; Türkçe adlar
        # bozulmasın) → burada açılır. Bu yüzden X-Filename bilinçli bir sözleşmedir.
        filename_raw = unquote((request.headers.get("x-filename") or "").strip().strip('"'))
        name = filename_raw.replace("\\", "/").rsplit("/", 1)[-1].strip()
        stem, suffix = os.path.splitext(name)
        if not name or name.lower() in _UPLOAD_FORBIDDEN_NAMES or ".." in name:
            raise ArenaError(
                code="UPLOAD_FILENAME_INVALID",
                message="Geçerli bir dosya adı gerekli (X-Filename başlığı).",
                details={"received": filename_raw[:120]},
            )
        if suffix.lower() not in _UPLOAD_SUFFIXES:
            raise ArenaError(
                code="UPLOAD_TYPE_UNSUPPORTED",
                message="Yalnız .txt, .md, .json ve .csv dosyaları kabul edilir.",
                details={"received": suffix or "(uzantı yok)", "allowed": sorted(_UPLOAD_SUFFIXES)},
            )
        body = await request.body()
        if not body:
            raise ArenaError(
                code="UPLOAD_EMPTY",
                message="Yüklenen dosya boş.",
                details={"field": "body"},
            )
        try:
            text = body.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ArenaError(
                code="UPLOAD_NOT_TEXT",
                message="Dosya UTF-8 metin olmalı (ikili dosyalar kabul edilmez).",
                details={"detail": str(exc)},
            ) from exc
        upload_id = generate_id("upl")
        stored_rel = Path("uploads") / upload_id / f"{stem}{suffix.lower()}"
        target = state.upload_root() / stored_rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
        record = {
            "id": upload_id,
            "filename": f"{stem}{suffix.lower()}",
            "size": len(body),
            "sha256": hashlib.sha256(body).hexdigest(),
            "stored_path": str(stored_rel),
            "created_at": now_iso(),
        }
        state.uploads[upload_id] = record
        state.flush_now()
        return record

    @app.get("/v1/uploads")
    async def list_uploads() -> list[dict[str, Any]]:
        return sorted(state.uploads.values(), key=lambda u: u["created_at"], reverse=True)

    @app.delete("/v1/uploads/{upload_id}")
    async def delete_upload(upload_id: str) -> dict[str, Any]:
        record = state.uploads.pop(upload_id, None)
        if record is None:
            raise ResourceNotFoundError("Upload", upload_id)
        target = state.upload_root() / record["stored_path"]
        try:
            target.unlink(missing_ok=True)
            target.parent.rmdir()
        except OSError:
            pass  # kilitlemiş dosya: kayıt yine de state'ten düşer
        state.flush_now()
        return {"id": upload_id, "deleted": True}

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
        # K3/[3-01]: smoke_test artık EVENT LOOP DIŞINDA koşar — in-process
        # işçi koşusu handler'ı kilitlediğinde yük penceresinde GET'ler 30+ sn
        # asılı kalıyordu. GIL masrafı azalır, yanıt verme geri gelir.
        gateway = get_gateway()
        before = gateway.ledger.snapshot_totals()
        smoke = await asyncio.to_thread(runner.smoke_test, framework_id)
        # K3/[5-05]: smoke'ın GERÇEK LLM maliyeti artık yanıtta — token'lar
        # dashboard'a yansımasa da çağıran herkes bunu görür ve denetleyebilir.
        # Delta penceresi: global toplam önceki koşularla karışık kaynaklı
        # olabileceğinden smoke'ın KENDİ kaynağı dürüst sınıflandırılır
        # (denetim bulgusu: mock modda "gerçek LLM çağrısı yaptı" yalanı).
        delta = gateway.ledger.delta_totals(before["requests_count"])
        llm_usage = {
            "requests": delta["requests_count"],
            "total_tokens": delta["total_tokens"],
            "cached_prompt_tokens": delta["cached_prompt_tokens"],
            "usage_source": delta["usage_source"],
            "note": _smoke_note(delta),
        }
        verified = not errors and smoke["passed"]
        return {
            "framework_id": framework_id,
            "verification_status": "verified" if verified else "failed",
            "manifest_valid": not errors,
            "manifest_errors": errors,
            "smoke_test": smoke,
            "llm_usage": llm_usage,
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
        # Gece döngüsü [2-01/2-02]: NaN/Infinity değerler JSON'a yazılamaz — ya
        # zarf üretiminde 500 patlamasına ya da state dosyasına ham "NaN"
        # literali sızmasına yol açar. Derin tarama: TÜM alanlardaki sayılar
        # sonlu (finite) olmak zorunda; serbest formlu iç içe yapılarda bile.
        def _reject_non_finite(node: Any, path: str) -> None:
            if isinstance(node, float) and not math.isfinite(node):
                label = "NaN" if node != node else ("Infinity" if node > 0 else "-Infinity")
                raise ArenaError(
                    code="TASK_DATA_INVALID",
                    message=f"{path} sonlu bir sayı olmalı (NaN/Infinity kabul edilmez).",
                    details={"field": path, "received": label},
                )
            if isinstance(node, dict):
                for key, value in node.items():
                    _reject_non_finite(value, f"{path}.{key}" if path else str(key))
            elif isinstance(node, list):
                for index, value in enumerate(node):
                    _reject_non_finite(value, f"{path}[{index}]")

        _reject_non_finite(task_data, "task_data")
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
        if "uploads" in task_data and task_data["uploads"] is not None:
            ids = task_data["uploads"]
            if not isinstance(ids, list) or not all(isinstance(i, str) and i for i in ids):
                raise ArenaError(
                    code="TASK_DATA_INVALID",
                    message="uploads bir metin (yükleme id) listesi olmalı.",
                    details={"field": "uploads"},
                )
            if len(ids) > 20:
                raise ArenaError(
                    code="TASK_DATA_INVALID",
                    message="uploads en fazla 20 belge içerebilir.",
                    details={"field": "uploads", "max": 20, "received": len(ids)},
                )
            unknown = [i for i in ids if i not in state.uploads]
            if unknown:
                raise ArenaError(
                    code="UPLOAD_NOT_FOUND",
                    message="task_data bilinmeyen yükleme id(ler)i içeriyor.",
                    details={"field": "uploads", "unknown": unknown},
                )
            seen = len({u for u in ids})
            if seen != len(ids):
                raise ArenaError(
                    code="TASK_DATA_INVALID",
                    message="uploads listesinde tekrarlanan yükleme id var.",
                    details={"field": "uploads"},
                )
        if "expectedConflicts" in task_data and task_data["expectedConflicts"] is not None:
            raw = task_data["expectedConflicts"]
            if isinstance(raw, bool) or not isinstance(raw, int) or not (0 <= raw <= 100000):
                raise ArenaError(
                    code="TASK_DATA_INVALID",
                    message="expectedConflicts 0-100000 aralığında bir tamsayı olmalı.",
                    details={"field": "expectedConflicts", "received": raw},
                )
        if "concurrency" in task_data and task_data["concurrency"] is not None:
            raw = task_data["concurrency"]
            if isinstance(raw, bool) or not isinstance(raw, int) or not (1 <= raw <= 10):
                raise ArenaError(
                    code="TASK_DATA_INVALID",
                    message="concurrency 1-10 aralığında bir tamsayı olmalı.",
                    details={"field": "concurrency", "received": raw},
                )
        if "acceptanceRule" in task_data and task_data["acceptanceRule"] is not None:
            # REV-3 D4: kabul kuralı şartname anında doğrulanır; D5 ile AYNI
            # normalize_acceptance_rule kullanılır (tek doğruluk kaynağı).
            try:
                runner.normalize_acceptance_rule(task_data["acceptanceRule"])
            except ValueError as exc:
                raise ArenaError(
                    code="TASK_DATA_INVALID",
                    message=str(exc),
                    details={"field": "acceptanceRule"},
                ) from exc

    @app.post("/v1/experiments", status_code=status.HTTP_201_CREATED)
    async def create_experiment(req: CreateExperimentRequest) -> dict[str, Any]:
        spec = state.specs.get(req.spec_id)
        if not spec:
            raise ResourceNotFoundError("TaskSpec", req.spec_id)
        if spec["status"] != "approved":
            raise SpecNotApprovedError(req.spec_id)

        # D7: onay KABUL KRİTERLERİ onayıdır. Onay anındaki kriter kümesi
        # saklanmıştır; şartnamedeki kriterler o andan sonra değiştiyse deney
        # açılmaz — kullanıcı kriterleri yeniden onaylamak zorundadır.
        task = spec["task_data"]
        approved_criteria_hash = spec.get("criteria_hash")
        if approved_criteria_hash:
            current_criteria_hash = canonical_json_hash(_criteria_subset(task))
            if current_criteria_hash != approved_criteria_hash:
                raise ArenaError(
                    code="CRITERIA_STALE",
                    message=(
                        "Kabul kriterleri onaydan sonra değişti; kriter adımından "
                        "güncel kriterleri yeniden onaylayın."
                    ),
                    details={
                        "approved_criteria_hash": approved_criteria_hash,
                        "current_criteria_hash": current_criteria_hash,
                    },
                    retryable=False,
                )

        # F-06: enforce the single-model lock. The UI's default sentinel is accepted
        # and normalized to the locked model; any explicit override is a 403.
        requested_model = (req.model_snapshot or "").strip()
        if requested_model in MODEL_SENTINELS:
            requested_model = locked_model_id
        policy_engine.enforce_model_lock(requested_model)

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
        # REV-3 D5: kabul kuralı task_data'dan okunur, D4'ün kullandığı aynı
        # normalize_acceptance_rule ile normalize edilir ve experiment kaydına
        # konur (scorer _run_candidate'ta bu kaydı tüketir).
        try:
            acceptance_rule = runner.normalize_acceptance_rule(task.get("acceptanceRule"))
        except ValueError as exc:
            raise ArenaError(
                code="TASK_DATA_INVALID",
                message=str(exc),
                details={"field": "acceptanceRule"},
            ) from exc
        # Stok senaryo seçimi (yeni senaryo = yeni public+held-out çifti):
        # bilinmeyen id oluşturma anında reddedilir — sessiz varsayılana düşme yok.
        scenario = resolve_scenario_or_raise(task.get("scenario"))
        exp_id = generate_id("exp")
        # Yüklemeler deney anlık görüntüsüne KOPYALANIR: sonradan silinen bir
        # yükleme geçmiş koşumların kanıt bütünlüğünü bozamaz.
        uploads_snapshot: list[dict[str, Any]] = []
        for uid in task.get("uploads") or []:
            record = state.uploads.get(uid)
            if record is None:
                raise ArenaError(
                    code="UPLOAD_NOT_FOUND",
                    message="Yükleme kaydı spec ile deney oluşturma arasında silinmiş.",
                    details={"field": "uploads", "upload_id": uid},
                )
            uploads_snapshot.append({
                "id": record["id"],
                "filename": record["filename"],
                "sha256": record["sha256"],
                "size": record["size"],
            })
        raw_concurrency = task.get("concurrency")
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
            "acceptance_rule": acceptance_rule,
            # F-feature: görev testleri için yüklenen veri + beyanlı etiket +
            # yuvarlanan zamanlayıcı genişliği (varsayılan 5 eşzamanlı aday).
            "uploads": uploads_snapshot,
            "expected_conflicts": task.get("expectedConflicts"),
            "scenario": scenario,
            "concurrency": max(1, min(10, int(raw_concurrency))) if raw_concurrency else 5,
            "created_at": now_iso(),
            "started_at": None,
            "finished_at": None,
            "error": None,
            "events": [],
            "event_seq": 0,
        }
        state.experiments[exp_id] = experiment
        # REV-3 D6: deney kaydı kritik eşik — debounced persist penceresini kapat.
        state.flush_now()
        return state.detail(experiment)

    @app.get("/v1/experiments")
    async def list_experiments() -> list[dict[str, Any]]:
        items = [state.summary(e) for e in state.experiments.values()]
        return sorted(items, key=lambda e: e["created_at"], reverse=True)

    @app.post("/v1/experiments/{exp_id}/build", status_code=status.HTTP_202_ACCEPTED)
    async def build_experiment(exp_id: str) -> dict[str, Any]:
        exp = state.experiment(exp_id)
        # REV-3 D6: doğrudan indeks yerine .get + temiz 404 (KeyError 500 olmasın).
        spec = state.specs.get(exp["spec_id"])
        if spec is None:
            raise ResourceNotFoundError("TaskSpec", exp["spec_id"])
        spec_data = spec["task_data"]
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

        # D7/D8: üretim VE uzman incelemesi onaylı şartnamenin TAM gereksinim
        # kümesiyle beslenir — yalnız amaç metni değil: kapsam yanıtları, görev
        # akışı, kabul kriteri planı ve beyanlı etiket. Böylece üretilen kod
        # "isteklere göre" üretilir ve "isteklere göre" denetlenir.
        requirements = {
            "objective": exp.get("objective", ""),
            "scope": spec_data.get("scope") or [],
            "scopeInstruction": spec_data.get("scopeInstruction") or "",
            "taskFlow": spec_data.get("taskFlow"),
            "benchmarkPlan": spec_data.get("benchmarkPlan"),
            "successCriteria": spec_data.get("successCriteria"),
            "acceptanceRule": exp.get("acceptance_rule"),
            "threshold": exp.get("threshold"),
            "expectedConflicts": exp.get("expected_conflicts"),
            "scenario": exp.get("scenario"),
            "uploads": [u.get("filename") for u in exp.get("uploads") or []],
        }

        async def _refine_candidates() -> dict[str, Any]:
            """Her aday İKİ ajan geçişinden geçer: üretim + uzman incelemesi.

            1. Üretim: framework'ün beceri paketini taşıyan ajan, referans
               iskeleti görev gereksinimlerine göre gerçek, framework'e özgü
               işçi koduna dönüştürür (derleme + giriş noktası + watchdog +
               I/O sözleşmesi doğrulaması; geçmezse iskelet dürüstçe kalır).
            2. Uzman incelemesi: alan-uzmanı ajan üretilen kodu onaylı
               gereksinimlere karşı denetler (verdict + bulgular + karşılama
               tablosu). BLOCKER bulgusu varsa TEK düzeltme turu: ajan
               bulguları gidererek yeniden üretir, sonuç yeniden inceletilir.
            Her sonuç aday kaydına ve olay akışına yazılır — sessiz taklit yok.
            Ajan çağrıları 5 eşzamanlıyla sınırlıdır; aday başına toplam aşama
            bütçesi (_CANDIDATE_STAGE_BUDGET_SECONDS) patholojik sağlayıcıları
            kırpılır.
            """
            sem = asyncio.Semaphore(5)
            objective = exp.get("objective", "")
            loop = asyncio.get_running_loop()
            tallies = {"refined": 0, "fallback": 0}
            review_tallies = {"reviewed": 0, "approved": 0, "needs_revision": 0, "repaired": 0, "unavailable": 0}

            async def _one(cid: str) -> None:
                cand = state.candidates.get(cid)
                if cand is None:
                    return
                fw = cand["framework_id"]
                try:
                    entrypoint = runner.entrypoint_name(cand["code"])
                except ValueError as exc:
                    with state.lock:
                        cand["refine_note"] = f"reference skeleton unusable: {exc}"
                    state.add_event(exp, fw, "build.refine_fallback", {"reason": str(exc)})
                    tallies["fallback"] += 1
                    return
                stage_started = loop.time()

                def _stage_over_budget() -> bool:
                    return loop.time() - stage_started > _CANDIDATE_STAGE_BUDGET_SECONDS

                async with sem:
                    code, why = await pipeline_agent.refine_candidate(
                        fw, entrypoint, objective, cand["code"], task_context=requirements
                    )
                    review: dict[str, Any] | None = None
                    review_reason = ""
                    repair_rounds = 0
                    # Uzman incelemesi: üretilmiş olsun ya da iskelet kalsın,
                    # kodun gereksinimlere uygunluğu bağımsız ajanla denetlenir.
                    if not _stage_over_budget():
                        review, review_reason, code, repair_rounds = await expert_agent.review_and_repair(
                            fw, requirements, code, cand["code"],
                            lambda feedback: pipeline_agent.refine_candidate(
                                fw, entrypoint, objective, cand["code"],
                                task_context=requirements, feedback=feedback,
                            ),
                            _stage_over_budget,
                        )

                with state.lock:
                    if code is not None:
                        cand["code"] = code
                        cand["code_source"] = "agent-refined"
                        cand.pop("refine_note", None)
                    else:
                        cand["code_source"] = "reference-skeleton"
                        cand["refine_note"] = why
                    if review is not None:
                        review["repair_rounds"] = repair_rounds
                        cand["expert_review"] = review
                if code is not None:
                    tallies["refined"] += 1
                    state.add_event(exp, fw, "build.agent_refined", {})
                else:
                    tallies["fallback"] += 1
                    state.add_event(exp, fw, "build.refine_fallback", {"reason": why})
                if review is not None:
                    review_tallies["reviewed"] += 1
                    review_tallies[review.get("verdict", "needs_revision")] = review_tallies.get(
                        review.get("verdict", "needs_revision"), 0
                    ) + 1
                    if repair_rounds:
                        review_tallies["repaired"] += 1
                    state.add_event(
                        exp, fw, "build.expert_review",
                        {"verdict": review.get("verdict"), "findings": len(review.get("findings", [])),
                         "repair_rounds": repair_rounds},
                    )
                else:
                    review_tallies["unavailable"] += 1
                    state.add_event(exp, fw, "build.expert_review", {"mode": "unavailable", "reason": review_reason})

            await asyncio.gather(*(_one(cid) for cid in ids))
            state.flush_now()
            return {**tallies, **{f"expert_{key}": value for key, value in review_tallies.items()}}

        if exp.get("refining"):
            raise ArenaError(
                code="EXPERIMENT_BUSY",
                message="Bu deney için ajan zenginleştirmesi zaten sürüyor.",
                details={"experiment_id": exp_id},
                retryable=True,
            )
        if pipeline_agent.refinement_enabled():
            with state.lock:
                exp["refining"] = True
            try:
                tallies = await _refine_candidates()
                summary = {**tallies, "mode": "agent"}
            finally:
                with state.lock:
                    exp["refining"] = False
        else:
            summary = {
                "refined": 0,
                "fallback": 0,
                "mode": "reference-only",
                "reason": "ARENA_DESIGN sağlayıcısı yapılandırılmadı veya ARENA_AGENT_BUILD=0",
                "expert_reviewed": 0,
                "expert_unavailable": len(ids),
                "expert_mode": "unavailable",
                "expert_reason": "ARENA_DESIGN sağlayıcısı yapılandırılmadı veya ARENA_AGENT_BUILD=0",
            }
        return {
            "experiment_id": exp_id,
            "status": "built",
            "candidates_count": len(ids),
            "agent_refinement": summary,
        }

    @app.post("/v1/experiments/{exp_id}/run", status_code=status.HTTP_202_ACCEPTED)
    async def run_experiment(exp_id: str) -> dict[str, Any]:
        exp = state.experiment(exp_id)
        if exp.get("refining"):
            raise ArenaError(
                code="EXPERIMENT_BUSY",
                message="Ajan zenginleştirmesi sürüyor; koşum bitince tekrar deneyin.",
                details={"experiment_id": exp_id},
                retryable=True,
            )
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
            # REV-3 D6: doğrudan indeks yerine .get + temiz 404 (KeyError 500 olmasın).
            can = cands_map.get(cid)
            if can is None:
                raise ResourceNotFoundError("Candidate", cid)
            comparisons.append({
                "candidate_id": can["id"],
                "framework_id": can["framework_id"],
                "status": can["status"],
                "metrics": can["metrics"],
                "evaluation": can["evaluation"],
                "usage": can["usage"],
                "measured": can.get("measured"),
                "duration_ms": can.get("duration_ms"),
                "telemetry": can["telemetry"],
                # B kapanışı: adayın gerçek yürütme modu karşılaştırmada görünür.
                "execution_mode": can.get("execution_mode", "reference"),
            })
        modes = {row["execution_mode"] for row in comparisons}
        execution_label = (
            "sdk" if modes == {"sdk"} else ("reference_worker" if modes <= {"reference"} else "mixed")
        )
        return {
            "experiment_id": exp_id,
            "status": exp["status"],
            "objective": exp.get("objective", ""),
            "threshold": exp["threshold"],
            "repetitions": exp["repetitions"],
            "execution": execution_label,
            "fixture": exp.get("fixture"),
            "usage_totals": state.usage_totals_for(exp),
            "comparisons": comparisons,
        }

    @app.get("/v1/experiments/{exp_id}/report.md")
    async def download_experiment_report(exp_id: str) -> Response:
        comparison = await get_experiment_comparison(exp_id)
        execution = comparison.get("execution", "reference_worker")
        mode_line = {
            "sdk": "Execution mode: real framework SDK orchestration (langgraph / google-adk; pipeline steps identical to the reference skeleton).",
            "reference_worker": "Execution mode: reference worker simulation.",
            "mixed": "Execution mode: MIXED — some frameworks ran on real SDK orchestration, others on the reference worker simulation (see per-framework mode below).",
        }.get(execution, "Execution mode: reference worker simulation.")
        lines = [
            "# AFA reference experiment",
            "",
            mode_line,
            "",
            f"Planned repetitions per framework: {comparison['repetitions']}",
            "",
            "| Framework | Mode | Status | Successful executions / attempted | Median ms (successful) | Token source | Cost (USD, catalog est.) |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
        for row in comparison["comparisons"]:
            measured = row["measured"] or {}
            usage = row["usage"] or {}
            count = measured.get("repetitions")
            successes = f"{measured['successes']}/{count}" if count else "–"
            median = measured.get("successful_median_duration_ms")
            median_display = f"{median:.3f}" if median is not None else "–"
            cost = usage.get("cost_usd_estimate")
            cost_display = f"~${cost:.6f}" if isinstance(cost, (int, float)) else "–"
            lines.append(
                f"| {row['framework_id']} | {row.get('execution_mode', 'reference')} | {row['status']} | {successes} | "
                f"{median_display} | {usage.get('source', 'none')} | {cost_display} |"
            )
        runs = [
            (row["framework_id"], run)
            for row in comparison["comparisons"]
            for run in (row["measured"] or {}).get("runs", [])
        ]
        if runs:
            lines.extend([
                "", "## Repetitions", "",
                "| Framework | Run | Execution | Acceptance | Wall-clock ms | Tokens | Source |",
                "| --- | --- | --- | --- | --- | --- | --- |",
            ])
            for framework, run in runs:
                execution = "OK" if run["execution_ok"] else "Failed"
                acceptance = "Pass" if run["acceptance_passed"] else "Fail"
                tokens = run["tokens"] if run["tokens"] is not None else "–"
                lines.append(
                    f"| {framework} | {run['repetition']} | {execution} | {acceptance} | "
                    f"{run['duration_ms']:.3f} | {tokens} | {run['usage_source']} |"
                )
        return Response(
            "\n".join(lines) + "\n",
            media_type="text/markdown",
            headers={"Content-Disposition": 'attachment; filename="afa-comparison.md"'},
        )

    @app.post("/v1/experiments/{exp_id}/rankings")
    async def calculate_rankings(exp_id: str, req: RankingRequest) -> dict[str, Any]:
        exp = state.experiment(exp_id)
        cands_map = state.candidates_of(exp)  # terminal-offloaded experiments hydrate lazily
        data: list[CandidateBenchmarkData] = []
        below_quality: list[str] = []
        unmeasured: list[str] = []  # F-32: cancelled/failed candidates must stay visible
        unlabeled_quality: list[str] = []  # etiketsiz özel koşum: kalite bilinmiyor
        for cid in exp["candidates"]:
            # REV-3 D6: doğrudan indeks yerine .get + temiz 404 (KeyError 500 olmasın).
            can = cands_map.get(cid)
            if can is None:
                raise ResourceNotFoundError("Candidate", cid)
            m = can["metrics"]
            ev = can["evaluation"]
            if not m or not ev:
                unmeasured.append(can["framework_id"])
                continue  # not measured (cancelled / failed before scoring)
            quality = m.get("quality")
            if quality is None:
                # Etiketsiz özel yükleme koşumu: F1 hesaplanamadığı için kalite
                # bilinmiyor. Sıralamaya "bilinmiyor → 0" ile katılır ve durum
                # 'unlabeled_quality' listesinde dürüstçe raporlanır; uydurma
                # bir F1 üretilmez.
                unlabeled_quality.append(can["framework_id"])
                quality = 0.0
            if quality < req.min_quality:
                below_quality.append(can["framework_id"])
            data.append(
                CandidateBenchmarkData(
                    candidate_id=can["id"],
                    framework_id=can["framework_id"],
                    is_eligible=bool(ev["eligible"]) and quality >= req.min_quality,
                    quality_score=quality,
                    speed_score=m["speed"],
                    token_efficiency_score=m["token"],
                    reliability_score=m["reliability"],
                )
            )
        result = ranking_engine.rank_candidates(data, req.weights)
        return {
            **result,
            "min_quality": req.min_quality,
            "below_quality": below_quality,
            "unmeasured": unmeasured,
            "unlabeled_quality": unlabeled_quality,
        }

    # Artifact Export (GP §14.2, ADR-009)
    def _docker_extras(candidate: dict[str, Any]) -> dict[str, str]:
        """F-20: give the 'docker' format its own artifacts instead of duplicating zip."""
        fw = candidate["framework_id"]
        # Dürüstlük notu (denetim bulgusu): offline shim hiçbir sağlayıcı env'i
        # OKUMAZ — "anahtar geçer" satırları işlevsiz vaatti; yorumla beyan edildi.
        compose = (
            "# Not: bu paket offline stand-in model shim'i ile çalışır; aşağıdaki\n"
            "# sağlayıcı değişkenleri şimdilik shim tarafından okunmaz (yer tutucu —\n"
            "# gerçek model entegrasyonu WorkerProtocol.complete'e bağlanınca etkinleşir).\n"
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
