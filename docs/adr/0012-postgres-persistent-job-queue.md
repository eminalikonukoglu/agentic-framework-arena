# ADR 0012: Postgres-based persistent job queue (SKIP LOCKED)

## Status
Accepted, partial implementation (updated 2026-12-02). Honest current state:
the tested implementation is the in-process `InMemoryJobQueue`
(`services/experiment_controller`) with the full lease/heartbeat/idempotency
semantics; the control plane still orchestrates experiments with asyncio
tasks. The PostgreSQL table design below is the plan; the SQLAlchemy schema
already carries a matching `jobs` table (portable JSON column), and a
Postgres-backed `JobQueue` implementation using `FOR UPDATE SKIP LOCKED` is
future work that requires a reachable PostgreSQL instance to be honestly
tested (a queue never exercised against a real server must not be labeled
"persistent"). The optional experiment archive (`apps/api/db/archive.py`) is
the first live consumer of that database layer.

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
Accepted — kısmi uygulama (2026-12-02 güncellemesi). Dürüst mevcut durum:
test edilmiş uygulama süreç-içi `InMemoryJobQueue` (tam lease/heartbeat/
idempotens mantığıyla); kontrol düzlemi deneyleri asyncio görevleriyle
yönetmeye devam ediyor. Aşağıdaki PostgreSQL tablo tasarımı plandır; SQLAlchemy
şemasında karşılık gelen `jobs` tablosu zaten var (taşınabilir JSON kolonu) ve
`FOR UPDATE SKIP LOCKED` kullanan Postgres-backed `JobQueue`, erişilebilir bir
PostgreSQL örneğiyle DÜRÜSTÇE test edilebileceği zaman yazılacak (gerçek
sunucuya hiç bağlanmamış bir kuyruk "persistent" olarak etiketlenmez). İsteğe
bağlı deney arşivi (`apps/api/db/archive.py`) bu veritabanı katmanının ilk
canlı tüketicisidir.

## Bağlam
Görevlerin asenkron yürütülmesi, ölçeklenmesi ve kesintilerde iş kaybı yaşanmaması için bir kuyruk mekanizması gerekir. Ekstra bir kuyruk servisi (Redis, RabbitMQ) operasyonel yükü artırır.

## Karar
Job kuyruğu PostgreSQL tablosu üzerinde `FOR UPDATE SKIP LOCKED` mantığı ile çalışan atomik lease mekanizmasıyla inşa edilir. Her iş belirli bir süre için kiralanır; heartbeat ile güncellenir; düşen işler timeout sonrasında havuza geri döner.

## Sonuçlar
- **Olumlu:** Sıfır ek altyapı bağımlılığı; ACID garantisi; transactional iş üretimi.
- **Olumsuz:** Çok yüksek frekansta (saniyede on binlerce job) Redis kadar hızlı değildir, ancak benchmark orkestrasyonu için fazlasıyla yeterlidir.
