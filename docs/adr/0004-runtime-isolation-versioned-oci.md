# ADR 0004: Runtime isolation and versioned OCI manifests

## Status
Accepted — the PRODUCTION PATH is open and the catalog is COMPLETE: all ten
frameworks run real SDK orchestration inside isolated images (fourth
revision, 2026-12-03; the Türkçe section below carries the detailed numbered
history, including the first prototype and the third revision's
default-backend decision). Current state:

1. **Ten images are really built and pushed:** `docker/worker-*.Dockerfile` —
   nine Python frameworks with pinned real SDKs plus
   `docker/worker-mastra.Dockerfile` (TypeScript: a Node bridge installed
   with `npm ci` against the committed `package-lock.json`, no lockless
   fallback). `scripts/build_worker_image.ps1` builds all ten; every image is
   pushed to the local registry (`arena-registry`, 127.0.0.1:5555) and
   `manifest.yaml` `image_digest` fields carry the real push digests.
2. **Isolation is tested, not claimed:** `tests/oci/test_worker_image.py`
   (parametrized over all ten images, honest-skip without Docker/image)
   executes each worker with `--network none`, a read-only root filesystem,
   non-root user (65534), `--cap-drop ALL` and `no-new-privileges`, and
   verifies the JSONL event stream + `sdk_run_summary` (a single-SDK image
   reports ONLY its own pinned version; honest `usage_source: mock` while
   offline).
3. **The main app schedules workers into containers BY DEFAULT:** with
   `ARENA_SDK_BACKEND=oci` (default since 2026-12-03),
   `sdk_executor.run_sdk_repetition` executes the run inside the isolated
   image (`container_executor.py`); the run record carries
   `execution_mode: "sdk-oci"` with the image id and isolation note in its
   `sdk` field. When Docker/the image is unavailable the run is NEVER faked
   as OCI — it falls back to the (real) venv SDK path with an honest note, or
   honestly reports unavailable. End-to-end proof:
   `tests/oci/test_container_executor_e2e.py` (API → runner → container).
4. **SBOM/manifest records:** `scripts/record_image_sbom.py` writes the
   in-image package inventory — `pip list` for the Python images,
   `npm ls --depth=0 --json` for mastra (the record's `inventory_source`
   states which) — plus the image id to `artifacts/oci/*.sbom.json`;
   `tests/oci/test_image_sbom.py` verifies the record matches the live image
   and the pinned SDK is really installed.
5. **Multi-process proof (queue side):** `test_postgres_queue_multiprocess.py`
   proves 4 separate OS processes lease and complete 8 jobs with zero
   double-leases in persistent PostgreSQL.

Honest remaining gap: the registry is still LOCAL (an authenticated remote
registry + CI push is separate work); the SBOM record is not
SPDX/CycloneDX-schema (it is a minimal verifiable inventory); capability
values are `declared` (SDK integration proves the orchestration, not
platform-side verification of the capability claims). None of these gaps is
ever claimed as "full isolation" in the product.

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
Accepted - İLK GERÇEK prototip tamamlandı ve ÜRETİM YOLU AÇILDI (2026-12-02;
2026-12-03 üçüncü güncelleme: gerçek registry digest'leri, varsayılan backend
kararı; dördüncü güncelleme: katalog 10/10 — mastra Node köprüsü). Mevcut
durum:

1. **İki imaj gerçekten üretilir ve koşar:** `docker/worker-langgraph.Dockerfile`
   (langgraph==1.0.5) ve `docker/worker-adk.Dockerfile` (google-adk==1.20.0);
   `scripts/build_worker_image.ps1` her ikisini üretir. İzolasyon testleri
   (`tests/oci/test_worker_image.py`, iki imaj parametrik, Docker/imaj yoksa
   dürüst skip) her imajı `--network none`, salt-okunur kök dosya sistemi,
   non-root (65534), `--cap-drop ALL`, `no-new-privileges` ile koşturup JSONL
   olay akışı + `sdk_run_summary`'yi doğrular (tek SDK'lı imaj yalnız KENDİ
   pinli sürümünü raporlar; eksik SDK uydurmaz; çevrimdışıyken dürüst
   `usage_source: mock`).
2. **Ana uygulama worker'ı GERÇEKTEN konteynere planlayabiliyor:**
   `ARENA_SDK_BACKEND=oci` verildiğinde `sdk_executor.run_sdk_repetition`
   koşumu izole imajda yürütür (`container_executor.py`); koşu kaydı
   `execution_mode: "sdk-oci"` taşır, imaj kimliği ve izolasyon notu `sdk`
   alanındadır. Docker/imaj yoksa koşum SAHTE OCI gibi GÖSTERİLMEZ: dürüst
   gerekçeyle (gerçek) venv SDK yoluna düşer, not sonuçta taşınır; venv da
   yoksa dürüstçe unavailable. Varsayılan venv yolu değişmedi — OCI opt-in.
   Uçtan uca kanıt: `tests/oci/test_container_executor_e2e.py`
   (API → runner → konteyner).
3. **SBOM/manifest kaydı:** `scripts/record_image_sbom.py` imaj İÇİNDE koşan
   `pip list` envanterini + imaj kimliğini `artifacts/oci/*.sbom.json` altına
   yazar; `tests/oci/test_image_sbom.py` kaydın canlı imajla aynı olduğunu ve
   pinli SDK'nın gerçekten kurulu olduğunu doğrular.
4. **Çok-süreçli kanıt (kuyruk tarafı):** `test_postgres_queue_multiprocess.py`
   4 ayrı OS process'inin 8 işi çift kiralamadan tamamladığını kalıcı
   PostgreSQL'de kanıtlar.

**Üçüncü güncelleme (2026-12-03) — katalog tam duruma geldi:**

5. **9/10 framework gerçek SDK orkestrasyonu + izole imaj:** crewai, agno,
   llama-agents (llama-index-workflows), microsoft-af, openai-agents,
   pydantic-ai ve smolagents kendi İZOLE köprü venv'lerinde
   (`benchmarks/bridges/<fw>`, framework başına uv.lock) GERÇEK SDK
   orkestrasyonuyla koşar; her biri için imaj üretildi. 9 imajın tamamı
   gerçek bir yerel OCI registry'ye (arena-registry, 127.0.0.1:5555) push
   edildi ve `manifest.yaml` `image_digest` alanları ARTIK GERÇEK push
   digest'lerini taşır; `lockfile_sha256` her framework'ün kendi köprü
   lockfile'ının hash'idir. mastra (TypeScript) Dördüncü güncellemeyle
   (aşağıda) KENDİ Node köprüsüyle eklendi — katalog 10/10'a tamamlandı.
6. **Ölçüm (göstergelik):** tek makinede langgraph × 3 tekrar, mock
   sağlayıcı: venv backend medyan ~17.3 sn (yayılım 15.8–38.3), OCI backend
   medyan ~4.7 sn (4.6–5.3). Elma-armut notu: venv Python 3.14, konteyner
   Python 3.12. Karar girdisi olarak kaydedildi
   (`artifacts/oci/backend_overhead.json`); benchmark İDDİASI DEĞİLDİR.
7. **Varsayılan backend kararı: `oci` (çevrildi).** Gerekçe: 9 imaj yerelde
   hazır + push'lu, izolasyon bayrakları testlerle kanıtlı, koşum gecikmesi
   cezası ölçülmedi. Güvenlik: Docker/imaj yoksa koşum SAHTE `sdk-oci`
   OLMADAN dürüst gerekçeyle venv'e düşer — varsayılanın çevrilmesi bu
   mekanizma sayesinde güvenlidir (`test_default_backend_attempts_container_
   and_falls_back_honestly`). `venv` isteyen `ARENA_SDK_BACKEND=venv` der.
   Kuyruk modu (`ARENA_EXPERIMENT_SCHEDULER=queue`) ise hâlâ opt-in kalır:
   tam mod PostgreSQL gerektirir, varsayılan geçiş PG'yi paketleme kararıyla
   birlikte yapılır (ADR-0012).

**Dördüncü güncelleme (2026-12-03) — 10/10: mastra (TypeScript) köprüsü:**

8. **mastra Node köprüsü (gerçek SDK orkestrasyonu):**
   `benchmarks/bridges/mastra/node_bridge.mjs` stdin'e tek satır JSON görev
   alır, stdout'a JSONL olay akışı + `sdk_run_summary` yazar — Python
   köprüleriyle BİREBİR protokol. Orkestrasyon GERÇEK mastra Workflow'dur
   (`createWorkflow`/`createStep`; adımlar `read_documents` →
   `identify_conflicts` → `generate_report`); model mock'tur (`ai@5.0.295
   MockLanguageModelV2`, ağ yok, dürüst `usage_source: mock`). Tüm public
   fixture'larda (`doc-review` + `doc-review-logistics`) Node çıktısı Python
   köprüsüyle bayt düzeyinde eşittir — token sayıları dahil (js-tiktoken
   `o200k_base` ≡ Python tiktoken). Sürüm dürüstlüğü: `@mastra/core` 1.87.0
   exact pin (npm latest; 1.86.0 npm'de gerçek bir yayın olsa da köprü
   1.87.0 koşuyor — beyan ölçülene çekildi, manifest
   `release_version: "1.87.0"`).
9. **İmaj + registry + SBOM:** `docker/worker-mastra.Dockerfile`
   (node:24-slim; `npm ci` — lock'suz fallback YOK, lock senkron değilse
   build bilinçli olarak başarısız; non-root 65534, `HOME=/tmp`,
   `MASTRA_TELEMETRY_DISABLED=1`) yerel registry'ye push edildi; manifest
   `image_digest` GERÇEK push digest'idir, `lockfile_sha256` npm
   `package-lock.json` sha256'sıdır. SBOM envanteri npm-temellidir
   (`inventory_source: "npm ls --depth=0 --json"`, `pinned_match: true`);
   izolasyon testleri (`tests/oci/test_worker_image.py`) artık 10 imaja
   parametrik.
10. **Kanıt:** `tests/api/test_pilot_sdk_bridge.py` 14 case (mastra dahil;
    Node ortamı yoksa dürüst skip); `tests/oci` 10 imaj smoke + e2e + SBOM;
    10/10 gerçek SDK koşum demosu `artifacts/oci/all_ten_demo.json` (her
    framework `execution_mode: sdk`, `conflict_count: 2`, kendi sürümü —
    mastra 1.87.0).

Dürüst kalan boşluklar: registry hâlâ YERELDİR (kimlik doğrulamalı dış
registry + CI push ayrı iş); SBOM kaydı SPDX/CycloneDX şemasında değildir;
capability değerleri `declared` (SDK entegrasyonu orkestrasyonu kanıtlar,
yetenek beyanlarının platform doğrulamasını değil).

## Bağlam
Farklı Python paketleri (örn. LangGraph ve CrewAI) bağımlılık çakışması yaşar ve çalıştırılan aday kodlarının sisteme zarar vermemesi gerekir.

## Karar
Her framework ayrı bir OCI (Docker) container image'ı olarak paketlenir. Image'lar non-root kullanıcı, salt-okunur dosya sistemi ve `internal: true` sandbox ağı ile çalıştırılır. Sürümler `manifest.yaml` dosyasında OCI digest ile sabitlenir.

## Sonuçlar
- **Olumlu:** Bağımlılık çakışması önlenir; güvenlik yalıtımı sağlanır.
- **Olumsuz:** Image boyutu ve build süresi yönetimi gerektirir.
