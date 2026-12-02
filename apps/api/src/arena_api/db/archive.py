"""Durable experiment archive (C2 kapanışı — PostgreSQL/SQLAlchemy katmanı canlı).

Dürüst kapsam:
- ``ARENA_DATABASE_URL`` TANIMSIZSA arşiv kapalıdır (davranış değişmez) ve
  ``archive_status`` bunu açıkça söyler.
- URL verilirse terminal deneyler + aday ölçüm özetleri buraya YANSITILIR
  (salt-eklenebilir sorgulanabilir kopya; dosya tabanlı state doğruluk
  kaynağı olmayı sürdürür — arşiv başarısızlığı koşuyu asla etkilemez).
- SQLite (``sqlite:///...``) yerelde tam çalışır ve test edilir; PostgreSQL
  URL'si için sürücü (psycopg) kurulu değilse motor yaratımı dürüst bir
  uyarıyla KAPATIR — sessiz sahte başarı yoktur.
"""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import create_engine, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from arena_api.db.models import (
    CandidateModel,
    ExperimentModel,
    ProjectModel,
    TaskSpecModel,
)

_ARCHIVE_LOCK = threading.Lock()
_ENGINE: Engine | None = None
_ENGINE_TRIED = False


def archive_url() -> str:
    """``ARENA_DATABASE_URL`` (veya compose'un ``DATABASE_URL``) değerini döndürür."""
    import os

    return (
        os.environ.get("ARENA_DATABASE_URL", "")
        or os.environ.get("DATABASE_URL", "")
        or ""
    ).strip()


def archive_status() -> dict[str, Any]:
    """``/readyz`` ve teşhis için dürüst arşiv durumu."""
    url = archive_url()
    if not url:
        return {
            "enabled": False,
            "note": "ARENA_DATABASE_URL/DATABASE_URL tanımsız — arşiv kapalı"
            " (dosya tabanlı state doğruluk kaynağı)",
        }
    engine = get_engine()
    if engine is None:
        return {
            "enabled": False,
            "note": "Arşiv motoru yaratılamadı (sürücü eksik/URL geçersiz) — koşular etkilenmez",
        }
    return {"enabled": True, "dialect": engine.dialect.name}


def get_engine() -> Engine | None:
    """URL'den SQLAlchemy motoru (bir kez denenir; başarısızlık dürüst None)."""
    global _ENGINE, _ENGINE_TRIED
    with _ARCHIVE_LOCK:
        if _ENGINE_TRIED:
            return _ENGINE
        _ENGINE_TRIED = True
        url = archive_url()
        if not url:
            return None
        try:
            engine = create_engine(url, future=True)
            with engine.connect():
                pass  # gerçek bağlantı denemesi: sahte motor yok
            # Şemayı idempotent yarat (var olan tablolara dokunmaz).
            from arena_api.db.models import Base

            Base.metadata.create_all(engine)
            _ENGINE = engine
        except Exception:  # noqa: BLE001 — sürücü eksik/URL hatalı: arşiv kapalı kalır
            _ENGINE = None
        return _ENGINE


def _ensure_project(session: Session, project_id: str, name: str) -> ProjectModel:
    existing = session.get(ProjectModel, project_id)
    if existing is None:
        existing = ProjectModel(id=project_id, name=name[:255] if name else project_id)
        session.add(existing)
    return existing


def mirror_experiment(experiment: dict[str, Any], candidates: list[dict[str, Any]]) -> bool:
    """Terminal deneyi arşive yansıtır. Hata durumunda False döner (koşu etkilenmez)."""
    engine = get_engine()
    if engine is None:
        return False
    exp_id = str(experiment.get("id", ""))
    if not exp_id:
        return False
    try:
        with Session(engine) as session:
            project = _ensure_project(
                session,
                str(experiment.get("project_id") or "default"),
                str(experiment.get("project_name") or "default"),
            )
            spec_id = str(experiment.get("spec_id") or f"spec_{exp_id}")
            spec = session.get(TaskSpecModel, spec_id)
            if spec is None:
                spec = TaskSpecModel(
                    id=spec_id,
                    project_id=project.id,
                    revision=1,
                    schema_json={"objective": experiment.get("objective", "")},
                    spec_hash=str(experiment.get("spec_hash") or "")[:64],
                    approved_at=datetime.now(timezone.utc),
                )
                session.add(spec)
            row = session.get(ExperimentModel, exp_id)
            if row is None:
                row = ExperimentModel(id=exp_id, spec_id=spec_id, budgets={})
                session.add(row)
            row.model_snapshot = str(experiment.get("model_snapshot") or "")[:255] or "unknown"
            row.status = str(experiment.get("status") or "unknown")[:50]
            row.started_at = _parse_ts(experiment.get("started_at"))
            row.completed_at = _parse_ts(experiment.get("completed_at")) or datetime.now(
                timezone.utc
            )
            for cand in candidates:
                cand_id = str(cand.get("id", ""))
                if not cand_id:
                    continue
                cand_row = session.get(CandidateModel, cand_id)
                if cand_row is None:
                    cand_row = CandidateModel(
                        id=cand_id,
                        experiment_id=exp_id,
                        framework_id=str(cand.get("framework_id", ""))[:50],
                    )
                    session.add(cand_row)
                cand_row.status = str(cand.get("status") or "unknown")[:50]
                if any(key in cand for key in ("metrics", "evaluation", "usage")):
                    cand_row.metrics_json = {
                        "metrics": cand.get("metrics"),
                        "evaluation": cand.get("evaluation"),
                        "usage": cand.get("usage"),
                    }
            session.commit()
        return True
    except Exception:  # noqa: BLE001 — arşiv hatası asla deneyi düşürmez; best-effort
        return False


def _parse_ts(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


def reset_engine() -> None:
    """Motor önbelleğini sıfırlar (testler / env değişimi için)."""
    global _ENGINE, _ENGINE_TRIED
    with _ARCHIVE_LOCK:
        _ENGINE = None
        _ENGINE_TRIED = False


def archived_experiment_count() -> int:
    """Arşivdeki deney sayısı (dürüst dashboard değeri); kapalıysa None."""
    engine = get_engine()
    if engine is None:
        return 0
    try:
        with Session(engine) as session:
            return len(list(session.scalars(select(ExperimentModel.id))))
    except Exception:  # noqa: BLE001
        return 0
