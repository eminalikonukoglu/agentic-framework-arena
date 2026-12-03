# ADR 0004: Runtime isolation and versioned OCI manifests

## Status
Accepted — first REAL prototype landed and the PRODUCTION PATH is open
(updated 2026-12-02, second revision). Current state:

1. **Two images are really built and run:** `docker/worker-langgraph.Dockerfile`
   (langgraph==1.0.5) and `docker/worker-adk.Dockerfile` (google-adk==1.20.0);
   `scripts/build_worker_image.ps1` builds both. The isolation tests
   (`tests/oci/test_worker_image.py`, parametrized over both images,
   honest-skip without Docker/image) execute each worker with
   `--network none`, a read-only root filesystem, non-root user (65534),
   `--cap-drop ALL` and `no-new-privileges`, and verify the JSONL event stream
   + `sdk_run_summary` (a single-SDK image reports ONLY its own pinned
   version; honest `usage_source: mock` while offline).
2. **The main app can now actually schedule workers into containers:** with
   `ARENA_SDK_BACKEND=oci`, `sdk_executor.run_sdk_repetition` executes the run
   inside the isolated image (`container_executor.py`); the run record carries
   `execution_mode: "sdk-oci"` with the image id and isolation note in its
   `sdk` field. When Docker/the image is unavailable the run is NEVER faked as
   OCI — it falls back to the (real) venv SDK path with an honest note, or
   honestly reports unavailable. Default venv path unchanged — OCI is opt-in.
   End-to-end proof: `tests/oci/test_container_executor_e2e.py`
   (API → runner → container).
3. **SBOM/manifest records:** `scripts/record_image_sbom.py` writes the
   in-image `pip list` inventory plus the image id to
   `artifacts/oci/*.sbom.json`; `tests/oci/test_image_sbom.py` verifies the
   record matches the live image and the pinned SDK is really installed.
4. **Multi-process proof (queue side):** `test_postgres_queue_multiprocess.py`
   proves 4 separate OS processes lease and complete 8 jobs with zero
   double-leases in persistent PostgreSQL.

Honest remaining gap: the remaining eight runtimes have no SDK bridge (and
therefore no images); images are not pushed to a registry yet — `manifest.yaml`
`image_digest` stays empty, and the SBOM record is not SPDX/CycloneDX-schema
(it is a minimal verifiable inventory). None of these gaps is ever claimed as
"full isolation" in the product.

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
2026-12-03 üçüncü güncelleme: katalog 9/10, gerçek registry digest'leri,
varsayılan backend kararı). Mevcut durum:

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
   digest'lerini taşır; `lockfile_sha256` bridge venv lock'unun hash'idir.
   mastra (TypeScript) dürüst kapsam dışıdır — uydurulmaz.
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

Dürüst kalan boşluklar: mastra SDK köprüsü yok (TS); registry hâlâ YERELDİR
(kimlik doğrulamalı dış registry + CI push ayrı iş); SBOM kaydı
SPDX/CycloneDX şemasında değildir; capability değerleri `declared` (SDK
entegrasyonu orkestrasyonu kanıtlar, yetenek beyanlarının platform
doğrulamasını değil).

## Bağlam
Farklı Python paketleri (örn. LangGraph ve CrewAI) bağımlılık çakışması yaşar ve çalıştırılan aday kodlarının sisteme zarar vermemesi gerekir.

## Karar
Her framework ayrı bir OCI (Docker) container image'ı olarak paketlenir. Image'lar non-root kullanıcı, salt-okunur dosya sistemi ve `internal: true` sandbox ağı ile çalıştırılır. Sürümler `manifest.yaml` dosyasında OCI digest ile sabitlenir.

## Sonuçlar
- **Olumlu:** Bağımlılık çakışması önlenir; güvenlik yalıtımı sağlanır.
- **Olumsuz:** Image boyutu ve build süresi yönetimi gerektirir.
