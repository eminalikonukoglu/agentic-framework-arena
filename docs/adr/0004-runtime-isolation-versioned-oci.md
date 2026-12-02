# ADR 0004: Runtime isolation and versioned OCI manifests

## Status
Accepted — first REAL prototype landed (updated 2026-12-02). The langgraph
worker now runs in a dedicated OCI image (`docker/worker-langgraph.Dockerfile`,
built by `scripts/build_worker_image.ps1`) with the pinned real SDK
(langgraph==1.0.5). The isolation test
(`tests/oci/test_worker_image.py`, honest-skip without Docker/image) executes
the worker with `--network none`, a read-only root filesystem, non-root user
(65534), `--cap-drop ALL` and `no-new-privileges`, feeding the task via stdin
and verifying the JSONL event stream + `sdk_run_summary` (real `sdk_versions`,
honest `usage_source: mock` while offline). Bridge improvements enabling this:
`preload_sdks`/`sdk_versions` are framework-filtered, so a single-SDK image
never imports the missing SDK and never fabricates its version.
Honest remaining gap: this is a prototype for ONE framework — the remaining
nine runtimes, versioned image builds with digest push to a registry, SBOM
scanning, and the main app actually scheduling workers into containers are
future work; `manifest.yaml` `image_digest` stays empty until a real image is
pushed, and nothing claims full isolation today.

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
Accepted — İLK GERÇEK prototip tamamlandı (2026-12-02 güncellemesi). langgraph
worker'ı artık özel bir OCI imajında koşuyor (`docker/worker-langgraph.Dockerfile`,
`scripts/build_worker_image.ps1` ile üretilir; pinli gerçek SDK langgraph==1.0.5).
İzolasyon testi (`tests/oci/test_worker_image.py` — Docker/imaj yoksa dürüstçe
skip) worker'ı `--network none`, salt-okunur kök dosya sistemi, non-root
kullanıcı (65534), `--cap-drop ALL` ve `no-new-privileges` ile koşturur; stdin
görevini JSONL olay akışı + `sdk_run_summary`'ye (gerçek `sdk_versions`,
çevrimdışıyken dürüst `usage_source: mock`) doğrular. Bunu mümkün kılan köprü
düzenlemesi: `preload_sdks`/`sdk_versions` artık framework'e göre filtrelenir —
tek SDK'lı imaj eksik SDK'yı import etmez, sürümünü de uydurmaz.
Dürüst kalan boşluk: bu TEK framework için prototiptir — kalan 9 runtime,
digest push'lu sürümlü imaj üretimi, SBOM taraması ve ana uygulamanın worker'ları
gerçekten konteynere planlaması gelecek iştir; imaj bir kayıt defterine
push edilene dek `manifest.yaml` `image_digest` boş kalır ve bugün tam
izolasyon iddiası yoktur.

## Bağlam
Farklı Python paketleri (örn. LangGraph ve CrewAI) bağımlılık çakışması yaşar ve çalıştırılan aday kodlarının sisteme zarar vermemesi gerekir.

## Karar
Her framework ayrı bir OCI (Docker) container image'ı olarak paketlenir. Image'lar non-root kullanıcı, salt-okunur dosya sistemi ve `internal: true` sandbox ağı ile çalıştırılır. Sürümler `manifest.yaml` dosyasında OCI digest ile sabitlenir.

## Sonuçlar
- **Olumlu:** Bağımlılık çakışması önlenir; güvenlik yalıtımı sağlanır.
- **Olumsuz:** Image boyutu ve build süresi yönetimi gerektirir.
