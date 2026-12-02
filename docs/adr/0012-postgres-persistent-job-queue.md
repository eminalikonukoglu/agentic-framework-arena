# ADR 0012: Postgres-based persistent job queue (SKIP LOCKED)

## Status
Accepted — queue implemented and tested against real PostgreSQL (updated
2026-12-02). `SqlalchemyJobQueue` (same module as the in-memory queue) provides
the atomic `FOR UPDATE SKIP LOCKED` lease, heartbeats, idempotent enqueue,
retry-until-max-attempts with persisted `last_error`, and priority ordering;
six integration tests run against a real PostgreSQL 17 server
(`services/experiment_controller/tests/unit/test_postgres_queue.py` — they
honestly SKIP when no server is reachable, including the concurrent-workers
test proving two workers never lease one job). The queue shares the `jobs`
table schema with `apps/api/db/models.py::JobModel` (whichever side creates it,
the other reuses it — checkfirst) and is importable dependency-free
(`sqlalchemy` is an optional extra: `arena-controller[postgres]`; driver is
psycopg or pg8000). Honest remaining gap: the control plane still orchestrates
experiments with asyncio tasks — WIRING the orchestration onto this queue is
the next step; shipping the queue without that wiring is not yet claimed as
"done". The optional experiment archive (`apps/api/db/archive.py`) is the first
live consumer of the database layer.

## Context
A queueing mechanism is needed for asynchronous execution of jobs, for scaling, and for avoiding job loss during outages. An extra queueing service (Redis, RabbitMQ) increases the operational burden.

## Decision
The job queue is built on a PostgreSQL table with an atomic lease mechanism based on `FOR UPDATE SKIP LOCKED` semantics. Each job is leased for a fixed duration; renewed via heartbeat; and jobs that drop are returned to the pool after a timeout.

## Consequences
- **Positive:** Zero additional infrastructure dependency; ACID guarantees; transactional job production.
- **Negative:** At very high frequencies (tens of thousands of jobs per second) it is not as fast as Redis, but it is more than sufficient for benchmark orchestration.

---

## Türkçe

## Durum
Accepted — kuyruk uygulandı ve GERÇEK PostgreSQL'e karşı test edildi (2026-12-02
güncellemesi). `SqlalchemyJobQueue` (InMemory ile aynı modül) atomik
`FOR UPDATE SKIP LOCKED` lease, heartbeat, idempotent enqueue,
max-attempts'a kadar retry (+ kalıcı `last_error`) ve priority sıralaması
sağlar; altı entegrasyon testi gerçek PostgreSQL 17 sunucusuna karşı koşar
(`services/experiment_controller/tests/unit/test_postgres_queue.py` — sunucu
erişilemezse dürüstçe SKIP olur; iki worker'ın aynı işi kiralamadığını kanıtlayan
eşzamanlılık testi dahil). Kuyruk, `apps/api/db/models.py::JobModel` ile aynı
`jobs` tablo şemasını paylaşır (tabloyu hangi taraf yaratırsa öteki kullanır —
checkfirst) ve bağımlılıksız import edilir (`sqlalchemy` opsiyonel extra:
`arena-controller[postgres]`; sürücü psycopg veya pg8000). Dürüst kalan boşluk:
kontrol düzlemi deneyleri hâlâ asyncio görevleriyle yönetiyor — orkestrasyonu
bu kuyruğa BAĞLAMAK sonraki adımdır; kuyruğun kendisi bu bağlama rağmen "bitti"
ilan edilmez. İsteğe bağlı deney arşivi (`apps/api/db/archive.py`) veritabanı
katmanının ilk canlı tüketicisidir.

## Bağlam
Görevlerin asenkron yürütülmesi, ölçeklenmesi ve kesintilerde iş kaybı yaşanmaması için bir kuyruk mekanizması gerekir. Ekstra bir kuyruk servisi (Redis, RabbitMQ) operasyonel yükü artırır.

## Karar
Job kuyruğu PostgreSQL tablosu üzerinde `FOR UPDATE SKIP LOCKED` mantığı ile çalışan atomik lease mekanizmasıyla inşa edilir. Her iş belirli bir süre için kiralanır; heartbeat ile güncellenir; düşen işler timeout sonrasında havuza geri döner.

## Sonuçlar
- **Olumlu:** Sıfır ek altyapı bağımlılığı; ACID garantisi; transactional iş üretimi.
- **Olumsuz:** Çok yüksek frekansta (saniyede on binlerce job) Redis kadar hızlı değildir, ancak benchmark orkestrasyonu için fazlasıyla yeterlidir.
