"""ADR-012 kapanışı: SqlalchemyJobQueue'nun GERÇEK PostgreSQL'e karşı testi.

Dürüstlük kuralı: sunucu (``ARENA_TEST_PG_URL``, varsayılan kullanıcı-düzeyi
arena-pg konteyneri) erişilemezse test SKIP olur — sahte geçiş yok. SKIP LOCKED
davranışı yalnız gerçek PostgreSQL'de anlamlıdır; bu yüzden bu testler
birim-zafer değil, entegrasyon kanıtıdır.
"""

from __future__ import annotations

import asyncio
import os
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from arena_controller.domain.jobs import JobState, SqlalchemyJobQueue

_PG_URL = os.environ.get(
    "ARENA_TEST_PG_URL",
    "postgresql+psycopg://arena:arena_secret@127.0.0.1:5433/agentic_arena",
)
_MAX_ATTEMPTS = 3
_CONCURRENT_WORKERS = 6


def _pg_reachable(url: str) -> bool:
    try:
        import psycopg

        conn = psycopg.connect(url.replace("+psycopg", ""), connect_timeout=3)
    except Exception:  # noqa: BLE001 — erişilemez sunucu = dürüst skip
        return False
    conn.close()
    return True


pytestmark = pytest.mark.skipif(
    not _pg_reachable(_PG_URL),
    reason=f"PostgreSQL erişilemedi: {_PG_URL} (arena-pg konteynerini başlatın)",
)


@pytest.fixture()
def queue():
    from sqlalchemy import create_engine, text

    engine = create_engine(_PG_URL, future=True)
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS jobs"))  # taze şema (last_error dahil)
    q = SqlalchemyJobQueue(engine)
    yield q
    engine.dispose()


def _run(coro):
    return asyncio.run(coro)


def test_lifecycle_enqueue_lease_heartbeat_complete(queue: SqlalchemyJobQueue) -> None:
    payload = {"framework": "langgraph"}
    job = _run(queue.enqueue("build_candidate", "scope_1", payload, idempotency_key="key-1"))
    # İdempotens: aynı anahtar → aynı kayıt, kopya yok.
    dup = _run(queue.enqueue("build_candidate", "scope_1", payload, idempotency_key="key-1"))
    assert dup.id == job.id

    leased = _run(queue.lease_next("worker-1"))
    assert leased is not None and leased.id == job.id
    assert leased.state == JobState.LEASED
    assert leased.lease_owner == "worker-1"
    assert leased.attempts == 1

    assert _run(queue.heartbeat(job.id, "worker-1")) is True
    assert _run(queue.heartbeat(job.id, "yabancı")) is False

    assert _run(queue.complete(job.id, "yabancı")) is False
    assert _run(queue.complete(job.id, "worker-1")) is True
    # Tamamlanan iş artık kiralanamaz.
    assert _run(queue.lease_next("worker-2")) is None


def test_fail_retries_until_max_attempts_then_failed_with_last_error(
    queue: SqlalchemyJobQueue,
) -> None:
    job = _run(queue.enqueue("export", "scope_2", {"fmt": "zip"}))
    for attempt in range(1, _MAX_ATTEMPTS + 1):
        leased = _run(queue.lease_next("worker-r"))
        assert leased is not None and leased.id == job.id
        assert leased.attempts == attempt
        ok = _run(queue.fail(job.id, "worker-r", f"hata-{attempt}"))
        assert ok is True
        if attempt < _MAX_ATTEMPTS:
            # Retry: state queued'a döner; lease_owner temizlenir.
            assert _run(queue.heartbeat(job.id, "worker-r")) is False
    final = _run(queue.lease_next("worker-r"))
    assert final is None, "max_attempts aşıldıktan sonra iş yeniden kiralanmamalı"
    from sqlalchemy import create_engine, text

    with create_engine(_PG_URL, future=True).connect() as conn:
        row = conn.execute(
            text("SELECT state, last_error FROM jobs WHERE id = :id"),
            {"id": job.id},
        ).fetchone()
        assert row[0] == "failed"
        assert row[1] == "hata-3", "son hata mesajı kalıcı yazılmalı"


def test_priority_order_lowest_number_first(queue: SqlalchemyJobQueue) -> None:
    low = _run(queue.enqueue("a", "s", {}, priority=200))
    high = _run(queue.enqueue("b", "s", {}, priority=1))
    first = _run(queue.lease_next("w"))
    assert first is not None and first.id == high.id, "düşük priority önce kiralanmalı"
    second = _run(queue.lease_next("w2"))
    assert second is not None and second.id == low.id


def test_skip_locked_two_workers_never_share_one_job(queue: SqlalchemyJobQueue) -> None:
    """SKIP LOCKED'ın asıl vaadi: eşzamanlı worker'lar aynı işi İKİNCİ KEZ alamaz."""
    jobs = [_run(queue.enqueue(f"t{i}", "s", {})) for i in range(_CONCURRENT_WORKERS)]
    pool = ThreadPoolExecutor(max_workers=_CONCURRENT_WORKERS)

    def worker(idx: int) -> str | None:
        leased = _run(queue.lease_next(f"w{idx}"))
        return leased.id if leased else None

    results = list(pool.map(worker, range(_CONCURRENT_WORKERS)))
    pool.shutdown()
    leased_ids = [r for r in results if r]
    none_count = sum(1 for r in results if r is None)
    assert len(set(leased_ids)) == len(leased_ids), "bir iş iki worker'a dağıtılamaz"
    assert len(leased_ids) == _CONCURRENT_WORKERS and none_count == 0
    assert set(leased_ids) == {j.id for j in jobs}


def test_expired_lease_is_released_to_next_worker(queue: SqlalchemyJobQueue) -> None:
    job = _run(queue.enqueue("t", "s", {}))
    leased = _run(queue.lease_next("w1", lease_seconds=1))
    assert leased is not None
    time.sleep(1.2)  # lease süresi dolsun
    stolen = _run(queue.lease_next("w2", lease_seconds=60))
    assert stolen is not None and stolen.id == job.id and stolen.lease_owner == "w2"
    # Eski sahibinin heartbeat/complete'i artık işe yaramamalı.
    assert _run(queue.heartbeat(job.id, "w1")) is False
    assert _run(queue.complete(job.id, "w1")) is False


def test_postgres_queue_from_env_helper(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ARENA_DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    from arena_controller.domain.jobs import postgres_queue_from_env

    assert postgres_queue_from_env() is None  # URL yoksa dürüst None — sahte kuyruk yok
    monkeypatch.setenv("ARENA_DATABASE_URL", _PG_URL)
    q = postgres_queue_from_env()
    assert q is not None
