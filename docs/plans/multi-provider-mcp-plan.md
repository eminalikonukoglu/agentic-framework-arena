# Plan: Çoklu Sağlayıcı (OpenAI/Codex/Claude/Gemini) + MCP Entegrasyonu

**Tarih:** 2026-12-02 · **Uygulama:** 4 paralel ajan (A1–A4) · **Sahiplik haritası dosya bazlı ayrılmıştır; ajanlar kendi dosyaları dışına YAZMAZ.**

## Hedef

Kullanıcı, repoyu çekip tek komutla kurmalı; LLM sağlayıcısını **ChatGPT (abonelik), Codex (abonelik), OpenAI API, Claude (API + abonelik), Gemini** seçeneklerinden biriyle 1 dakikada yapılandırabilmeli; sistem bir **MCP sunucusu** ile Claude Desktop / Codex / Gemini CLI gibi MCP istemcilerinden sürülebilmeli.

## Kanonik Çevre Değişkeni Sözleşmesi (tüm ajanlar buna uyar — DEĞİŞTİRMEYİN)

```
<PREFIX>_TRANSPORT = openai | anthropic | gemini | opencode | chatgpt-subscription | codex-subscription | claude-subscription
<PREFIX>_API_KEY   = API anahtarı VEYA abonelik transportlarında OAuth token dosyasının YOLU
<PREFIX>_MODEL     = model kimliği (ör. gpt-4.1, claude-sonnet-4-5, gemini-2.5-pro)
<PREFIX>_BASE_URL  = opsiyonel override (her transportun varsayılanı kodda)
<PREFIX>_REQUEST_TIMEOUT_MS = opsiyonel (mevcut davranış korunur)
PREFIX'ler: ARENA_PROVIDER (benchmark), ARENA_DESIGN (tasarım)
```

Abonelik transportları yerel CLI kimlik dosyalarını okur:
- `codex-subscription`: `~/.codex/auth.json` (OAuth access token + expiry) → `chatgpt.com/backend-api/codex/responses`
- `claude-subscription`: `~/.claude/.credentials.json` (OAuth) → `api.anthropic.com/v1/messages` + `anthropic-beta: oauth-*`
- `chatgpt-subscription`: ChatGPT backend `chatgpt.com/backend-api/` (OpenAI oturum token'ı)
- Süre dolmuş token → **net hata** ("`codex login` / `claude login` çalıştırın"), sessiz fallback YOK (mevcut [4-01] ilkesi).

## Ajan Sahiplik Haritası

| Ajan | Sahip olduğu dosyalar | Yasağı |
|---|---|---|
| **A1 Sağlayıcı Adaptörleri** | `services/model_gateway/**`, `.env.example` | main.py, web, cli, README'ye dokunmaz |
| **A2 MCP Sunucusu** | `services/mcp_server/**` (yeni), `pyproject.toml` (yalnız workspace üye satırı) | gateway çekirdeğine dokunmaz; REST API'yi HTTP üzerinden çağırır |
| **A3 Kolay Kurulum** | `apps/cli/**`, `run_system.bat`, `README.md`, `docs/providers.md` (yeni), `compose.yaml` | gateway/factory koduna dokunmaz; A1'in sözleşmesini TÜKETİR |
| **A4 Doğrulama & Testler** | `tests/api/test_provider_matrix.py` (yeni), `services/mcp_server/tests/**` (yeni), `CHANGELOG.md`, `docs/plans/multi-provider-mcp-plan.md` (bu dosya; ilerleme işaretler) | üretim koduna dokunmaz; tam süiti çalıştırıp raporlar |

**Paylaşılan sabitler (henüz yazılmamış kod için):** transport adları yukarıdaki gibidir; `build_provider` A1 tarafından genişletilir (`_KNOWN_TRANSPORTS` ve `_DEFAULT_BASE_URLS`); A3'ün sihirbazı transport listesini `ARENA_KNOWN_TRANSPORTS` env'inden değil **kendi statik listesinden** okur (döngüsel bağımlılık yok).

## A1 — Sağlayıcı Adaptörleri (gateway)
1. `adapters/anthropic_provider.py`: Messages API, `x-api-key` + `anthropic-version`, usage dönüşümü (`input_tokens/output_tokens` → UsageRecord, `provider_reported`), stream şart değil.
2. `adapters/gemini_provider.py`: Generative Language API (`x-goog-api-key`), `generateContent` ↔ messages dönüşümü; alternatif: OpenAI-uyumlu uç + `/v1beta/openai` fallback.
3. `adapters/subscription_providers.py`: üç abonelik transportu — token dosyası okuma, expiry denetimi, net hata mesajları; Codex/ChatGPT `responses` API formatı, Claude OAuth beta başlığı.
4. `factory.py`: transport kaydı + varsayılan URL'ler; `probe()` her adaptörde dürüst (ADR-0005).
5. `pricing.py` + `usage.json` şema uyumu; `.env.example` güncelleme (tüm transportlar örnekli).
6. Birim testleri: `services/model_gateway/tests/unit/` altına mock-httpx ile (ağ çağrısı yok).

## A2 — MCP Sunucusu
1. Yeni paket `services/mcp_server` (`arena_mcp`): stdio + streamable-http transport, Python resmi `mcp` SDK.
2. Araçlar: `list_frameworks`, `create_project`, `create_spec`, `approve_spec`, `create_experiment`, `build`, `run`, `get_status`, `get_events`, `get_results`, `export_report`.
3. Kaynaklar: `arena://experiments/{id}` (durum), `arena://system/health`.
4. Backend: `ARENA_API_URL` (vars. `http://127.0.0.1:8080`) REST çağrıları; API kapalıysa araçlar net hata döner.
5. Kimlik doğrulama: ops. `ARENA_MCP_TOKEN` (bearer) — lokal kullanımda opsiyonel.

## A3 — Kolay Kurulum (pull & run)
1. `arena setup` sihirbazı: sağlayıcı menüsü (ChatGPT abonelik / Codex abonelik / OpenAI API / Claude API / Claude abonelik / Gemini / OpenCode yerel), anahtar girişi, model seçimi → `.env` yazımı + `/v1/frameworks/verify` benzeri **canlı doğrulama** (tek test istemi).
2. `arena doctor`: env/liman/framework kurulum sağlık raporu.
3. `run_system.bat`: setup kontrolü + eksikse sihirbaz önerisi; `README.md` Quickstart (uv sync → setup → run), `docs/providers.md` sağlayıcı tablosu, `compose.yaml` yorumlu profil.

## A4 — Doğrulama
1. `tests/api/test_provider_matrix.py`: her transport için factory kurulum + yanlış yapılandırmada fail-fast + abonelik token-dosyası yolları (tmp_path fixture) — **ağ çağrısı yok**.
2. MCP testleri: araç şemaları + mock REST.
3. Tam süit + tsc; sonuçları plan dosyasına işaretle; commit YOK (merkezi commit proje sahibinde).

## Kabul Kriterleri
- `uv sync && python -m arena_cli setup` → çalışır `.env`; `run_system.bat` sistemi ayağa kaldırır.
- 7 transportun hepsi `build_provider` ile kurulabilir; 3'ü (openai/anthropic/gemini) gerçek uçlarla probe edilebilir, 3 abonelik transportu CLI kimlik dosyasından çalışır.
- Claude Desktop config örneği: `{"mcpServers": {"arena": {"command": "uv", "args": ["run", "arena-mcp"]}}}` ile bağlanır.
- Tüm testler yeşil; ağ bağımlı test yok.

## Durum (A4 doğrulama raporu — 2026-12-02)

| Ajan | Tamamlanan | Test sayıları | Engeller / Gözlemler |
|---|---|---|---|
| **A1 Sağlayıcı Adaptörleri** | 7 transportun tamamı `factory.py`'de kayıtlı (`_KNOWN_TRANSPORTS` + `_DEFAULT_BASE_URLS`): `openai`, `anthropic` (`AnthropicProviderAdapter`), `gemini` (`GeminiProviderAdapter`), `opencode`, `chatgpt-subscription`, `codex-subscription`, `claude-subscription`. Abonelik kimliği yerel CLI dosyasından, `SubscriptionAuthError` net hata mesajları (`codex login` / `claude login` ipucu), ağdan-önce fail-fast doğrulandı. | A1'in kendi birim testleri: services/mcp_server dışı gateway testleri tam süitte yeşil. | Yok. (Not: eksik/bozuk dosya mesajı genel "`login` komutu" diyor; CLI adı yalnız süre-dolmuş/geçersiz belirteç mesajlarında geçiyor — kabul edilebilir, planın kesin gereksinimi süre dolmuş durumu içindir.) |
| **A2 MCP Sunucusu** | `services/mcp_server` (`arena_mcp`) mevcut: `server.py`, `stdio.py`, `http.py`, `tools.py`, `resources.py`, `rest.py`, `config.py`, `cli.py`; testleri `tests/` altında. | `pytest services/mcp_server -q`: **17 passed** (başlangıçta 10 passed/1 failed → çalışma ortasında A2 düzeltti). | Tam süitte anlık 2 hata görüldü ve A2 tarafından giderildi: `test_errors.py::test_spec_hash_mismatch_is_propagated` (NameError: `json` importu eksikti) ve `test_protocol.py::test_resources_read_experiment_detail` (KeyError: 'result'). |
| **A3 Kolay Kurulum** | `apps/cli`'de `arena setup` sihirbazı + `arena doctor` mevcut; `docs/providers.md` yazılmış; `run_system.bat` güncel. | CLI testleri tam süitte yeşil. | Yok. |
| **A4 Doğrulama** | `tests/api/test_provider_matrix.py` (yeni): transport matrisi (7 × adaptör-tipi `isinstance`), varsayılan base_url sözleşmesi, `ARENA_DESIGN` prefix, API_KEY'siz abonelik kurulumu + `<PREFIX>_OAUTH_FILE` override, bilinmeyen transport fail-fast (Türkçe), `REQUEST_TIMEOUT_MS` aralık denetimi, abonelik token-dosyası yolları (eksik/bozuk/süresi dolmuş/geçerli + token sızmama denetimi) — **ağ çağrısı yok** (httpx guard'lı). `CHANGELOG.md` güncellendi. | Kendi süitim: **29 passed**. Tam süit (`python -m pytest tests packages services apps -q`): **297 passed / 2 failed** (iki hata da A2'nin o an in-flight MCP testleriydi; sonraki mcp_server koşumunda 17/17 yeşil). Commit YOK (sahiplik planı gereği). | Yok. |
