# ADR 0001: Framework-independent control plane

## Status
Accepted

## Context
Agentic Arena races 10 different agent frameworks on equal terms. If the control plane (API, experiment controller, task studio, web) depends on the upstream frameworks' SDKs, version conflicts, tangled dependency trees, and a biased architecture emerge.

## Decision
No code under the control plane (`apps/`, `services/`, `packages/`) may import the frameworks under comparison. Framework code lives only inside `runtimes/<id>/` and in its own isolated container image. The rule is enforced in CI with `import-linter`.

## Consequences
- **Positive:** Version conflicts become impossible; the control plane stays lightweight and stable; adding a new framework does not touch the core code.
- **Negative:** Communication requires inter-process/inter-container contracts (stdio JSONL / HTTP).

---

## Türkçe

## Durum
Accepted

## Bağlam
Agentic Arena, 10 farklı agent framework'ünü eşit koşullarda yarıştırır. Control plane (API, experiment controller, task studio, web) upstream framework'lerin SDK'larına bağımlı olursa sürüm çakışmaları, karmaşık bağımlılık ağaçları ve taraflı mimari oluşur.

## Karar
Control plane (`apps/`, `services/`, `packages/`) altındaki hiçbir kod karşılaştırılan framework'leri import edemez. Framework kodu yalnızca `runtimes/<id>/` içinde ve kendi yalıtılmış container image'ında yaşar. Kural CI'da `import-linter` ile zorlanır.

## Sonuçlar
- **Olumlu:** Sürüm çakışması imkansız hale gelir; control plane hafif ve kararlı kalır; yeni framework eklemek ana koda dokunmaz.
- **Olumsuz:** İletişim süreçler/container'lar arası sözleşmeler (stdio JSONL / HTTP) gerektirir.
