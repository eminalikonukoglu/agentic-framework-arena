# REV-3 Düzeltme Planı — P0 #2-6 + P1 (Framework Arena)

Tarih: 2026-11-30 · Kaynak: 10 ajanlı kod incelemesi · Uygulama: 5 iş paketi (A-E) + doğrulama
Bu dosya ajanlar için çalışma sözleşmesidir. Her paket YALNIZCA kendi dosyalarına dokunur.

## Kapsam Dışı (bilinçli)
API kimlik doğrulama/CORS (P0#1), subprocess/container izolasyonu, SQLite'a geçiş,
gerçek SDK portlama (yerine dürüst konumlandırma yapılıyor), dict temizliği/pass'i,
deps yükseltme, commit/push.

## Ortak Kurallar (tüm paketler)
1. Kod ve yorumlar Türkçe; mevcut üslup korunur. Küçük, hedefli edit'ler; yeniden biçimlendirme yok.
2. Repo üzerinde PARALEL DÜZENLEME OTURUMU olabilir: her edit öncesi dosyayı TAZE oku,
   edit'leri küçük ve tek noktalı yap. Çakışma alırsan dosyayı yeniden okuyup uyarla.
3. Bitişte `cd apps/web && ./node_modules/.bin/tsc.cmd -b --pretty` TEMİZ olmalı (web'e dokunanlar).
   Backend'e dokunanlar: `python -m pytest tests -x -q` (repo kökü) ilgili alt küme — varsa.
4. `.env`, lockfile, `node_modules` ASLA dokunma. Bağımlılık EKLEME.
5. t() anahtarları = Türkçe metin; EN çevirisi ilgili dict dosyasına eklenir (dosya sahipliğine göre).
6. Hiçbir ajan commit/push yapmaz; çalışma ağacında biter.

## Dosya Sahipliği (ÇAKIŞMA ÖNLEME — kural, değil öneri)
- **A**: `apps/web/src/components/TaskQuestionnaire.tsx`, `components/UI.tsx`, `i18n/index.tsx`,
  `i18n/dict-components.ts`, `i18n/dict-shared.ts`
- **B**: `apps/web/src/pages/TaskPipelinePage.tsx`, `api/pipelineStorage.ts`, `i18n/dict-task-pipeline.ts`
- **C**: `apps/api/src/arena_api/task_design.py`, `services/model_gateway/src/arena_gateway/**`
- **D**: `apps/api/src/arena_api/main.py`, `experiments.py`, `runner.py`, `runtimes/*/manifest.yaml`, `README.md`, `docs/`
- **E**: `apps/web/src/pages/{ExecutionArenaPage,ComparisonLabPage,DashboardPage,FrameworkHubPage}.tsx`,
  `api/client.ts`, `api/useExperiment.ts`, `components/Toast.tsx`, `components/SuccessTestFlow.css`, `App.tsx`, `styles/theme.css`
- Sıra: **Dalga 1: A ∥ C ∥ D → Dalga 2: E → Dalga 3: B → Dalga 4: Doğrulama**

## Paket A — Anket bileşeni + i18n kabloları + Modal erişilebilirliği
A1 (P0#5) "Diğer" akışını yeniden tasarla — TaskQuestionnaire.tsx:
   - `export const OTHER_SENTINEL = "__diğer__";` — "Diğer açık ama boş" durumu cevapta [OTHER_SENTINEL] olarak temsil edilir.
   - Tek seçimde (multi=false) Diğer kartına/kareye tıklamak ARTIK mevcut cevabı SİLMEZ: seçim [OTHER_SENTINEL] olur; metin yazılınca [metin] olur; metin silinirse geri [OTHER_SENTINEL].
   - Çok seçimde Diğer karesi `checked={otherOpen || Boolean(otherValue)}` gibi görünür durum alır; tik = sentinel ekle/çıkar (mevcut seçimler korunur).
   - `otherValue` türetiminde sentinel HARİÇ tutulur (`!options.includes && !== OTHER_SENTINEL`).
   - `otherDraft`/`otherOpen` soru değişince (goTo) sıfırlanır — sorular arası taslak sızması biter.
   - `answeredCount`/`allAnswered`: [OTHER_SENTINEL] içeren satır "yanıtlandı" SAYILIR ("boş Diğer de olur" vaadi böyle gerçek olur).
   - checkboxTouched artık ayrıca ŞEKİLDEN türetilir: `touched = checkboxTouched.has(index) || selected.some(v => !options.includes(v) && v !== OTHER_SENTINEL) || selected.length > 1` (yenileme sonrası tutarlı davranış).
   - a11y: Diğer input'a `aria-label="Diğer — kendi cevabınız"`, açılışta odak (ref+useEffect).
A2 (P0#6) TaskQuestionnaire'i t()'ye bağla — tüm sabit metinler (Soru x/y legend'ı, yardım metni, butonlar, "Diğer…", placeholder) `t()` ile; soru/şıklar `t(question)`/`t(option)` (dict-components'ta hazır EN'ler var; eksikleri dict-components'a ekle). OTHER_LABEL sabiti yerine t() ile çöz.
A3 UI.tsx: GenerationProgress adım metinlerini ve "Kapat (Esc)"i t()'ye bağla; dict-task-pipeline'daki hazır çeviriyle imlayı eşitle (girdiyi dict-components'a taşı).
A4 UI.tsx Modal odak tuzağı: mount'ta ilk odaklanabilir öğeye odak, unmount'ta tetikleyiciye geri odak, basit Tab döngüleyici (keydown, ilk/son sarmalama). Harici bağımlılık yok.
A5 i18n/index.tsx: `useEffect` ile `document.documentElement.lang = lang` (EN/TR).
A6 dict-shared.ts: "Genel Bakış'a dön" (App.tsx kullanıyor) EN ekle.
Kabul: ankette boş Diğer = yanıtlandı; tek seçimde Diğer seçimi mevcut cevabı silmez; yenileme sonrası davranış aynı; tsc temiz.

## Paket C — Görev tasarımı + model gateway sağlamlığı
C1 factory.py: base_url varsayılanı transport'a göre (opencode → `http://127.0.0.1:4096`); ARENA_DESIGN için API_KEY var+MODEL yok → None dönsün (dashboard `design_model_configured` ile aynı koşul); literal "selected-model" placeholder'ı yalnız ARENA_PROVIDER legacy yolunda kalsın.
C2 opencode_provider.py: yapılandırılan modeli ve temperature'ı iletilabilecek yerde İLET (session/prompt gövdesini sunucu şemasına göre incele); model 404 retry'ları bittiğinde SUNUCU VARSAYILANINA sessiz düşme → ArenaError fırlat (tek-model kilidi korunur). Session akışına toplam deadline parametresi (varsayılan 120 sn): create→prompt→wait→list zinciri bu bütçeye sığar; wait timeout'ta oturumu SİL (üretimi durdur), sonra tek stateless deneme; toplam süre yine bütçe içinde.
C3 litellm_provider.py: task-design çağrısında max_tokens üst bandı (ör. 8000) geçilebilir olsun; yanıt `finish_reason=="length"` → ayırt edilebilir ArenaError (TRUNCATED_OUTPUT). retryable bayrağını küçük bir retry politikası tüketin: 429/5xx → en fazla 2 ek deneme, üstel backoff (1-2-4 sn), Retry-After'a saygı.
C4 task_design.py: JSON dayanıklılığı — (a) yanıttan ilk dengeli `{...}` bloğunu süpürerek çıkaran extractor (string/escape duyarlı), (b) kuyruk virgülü temizliği, (c) parse başarısızsa sistemine "SADECE ham JSON döndür" nudge'ı ekleyerek TEK otomatik retry, (d) boş içerik ayrı hata kodu. `content: null` → AttributeError yerine güvenli yol. OpenAI transport'ta `response_format={"type":"json_object"}` dene (desteklenmiyorsa sessizce yok say). Sistemde zaten olan 503 mesajına eksik env adlarını ekle (`ARENA_DESIGN_API_KEY`).
C5 task_design.py teşhis: `from None` yerine `logger.warning(..., exc_info=True)`; HTTPException detail'i yapılandırılmış dict: `{"code": "DESIGN_AUTH_FAILED|DESIGN_INVALID_OUTPUT|DESIGN_TRUNCATED|...", "message": tr-kısa, "retryable": bool}` (main.py zarf yorumu bunu bekliyor). Doğrulamaya `nodes` benzersizlik kontrolü ekle.
Kabul: opencode transportta model zorlanır/sessiz düşüş yok; bozuk JSON tek jenerik 502 yerine kodlu; pytest gateway/test alt kümesi yeşil.

## Paket D — Runner adilliği + backend doğrulama + dürüst konumlandırma
D1 (P0#3) run-düzeyi cancel ayrımı — runner.py/experiments.py: her `run_worker` koşusu KENDİ `threading.Event`'ini alır; watchdog timeout yalnız O koşuyu `failed` işaretler ve deney DİĞER framework'lere devam eder. Deney-düzeyi kullanıcı iptali artık yalnız içeri doğru propagate edilir (tekrarlar ARASINDA kontrol edilir, koşu ortasında zorla kesilmez). `_orchestrate` döngüsü timeout sonrası sıradaki framework'e geçer.
D2 usage kaynak birleştirme — experiments.py: `usage_source` son tekrardan EZİLMEZ; tüm tekrarlar birleştirilir (tümü 0 → "none", karışık → "mixed", aksi tek kaynak); not/exact metni buna göre.
D3 (P0#2 dürüst konumlandırma) runtimes/*/manifest.yaml: `capabilities` iddialarını kanıta bağla — gerçek SDK koşulmadığından `tool_calling` vb. `verified` yerine `declared`/`pending_probe` olur; manifest'e `simulation: reference-worker` + `implementation: embedded-sim` alanları eklenir. README + docs/plans'a kısa dürüstlük notu: "Koşular referans işçi simülasyonudur; gerçek SDK entegrasyonu ADR-004 kapsamındadır."
D4 main.py `_validate_task_data`: `acceptanceRule` doğrulaması — minimumPercent (0<v≤100, sayıya çevrilebilir), sampleCount (>0 tamsayı), repetitions (>0), mandatoryFailure string. D5 ile aynı normalizasyon.
D5 (P1) kabul kuralını scorer'a bağla: `create_experiment` task_data'dan acceptanceRule'u okuyup experiment kaydına koyar; scorer/runner (a) `mandatoryFailure` terimini çıktı metninde arayıp eşleşmede o tekrarı FAIL yapar, (b) `sampleCount` fixture şeması izin veriyorsa örnek seçimini sınırlar — kolayı yoksa yalnız (a)+kayıt; UI'daki "Test planı … içerir" vaadi ile fiilen uygulananın tutarlı olması şart.
D6 main.py: SPEC_HASH_MISMATCH Türkçe zarfa (_tr_messages) eklenir (hash'ler ilk 8 karakterle özetlenir); 422 zarfı ilk 3 pydantic hatasını "loc: msg" listesi olarak birleştirir; create_spec/approve/create_experiment sonrasında `flush_now()` (varsa) çağrılır — debounced persist penceresi kapatılır; `cand["error"]` ve `last_persist_error` yazımlarında `_mask_paths` uygulanır (regex POSIX yolları da kapsar); `state.specs[...]`/`cands_map[cid]` doğrudan indekslemeler `.get`+ResourceNotFoundError'a çevrilir; fixture_state try/except ile sarılır → fixture yoksa readyz/system_status 500 yerine degraded 503/bayrak.
Kabul: tek framework asılıyken deney tamamlanabilir; pytest `tests/` (api/gateway alt kümeleri) yeşil; manifest iddiaları kanıtla uyumlu.

## Paket E — Karar/Arena/Dashboard sayfaları + client.ts + enine UI
E1 client.ts: (a) `api()/post()`'a opsiyonel `{ timeoutMs?: number }` — `AbortSignal.timeout`; (b) `Ranking` tipine backend'in zaten gönderdikleri: `ineligible: string[]`, `below_quality: string[]`, `unmeasured: string[]` (alan adlarını main.py'dan DOĞRULA); (c) `ExperimentSummary` tipine backend'in gönderdiği `completed_count/failed_count/finished_count` alanlarını ekle; (d) 2xx+boş gövde → açık ApiError ("Sunucu boş yanıt döndü"); status=0 mesajındaki sabit port ipucunu yapılandırmaya bağla.
E2 useExperiment.ts: `finally` kilidini koşullu bırak (`currentId.current === id`); loading bayat yanıtla erken kapanmasın.
E3 ComparisonLabPage: `expId` değişince `setRanking(null); setRankError(""); setSelectedId(null)`; catch'te de `setRanking(null)`. "Elenenler" bölümü YALNIZ ranking yüklüyken çizilir; gerekçeler ranking'in ineligible/below_quality/unmeasured listelerinden okunur; unmeasured adaylar "Ölçülmedi" satırı olarak tabloya eklenir; gerekçe metni `schema_pass` durumunu da hesaba katar.
E4 ExecutionArenaPage: "Tamamlandı" sayacı backend `completed_count` (başarısızları saymaz); expId değişince `selectedId/eventFilter/showAllEvents` sıfırlanır; bayat/silinmiş experimentId'de dost boş-durum kartı (silinmiş olabilir + seçiciye yönlendir). Simülasyon şeffaflığı: koşu kartına/başına tek satır bilgi "Bu koşular referans işçi simülasyonuyla yürütülür" (dict-execution-arena EN ekle).
E5 DashboardPage: hata kutusu tema değişkenlerine geçirilir (THEME.red / --accent-rose-*; `#b3261e` ve `rgba(220,...)` temizlenir); görsel gereksinim yoksa `sr-only` h1 eklenir.
E6 Klavye erişimi: ComparisonLab sıralama tablosu satırları + FrameworkHub `<tr onClick>`: `tabIndex={0}`, Enter/Space `onKeyDown`, `aria-pressed`; FrameworkHub'daki onClick'siz düğme ya gerçek işlev alır ya kaldırılır.
E7 styles/theme.css + SuccessTestFlow.css: koyu palet `subtle` kontrastı yükselt (≈#9AA0A6); `.task-code-skeleton` zemini `var(--scrim)` yerine kart zemini değişkeni; SuccessTestFlow light bloğundaki sabit hex kopyaları silinir.
E8 Toast.tsx + App.tsx: ToastHost ağacın üstüne alınır; bildirim zamanlayıcıları ref Map'te tutulup unmount'ta temizlenir.
Kabul: deney değişince bayat kazanan/olay filtresi kalmaz; tsc temiz; klavyeyle tablo gezilebilir.

## Paket B — Stüdyo sayfası + kalıcılık + başlatma akışı (Dalga 3)
B1 pipelineStorage.ts `normalizeSnapshot(raw: unknown): PipelineSnapshot | null`: tüm alanları doğrula/indirge (diziler, dizelerin şekli, flow.edges fallback [], step whitelist'i sayfadan geçen sabitle, indeksler, builtInNotice). `loadPipelineSnapshot` bunu kullanır; `restoreSnapshot` da aynı fonksiyonu kullanır.
B2 Snapshot'a `historyId?: string` + `runNames?: string[]`: pushHistory aynı historyId'yi günceller; `removeHistoryEntry(id | label)` id varsa id, yoksa label ile (eski kayıtlar). historyLabelRef: push'ta kullanılan id/etiket ref'te saklanır; completion silmesi REF'tekini kullanır (demo+düzenleme yolu kapanır). historyKey ref'i başlangıçta restored sorulardan doldurulur (mount'ta yeniden push olmaz). Etiket boşsa ("İsimsiz görev") çakışmayı önlemek için etikete soru-seti hash'inin ilk 8 karakteri eklenir.
B3 TaskPipelinePage timer callback'inin İLK satırına `if (completedRef.current) return;` + anketler ve "Yükle" `launching` sırasında disabled.
B4 (P1 veri) benchmark çoklu seçim artık kaybolmaz: benchmarkPlan/successCriteria tüketimleri çoklu slotlarda `[0]` yerine `.filter(v => v !== OTHER_SENTINEL).join(", ")`; sentinel TaskQuestionnaire'den import edilir. Numeric alanlar (threshold %, testCount, repetitions) `parsePositive` ile normalize edilir (regex ile rakam çekme; threshold 0<v≤100; count/reps>0); ÇÖZÜMLENEMEYEN numeric alan → `benchmarkReady` false + buton yanında amber inline neden; gösterim ve gönderim AYNI normalize değerden beslenir ("0.9"→%0.9 karışıklığına karşı threshold yalnız yüzde olarak yorumlanır ve aralık dışıysa reddedilir).
B5 (P1 başlatma) launchArena zinciri: her `post`'a E'nin eklediği `timeoutMs` verilir (metadata 20 sn, approve 20 sn, build 180 sn, run 60 sn — gerekçesi yorumda); `stageRef` tutulur, catch mesajı `${stage}: ${mesaj}` olur; unmount guard (`mountedRef`) navigate'i korur; `rememberExperiment` DENey OLUŞTURULDUĞU anda (run'dan önce) çağrılır; retry öncesi resume: sessionStorage'da ilerleme (projectId/specId/experimentId) adım adım saklanır; yeniden tıklamada eksik adımlar tamamlanır (build idempotent — F-14); experiment var ve status running ise doğrudan arenaya navigate.
B6 (P1 sihirbaz) generateDesign: yanıt doğrulama `Array.isArray(draft?.questions)`; TimeoutError → "Tasarım isteği zaman aşımına uğradı." mesajı; benchmark regenerate çağrıları mevcut `benchmarkInstruction`'ı korur; scopeNeedsRefresh uyarı bandına doğrudan çalışan "Soruları Güncelle" düğmesi; scopeContext/benchmarkContext'te user metinleri OTHER_SENTINEL'siz kur.
B7 builtInNotice görünür: step nav altında, `builtInNotice && (step==="prompt" || step==="criteria")` iken amber band (mevcut dict anahtarı: "AI sağlayıcısı yapılandırılmadığı için yerleşik akış ve soru şablonu kullanıldı…").
B8 Kota dayanıklılığı: writeJson QuotaExceeded'da en eski history girdisini düşürüp TEK kez retry, sonra console.warn.
B9 dict-task-pipeline.ts: B'nin yeni metinlerine EN ekle ("Soruları Güncelle", "Tasarım isteği zaman aşımına uğradı.", numeric uyarı, stage önekli hata yardımcı metni).
Kabul: bozuk snapshot sayfayı çökertmez; yenileme kaldığın sorudan+seçimlerden devam; başlatma kilidi/çift koşu yolu kapalı; tsc temiz.

## Dalga 4 — Doğrulama ajanı
`git diff --stat` + planın kabul maddelerini madde madde doğrular; `tsc -b` + pytest; küçük entegrasyon kırıklarını kendisi onarır (hangisi olursa); arta kalan riskleri raporlar.
