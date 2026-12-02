# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versioning follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

> Türkçe sürüm bu dosyanın en altındadır. · *The Turkish version is at the bottom of this file.*

## [Unreleased]

### Added

- **PostgreSQL kalıcı iş kuyruğu (ADR-012) gerçek sunucuya karşı test edildi:** `SqlalchemyJobQueue` — atomik `FOR UPDATE SKIP LOCKED` lease, heartbeat, idempotent enqueue, max-attempts retry + kalıcı `last_error`, priority sıralaması; eşzamanlı worker'ların aynı işi kiralamadığı gerçek PostgreSQL 17 entegrasyon testiyle kanıtlandı (sunucu yoksa testler dürüstçe skip). `arena-controller[postgres]` opsiyonel extra; InMemory kuyruk sıfır bağımlılıkla sürüyor. Tablo şeması `apps/api::JobModel` ile paylaşımlı (checkfirst).
- **Yönetici-yetkisiz ortam zinciri:** arena'nın kendi PostgreSQL 17 konteyneri kullanıcı düzeyinde Docker ile koşar (arena-pg, 127.0.0.1:5433); DB arşivi ve kuyruk testleri bu gerçek sunucuya karşı doğrulandı (JSONB sorguları dahil).
- **Gerçek SDK koşumu (langgraph & google-adk artık "gerçekten koşuyor"):** pilot venv'inde (`benchmarks/pilot`) bir alt-süreç köprüsü (`benchmarks/pilot/sdk_bridge.py` + `apps/api .../sdk_executor.py`) gerçek framework paketlerini import eder ve adayın pipeline adımlarını gerçek SDK orkestrasyonuyla yürütür (köprü event akışı + `sdk_run_summary`: sürümler/import süresi/usage). Yürütme modu dürüst etiketlenir: `execution_mode: "sdk"` vs `"reference"`; ortam hazır değilse koşum `sdk.fallback` olayı + gerekçeyle referans yolda sürer ve asla "sdk" gibi gösterilmez. `ARENA_SDK_EXECUTION=off` SDK yolunu tamamen kapatır; manifest'lerde langgraph/google-adk artık `simulation: sdk-integration` (gerçek koşum kanıtı: `tests/api/test_pilot_sdk_bridge.py` — gerçek langgraph 1.0.5 + google-adk 1.20.0 koşumları). Web UI aday kartlarında "⚙ SDK koşumu" rozeti + gerçek sürüm etiketleri gösterir.
- **Maliyet ölçümü (katalog tahmini, dürüst sınırlarla):** yeni `pricing.py` yerleşik yaklaşık katalog (as_of 2025-12-01) + `ARENA_MODEL_PRICES` override merge; ledger `record_request` güvenilir token kaynaklarında (`provider_reported`/`derived`) USD tahmini doldurur (`cost_source: catalog_estimate`), mock/estimated kaynaklar ve bilinmeyen modeller maliyeti açıkça `null` bırakır (`unavailable`/`partial_coverage` — uydurma toplam yok). API, comparison ve rapor çıktılarına Cost sütunu/alanları eklendi; mock kaynak için "tahmin içermez" yalanı kaynağa-dürüst notlara çevrildi.
- **Aspect bazlı F1 (sayı-proxy'nin ötesi):** `match_conflict_aspects()` etiketli aspect'leri tahminin aspect/detail metinleriyle deterministik eşleştirir; `score_output` artık gerçek precision/recall/F1 üretir (`match_mode: "aspect"`), aspect listesi olmayan çıktılar sayı-proxy'ye düşer ve bu açıkça raporlanır. Fixture ikinci held-out örnekle (`held-out/eval2.txt`) ve aspect etiketleriyle genişletildi.
- **sampleCount fiilen uygulandı:** `plan_sample_selection()` held-out örneklerinden gerçek seçim yapar (aşım durumunda dürüst notla), `score_output` çok örnekli ortalama (`sample_scores`) döndürür; aday kaydında `evaluation.sample_selection` alanı gerçek seçimi belgeler.
- **Contracts kod üretimi gerçek oldu:** `scripts/generate_contracts.py` 10 JSON şemadan `packages/contracts/typescript/src/generated.ts` (arayüzler + birleşimler) ve `packages/contracts/python/src/arena_contracts/generated.py` (TypedDict/Literal) üretir — deterministik çıktı, `make contracts` / `scripts/generate-contracts.ps1` artık gerçekten üretir (yalnız doğrulama değildi); drift kilidi `tests/contract/test_generated_contracts.py` bayt-bayt eşliği doğrular. Üretici şemaların kullanılan alt kümesini destekler; bilinmeyen yapıda sessiz yanlış tip yerine HATA verir.
- **Ölü kod hayata geçirildi / dürüst temizlik:** `TokenBudgetManager` canlıya bağlandı (koşum kapsamında rezerve→çağrı→settle; aşım `RUN_TOKEN_BUDGET_EXCEEDED` non-retryable; `ARENA_RUN_TOKEN_BUDGET`, 0=kapalı); `ARENA_LOG_FILE` ile kalıcı JSONL log sink'i (redaksiyonlu) eklendi; SQLAlchemy/PostgreSQL şeması `db.archive.py` ile gerçek arşiv yoluna bağlandı (`ARENA_DATABASE_URL`/`DATABASE_URL`; SQLite yerelde uçtan uca testli, `/readyz` arşiv durumunu dürüstçe raporlar, arşiv hatası koşuyu asla etkilemez).
- **Kaldırıldı (güvenlik):** `SecretStore` silindi — kod hiçbir yere bağlı değildi ve sabit-kodlanmış "varsayılan master key" (depo public'i sayılır) ile AES-256-GCM sahte güvenlik yanılsaması sunuyordu; gerçek gizli yönetimi gelecekte gerçek anahtar yönetimiyle tasarlanacaktır.

- **Design & criteria agent (resident reviewer):** new `POST /v1/task-design/assist` endpoint hosts a senior-designer agent inside the problem-definition and acceptance-criteria steps. It audits the task objective, draft workflow and draft criteria questions, returns a verdict (`good` / `improve`), concrete Turkish critique bullets and — when warranted — a complete improved draft. The web UI surfaces it as an "Agent İncelemesi" panel in steps 1 and 3; applying a suggestion is always user-owned ("Öneriyi Uygula").
- **Project-specific questions without an AI provider:** `POST /v1/task-design` accepts `allow_fallback`; when the design provider is unconfigured it now returns a deterministic draft (`source: "heuristic"`) whose 10 questions are woven from the user's own task vocabulary (salient terms and quoted phrases extracted from the objective and context) instead of a generic canned set. The 503 contract is preserved when the flag is absent.
- **Domain-expert review of produced frameworks:** during `POST /v1/experiments/{id}/build` every candidate's produced worker code is audited by a second, domain-expert agent against the approved requirements (objective, scope answers, acceptance rule, benchmark plan). Reviews carry a verdict, severity-ranked findings and a requirement-coverage table; a `blocker` verdict triggers exactly one repair round (findings are fed back to the production agent, the output is re-validated and re-reviewed). Results land on the candidate record (`expert_review`), in the event stream (`build.expert_review`) and in the build summary; without a provider the review is honestly reported as unavailable.
- **Explicit acceptance-criteria approval (onay = kriter onayı):** `POST /v1/specs/{id}/approve` now accepts the criteria subset the user confirmed; a mismatch with the stored spec is rejected (`CRITERIA_MISMATCH`), the approval records a `criteria_hash`, and opening an experiment whose criteria drifted after approval is refused (`CRITERIA_STALE`, 409). The web criteria step gained a structured "Onaylanacak Kabul Kriterleri" summary card and a required confirmation checkbox before the arena can launch.

### Changed

- **Build-time production grounded in the full spec:** the agent that produces each framework's worker code now receives the complete approved requirements context (scope answers, task flow, benchmark plan, acceptance rule, upload filenames) instead of only the objective string; the skill-pack prompt states plainly that the output is the real pipeline that will run and be reviewed.
- **Honest run-positioning note:** the execution arena disclaimer now distinguishes runs executed with agent-produced framework-specific worker code from reference-skeleton runs, and candidate rows show "ajan üretimi" / "uzman onaylı" / "revizyon geçti" badges with the expert review card in the detail pane.

### Fixed

- **Honesty audit — measurements & claims now match reality:**
  - `/v1/frameworks/{id}/verify` no longer claims "this verification made real LLM calls" in mock mode: the note is chosen from the *delta's* usage source (new `UsageLedger.delta_totals`), so a mock smoke test honestly reports "mock model ile koştu — gerçek LLM çağrısı yapılmadı".
  - The mock provider's token counts are no longer fabricated "exact measured" numbers: prompt/completion tokens are approximated with the BPE tokenizer (word-count fallback) instead of fixed 25/5 constants, and the usage source is now the honest `mock` (not `measured`) — mock runs report `exact: false` everywhere (API, comparison, rankings). The `measured` enum value remains for legacy records.
  - Export packages no longer advertise "runs with an external API key": the exported README describes the offline stand-in shim truthfully and how to wire a real provider via `WorkerProtocol.complete`; the broken `pip install <framework_id>` line (framework ids are not PyPI names) was removed, and the docker-compose placeholder env vars are marked as not-yet-read.
  - Framework manifests no longer show placeholder OCI digests (e.g. the empty-string SHA-256) and lockfile hashes as if they were pins: the fields are explicitly cleared, and the SBOM claim is honestly `scan_status: not_scanned` (schema enum extended) instead of an unverifiable "passed".
  - CLI now honors `ARENA_API_URL` and sends a Bearer token from `ARENA_API_TOKEN` — it previously sent neither, so any token-auth-enabled deployment broke every CLI command.
  - Web UI: an explicit warning band is shown when all candidates ran on the mock model; the run-mode disclaimer is now exact for mixed groups (partial agent-produced code) and for candidates whose expert review could not run; the "kesin token" blanket claim was softened and approximate totals get a "~" marker; the "revizyon geçti" badge became "revizyon gerektirdi" (`needs_revision` without a successful repair round must not read as "repaired"); the Framework Hub "Performans Profili" bars are labeled as catalog profiles, not measured values; exporter badges no longer promise an unconditional "Isolation Guarantee".
  - Documentation/status corrections: README "10 tabs" → the 5 real pages; `make contracts` described as validation-only (no code generation yet); the stale live-test note about silent model-default fallback was aligned with the current fail-loud behavior; `/v1/system/status` `executor` label renamed to `reference-worker-simulation`.

- **Web UI (Lumen theme-following fixes):**
  - FOUC eliminated: `index.html` now reads the theme from `localStorage` and applies `data-theme` before React mounts (first paint now happens with the selected theme; light theme is the default).
  - Amber text contrast on the light theme raised to WCAG AA: new `--accent-amber-ink` token (light: `#A56300` ≈ 4.5:1+, dark: `#FDD663` unchanged); 14 `THEME.amber` text/graphic usages bound to this token.
  - Undefined `var(--accent)` fallback (`TaskQuestionnaire`) and hard-coded old-palette border colors in the flow editor (`TaskFlowEditor`) moved onto theme tokens.
  - Old palette remnants cleaned up: `.arena-btn` slate/sky/mint hexes, scrollbar literals and the brand gradient bound to tokens; old `rgba` tints in 10 files migrated to the new `-soft` / `-line` tonal tokens.
- **OpenCode transport transient-404 resilience:** when the model reference returns 404 on the stateless path, the server default is no longer used immediately; the same reference is retried twice (2s/4s backoff) — covering the server occasionally reloading its model registry — and if it still fails, the default is used and the returned model label reflects the actual source.
- **Candidate code snapshot consistency:** `experiments.start()` refreshes the candidate's `code` field from the current skeleton on disk at the start of every run; inconsistency between stale snapshots left over from an earlier run and the event stream is prevented.

### Changed

- **Live test report (round 3) clarified:** a re-run of `exp_01M88V9T1D5WCQGPQXVYZ3QYXE` was documented; "completed" = orchestration finished, **acceptance threshold not passed** (conflict_F1 0.80 < spec threshold 0.90 → all three candidates `eligible: false`, excluded from ranking per ADR-007).

## [0.2.0] - 2026-11-25

### Changed

- **Worker skeletons connected to the real LLM:** the 10 framework skeletons (`runtimes/*/skeleton`) now execute their LLM steps against the real provider through the Model Gateway; they fall back to the deterministic MockProvider when `ARENA_PROVIDER_API_KEY` is undefined.
- **uv workspace fixes:** uv workspace / lockfile alignment fixes (pyproject configuration including `uv.lock`).
- **Watchdog / cancel fixes:** bugs in the builder watchdog and the experiment cancellation flow were resolved.

### Added

- **Exact token telemetry (ADR-0006):** token values now come from the canonical Model Gateway usage ledger rather than estimates. The new `arena_gateway.runtime.ModelGateway` records every physical LLM request in the ledger with provider-reported token counts; `WorkerProtocol.complete()` lets workers execute their LLM steps through this gateway and writes exact usage into the stream via the `model.completion` event. All 10 framework skeletons were updated to make real gateway calls and the `estimate_tokens` heuristic was removed; a candidate's `usage` record is now reported with the `provider_reported` source and a `prompt_tokens` / `completion_tokens` / `requests` breakdown. UI labels show the ledger record instead of "estimated".
- **tiktoken token counting:** for providers that do not report usage, the `arena_gateway.domain.token_counter` module was added; token counts are derived from the exact wire payload via tiktoken's `o200k_base` BPE encoding instead of the `chars/4` heuristic (falling back to the heuristic only when tiktoken is unavailable).
- **OpenCode transport:** `services/model_gateway/src/arena_gateway/adapters/opencode_provider.py`: an alternative transport that routes completions through the OpenCode (ivmeX) server's one-shot generate endpoint over HTTP Basic auth; selected with `ARENA_PROVIDER_TRANSPORT=opencode` and configured via `ARENA_PROVIDER_OPENCODE_USER` and `ARENA_PROVIDER_OPENCODE_PROVIDER_ID`.
- **One-click launcher (`run_system.bat`):** a one-click runner for Windows that configures `PYTHONPATH` for every kernel, contract, SDK and service, starts the FastAPI API server (port 8080) and the Vite web UI server (port 3000) in the background, and opens the browser directly at `http://localhost:3000`.
- **Polished, minimalist, high-quality web UI:** `apps/web`: a fully integrated modern interface covering all 10 tabs from plan §13 (`Overview`, `Task Studio`, `Pipeline Designer`, `Framework Hub`, `Development Studio`, `Execution Arena`, `Telemetry Center`, `Evaluation Center`, `Comparison Lab`, `Project & Exporter`) plus the reference visual designs (`01-live-pipeline`, `02-agent-communication`, `03-capability-matrix`, `04-recommendation-arena`), with dark mode (`#090d12`), interactive weight sliders and dynamic SVG visualizations.
- **Live benchmark orchestration demo:** `scripts/demo_benchmark.py`: an end-to-end demo that runs every step in a terminal with one command — from TaskSpec approval through 10 framework runs, usage-ledger reconciliation, the ADR-007 recommendation engine and the ADR-009 secret-free export.
- **Live model gateway provider:** `services/model_gateway/src/arena_gateway/adapters/litellm_provider.py`: an adapter that talks to live OpenAI/LiteLLM-compatible LLM endpoints, measures latency and counts tokens.
- **Interactive web UI:** `apps/web`: Task Studio (interactive TaskSpec creation with hash locking), Framework Registry (validation status for the 10 frameworks), Recommendation Arena (ranking with live weight sliders) and Artifact Exporter (standalone project package download) screens.
- **10 framework runtimes & conformance:** manifests and native skeleton implementations completed for all 10 frameworks in the catalog (`langgraph`, `google-adk`, `microsoft-af`, `openai-agents`, `crewai`, `agno`, `pydantic-ai`, `llama-agents`, `smolagents`, `mastra`). All 10 frameworks pass the `tests/contract/worker_conformance` test suite.
- **Shared Tool SDK:** `packages/shared-tool-sdk` (`arena-shared-tool-sdk`): a wrapper that converts the shared `ToolContract` definitions into OpenAI/FunctionTool primitives and validates ACLs.
- **Extended REST API:** `apps/api`: framework listing and validation (`/v1/frameworks`), experiment creation with an approved spec, candidate generation for the 10 frameworks (`/build`), benchmarking (`/comparison`), user-weighted recommendation ranking (`/rankings`) and standalone export download (`/exports`) endpoints.
- **Arena CLI:** `apps/cli` (`arena-cli`): a command-line interface with `arena --version`, `arena frameworks` and `arena validate-spec`.
- **F0 Foundation:** uv/pnpm monorepo skeleton, ADRs 0001–0016, 10 JSON Schema contracts, `arena-kernel` (ULID, clock, errors, hashing, log redaction), `apps/api` (FastAPI app factory, error/correlation middleware), Postgres DB models and the first Alembic migration, state machines, a lease-based job queue, the `apps/web` shell (10 page routes), the compose core profile and the CI/Security GitHub Actions workflows.
- **F1 Single Model Core:** `services/model_gateway` (AES-256-GCM secret store, model-lock policy engine, atomic token budget manager, usage ledger preventing double counting, MockProvider), `services/tool_broker` (shared tool broker and ACL enforcement).
- **F2 Pilot Runtimes:** `packages/worker-sdk/python` (stdio JSONL transport protocol), `registry/framework-catalog.yaml` with 10 frameworks, LangGraph and Google ADK manifests and skeleton pipelines, worker conformance test suite.
- **F3 Builder & Requirements:** `services/builder` (Clarifier engine, a Security Watchdog blocking prompt injection and unsafe code, a Coding Harness with a test-and-repair loop).
- **F4–F7 Telemetry, evaluation, recommendation and hardening:** `services/telemetry` (idempotent event store), `services/evaluation` (hard-gate evaluation engine), `services/recommendation` (ADR-007 hard eligibility gate and weighted recommendation engine), `services/artifact_exporter` (ADR-009 secret-free standalone project export).
- Technical Development Plan and phase-by-phase Build Plan (`docs/plans/`).
- Repo hygiene files: README, LICENSE, CONTRIBUTING, SECURITY, CHANGELOG, `.editorconfig`, `.gitattributes`, `.gitignore`.

---

## Türkçe

Bu projedeki tüm önemli değişiklikler bu dosyada belgelenir.

Biçim [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) standardına, sürümleme [Semantic Versioning](https://semver.org/spec/v2.0.0.html) kurallarına uyar.

## [Unreleased]

### Added

- **Tasarım & kriter ajanı (yerleşik inceleyici):** yeni `POST /v1/task-design/assist` uç noktası, kullanıcının sorunu tanımladığı ve çözümün kurgulandığı alanda bir "senior tasarımcı" ajanı devreye alır. Görev tanımını, taslak akışı ve taslak kriter sorularını denetler; `good` / `improve` yargısı, somut Türkçe eleştiri maddeleri ve gerektiğinde geliştirilmiş tam taslak döndürür. Web arayüzünde 1. ve 3. adımlarda "Agent İncelemesi" paneli olarak görünür; uygulama daima kullanıcıya aittir ("Öneriyi Uygula").
- **AI sağlayıcısı olmadan görev-özgü sorular:** `POST /v1/task-design` artık `allow_fallback` kabul eder; sağlayıcı yapılandırılmamışken 503 yerine deterministik bir taslak (`source: "heuristic"`) döner — 10 soru, görev metninden ve bağlamdan çıkarılan belirgin terimlerle kullanıcının kendi sözlüğüyle kurulur (jenerik kalıp değil). Bayrak yokken eski 503 sözleşmesi korunur.
- **Üretilen framework'lere alan-uzmanı incelemesi:** `POST /v1/experiments/{id}/build` sırasında her adayın üretilen işçi kodu, ikinci bir alan-uzmanı ajan tarafından onaylı gereksinimlere göre denetlenir (amaç, kapsam yanıtları, kabul kuralı, benchmark planı). İnceleme; yargı, önem dereceli bulgular ve gereksinim karşılama tablosu döndürür; `blocker` yargısı tam olarak bir düzeltme turunu tetikler (bulgular üretim ajanına geri beslenir, çıktı yeniden doğrulanır ve yeniden inceletilir). Sonuçlar aday kaydına (`expert_review`), olay akışına (`build.expert_review`) ve build özetine yazılır; sağlayıcı yoksa inceleme dürüstçe "yapılamadı" olarak raporlanır.
- **Açık kabul kriteri onayı (onay = kriter onayı):** `POST /v1/specs/{id}/approve` artık kullanıcının onayladığı kriter kümesini de kabul eder; şartnamedeki kümeyle uyuşmazsa onay reddedilir (`CRITERIA_MISMATCH`), onay bir `criteria_hash` kaydeder ve onaydan sonra kriterleri değişen şartnamede deney açılmaz (`CRITERIA_STALE`, 409). Web kriter adımına yapılandırılmış "Onaylanacak Kabul Kriterleri" özet kartı ve arena başlatılmadan zorunlu onay kutusu eklendi.

### Changed

- **Üretim artık tam şartname bağlamıyla:** her framework'ün işçi kodunu üreten ajan artık yalnızca amaç metnini değil, onaylı gereksinimlerin tamamını alır (kapsam yanıtları, görev akışı, benchmark planı, kabul kuralı, yüklenen belge adları); beceri paketi istemi, çıktının koşulacak ve uzman ajanca denetlenecek gerçek pipeline olduğunu açıkça belirtir.
- **Dürüst koşum konumlandırması:** çalıştırma arenası notu, koşumların ajanla üretilen framework'e özel işçi koduyla mı yoksa referans iskeletle mi yürütüldüğünü ayrıştırır; aday satırlarında "ajan üretimi" / "uzman onaylı" / "revizyon geçti" rozetleri ve detay bölmesinde uzman inceleme kartı gösterilir.

### Fixed

- **Dürüstlük denetimi — ölçümler ve beyanlar artık gerçeği söylüyor:**
  - `/v1/frameworks/{id}/verify` mock modda artık "gerçek LLM çağrıları yaptı" DEMİYOR: not, delta penceresinin (yeni `UsageLedger.delta_totals`) kullanım kaynağına göre seçilir — mock smoke testi dürüstçe "mock model ile koştu — gerçek LLM çağrısı yapılmadı" der.
  - Mock sağlayıcının token sayaçları artık uydurma "kesin ölçüm" değil: sabit 25/5 yerine BPE tokenlaştırıcıyla yaklaşık sayım (tokenlaştırıcı yoksa kelime sayımı) ve kullanım kaynağı dürüstçe `mock` (eski adıyla `measured`) — mock koşular her katmanda `exact: false` raporlar. `measured` enum değeri eski kayıtlar için korunur.
  - Dışa aktarım paketleri artık "harici API anahtarıyla çalışır" vaadi vermiyor: README offline stand-in shim'i ve gerçek sağlayıcıyı `WorkerProtocol.complete` üzerinden bağlama yolunu anlatır; kırık `pip install <framework_id>` satırı (framework id'leri PyPI adı değil) kaldırıldı, docker-compose yer tutucu env'leri "henüz okunmuyor" diye işaretlendi.
  - Framework manifest'leri artık yer tutucu OCI digest'lerini (boş string'in SHA-256'sı gibi) ve lockfile hash'lerini pin gibi göstermiyor: alanlar bilinçli olarak boşaltıldı, SBOM iddiası doğrulanamaz "passed" yerine dürüst `scan_status: not_scanned` (şema enum'u genişletildi).
  - CLI artık `ARENA_API_URL`'i dinler ve `ARENA_API_TOKEN` ile Bearer başlığı gönderir — daha önce ikisini de yapmadığı için token-auth açık dağıtımlarda her CLI komutu 401 alıyordu.
  - Web arayüzü: tüm adaylar mock model ile koştuğunda açık uyarı bandı gösterilir; koşum dürüstlük notu karışık gruplar (kısmi ajan üretimi) ve incelemesi yapılamayan adaylar için TAM OLARAK doğru cümleyi seçer; "kesin token" genel iddiası yumuşatıldı ve yaklaşık toplamlara "~" işareti geldi; "revizyon geçti" rozeti "revizyon gerektirdi" oldu (düzeltme turu başarısızsa/geçmediyse "geçti" iması yanıltıcıydı); Framework Hub "Performans Profili" çubukları katalog profili olarak etiketlendi (ölçüm değildir); dışa aktarım rozetleri koşulsuz "İzolasyon Garantisi" vaadi yapmıyor.
  - Doküman/durum düzeltmeleri: README "10 tabs" → gerçek 5 sayfa; `make contracts` yalnızca doğrulama yapıyor (kod üretimi henüz yok); canlı-test notundaki eski "sessiz varsayılana düş" anlatımı güncel fail-loud davranışıyla hizalandı; `/v1/system/status` `executor` etiketi `reference-worker-simulation` oldu.

- **Web UI (Lumen teması takip düzeltmeleri):**
  - FOUC giderildi: `index.html` artık React mount olmadan önce `localStorage`'dan temayı okuyup `data-theme` uyguluyor (ilk boyama artık seçili temayla yapılıyor; varsayılan açık tema).
  - Açık temada amber metin kontrastı WCAG AA'ya getirildi: yeni `--accent-amber-ink` token'ı (açık: `#A56300` ≈ 4.5:1+, koyu: `#FDD663` değişmedi); 14 `THEME.amber` metin/grafik kullanımı bu token'a bağlandı.
  - Tanımsız `var(--accent)` fallback'i (`TaskQuestionnaire`) ve akış editöründeki sabit eski-palet kenar renkleri (`TaskFlowEditor`) tema token'larına taşındı.
  - Eski palet kalıntıları temizlendi: `.arena-btn` slate/sky/mint hex'leri, scrollbar literalleri ve brand gradyanı token'lara bağlandı; 10 dosyadaki eski `rgba` tint'leri yeni `-soft` / `-line` tonal token'larına taşındı.
- **OpenCode transport geçici 404 dayanıklılığı:** Stateless yolda model referansı 404 döndüğünde artık anında sunucu-varsayılanına düşülmüyor; aynı referans 2 kez (2s/4s backoff) yeniden deneniyor (sunucunun ara sıra model kaydını yeniden yüklemesi senaryosu), hâlâ çözülmezse varsayılana düşülüyor ve dönen model etiketi gerçek kaynağı yansıtıyor.
- **Candidate kod snapshot tutarlılığı:** `experiments.start()` adayın `code` alanını her koşum başında diskteki güncel skeleton'dan tazeliyor; eski koşumdan kalan bayat snapshot ile event akışı arasındaki tutarsızlık önlendi.

### Changed

- **Canlı test raporu (Tur 3) netleştirildi:** `exp_01M88V9T1D5WCQGPQXVYZ3QYXE` yeniden koşumu belgelendi; "completed" = orkestrasyon tamam, **kabul eşiği geçilmedi** (conflict_F1 0.80 < spec eşiği 0.90 → üç aday da `eligible: false`, ADR-007 gereği ranking'e giremez).

## [0.2.0] - 2026-11-25

### Changed

- **Worker skeleton'ları gerçek LLM'e bağlandı:** 10 framework skeleton'ı (`runtimes/*/skeleton`) LLM adımlarını artık Model Gateway üzerinden gerçek provider'a yürütüyor; `ARENA_PROVIDER_API_KEY` tanımlı değilse deterministik MockProvider'a düşüyor.
- **uv workspace düzeltmeleri:** uv workspace / lockfile hizalama düzeltmeleri (`uv.lock` dahil pyproject yapılandırması).
- **Watchdog / cancel düzeltmeleri:** builder watchdog ve deney iptal akışındaki hatalar giderildi.

### Added

- **Kesin Token Telemetrisi (ADR-0006):** Token değerleri artık tahmin değil, kanonik Model Gateway usage ledger'ından gelir. Yeni `arena_gateway.runtime.ModelGateway` her fiziksel LLM isteğini provider-reported token sayısıyla ledger'a kaydeder; `WorkerProtocol.complete()` işçilerin LLM adımlarını bu gateway üzerinden yürütür ve `model.completion` olayıyla kesin kullanımı akışa yazar. 10 framework skeleton'ı gerçek gateway çağrısı yapacak şekilde güncellendi, `estimate_tokens` sezgisel tahmini kaldırıldı; aday `usage` kaydı artık `prompt_tokens` / `completion_tokens` / `requests` kırılımıyla `provider_reported` kaynağıyla raporlanır. UI etiketleri "tahmin" yerine ledger kaydını gösterir.
- **tiktoken token sayımı:** Usage raporlamayan provider'lar için `arena_gateway.domain.token_counter` modülü eklendi; `chars/4` sezgisel tahmini yerine tiktoken `o200k_base` BPE encoding'i ile tel payload üzerinden türetilmiş token sayımı (tiktoken yoksa sezgisel tahmine yavaş geçiş).
- **OpenCode transport:** `services/model_gateway/src/arena_gateway/adapters/opencode_provider.py`: OpenCode (ivmeX) sunucusunun one-shot generate uç noktası üzerinden HTTP Basic auth ile completion yönlendiren alternatif transport; `ARENA_PROVIDER_TRANSPORT=opencode` ile seçilir, `ARENA_PROVIDER_OPENCODE_USER` ve `ARENA_PROVIDER_OPENCODE_PROVIDER_ID` ile yapılandırılır.
- **Tek Tıkla Başlatma Betiği (`run_system.bat`):** Windows ortamında tüm kernel, sözleşme, SDK ve servislerin `PYTHONPATH` konfigürasyonunu otomatik ayarlayan, FastAPI API sunucusunu (port 8080) ve Vite Web UI sunucusunu (port 3000) arka planda başlatan ve tarayıcıyı doğrudan `http://localhost:3000` adresine yönlendiren tek tıkla çalıştırma aracı.
- **Şık, Minimalist ve Yüksek Kaliteli Web Arayüzü:** `apps/web`: Planın §13 bölümündeki 10 sekmenin tamamını (`Overview`, `Task Studio`, `Pipeline Designer`, `Framework Hub`, `Development Studio`, `Execution Arena`, `Telemetry Center`, `Evaluation Center`, `Comparison Lab`, `Project & Exporter`) ve referans görsel tasarımlarını (`01-live-pipeline`, `02-agent-communication`, `03-capability-matrix`, `04-recommendation-arena`) içeren, karanlık mod (`#090d12`), interaktif ağırlık kaydırıcıları ve dinamik SVG görselleştirmeleri barındıran tam entegre modern arayüz.
- **Canlı Benchmark Orkestrasyon Demosu:** `scripts/demo_benchmark.py`: TaskSpec onayından 10 framework çalıştırmasına, usage ledger mutabakatından ADR-007 öneri motoru ve ADR-009 secret-free export'a kadar tüm adımları tek komutla terminalde çalıştıran uçtan uca demo.
- **Canlı Model Gateway Provider'ı:** `services/model_gateway/src/arena_gateway/adapters/litellm_provider.py`: Canlı OpenAI/LiteLLM uyumlu LLM uç noktalarıyla konuşan, gecikme ölçen ve token hesaplayan adaptör.
- **Etkileşimli Web Arayüzü:** `apps/web`: Task Studio (interaktif TaskSpec oluşturma ve hash kilitleme), Framework Registry (10 framework doğrulama durumu), Recommendation Arena (canlı ağırlık kaydırıcıları ile sıralama) ve Artifact Exporter (bağımsız proje paketi indirme) ekranları.
- **10 Framework Runtimes & Conformance:** Katalogdaki 10 framework'ün tamamı için manifest ve native skeleton uygulamaları tamamlandı (`langgraph`, `google-adk`, `microsoft-af`, `openai-agents`, `crewai`, `agno`, `pydantic-ai`, `llama-agents`, `smolagents`, `mastra`). 10 framework'ün tümü `tests/contract/worker_conformance` test suite'inden geçti.
- **Shared Tool SDK:** `packages/shared-tool-sdk` (`arena-shared-tool-sdk`): Ortak `ToolContract` tanımlarını OpenAI/FunctionTool primitive'lerine dönüştüren ve ACL doğrulayan sarmalayıcı.
- **Genişletilmiş REST API:** `apps/api`: Framework listesi ve doğrulama (`/v1/frameworks`), onaylı spec ile deney oluşturma, 10 framework için aday üretimi (`/build`), kıyaslama (`/comparison`), kullanıcı ağırlıklı öneri sıralaması (`/rankings`) ve bağımsız export indirme (`/exports`) uç noktaları.
- **Arena CLI:** `apps/cli` (`arena-cli`): `arena --version`, `arena frameworks`, `arena validate-spec` komut satırı arayüzü.
- **F0 Foundation:** uv/pnpm monorepo iskeleti, ADR 0001–0016, 10 adet JSON Schema sözleşmesi, `arena-kernel` (ULID, clock, errors, hashing, log redaction), `apps/api` (FastAPI app factory, error/correlation middleware), Postgres DB modelleri ve ilk Alembic migration'ı, state machine'ler, lease tabanlı job kuyruğu, `apps/web` kabuğu (10 sayfa rotası), compose core profili ve CI/Security GitHub Actions iş akışları.
- **F1 Single Model Core:** `services/model_gateway` (AES-256-GCM secret store, model kilidi policy motoru, atomik token bütçe yöneticisi, çift sayımı engelleyen usage ledger, MockProvider), `services/tool_broker` (ortak araç broker'ı ve ACL denetimi).
- **F2 Pilot Runtimes:** `packages/worker-sdk/python` (stdio JSONL taşıma protokolü), 10 framework'lük `registry/framework-catalog.yaml`, LangGraph ve Google ADK manifest ve skeleton pipeline'ları, worker conformance test suite'i.
- **F3 Builder & Requirements:** `services/builder` (Clarifier motoru, prompt injection ve güvensiz kod engelleyici Security Watchdog, Coding Harness ve test-and-repair döngüsü).
- **F4-F7 Telemetri, Değerlendirme, Öneri ve Hardening:** `services/telemetry` (idempotent event store), `services/evaluation` (hard gate değerlendirme motoru), `services/recommendation` (ADR-007 hard eligibility kapısı ve ağırlıklı öneri motoru), `services/artifact_exporter` (ADR-009 secret içermeyen bağımsız proje dışa aktarımı).
- Teknik Geliştirme Planı ve faz faz İnşa Planı (`docs/plans/`).
- Repo hijyen dosyaları: README, LICENSE, CONTRIBUTING, SECURITY, CHANGELOG, `.editorconfig`, `.gitattributes`, `.gitignore`.
