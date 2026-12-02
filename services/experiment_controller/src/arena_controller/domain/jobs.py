"""Postgres-compatible persistent Job Queue with leases (ADR-012, İnşa Planı §4.2)."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any, Protocol
from arena_kernel.ids import generate_id


class JobState(StrEnum):
    QUEUED = "queued"
    LEASED = "leased"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class JobRecord:
    id: str
    job_type: str
    scope_id: str
    payload: dict[str, Any]
    state: JobState = JobState.QUEUED
    priority: int = 100
    attempts: int = 0
    max_attempts: int = 3
    lease_owner: str | None = None
    lease_expires_at: datetime | None = None
    idempotency_key: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class JobQueue(Protocol):
    """Job queue interface for atomic scheduling and lease acquisition."""

    async def enqueue(
        self,
        job_type: str,
        scope_id: str,
        payload: dict[str, Any],
        idempotency_key: str | None = None,
        priority: int = 100,
        max_attempts: int = 3,
    ) -> JobRecord:
        ...

    async def lease_next(self, worker_id: str, lease_seconds: int = 60) -> JobRecord | None:
        ...

    async def heartbeat(self, job_id: str, worker_id: str, extend_seconds: int = 60) -> bool:
        ...

    async def complete(self, job_id: str, worker_id: str) -> bool:
        ...

    async def fail(self, job_id: str, worker_id: str, error_message: str) -> bool:
        ...

    async def cancel_queued(self, scope_id: str) -> int:
        """Best-effort iptal: scope'taki hâlâ QUEUED işleri CANCELLED yapar."""
        ...


class InMemoryJobQueue:
    """Thread-safe and async in-memory implementation of JobQueue for tests and dev."""

    def __init__(self) -> None:
        self._jobs: dict[str, JobRecord] = {}
        self._idempotency_index: dict[str, str] = {}

    async def enqueue(
        self,
        job_type: str,
        scope_id: str,
        payload: dict[str, Any],
        idempotency_key: str | None = None,
        priority: int = 100,
        max_attempts: int = 3,
    ) -> JobRecord:
        if idempotency_key and idempotency_key in self._idempotency_index:
            existing_id = self._idempotency_index[idempotency_key]
            return self._jobs[existing_id]

        job_id = generate_id("job")
        record = JobRecord(
            id=job_id,
            job_type=job_type,
            scope_id=scope_id,
            payload=payload,
            priority=priority,
            max_attempts=max_attempts,
            idempotency_key=idempotency_key,
        )
        self._jobs[job_id] = record
        if idempotency_key:
            self._idempotency_index[idempotency_key] = job_id
        return record

    async def lease_next(self, worker_id: str, lease_seconds: int = 60) -> JobRecord | None:
        now = datetime.now(timezone.utc)
        # Find queued or expired lease jobs
        candidates = [
            j for j in self._jobs.values()
            if j.state == JobState.QUEUED or (
                j.state == JobState.LEASED and j.lease_expires_at is not None and j.lease_expires_at < now
            )
        ]
        if not candidates:
            return None

        candidates.sort(key=lambda j: (j.priority, j.created_at))
        job = candidates[0]
        from datetime import timedelta
        job.state = JobState.LEASED
        job.lease_owner = worker_id
        job.lease_expires_at = now + timedelta(seconds=lease_seconds)
        job.attempts += 1
        job.updated_at = now
        return job

    async def heartbeat(self, job_id: str, worker_id: str, extend_seconds: int = 60) -> bool:
        job = self._jobs.get(job_id)
        if not job or job.lease_owner != worker_id or job.state != JobState.LEASED:
            return False
        from datetime import timedelta
        now = datetime.now(timezone.utc)
        job.lease_expires_at = now + timedelta(seconds=extend_seconds)
        job.updated_at = now
        return True

    async def complete(self, job_id: str, worker_id: str) -> bool:
        job = self._jobs.get(job_id)
        if not job or job.lease_owner != worker_id:
            return False
        job.state = JobState.COMPLETED
        job.lease_owner = None
        job.lease_expires_at = None
        job.updated_at = datetime.now(timezone.utc)
        return True

    async def fail(self, job_id: str, worker_id: str, error_message: str) -> bool:
        job = self._jobs.get(job_id)
        if not job or job.lease_owner != worker_id:
            return False
        if job.attempts >= job.max_attempts:
            job.state = JobState.FAILED
        else:
            job.state = JobState.QUEUED  # Retry
        job.lease_owner = None
        job.lease_expires_at = None
        job.updated_at = datetime.now(timezone.utc)
        return True

    async def cancel_queued(self, scope_id: str) -> int:
        """Best-effort iptal: scope'taki hâlâ QUEUED işler CANCELLED olur."""
        cancelled = 0
        now = datetime.now(timezone.utc)
        for job in self._jobs.values():
            if job.scope_id == scope_id and job.state == JobState.QUEUED:
                job.state = JobState.CANCELLED
                job.lease_owner = None
                job.lease_expires_at = None
                job.updated_at = now
                cancelled += 1
        return cancelled


class SqlalchemyJobQueue:
    """Postgres-backed persistent JobQueue (ADR-012, ``FOR UPDATE SKIP LOCKED``).

    InMemory uygulamanın davranışını birebir yansıtır ve onu ŞEMASIYLA paylaşır:
    tablo ``jobs``; kolonlar ``apps/api/db/models.py::JobModel`` ile aynıdır
    (id, job_type, scope_id, payload, state, priority, attempts, max_attempts,
    lease_owner, lease_expires_at, idempotency_key, last_error, created_at,
    updated_at). İki taraftan biri tabloyu yaratmışsa diğeri onu kullanır
    (checkfirst) — tek doğruluk kaynağı korunur.

    Dürüstlük notu: bu sınıf YALNIZ gerçek bir PostgreSQL'e karşı test edildi
    (SKIP LOCKED davranışı SQLite'ta doğru biçimde benzetilemez); sunucu yoksa
    testler dürüstçe skip olur. Sürücü bağımsızdır: ``sqlalchemy`` tercih edilen
    sürücü ile (psycopg/pg8000) çalışır; import YALNIZ bu sınıf kullanıldığında
    yapılır — InMemory yolu sıfır ek bağımlılık ister.
    """

    _TABLE_NAME = "jobs"

    def __init__(self, engine: Any, *, default_lease_seconds: int = 60) -> None:
        # ``str`` verilirse SQLAlchemy Engine'i üret (çok-süreçli worker'ların
        # yalnız URL taşıyabilmesi için) — sürücü prefix'i zorunludur
        # (örn. postgresql+psycopg://), ham ``postgresql://`` psycopg2 ister.
        if isinstance(engine, str):
            from sqlalchemy import create_engine

            engine = create_engine(engine, future=True)
        self._engine = engine
        self._default_lease = default_lease_seconds
        self._ensure_table()

    # ------------------------------------------------------------------ schema
    def _ensure_table(self) -> None:
        from sqlalchemy import (
            Column,
            DateTime,
            Integer,
            MetaData,
            String,
            Table,
            Text,
        )

        payload_type = _portable_json()
        self._metadata = MetaData()
        self._table = Table(
            self._TABLE_NAME,
            self._metadata,
            Column("id", String(32), primary_key=True),
            Column("job_type", String(100), nullable=False),
            Column("scope_id", String(32), nullable=False),
            Column("payload", payload_type, nullable=False),
            Column("state", String(50), nullable=False, default="queued"),
            Column("priority", Integer, nullable=False, default=100),
            Column("attempts", Integer, nullable=False, default=0),
            Column("max_attempts", Integer, nullable=False, default=3),
            Column("lease_owner", String(100), nullable=True),
            Column("lease_expires_at", DateTime(timezone=True), nullable=True),
            Column("idempotency_key", String(128), nullable=True, unique=True),
            Column("last_error", Text, nullable=True),
            Column("created_at", DateTime(timezone=True), nullable=False),
            Column("updated_at", DateTime(timezone=True), nullable=False),
        )
        self._table.create(self._engine, checkfirst=True)

    # -------------------------------------------------------------- operations
    def _enqueue_sync(
        self,
        job_type: str,
        scope_id: str,
        payload: dict[str, Any],
        idempotency_key: str | None,
        priority: int,
        max_attempts: int,
    ) -> JobRecord:
        from sqlalchemy import select

        now = datetime.now(timezone.utc)
        with self._engine.begin() as conn:
            if idempotency_key:
                existing = conn.execute(
                    select(self._table).where(self._table.c.idempotency_key == idempotency_key)
                ).mappings().first()
                if existing is not None:
                    return self._row_to_record(existing)
            job_id = generate_id("job")
            conn.execute(
                self._table.insert().values(
                    id=job_id,
                    job_type=job_type,
                    scope_id=scope_id,
                    payload=payload,
                    state=JobState.QUEUED.value,
                    priority=priority,
                    attempts=0,
                    max_attempts=max_attempts,
                    idempotency_key=idempotency_key,
                    last_error=None,
                    created_at=now,
                    updated_at=now,
                )
            )
        return JobRecord(
            id=job_id,
            job_type=job_type,
            scope_id=scope_id,
            payload=payload,
            priority=priority,
            max_attempts=max_attempts,
            idempotency_key=idempotency_key,
            created_at=now,
            updated_at=now,
        )

    def _lease_next_sync(self, worker_id: str, lease_seconds: int) -> JobRecord | None:
        from datetime import timedelta

        from sqlalchemy import select, update

        now = datetime.now(timezone.utc)
        expires = now + timedelta(seconds=lease_seconds)
        with self._engine.begin() as conn:
            # Atomik lease: FOR UPDATE SKIP LOCKED — rakip worker'lar bu satırı
            # atlayıp kendi işlerini alır; çift dağıtım/lost update olmaz.
            selectable = (
                select(self._table.c.id)
                .where(
                    (self._table.c.state == JobState.QUEUED.value)
                    | (
                        (self._table.c.state == JobState.LEASED.value)
                        & (self._table.c.lease_expires_at < now)
                    )
                )
                .order_by(self._table.c.priority, self._table.c.created_at)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            row = conn.execute(selectable).first()
            if row is None:
                return None
            job_id = row[0]
            result = conn.execute(
                update(self._table)
                .where(self._table.c.id == job_id)
                .values(
                    state=JobState.LEASED.value,
                    lease_owner=worker_id,
                    lease_expires_at=expires,
                    attempts=self._table.c.attempts + 1,
                    updated_at=now,
                )
            )
            if result.rowcount != 1:  # pragma: no cover — FOR UPDATE ile imkânsız
                return None
            fresh = (
                conn.execute(select(self._table).where(self._table.c.id == job_id))
                .mappings()
                .first()
            )
            return self._row_to_record(fresh)

    def _heartbeat_sync(self, job_id: str, worker_id: str, extend_seconds: int) -> bool:
        from datetime import timedelta

        from sqlalchemy import update

        now = datetime.now(timezone.utc)
        with self._engine.begin() as conn:
            result = conn.execute(
                update(self._table)
                .where(
                    (self._table.c.id == job_id)
                    & (self._table.c.lease_owner == worker_id)
                    & (self._table.c.state == JobState.LEASED.value)
                )
                .values(
                    lease_expires_at=now + timedelta(seconds=extend_seconds),
                    updated_at=now,
                )
            )
            return result.rowcount == 1

    def _complete_sync(self, job_id: str, worker_id: str) -> bool:
        from sqlalchemy import update

        now = datetime.now(timezone.utc)
        with self._engine.begin() as conn:
            result = conn.execute(
                update(self._table)
                .where(
                    (self._table.c.id == job_id) & (self._table.c.lease_owner == worker_id)
                )
                .values(
                    state=JobState.COMPLETED.value,
                    lease_owner=None,
                    lease_expires_at=None,
                    updated_at=now,
                )
            )
            return result.rowcount == 1

    def _fail_sync(self, job_id: str, worker_id: str, error_message: str) -> bool:
        from sqlalchemy import select, update

        now = datetime.now(timezone.utc)
        with self._engine.begin() as conn:
            row = conn.execute(
                select(
                    self._table.c.attempts,
                    self._table.c.max_attempts,
                ).where(
                    (self._table.c.id == job_id) & (self._table.c.lease_owner == worker_id)
                )
            ).first()
            if row is None:
                return False
            attempts, max_attempts = row
            next_state = (
                JobState.FAILED.value if attempts >= max_attempts else JobState.QUEUED.value
            )
            conn.execute(
                update(self._table)
                .where(self._table.c.id == job_id)
                .values(
                    state=next_state,
                    lease_owner=None,
                    lease_expires_at=None,
                    last_error=error_message,
                    updated_at=now,
                )
            )
            return True

    @staticmethod
    def _row_to_record(row: Any) -> JobRecord:
        return JobRecord(
            id=row["id"],
            job_type=row["job_type"],
            scope_id=row["scope_id"],
            payload=dict(row["payload"] or {}),
            state=JobState(row["state"]),
            priority=row["priority"],
            attempts=row["attempts"],
            max_attempts=row["max_attempts"],
            lease_owner=row["lease_owner"],
            lease_expires_at=row["lease_expires_at"],
            idempotency_key=row["idempotency_key"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    # ----------------------------------------------------- async Protocol yüzü
    async def enqueue(
        self,
        job_type: str,
        scope_id: str,
        payload: dict[str, Any],
        idempotency_key: str | None = None,
        priority: int = 100,
        max_attempts: int = 3,
    ) -> JobRecord:
        import asyncio

        return await asyncio.to_thread(
            self._enqueue_sync, job_type, scope_id, payload, idempotency_key, priority, max_attempts
        )

    async def lease_next(
        self, worker_id: str, lease_seconds: int | None = None
    ) -> JobRecord | None:
        import asyncio

        seconds = lease_seconds if lease_seconds is not None else self._default_lease
        return await asyncio.to_thread(self._lease_next_sync, worker_id, seconds)

    async def heartbeat(self, job_id: str, worker_id: str, extend_seconds: int = 60) -> bool:
        import asyncio

        return await asyncio.to_thread(self._heartbeat_sync, job_id, worker_id, extend_seconds)

    async def complete(self, job_id: str, worker_id: str) -> bool:
        import asyncio

        return await asyncio.to_thread(self._complete_sync, job_id, worker_id)

    async def fail(self, job_id: str, worker_id: str, error_message: str) -> bool:
        import asyncio

        return await asyncio.to_thread(self._fail_sync, job_id, worker_id, error_message)

    async def cancel_queued(self, scope_id: str) -> int:
        """Best-effort iptal: scope'taki hâlâ QUEUED işler CANCELLED olur."""
        import asyncio

        return await asyncio.to_thread(self._cancel_queued_sync, scope_id)

    def _cancel_queued_sync(self, scope_id: str) -> int:
        from sqlalchemy import update

        now = datetime.now(timezone.utc)
        with self._engine.begin() as conn:
            result = conn.execute(
                update(self._table)
                .where(
                    (self._table.c.scope_id == scope_id)
                    & (self._table.c.state == JobState.QUEUED.value)
                )
                .values(
                    state=JobState.CANCELLED.value,
                    lease_owner=None,
                    lease_expires_at=None,
                    updated_at=now,
                )
            )
            return result.rowcount


def _portable_json() -> Any:
    """SQLite'ta JSON, PostgreSQL'de JSONB — apps/api JobModel ile aynı davranış."""
    from sqlalchemy import JSON
    from sqlalchemy.dialects.postgresql import JSONB

    return JSON().with_variant(JSONB(), "postgresql")


def postgres_queue_from_env() -> SqlalchemyJobQueue | None:
    """``ARENA_DATABASE_URL``/``DATABASE_URL``den kuyruk kurar; URL yoksa None.

    Motor yaratımı/bağlantı başarısızsa (sürücü eksik, sunucu kapalı) dürüstçe
    None döner — sessiz sahte kuyruk yoktur. Sürücü tercihi: kurulu olan
    psycopg (tercihen) veya pg8000.
    """
    import os

    url = (
        os.environ.get("ARENA_DATABASE_URL", "")
        or os.environ.get("DATABASE_URL", "")
        or ""
    ).strip()
    if not url:
        return None
    try:
        from sqlalchemy import create_engine

        engine = create_engine(url, future=True)
        with engine.connect():
            pass  # gerçek bağlantı denemesi
        return SqlalchemyJobQueue(engine)
    except Exception:  # noqa: BLE001 — sürücü eksik/sunucu kapalı: kuyruk kurulamaz
        return None
