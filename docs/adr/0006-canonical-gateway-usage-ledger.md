# ADR 0006: Canonical gateway usage ledger + OTel/event-based telemetry

## Status
Accepted

## Context
A single point of reconciliation is required for token and cost measurements to be reliable.

## Decision
All token consumption is recorded canonically in the `usage_ledger` table on the Model Gateway. As a secondary measure, telemetry is enriched via OpenTelemetry and the event stream. The gateway usage ledger is the single source of truth for reporting and budget auditing.

## Consequences
- **Positive:** A tamper-proof, exact, and auditable consumption record.
- **Negative:** Uninterrupted operation of the gateway processes is a requirement.

---

## Türkçe

## Durum
Accepted

## Bağlam
Token ve maliyet ölçümlerinin güvenilir olması için tek bir mutabakat noktası gereklidir.

## Karar
Tüm token tüketimi Model Gateway üzerindeki `usage_ledger` tablosunda kanonik olarak kaydedilir. İkincil olarak OpenTelemetry ve olay akışı üzerinden telemetri zenginleştirilir. Raporlama ve bütçe denetiminde tek gerçek kaynak gateway usage ledger'dır.

## Sonuçlar
- **Olumlu:** Manipüle edilemez, kesin ve denetlenebilir tüketim kaydı.
- **Olumsuz:** Gateway süreçlerinin kesintisiz çalışması şarttır.
