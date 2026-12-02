# Sağlayıcılar (Transports)

Agentic Arena tek bir modelle çalışır: benchmark worker'ları, görev tasarımı
(`ARENA_DESIGN_*`) ve inceleme ajanları hep aynı sağlayıcıya gider. `arena setup`
sihirbazı aşağıdaki 7 transporttan birini seçip `.env` dosyasını yazar ve
**canlı doğrulama** yapar (tek minimal test isteği: "Tek kelime: OK").

## Hızlı tablo

| # | Transport | Tür | `*_TRANSPORT` değeri | Anahtar / kimlik kaynağı | Örnek model | Varsayılan BASE_URL |
|---|---|---|---|---|---|---|
| 1 | ChatGPT aboneliği | Abonelik (OAuth) | `chatgpt-subscription` | ChatGPT oturum token dosyası (yolu `*_API_KEY`'e yazılır) | `gpt-4.1` | `https://chatgpt.com/backend-api` |
| 2 | Codex aboneliği | Abonelik (OAuth) | `codex-subscription` | `codex login` → `~/.codex/auth.json` | `gpt-4.1` | `https://chatgpt.com/backend-api` |
| 3 | OpenAI API | API anahtarı | `openai` | [platform.openai.com/api-keys](https://platform.openai.com/api-keys) | `gpt-4o-mini` | `https://api.openai.com/v1` |
| 4 | Claude API | API anahtarı | `anthropic` | [console.anthropic.com/settings/keys](https://console.anthropic.com/settings/keys) | `claude-sonnet-4-5` | `https://api.anthropic.com` |
| 5 | Claude aboneliği | Abonelik (OAuth) | `claude-subscription` | `claude login` → `~/.claude/.credentials.json` | `claude-sonnet-4-5` | `https://api.anthropic.com` |
| 6 | Gemini API | API anahtarı | `gemini` | [aistudio.google.com/apikey](https://aistudio.google.com/apikey) | `gemini-2.5-pro` | `https://generativelanguage.googleapis.com` |
| 7 | OpenCode yerel | Yerel sunucu | `opencode` | Yerel OpenCode sunucu şifresi (HTTP Basic auth) | *(sunucu varsayılanı)* | `http://127.0.0.1:4096` |

## Yazılan çevre değişkenleri

Sihirbaz `.env`'de **hem benchmark hem tasarım öneklerini aynı seçime** ayarlar
(`ARENA_MODEL_ID` eski ad olarak eşzamanlı tutulur):

```dotenv
ARENA_PROVIDER_TRANSPORT=<transport>
ARENA_PROVIDER_API_KEY=<API anahtarı VEYA abonelikte kimlik dosyası yolu>
ARENA_PROVIDER_MODEL=<model kimliği>
ARENA_PROVIDER_BASE_URL=<opsiyonel override>
ARENA_MODEL_ID=<model kimliği — eski ad>

ARENA_DESIGN_TRANSPORT=<aynı transport>
ARENA_DESIGN_API_KEY=<aynı anahtar/yol>
ARENA_DESIGN_MODEL=<aynı model>
ARENA_DESIGN_BASE_URL=<aynı override>
```

Her iki önek için opsiyonel `*_REQUEST_TIMEOUT_MS` de desteklenir (bkz.
[.env.example](../.env.example)). Anahtar asla konsola yazdırılmaz; yalnızca
`.env`'e yazılır (dosya `.gitignore` kapsamındadır).

## Abonelik önkoşulları

Abonelik transportları yerel CLI kimlik dosyalarını okur; `*_API_KEY` bu
dosyaların **yolunu** tutar. Süre dolmuş token net hata verir — sessiz fallback
yoktur (çözüm terminalde yeniden login):

| Transport | Önkoşul | Dosya | Süre bitince |
|---|---|---|---|
| `codex-subscription` | Terminalde `codex login` çalıştırın (OpenAI/Codex hesabı) | `~/.codex/auth.json` | "`codex login` çalıştırın" hatası |
| `claude-subscription` | Terminalde `claude login` çalıştırın (Claude Code; Pro/Max aboneliği) | `~/.claude/.credentials.json` | "`claude login` çalıştırın" hatası |
| `chatgpt-subscription` | ChatGPT web oturumunuzun token'ını bir JSON dosyasına kaydedin ve yolunu `ARENA_PROVIDER_API_KEY`'e yazın | kendi dosyanız | dosyayı tazeleyin |

Doğrulama uçları: Codex/ChatGPT için `chatgpt.com/backend-api/codex/responses`
(Responses API), Claude aboneliği için `api.anthropic.com/v1/messages`
(`anthropic-beta: oauth-*` başlığıyla).

## Fiyat notları

- Kullanım maliyetleri **katalog tahminidir** (`cost_source: catalog_estimate`,
  as_of 2025-12-01); mock/estimated usage kayıtlarında maliyet bilinçli olarak
  `null` kalır — sistem uydurma rakam göstermez.
- Abonelik transportlarında (ChatGPT/Codex/Claude) tüketim abonelik kotasından
  düşer; API faturası çıkmaz. Katalog fiyatları bu transportlarda yalnızca
  *karşılaştırma referansıdır*, gerçek faturalanma olmaz.
- Farklı fiyat kullanmak için `ARENA_MODEL_PRICES` ile JSON override verin
  (şema: `services/model_gateway` fiyat kataloğu).

## Doğrulama

- `arena setup` seçiminizi yazar ve tek minimal istekle uçtan uca sınar
  (30 sn zaman aşımı); sonuç `OK` / `KIMLIK_HATASI` (401/403, süresi dolmuş
  token, eksik kimlik dosyası) / `LINK_HATASI` (erişilememe, zaman aşımı,
  beklenmeyen yanıt) olarak raporlanır.
- `.env` sonradan değiştiyse veya CI'da kontrol gerektiyse:
  `uv run --package arena-cli arena setup --check` (etkileşimsiz, çıkış kodu 0/1).
- Genel sistem sağlığı için: `uv run --package arena-cli arena doctor`
  (kompakt OK/FAIL tablosu).
