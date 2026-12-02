# ADR 0013: JSON Schema as the single source of truth; Py/TS code generation

## Status
Accepted — implemented (updated 2026-12-02). The generator now exists in-repo:
`scripts/generate_contracts.py` renders `packages/contracts/typescript/src/generated.ts`
(interfaces + unions) and `packages/contracts/python/src/arena_contracts/generated.py`
(TypedDict/Literal) deterministically from the schemas; `make contracts` and
`scripts/generate-contracts.ps1` run it, and `tests/contract` locks byte-exact
output (drift fails CI). Tooling note (honest delta from the original text):
generation is a small dependency-free in-repo renderer, not
`datamodel-code-generator`/`json-schema-to-typescript`; it supports the schema
subset actually used (objects, arrays, primitives, string enums, const,
type-list unions, additionalProperties enums, one-level nesting) and fails
loudly on unsupported nodes instead of emitting wrong types. Runtime pydantic
models in `arena_contracts` remain hand-written and intentionally not re-exported
from the generated module.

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
Accepted — uygulandı (2026-12-02 güncellemesi). Üretici artık depoda:
`scripts/generate_contracts.py` şemalardan `packages/contracts/typescript/src/generated.ts`
(arayüzler + birleşimler) ve `packages/contracts/python/src/arena_contracts/generated.py`
(TypedDict/Literal) deterministik üretir; `make contracts` ve
`scripts/generate-contracts.ps1` bunu koşar, `tests/contract` çıktının
bayt-bayt eşliğini kilitler (drift CI'ı düşürür). Dürüst fark: üretim,
`datamodel-code-generator`/`json-schema-to-typescript` değil; bağımlılıksız
küçük bir depo-içi render'dır ve şemaların fiilen kullanılan alt kümesini
destekler — desteklenmeyen yapıda yanlış tip üretmek yerine HATA verir.
Çalışma zamanı pydantic modelleri elle yazılmaya devam eder ve üretilen
modülden bilinçli olarak re-export edilmez.

## Bağlam
Python (backend) ve TypeScript (frontend/Mastra worker) arasında veri modelleri elle senkronize edilirse kaçınılmaz olarak uyumsuzluk ve tipler arası sapma doğar.

## Karar
Tüm veri sözleşmeleri (TaskSpec, ArenaEvent, RunSpec, ToolContract vb.) `packages/contracts/schemas/` altında JSON Schema (Draft 2020-12) olarak yazılır. Python Pydantic sınıfları ve TypeScript tipleri bu şemalardan otomatik araçlarla (`datamodel-code-generator`, `json-schema-to-typescript`) üretilir. Elle DTO kopyalamak yasaktır.

## Sonuçlar
- **Olumlu:** Çapraz dil mutlak tip uyumu ve tek doğruluk kaynağı.
- **Olumsuz:** Şema değişikliği sonrası kod üretim adımı gerekir.
