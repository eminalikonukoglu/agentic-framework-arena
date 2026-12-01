# ADR 0012: Postgres-based persistent job queue (SKIP LOCKED)

## Status
Accepted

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
Accepted

## Bağlam
Görevlerin asenkron yürütülmesi, ölçeklenmesi ve kesintilerde iş kaybı yaşanmaması için bir kuyruk mekanizması gerekir. Ekstra bir kuyruk servisi (Redis, RabbitMQ) operasyonel yükü artırır.

## Karar
Job kuyruğu PostgreSQL tablosu üzerinde `FOR UPDATE SKIP LOCKED` mantığı ile çalışan atomik lease mekanizmasıyla inşa edilir. Her iş belirli bir süre için kiralanır; heartbeat ile güncellenir; düşen işler timeout sonrasında havuza geri döner.

## Sonuçlar
- **Olumlu:** Sıfır ek altyapı bağımlılığı; ACID garantisi; transactional iş üretimi.
- **Olumsuz:** Çok yüksek frekansta (saniyede on binlerce job) Redis kadar hızlı değildir, ancak benchmark orkestrasyonu için fazlasıyla yeterlidir.
