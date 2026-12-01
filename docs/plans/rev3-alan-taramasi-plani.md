# REV-3 ALAN TARAMASI — 10 Ajan, 10 Alan, Tek Rapor Klasörü

Tarih: 2026-12-01 · Amaç: "Sistem GERÇEKTEN çalışıyor mu?" sorusuna kanıta dayalı,
alan-alan cevap. Statik okuma değil; çalıştırılabilir her şey ÇALIŞTIRILARAK doğrulanır.

## Rapor klasörü (TEK klasör)
`temp-dosyalar/raporlar/rev3-alan-taramasi/`
- `01-kurulum.md` … `10-guvenlik-testler.md` → her ajan yalnız KENDİ dosyasına yazar.
- `00-OZET.md` → tüm ajanlar bitince koordinatör (ana oturum) yazar; ajanlar dokunmaz.

## Ortak kurallar (TÜM ajanlar için ZORUNLU)
1. **Kod salt-okunur.** Hiçbir ajan kaynak dosyayı DÜZENLEMEZ/commit'lemez. Tek yazma
   izni: kendi rapor dosyası (yukarıdaki klasörde).
2. **Kanıt zorunlu:** her bulgu `dosya:yaklaşık-satır` + ilgili komut çıktısı alıntısıyla.
   "Sanırım" yok; göremediğin iddia rapora girmez.
3. **Canlı sunucu:** test API örneği `http://127.0.0.1:8091` ayakta (izole state:
   `data/arena_state_smoke.json`). GET uçları HERKese açık.
   - POST **yasak**: `/v1/task-design` (maliyet) — mevcut kanıt dosyaları okunabilir
     (bkz. aşağıdaki artifact listesi).
   - POST `/v1/experiments/{id}/run` **yalnız A3** için, bütçe: 1 deney, 2 framework,
     1 tekrar (~25-30k token). Diğerleri run açmaz.
   - A2 validation negatifleri (400/422 üreten POST'lar) serbest — token harcamaz.
4. **Python:** `.venv\Scripts\python.exe`; pytest için PowerShell'de PYTHONPATH:
   `packages\kernel\src;packages\contracts\python\src;packages\worker-sdk\python\src;packages\shared-tool-sdk\src;services\experiment_controller\src;services\model_gateway\src;services\tool_broker\src;services\builder\src;services\telemetry\src;services\evaluation\src;services\recommendation\src;services\artifact_exporter\src;apps\api\src;apps\cli\src`
5. **Web derlemesi:** `cd apps/web` → `& ".\node_modules\.bin\tsc.cmd" -b --pretty`
   (dist yazımı serbest, gitignored).
6. **Önceden bilinen kabul edilmiş bulgular yeniden "yeni" sayılmaz** — ama DOĞRULANMASI
   istenir (hâlâ geçerli mi?): API auth/CORS yok (C partisi), simüle referans işçi +
   manifest `declared` iddiaları (bilinçli), SQLite'a geçiş bekleniyor, oturum-başı ~11.5k
   sistem tokenı (ADR-0006 takası), slow persist ~1 sn (EDR + adaptif), `winner` string,
   hash-mismatch 400 kararlı, `sampleCount` kayıt-altı (uygulanmaz notu), i18n ölü anahtarlar.
7. Rapor şablonu (her dosyada):
   ```
   # Alan NN — <ad>
   ## Özet (3-5 satır, çalıştırılan şeyler dahil)
   ## Yöntem (çalıştırılan komutlar/istekler, saat)
   ## Bulgular
   ### 🔴 P0 (akışı bozar) / 🟠 P1 (yanlış davranış) / 🟡 P2 (temizlik)
   - [B-NUM] <başlık> — dosya:satır — kanıt: <çıktı alıntısı>
   ## Doğrulanan kabul-bilinenler (madde madde: hâlâ geçerli mi?)
   ## Önerilen düzeltme sırası
   ## Test çıktısı özetleri (pytest/tsc/istek durum kodları)
   ```
8. Numaralandırma: `[N-01]` (N = alan numarası) — özet rapor çakışmasız birleşsin.

## Halihazırda mevcut kanıt artifactleri (ajanlar okuyabilir, yazamaz)
`C:\Users\108097\AppData\Local\Temp\opencode\`
- `arena_smoke.py` + çıktısı (oturumda) · `design_response.json` (scope, gerçek LLM)
- `design_benchmark_response.json` (benchmark, gerçek LLM) · `arena_e2e_result.json` (tam zincir 12/12)
- `arena_cancel_result.json` (cancel→unmeasured 5/5)

## Alan dağılımı ve özel yetkiler
| # | Dosya | Alan | Özel yetki |
|---|---|---|---|
| 01 | kurulum | run_system.bat, supervise_api.py, serve.py, start betikleri, README çalıştırma | GET uçları, import kontrolleri |
| 02 | api | main.py tüm uçlar, zarflar, doğrulama, correlation-id | 400/422 üreten negatif POST'lar serbest |
| 03 | yaşam-döngüsü | experiments.py/runner.py yaşam döngüsü, offload, snapshot | **1 koşu bütçesi** (pause/resume/cancel sekansı) |
| 04 | gateway | factory + opencode/litellm/mock adapter'ları | pytest gateway alt kümesi + TEK küçük provider.complete |
| 05 | framework-bilgisi | 10 manifest.yaml, catalog, README iddiaları, verify/smoke_test | websearch ile sürüm doğrulama; POST /verify (token harcamaz) |
| 06 | scorer | score_output, fixture, usage ledger, kabul kuralı, politika | pytest scorer alt kümesi |
| 07 | sihirbaz | TaskPipelinePage, Questionnaire, pipelineStorage, taskFlow | tsc; tip-sözleşme okuma |
| 08 | karar-sayfaları | Arena/Lab/Dashboard/FrameworkHub, client.ts tip-backend uyumu, exports | tsc |
| 09 | i18n | dict dosyaları, t() kablosuzlar, ölü anahtar sayımı, imla | sayım betikleri (yalnız rapor klasörüne yazar) |
| 10 | güvenlik-testler | CORS/auth derinlik, body limit, path traversal, secrets, kapsam haritası | pytest tam süit |
