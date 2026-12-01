# ADR 0013: JSON Schema as the single source of truth; Py/TS code generation

## Status
Accepted

## Context
If data models are synchronized manually between Python (backend) and TypeScript (frontend/Mastra worker), incompatibilities and drift between types inevitably arise.

## Decision
All data contracts (TaskSpec, ArenaEvent, RunSpec, ToolContract, etc.) are written as JSON Schema (Draft 2020-12) under `packages/contracts/schemas/`. Python Pydantic classes and TypeScript types are generated from these schemas by automated tooling (`datamodel-code-generator`, `json-schema-to-typescript`). Manually copying DTOs is forbidden.

## Consequences
- **Positive:** Cross-language, absolute type compatibility and a single source of truth.
- **Negative:** A code generation step is required after every schema change.

---

## Türkçe

## Durum
Accepted

## Bağlam
Python (backend) ve TypeScript (frontend/Mastra worker) arasında veri modelleri elle senkronize edilirse kaçınılmaz olarak uyumsuzluk ve tipler arası sapma doğar.

## Karar
Tüm veri sözleşmeleri (TaskSpec, ArenaEvent, RunSpec, ToolContract vb.) `packages/contracts/schemas/` altında JSON Schema (Draft 2020-12) olarak yazılır. Python Pydantic sınıfları ve TypeScript tipleri bu şemalardan otomatik araçlarla (`datamodel-code-generator`, `json-schema-to-typescript`) üretilir. Elle DTO kopyalamak yasaktır.

## Sonuçlar
- **Olumlu:** Çapraz dil mutlak tip uyumu ve tek doğruluk kaynağı.
- **Olumsuz:** Şema değişikliği sonrası kod üretim adımı gerekir.
