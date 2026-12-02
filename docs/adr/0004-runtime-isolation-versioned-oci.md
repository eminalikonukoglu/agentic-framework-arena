# ADR 0004: Runtime isolation and versioned OCI manifests

## Status
Accepted, not yet implemented (updated 2026-12-02). Honest current state: the
main app runs worker code in-process (reference workers and agent-produced
worker code executed by the API process; `simulation` field on each manifest
labels what runs). The pilot's langgraph/google-adk runs execute in a
dedicated subprocess bridge (`benchmarks/pilot/.venv`) — real SDK
orchestration, but a separate venv, not an OCI sandbox. No container image,
digest pin, read-only rootfs, or sandbox network from this ADR exists yet;
`manifest.yaml` `image_digest`/`lockfile_sha256` fields stay honestly empty
until real images are built and pushed. Building and verifying OCI images is
future work that requires a container build environment; until then nothing
in the product may claim "isolation".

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
Accepted — henüz uygulanmadı (2026-12-02 güncellemesi). Dürüst mevcut durum:
ana uygulama worker kodunu süreç-içinde çalıştırır (referans worker'lar ve
ajanla üretilmiş worker kodu; her manifest'teki `simulation` alanı neyin
koştuğunu etiketler). Pilotın langgraph/google-adk koşumları özel bir
alt-süreç köprüsünde (`benchmarks/pilot/.venv`) yürür — gerçek SDK
orkestrasyonudur ama ayrı venv'tir, OCI sandbox değildir. Bu ADR'deki
container imajı, digest pini, salt-okunur rootfs veya sandbox ağı bugün
yoktur; gerçek imajlar üretilip push edilene dek `manifest.yaml`
`image_digest`/`lockfile_sha256` alanları dürüstçe boş kalır. İmaj üretimi ve
doğrulaması container build ortamı gerektiren gelecek iştir; o güne dek
üründe "izolasyon" iddiası bulunamaz.

## Bağlam
Farklı Python paketleri (örn. LangGraph ve CrewAI) bağımlılık çakışması yaşar ve çalıştırılan aday kodlarının sisteme zarar vermemesi gerekir.

## Karar
Her framework ayrı bir OCI (Docker) container image'ı olarak paketlenir. Image'lar non-root kullanıcı, salt-okunur dosya sistemi ve `internal: true` sandbox ağı ile çalıştırılır. Sürümler `manifest.yaml` dosyasında OCI digest ile sabitlenir.

## Sonuçlar
- **Olumlu:** Bağımlılık çakışması önlenir; güvenlik yalıtımı sağlanır.
- **Olumsuz:** Image boyutu ve build süresi yönetimi gerektirir.
