# ADR 0004: Runtime isolation and versioned OCI manifests

## Status
Accepted

## Context
Different Python packages (e.g. LangGraph and CrewAI) have dependency conflicts, and the executed candidate code must be prevented from harming the system.

## Decision
Each framework is packaged as a separate OCI (Docker) container image. Images are run with a non-root user, a read-only filesystem, and an `internal: true` sandbox network. Versions are pinned in the `manifest.yaml` file with OCI digests.

## Consequences
- **Positive:** Dependency conflicts are prevented; security isolation is provided.
- **Negative:** Image size and build-time management is required.

---

## Türkçe

## Durum
Accepted

## Bağlam
Farklı Python paketleri (örn. LangGraph ve CrewAI) bağımlılık çakışması yaşar ve çalıştırılan aday kodlarının sisteme zarar vermemesi gerekir.

## Karar
Her framework ayrı bir OCI (Docker) container image'ı olarak paketlenir. Image'lar non-root kullanıcı, salt-okunur dosya sistemi ve `internal: true` sandbox ağı ile çalıştırılır. Sürümler `manifest.yaml` dosyasında OCI digest ile sabitlenir.

## Sonuçlar
- **Olumlu:** Bağımlılık çakışması önlenir; güvenlik yalıtımı sağlanır.
- **Olumsuz:** Image boyutu ve build süresi yönetimi gerektirir.
