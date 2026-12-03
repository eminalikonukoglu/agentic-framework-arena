# ADR 0012: Postgres-based persistent job queue (SKIP LOCKED)

## Status
Accepted — queue implemented, tested against real PostgreSQL AND wired into the
experiment orchestrator (updated 2026-12-02). `SqlalchemyJobQueue` (same module
as the in-memory queue) provides the atomic `FOR UPDATE SKIP LOCKED` lease,
heartbeats, idempotent enqueue, retry-until-max-attempts with persisted
`last_error`, priority ordering and `cancel_queued`; tests run against a real
PostgreSQL 17 server (`services/experiment_controller/tests/unit/test_postgres_queue.py`
— honest SKIP when no server is reachable, including the concurrent-workers
test proving two workers never lease one job). The queue shares the `jobs`
table schema with `apps/api/db/models.py::JobModel` (checkfirst — whichever
side creates it, the other reuses it). Driver is psycopg or pg8000;
`sqlalchemy` is an optional extra (`arena-controller[postgres]`) so the
in-memory path stays dependency-free.

**Orchestrator wiring (new):** with `ARENA_EXPERIMENT_SCHEDULER=queue` the
experiment orchestrator dispatches candidate runs through this queue — the
persistent PostgreSQL queue when `ARENA_DATABASE_URL` reaches a server, the
in-memory queue otherwise; the choice is reported honestly via the
`run.scheduler_mode` event (`tests/api/test_queue_scheduler.py` runs BOTH
backends end-to-end: queue jobs land as persistent `completed` rows in the
`jobs` table). Workers heartbeat their lease during runs (no steal on long
runs); cancel marks pending jobs CANCELLED. **The default `semaphore`
scheduler is unchanged** — queue mode is opt-in; switching the default is a
separate decision. The optional experiment archive
(`apps/api/db/archive.py`) was the first live consumer of the database layer;
queue mode is the second.

**Cross-process proof (new):** `test_postgres_queue_multiprocess.py` runs 4
SEPARATE operating-system processes (Windows spawn) as workers against the
real PostgreSQL queue: 8 jobs are each leased exactly once (attempts stay 1),
all land `completed`, and no job is processed twice — SKIP LOCKED holds across
process boundaries, not just asyncio tasks. The constructor also accepts a
plain SQLAlchemy URL string now (it builds the engine itself), which is what
standalone worker processes pass in.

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
Accepted — kuyruk uygulandı, GERÇEK PostgreSQL'e karşı test edildi VE orkestratöre
bağlandı (2026-12-02 güncellemesi). `SqlalchemyJobQueue` (InMemory ile aynı modül)
atomik `FOR UPDATE SKIP LOCKED` lease, heartbeat, idempotent enqueue,
max-attempts'a kadar retry (+ kalıcı `last_error`), priority sıralaması ve
`cancel_queued` sağlar; testler gerçek PostgreSQL 17'ye karşı koşar
(`services/experiment_controller/tests/unit/test_postgres_queue.py` — sunucu
erişilemezse dürüstçe SKIP). Tablo şeması `apps/api::JobModel` ile paylaşımlıdır
(checkfirst; hangi taraf yaratırsa öteki kullanır). Sürücü psycopg/pg8000;
`sqlalchemy` opsiyonel extra'dır (`arena-controller[postgres]`) — InMemory yolu
sıfır bağımlılık ister.

**Orkestratör bağlantısı (yeni):** `ARENA_EXPERIMENT_SCHEDULER=queue` verildiğinde
deney orkestratörü aday koşumlarını bu kuyruk üzerinden dağıtır — kalıcı
PostgreSQL varsa o, yoksa InMemory; seçim `run.scheduler_mode` olayıyla dürüstçe
raporlanır (`tests/api/test_queue_scheduler.py` iki arka planı da uçtan uca
koşar: kuyruk işleri `jobs` tablosunda kalıcı `completed` satırlar olarak biter).
Koşum sırasında worker lease heartbeat'ler (uzun koşumda çalma yok); iptal
bekleyen işleri CANCELLED eder. **Varsayılan `semaphore` davranışı değişmez** —
kuyruk modu opt-in'dir; tam varsayılan geçiş ayrı bir karardır.
İsteğe bağlı deney arşivi (`apps/api/db/archive.py`) veritabanı katmanının ilk
canlı tüketicisiydi; kuyruk modu ikincisidir.

**Süreçler-arası kanıt (yeni):** `test_postgres_queue_multiprocess.py` 4 AYRI
işletim-sistemi sürecini (Windows spawn) gerçek PostgreSQL kuyruğuna worker
olarak bağlar: 8 işin her biri tam bir kez kiralanır (attempts 1 kalır), tümü
`completed` olur ve hiçbir iş iki kez koşulmaz — SKIP LOCKED asyncio görevleri
değil SÜREÇLER arasında da tutar. Constructor artık ham SQLAlchemy URL dizgesi
de kabul eder (engine'i kendisi kurar) — ayrı worker süreçlerinin geçireceği
biçim budur.

**Varsayılan kararı (2026-12-03): kuyruk modu OPT-IN KALIR.**
`ARENA_EXPERIMENT_SCHEDULER=queue` bilinçli bir tercih olarak kalır;
varsayılan `semaphore` değişmez. Gerekçe: kuyruk modunun TAM biçimi kalıcı
PostgreSQL gerektirir; PG'yi varsayılan paketlemenin parçası yapmak ayrı bir
altyapı kararıdır (5433 arena örneği geliştirme ortamı içindir). Kanıtlar
(uzun koşum kira/heartbeat, iptal, süreçler-arası çift kiralama yok) hazır;
geçiş için ek ölçüm gerekmiyor — gereken, PG dağıtımı kararının alınmasıdır.

## Bağlam
Görevlerin asenkron yürütülmesi, ölçeklenmesi ve kesintilerde iş kaybı yaşanmaması için bir kuyruk mekanizması gerekir. Ekstra bir kuyruk servisi (Redis, RabbitMQ) operasyonel yükü artırır.

## Karar
Job kuyruğu PostgreSQL tablosu üzerinde `FOR UPDATE SKIP LOCKED` mantığı ile çalışan atomik lease mekanizmasıyla inşa edilir. Her iş belirli bir süre için kiralanır; heartbeat ile güncellenir; düşen işler timeout sonrasında havuza geri döner.

## Sonuçlar
- **Olumlu:** Sıfır ek altyapı bağımlılığı; ACID garantisi; transactional iş üretimi.
- **Olumsuz:** Çok yüksek frekansta (saniyede on binlerce job) Redis kadar hızlı değildir, ancak benchmark orkestrasyonu için fazlasıyla yeterlidir.
