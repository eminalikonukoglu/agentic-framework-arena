"""ÇOK SÜREÇLİ SKIP LOCKED kanıtı (ADR-012): 4 AYRI process, 8 iş.

Tek süreç içindeki eşzamanlılık testi (test_postgres_queue.py) asyncio
görevlerini kanıtlar; bu test gerçek işletim-sistemi süreçlerini kuyruğa
bağlar — SKIP LOCKED'in süreçler arasında da çift kiralamayı engellediğini
kanıtlar:

- Her iş tam BİR süreç tarafından kiralanır (attempts == 1 kalır).
- 8 işin tamamı ``completed`` olur; kimse iki kez koşmaz.
- Sunucu erişilemezse dürüstçe SKIP (sahte geçiş yok).
"""

from __future__ import annotations

import json
import multiprocessing
import os
from pathlib import Path

import pytest

_PG_URL = os.environ.get(
    "ARENA_TEST_PG_URL",
    "postgresql+psycopg://arena:arena_secret@127.0.0.1:5433/agentic_arena",
)
_JOB_COUNT = 8
_WORKER_COUNT = 4
_IDLE_ROUNDS = 3  # üst üste bu kadar boş tur → kuyruk tükendi


def _pg_reachable() -> bool:
    try:
        import psycopg

        conn = psycopg.connect(_PG_URL.replace("+psycopg", ""), connect_timeout=3)
    except Exception:  # noqa: BLE001 — erişilemez sunucu = dürüst skip
        return False
    conn.close()
    return True


def _child_worker(pg_url: str, worker_id: str, out_path: str) -> None:
    """Ayrı süreçte koşan worker: iş kirala → tamamla; kuyruk boşalınca çık."""
    import asyncio

    from arena_controller.domain.jobs import SqlalchemyJobQueue

    async def _loop() -> None:
        queue = SqlalchemyJobQueue(pg_url)
        idle = 0
        grabbed: list[str] = []
        while idle < _IDLE_ROUNDS:
            job = await queue.lease_next(worker_id, lease_seconds=30)
            if job is None:
                idle += 1
                await asyncio.sleep(0.05)
                continue
            idle = 0
            grabbed.append(job.id)
            await queue.complete(job.id, worker_id)
        Path(out_path).write_text(json.dumps(grabbed), encoding="utf-8")

    asyncio.run(_loop())


def test_skip_locked_across_real_processes(tmp_path: Path) -> None:
    if not _pg_reachable():
        pytest.skip(f"PostgreSQL erişilemedi: {_PG_URL}")

    from arena_controller.domain.jobs import SqlalchemyJobQueue
    from sqlalchemy import create_engine, text

    # Test-tablo kurulumu diğer PG testleriyle aynı kalıpta: temiz başla.
    engine = create_engine(_PG_URL, future=True)
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS jobs"))
    queue = SqlalchemyJobQueue(_PG_URL)

    import asyncio

    async def _seed() -> None:
        for index in range(_JOB_COUNT):
            await queue.enqueue(
                "mp_proof",
                "scope-multiproc",
                {"index": index},
                idempotency_key=f"mp-{index}",
                max_attempts=1,
            )

    asyncio.run(_seed())

    ctx = multiprocessing.get_context("spawn")
    out_paths = [str(tmp_path / f"worker_{index}.json") for index in range(_WORKER_COUNT)]
    processes = [
        ctx.Process(
            target=_child_worker,
            args=(_PG_URL, f"mp-worker-{index}", out_paths[index]),
            daemon=True,
        )
        for index in range(_WORKER_COUNT)
    ]
    for process in processes:
        process.start()
    for process in processes:
        process.join(timeout=90)
        assert not process.is_alive(), "worker süreç zamanında bitmedi"
        assert process.exitcode == 0, f"worker çöktü: exitcode={process.exitcode}"

    grabbed: list[str] = []
    for path in out_paths:
        grabbed.extend(json.loads(Path(path).read_text(encoding="utf-8")))

    # KANIT 1: her iş tam BİR kez kiralandı — çift kiralama yok.
    assert len(grabbed) == _JOB_COUNT, f"kiralanma sayısı: {len(grabbed)} (beklenen {_JOB_COUNT})"
    assert len(set(grabbed)) == len(grabbed), "AYNI İŞ İKİ SÜREÇTE KİRalandı"

    # KANIT 2: veritabanındaki kalıcı durum da aynı şeyi söyler.
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT state, attempts, COUNT(*) FROM jobs"
                " WHERE scope_id = 'scope-multiproc'"
                " GROUP BY state, attempts"
            )
        ).fetchall()
    states = {(state, attempts): count for state, attempts, count in rows}
    assert states == {("completed", 1): _JOB_COUNT}, states
