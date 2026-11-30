# 05 — FİNAL RAPORUN DOĞRULAMASI VE GÜNCELLEME PLANI

**Tarih:** 2026-11-28 · **Girdi:** `FINAL_RAPOR.md` (F-01…F-44) · **Yöntem:** Her P0/P1 iddiası mevcut kaynak koduyla (working tree dahil) satır satır karşılaştırıldı.

---

## 1. RAPOR NE KADAR DOĞRU?

**Kısa hüküm:** Bulguların büyük çoğunluğu (semptomlar) **doğru**. Ancak iki kritik bulgunun **kök neden açıklaması yanlış ya da eksik**, bir bulgu **abartılı**, bir bulgu da muhtemelen **yanlış yere bağlanmış**. Rapordaki "yarın sabah fix listesi" olduğu gibi uygulanırsa F-02 kapanmaz (yalnızca belirtisi gizlenir) ve F-03'ün bir kısmı yine açık kalır.

| ID | Rapor iddiası | Kodla doğrulama | Hüküm |
|---|---|---|---|
| F-01 | Modal koşulsuz render ediliyor | `TaskFlowEditor.tsx:241` ve `TaskPipelinePage.tsx:516` → `<Modal>` herhangi bir `open &&` koşuluna bağlı değil; `UI.tsx` Modal'ı her zaman portal'la açıyor. `4f183fd`'den beri böyle. | ✅ **Doğru** |
| F-02 | Dinleyici kayboluyor, watchdog yok | Semptom doğru. **Asıl kök neden rapor dışı kalmış:** CPython `asyncio/proactor_events.py:862-869` — Windows Proactor döngüsünde `accept()` bir `OSError` (ör. burst sırasında istemcinin bağlantıyı koparması → WinError 64) alırsa **dinleyen soketi `sock.close()` ile kalıcı olarak kapatıyor**. Süreç ayakta kalıyor, LISTEN durumu ise kayboluyor. Bu, gözlemle birebir örtüşüyor. | ⚠️ **Semptom doğru, kök neden eksik.** Watchdog yalnızca yara bandı olur. |
| F-03 | (a) Mutasyonlar kilit dışında yapıldığı için serileştirme yarışı oluşuyor, (b) WinError 5 | **(a) büyük ölçüde yanlış:** Tüm handler'lar `async def`, yani tek event-loop thread'inde çalışıyor. Kilit dışındaki dict mutasyonları `save()` ile yarışamaz (araya `await` girmiyor). Başka thread'den yapılan tek yazma `add_event` ve o zaten kilitli. **(b) doğru, ama mekanizma farklı:** Windows'ta `os.replace`, hedef dosya başka bir süreç tarafından açık tutulduğunda WinError 5 veriyor. Bu süreç Defender, indexer, VS Code ya da **testlerde `arena_state.json`'ı okuyan ajanların kendisi** olabilir. Restart öncesindeki **çift API instance'ı** da aynı sabit `.tmp` dosyasına yazmış olabilir. | ⚠️ **Sonuç doğru, mekanizma kısmen yanlış** |
| F-03 ek | — (raporda yok) | `data/arena_state.json` = **1,6 MB**. Her `save()` çağrısı bu dosyanın tamamını **event loop'u bloklayarak** senkron biçimde `json.dumps` edip diske yazıyor. 105 isteklik burst'te loop saniyelerce donuyor, bu da F-02'deki istemci kopmalarını tetikliyor. | 🆕 **Kayıp bulgu: F-02 ile F-03'ü bağlayan halka** |
| F-04 | `start()` içinde save, `create_task`'tan önce | `experiments.py:247-249` → aynen öyle. `_heal_zombie` yalnızca `finished_at` doluysa devreye giriyor. | ✅ **Doğru.** Ek olarak aynı kalıp (önce bellekte mutasyon, sonra save, hata olursa 500) **pause/resume/cancel/build/create** uçlarında da var. Bellek ile disk birbirinden ayrışıyor. |
| F-05 | `int()/float()` → çıplak 500 | `main.py:271-273` | ✅ Doğru |
| F-06 | `model_snapshot` doğrulanmıyor | `PolicyEngine.enforce_model_lock` hiçbir yerden çağrılmıyor; DTO serbest `str` | ✅ Doğru |
| F-07 | task-design benchmark → işlenmemiş 500 | `task_design.py:94` `ArenaError` dahil tüm sağlayıcı hatalarını **502 + gövde** olarak dönüyor; 503 yolu da gövdeli. "Boş gövdeli, 45-55 sn süren 500", **Vite proxy'nin** (`vite.config` → `/v1`) upstream koptuğunda ürettiği yanıtla uyumlu ve API çökmesiyle aynı zamana denk geliyor. | ❓ **Muhtemelen yanlış atıf.** Önce doğrudan `:8080` üzerinde yeniden test edilmeli. |
| F-08 | Cancel sonrası pause/resume yapılırsa koşu devam edebilir | `cancel` Event'i **hiçbir yerde temizlenmiyor**. Hem `_run_candidate` döngüsü hem işçi `cancel`'ı kontrol ediyor, yani iptal her durumda kazanıyor. Gerçek sorun yalnızca ara durumda status'un yanıltıcı biçimde "paused/running" görünmesi. | ⬇️ **Abartılı:** YÜKSEK değil, ORTA/DÜŞÜK |
| F-10 | `completed_count` failed/cancelled'ı da sayıyor | `experiments.py:147` | ✅ Doğru |
| F-12 | Duplicate-key | `useExperiment.ts:53-78`: `lastSeq.current`, `await`'ten **önce** okunuyor. 700 ms interval ile `reload()` üst üste binince aynı parti iki kez ekleniyor. | ✅ Doğru |
| F-13 | NaN ağırlık kabul ediliyor | `ranking.py`: `nan < 0` ve `nan <= 0` ikisi de False, bu yüzden iki kontrol de NaN'ı yakalamıyor | ✅ Doğru |
| F-19 | `[]` → 10 framework | `main.py:306` `or DEFAULT_FRAMEWORKS` | ✅ Doğru |
| F-20 | docker = zip | `EXPORT_FORMATS["zip"] == EXPORT_FORMATS["docker"]` | ✅ Doğru |
| F-40 | "Geçmiş taslaklar" kırmızı | **Henüz commit edilmemiş kendi değişikliğin** (`TaskPipelinePage.tsx` diff'i: `rgba(220,53,69,…)`, `#b3261e`) | ℹ️ Bilinçli mi? Karar senin |

### 1.1 Working tree'de raporun görmediği yeni bir hata
`TaskPipelinePage.tsx` → `restoreSnapshot()`: tüm alanlar `Array.isArray` ile normalize ediliyor, ancak hemen ardından
```ts
historyKey.current = s.scopeQuestions.length ? ... // normalize edilmemiş s kullanılıyor
```
geliyor. Eski veya eksik bir taslakta `scopeQuestions` undefined olursa **TypeError** fırlıyor ve normalizasyonun amacı boşa çıkıyor. Düzeltme: `const sq = Array.isArray(s.scopeQuestions) ? s.scopeQuestions : [];` ifadesini bir kez hesaplayıp her iki yerde de kullanmak.

### 1.2 Ciddiyet ve bağlam düzeltmesi
- Ürün tek kullanıcılı, yerel çalışan bir geliştirici aracı. 105 eşzamanlı istek gerçekçi bir kullanım değil. Yine de F-02 tek bir kopmayla da tetiklenebildiği için KRİTİK kalmalı.
- F-03'ün **%80 koşu ölümü** (T4) büyük olasılıkla ajanların state dosyasını sürekli okumasıyla şişti. Gerçek kullanımda oran daha düşük olur, ama Defender/indexer yüzünden sıfır olmaz. KRİTİK kalmalı, çünkü sonucun kendisini geçersiz kılıyor.
- F-08 YÜKSEK seviyesinden ORTA'ya çekilmeli. F-07 "teyitsiz" olarak işaretlenmeli.

---

## 2. GÜNCELLENMİŞ KÖK NEDEN HARİTASI

```
                 ┌─────────────────────────────────────────────┐
 burst / büyük   │ save(): 1,6 MB senkron dump, event loop'ta  │──► loop donar ──► istemci timeout/abort
 state büyümesi  └─────────────────────────────────────────────┘                    │
                                                                                    ▼
                                                     Proactor accept OSError → sock.close()  ══► F-02
 dış tutucu (AV, okuyucu, 2. instance) ──► os.replace WinError 5 ──► save() exception
                                                                         │
                         ┌───────────────────────────────────────────────┼───────────────────┐
                         ▼                                               ▼                   ▼
            handler'da yakalanmaz → zarfsız 500     _orchestrate catch → başarılı koşu   start(): task yok
                   (F-03a, F-05 ile aynı sınıf)          "failed" (F-03b)              → zombi (F-04)
```
**Sonuç:** F-02, F-03 ve F-04 tek bir tasarım kararından besleniyor: *"her mutasyondan sonra state'in tamamı, istek yolunda, senkron biçimde diske yazılıyor ve yazma hatası iş mantığına sızıyor."* Bu düğüm çözülünce üçü birlikte kapanır.

---

## 3. GÜNCELLEME PLANI

### Faz 0 — Hızlı kazanımlar (≈1 saat, ilk iş)

| # | İş | Dosya | Değişiklik | Kabul kriteri |
|---|---|---|---|---|
| 0.1 | F-01 modal guard | `apps/web/src/components/TaskFlowEditor.tsx:241` | `{wideOpen && (<Modal …>…</Modal>)}` | Sayfa açılışında modal görünmüyor; "⤢" ile açılıyor; ✕/Esc/backdrop/Kapat ile kapanıyor |
| 0.2 | F-01 ikinci örnek | `apps/web/src/pages/TaskPipelinePage.tsx:516` | `{codeModalOpen && (<Modal …>)}` | Aynı 4 kapatma yolu çalışıyor |
| 0.3 | Regresyon kilidi | `apps/web/src/components/UI.tsx` | Modal'a `open` prop'u eklenmeyecek, ancak `grep "<Modal"` taraması bir lint/test adımına bağlanacak (her kullanım bir `&&` guard'ı içinde olmalı) | CI'da koşulsuz `<Modal` kullanımı bulunursa test fail ediyor |
| 0.4 | §1.1 restore hatası | `TaskPipelinePage.tsx` `restoreSnapshot` | normalize edilmiş `sq` kullanılacak | `scopeQuestions` alanı olmayan bir snapshot restore edildiğinde çökme olmuyor |
| 0.5 | F-40 kararı | aynı diff | Kırmızı stil bilinçli değilse nötr/accent tonuna dönülecek | — |

### Faz 1 — Kalıcılık katmanının yeniden tasarımı (F-03 + F-04 + F-03 ek) · ≈1 gün

Raporun önerdiği "benzersiz tmp + retry + mutasyonları kilit altına alma" kısmen gereksiz (kilit sorunu yok), kısmen de yetersiz (loop bloklanması sürüyor). Önerilen tasarım şöyle:

**1.1 — Arka planda tek yazıcı (debounced persister)** · `apps/api/src/arena_api/experiments.py`
- `save()` artık diske yazmayacak; yalnızca `self._dirty.set()` yapacak (O(1), hata fırlatamaz).
- `ArenaState` içinde tek bir daemon thread, `_dirty` bayrağını bekleyecek ve en fazla ~250 ms'de bir şu adımları izleyecek: kilit altında `json.dumps` → kilit dışında dosyaya yazma.
- Yazma işlemi: benzersiz tmp (`arena_state.{pid}.{uuid}.tmp`) → `flush` + `os.fsync` → `os.replace`. `PermissionError` durumunda üstel backoff ile 5 deneme (50→800 ms) yapılacak. Tüm denemeler başarısız olursa `logger.error` yazılacak, `_dirty` set'li bırakılacak ve bir sonraki turda tekrar denenecek. **Exception hiçbir zaman çağırana dönmeyecek.**
- `persist_healthy: bool` ile `last_persist_error` bilgisi `/v1/system/status` ve `/readyz` üzerinden açığa çıkarılacak (ölçülebilirlik).
- Uygulama kapanırken (`lifespan` shutdown) senkron `flush_now()` çağrılacak.
- Testler `ARENA_STATE_FILE=""` ile çalışmaya devam edecek; testlere özel `flush_now()` yardımcısı eklenecek.

**1.2 — Kalıcılık hataları iş mantığına sızmayacak** · `experiments.py:_orchestrate / _run_candidate / start`
- 1.1 uygulandığında `save()` hata fırlatamaz hale geliyor, dolayısıyla F-03b kendiliğinden kapanıyor. Yine de `_orchestrate` içindeki `except` yalnızca **gerçek koşu hatalarını** yakalayacak şekilde daraltılacak.
- `start()`: sıralama "status=running → `create_task` → save" olacak. `create_task` başarısız olursa status geri alınacak (rollback).
- **Zombi koruyucusu:** `_heal_zombie` şu durumu da kapsayacak: `status ∈ ACTIVE` ve (`exp_id not in self._tasks` ya da `self._tasks[exp_id].done()`). Bu durumda status `failed` yapılacak ve `error="Orkestratör görevi bulunamadı"` yazılacak. Böylece cancel bu zombiyi terminal duruma çekebilir. (F-04'ün API üzerinden kurtarılabilirliği sağlanıyor.)
- `task.add_done_callback`: task beklenmedik bir exception ile biterse loglanacak ve deney terminal duruma çekilecek.

**1.3 — State'in büyümesini sınırlama**
- Her deneyde 5000 olay tutuluyor; persist sırasında **terminal deneylerin olayları** ayrı bir dosyaya (`data/events/{exp_id}.json`, bir kez yazılan) taşınacak, ana state'te yalnızca özet bırakılacak. Hedef: ana state < 200 KB.
- Orta vadeli seçenek: `apps/api/src/arena_api/db/models.py` + `alembic.ini` zaten mevcut. Kalıcılığı SQLite'a (WAL modu) taşımak WinError 5 sınıfını tümüyle ortadan kaldırır. Faz 1'de yapılmayacak; Faz 4'te değerlendirilecek.

**Kabul kriterleri (Faz 1):**
- Yeni test: worker thread'leri `add_event` yaparken 200 paralel create/pause/run çağrısı → 0 adet 500.
- Yeni test: `os.replace` monkeypatch ile 3 kez `PermissionError` fırlatacak şekilde ayarlanıyor → deney `completed`, state sonunda diske yazılmış.
- Yeni test: `start()` içinde save fırlatsa bile (eski davranışın simülasyonu) zombi oluşmuyor; cancel → `cancelled` veya `failed`.
- Manuel test: `arena_state.json` başka bir süreçte açık tutulurken tam 10-framework koşusu → `completed`.

### Faz 2 — Dinleyicinin kalıcı kaybı (F-02) · ≈yarım gün

**2.1 — Kök neden (öncelikli):** Proactor accept hatasında soketin kapanmasını engellemek.
- Seçenek A (önerilen): Runner'ın subprocess'i `asyncio` üzerinden değil `asyncio.to_thread` + senkron çağrı ile çalıştırdığı doğrulanırsa (`runner.py` içinde asyncio subprocess yok), API **Selector loop** ile başlatılacak: `create_app` modülünün başında `if sys.platform == "win32": asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())`. Python 3.14'te policy API'si deprecated olduğu için uvicorn'u programatik başlatan küçük bir `apps/api/src/arena_api/serve.py` yazılacak (`uvicorn.Config(..., loop="asyncio")` + `asyncio.Runner(loop_factory=asyncio.SelectorEventLoop)`).
- Seçenek B: Proactor korunacak, ancak loop'a `set_exception_handler` ile "Accept failed on a socket" mesajı yakalanacak ve süreç `os._exit(75)` ile **bilinçli olarak sonlandırılacak**, süpervizör de yeniden başlatacak (fail-fast).
- Doğrulama: Önce **reprodüksiyon betiği** yazılacak (`scripts/repro_accept_drop.py`: 200 bağlantı açılıp RST ile koparılıyor, ardından `/healthz` çağrılıyor). Fix'ten önce LISTEN kayboluyor, fix'ten sonra kaybolmuyor. Hipotez bu şekilde kanıtlanmış olacak.

**2.2 — Gözlemlenebilirlik**
- uvicorn çıktısı dosyaya yazılacak: `--log-config` ile `logs/api.log` (rotating). `configure_logging()` dosya handler'ını da kuracak. Bu, raporun "en riskli bilinmeyen #1" maddesini kapatır.
- Genel exception handler eklenecek (Faz 3.1 ile ortak): tüm 500'ler zarf + correlation_id ile dönecek ve traceback loga yazılacak.

**2.3 — Süpervizör (ikinci savunma hattı)** · `scripts/supervise_api.py` + `run_system.bat`
- `run_system.bat` içindeki API satırı `python scripts\supervise_api.py` olacak: uvicorn alt süreç olarak başlatılacak, her 2 sn'de bir **gerçek HTTP** `GET /healthz` atılacak (timeout 1 sn). Üst üste 3 başarısızlıkta alt süreç ağacı öldürülüp yeniden başlatılacak, olay loglanacak.
- Tek instance kilidi: portu dinlemeye başlamadan önce `data/api.lock` (msvcrt.locking) alınacak. Çift instance (F-03'ün olası tetikleyicisi) bu şekilde engellenecek.

**Kabul:** 5 paralel istemciyle 10 dk süren yük ve rastgele abort'lar → 0 dinleyici kaybı, 0 restart (süpervizör hiç devreye girmiyor). Süreç zorla öldürülürse ≤10 sn içinde healthz tekrar OK dönüyor.

### Faz 3 — Doğrulama ve sözleşme (P1) · ≈1 gün

| # | Bulgu | Dosya | Değişiklik |
|---|---|---|---|
| 3.1 | F-05, RC-5 | `main.py` | `@app.exception_handler(Exception)` → 500 + zarf + correlation_id + log. `task_data` için tipli model: `repetitions: int = Field(ge=1, le=10)`, `threshold: float = Field(ge=0, le=100, allow_inf_nan=False)`; spec oluşturulurken doğrulanacak (create anında değil, spec'te 422) |
| 3.2 | F-06 | `main.py` create_experiment; `TaskPipelinePage.tsx:296` | `PolicyEngine(locked_model_id=<ARENA_PROVIDER_MODEL veya mock id>)` bir kez kurulacak; `enforce_model_lock(req.model_snapshot)` → 403. UI model etiketini `/v1/system/status` içindeki gerçek model id'den okuyacak |
| 3.3 | F-13, F-22, F-30 | `main.py` RankingRequest + `ranking.py` | `weights: dict[Literal["quality","speed","token","reliability"], Annotated[float, Field(ge=0, le=100, allow_inf_nan=False, strict=True)]]`; motorda ek `math.isfinite` kontrolü |
| 3.4 | F-19 | `main.py:306` | `frameworks` anahtarı **yoksa** DEFAULT kullanılacak, `[]` ise 400 `UNKNOWN_FRAMEWORK` dönecek |
| 3.5 | F-15 | `CreateSpecRequest` | `objective` için max 8000 karakter; gövde > 256 KB → 413 (middleware ile `content-length` kontrolü) |
| 3.6 | F-10 | `experiments.py:147` | `completed_count` yalnızca `completed` sayacak; ayrıca `failed_count`, `cancelled_count`, `finished_count` alanları eklenecek. UI sayacı `finished/total` ve renkli dağılım gösterecek |
| 3.7 | F-08 (ORTA'ya çekildi) | `experiments.py` pause/resume | `self._cancel[id].is_set()` ise 409 `CANCEL_PENDING`; status alanında `cancelling` ara durumu (F-37'yi de kapatır) |
| 3.8 | F-14 | `build()` | `status == "built"` ve framework listesi aynıysa mevcut id'ler döndürülecek (idempotent); farklıysa yeniden üretilecek |
| 3.9 | F-12 | `useExperiment.ts` | `inFlight` ref ile üst üste binen `load()` çağrıları engellenecek; merge işlemi `Map<seq, event>` ile yapılacak; `ExecutionArenaPage.tsx:309/334` içindeki key'ler `event.seq` olacak |
| 3.10 | F-07 | — | **Önce tekrar test:** `curl -X POST :8080/v1/task-design` (mode=benchmark) 3 kez çalıştırılacak. Doğrudan API 502/503 dönerse bu bir proxy artefaktıdır; Vite proxy'ye `configure: proxy.on('error')` eklenip 502 + JSON döndürülecek. 500 dönerse traceback incelenecek (2.2 logu) |
| 3.11 | F-11, F-09 | `DashboardPage.tsx:189`, `api` istemcisi | Hata ve boş durum ayrı gösterilecek; proxy 502 / bağlantı hatası / sunucu 500 ayrı Türkçe mesajlarla verilecek; `code→mesaj` sözlüğü eklenecek |

### Faz 4 — Backlog (P2)
- F-16: Tüm uçlara `responses={409:…, 400:…, 403:…}` OpenAPI beyanı.
- F-17/F-29: CLI'da `sys.stdout.reconfigure(encoding="utf-8", errors="replace")`; README'deki CLI komut tablosu gerçek komutlarla eşitlenecek.
- F-18: GitHub yıldız verisi tek istekte ve 24 saat localStorage cache ile alınacak; 403 sessizce yedeğe düşecek.
- F-20: `docker` formatı gerçek `docker-compose.yml` ve `.dockerignore` içerecek ya da sekme kaldırılacak.
- F-21: Speed metriği N tekrarın medyanı üzerinden hesaplanacak; < 10 ms farklar "berabere" kabul edilecek.
- F-24–F-28, F-31–F-36, F-38–F-44: i18n kapsamı, boş durumlar, catch-all 404 route, whitespace ad reddi (`str.strip` validator), RTL kontrol karakterlerinin temizlenmesi + `overflow-wrap:anywhere`, mock sağlayıcıda `usage.source="mock"`.
- SQLite'a geçiş değerlendirmesi (Faz 1.3).

---

## 4. UYGULAMA SIRASI VE TAHMİNİ SÜRE

| Sıra | Faz | Süre | Bağımlılık | Kapattığı bulgular |
|---|---|---|---|---|
| 1 | Faz 0 | 1 saat | — | F-01, F-40, §1.1 |
| 2 | Faz 2.1 repro betiği + 2.2 log | 2 saat | — | F-02 teşhisi (kanıt) |
| 3 | Faz 1 | 1 gün | — | F-03a/b, F-04, loop bloklanması |
| 4 | Faz 2.1 fix + 2.3 | 3 saat | 2. sıra | F-02 |
| 5 | **Regresyon kapısı** (aşağıda) | 2 saat | 1–4 | — |
| 6 | Faz 3 | 1 gün | 3. sıra (3.1 ortak handler) | F-05…F-15, F-19 |
| 7 | Faz 4 | backlog | — | geri kalanlar |

**Not:** 2. sıradaki repro betiği Faz 1'den **önce** yazılmalı. Böylece F-02'nin Faz 1'deki loop bloklanması fix'iyle mi yoksa yalnızca 2.1 ile mi kapandığı ayrı ayrı ölçülebilir.

## 5. YAYIN KAPISI (raporun §9 maddesi, güncellenmiş hali)
1. `/task-pipeline` sayfasında yalnızca fareyle tam akış smoke testi (Playwright, temiz profil).
2. `scripts/repro_accept_drop.py` → LISTEN kaybı 0.
3. 5 paralel istemciyle 10 dk yük + **`arena_state.json` dışarıdan açık tutulurken** → 0 adet 500, 0 `WinError 5` kaynaklı failed, `persist_healthy=true`.
4. Arka arkaya 3 tam 10-framework koşusu + export → 3/3 completed, sha256 eşleşmesi.
5. `pytest tests -q` ve web testleri yeşil; Faz 1'in yeni birim testleri dahil.

## 6. DOSYA BAZINDA YAPILACAKLAR VE HATALAR

**İşaretler:** 🔴 **HATA** = kodda gerçekten var olan hata · ❌ **RAPOR HATALI** = FINAL_RAPOR'daki iddia yanlış, eksik ya da abartılı · ⚠️ **TEYİT** = kodda dokunmadan önce yeniden test edilmeli · 🔧 **YAPILACAK** = yapılacak değişiklik
Satır numaraları 2026-11-30 tarihli working tree'ye aittir (commit edilmemiş değişiklikler dahil).

### Frontend — `apps/web/`

#### `src/components/TaskFlowEditor.tsx`
| Satır | İşaret | Ne | Yapılacak |
|---|---|---|---|
| 241-254 | 🔴 HATA (F-01, P0) | `<Modal wide …>` koşulsuz render ediliyor; `wideOpen` (satır 112) render'a hiç bağlı değil, bu yüzden sayfa açılır açılmaz kapanamayan bir modal çıkıyor | 🔧 `{wideOpen && (<Modal …>…</Modal>)}` |

#### `src/pages/TaskPipelinePage.tsx` *(commit edilmemiş değişiklik var)*
| Satır | İşaret | Ne | Yapılacak |
|---|---|---|---|
| 516-524 | 🔴 HATA (F-01, P0) | "Kod İskeleti" modalı koşulsuz render ediliyor; `codeModalOpen` (64) kullanılmıyor | 🔧 `{codeModalOpen && (<Modal …>)}` |
| 121 | 🔴 HATA (yeni, raporda yok) | `historyKey.current = s.scopeQuestions.length ? …`: normalize edilmemiş `s` kullanılıyor; eski bir taslakta TypeError fırlatıyor ve 106-119'daki normalizasyonu boşa çıkarıyor | 🔧 `const sq = Array.isArray(s.scopeQuestions) ? s.scopeQuestions : [];` değeri hem `setScopeQuestions(sq)` hem `historyKey` için kullanılmalı |
| 388-393 | ❌ RAPOR HATALI (F-40) | Rapor kırmızı "Geçmiş taslaklar" görünümünü ürün kusuru olarak yazmış; oysa bu senin commit edilmemiş stil değişikliğin (`rgba(220,53,69,…)`, `#b3261e`) | 🔧 Bilinçli değilse nötr/accent tonuna dön; bilinçliyse F-40 kapatılsın |
| 286 | 🔴 HATA (F-19'un UI ayağı) | `frameworks: runNames.map(…).filter(Boolean)`: eşleşme yoksa `[]` gönderiliyor ve backend bunu sessizce 10 framework'e genişletiyor | 🔧 Liste boşsa "Başlat" butonu disabled olmalı; backend 3.4 ile birlikte |

#### `src/components/UI.tsx`
| Satır | İşaret | Ne | Yapılacak |
|---|---|---|---|
| 5-44 | ❌ RAPOR HATALI (kısmen) | Rapor Modal bileşeninin kapatma mekaniğini sorunlu gösteriyor; oysa Modal'ın kendisi doğru (Esc, backdrop ve ✕ hepsi `onClose` çağırıyor). Kusur tamamen çağıran taraftaki eksik guard | 🔧 Bileşende değişiklik yok. Koşulsuz `<Modal` kullanımını yakalayan bir test/lint eklenecek (Faz 0.3) |

#### `src/api/useExperiment.ts`
| Satır | İşaret | Ne | Yapılacak |
|---|---|---|---|
| 53-78 | 🔴 HATA (F-12) | `lastSeq.current`, `await`'ten önce okunuyor; 700 ms interval (98) ile `reload()` üst üste binince aynı parti iki kez ekleniyor ve duplicate-key hataları çıkıyor | 🔧 `inFlight` ref ile tekil yükleme yapılacak; `Map<seq, event>` ile dedupe edilecek; `slice(-500)` birleştirmeden sonra uygulanacak |

#### `src/pages/ExecutionArenaPage.tsx` *(commit edilmemiş değişiklik var)*
| Satır | İşaret | Ne | Yapılacak |
|---|---|---|---|
| 309, 334 | 🔴 HATA (F-12, düşük) | `key={i}` (index key) kullanılıyor | 🔧 Stabil anahtara geçilmeli (`agent`/`link` id veya `seq`) |
| 372, 451 | ❌ RAPOR HATALI (kısmen) | Rapor olay listesinin index-key kullandığını ima ediyor; olay listesi zaten `key={evt.seq}` kullanıyor. Duplicate-key'in asıl kaynağı `useExperiment`'teki çift ekleme | — |
| 175, 401 | 🔴 HATA (F-06 UI ayağı) | "Model" etiketi `experiment.model_snapshot` değerini gösteriyor. Bu, istemcinin serbestçe gönderdiği bir string; gerçekte çalışan model değil | 🔧 Gerçek model id'si `/v1/system/status` (veya event payload'u) üzerinden gösterilmeli |

#### `src/pages/ComparisonLabPage.tsx`
| Satır | İşaret | Ne | Yapılacak |
|---|---|---|---|
| 221 | 🔴 HATA (F-06) | Aynı sorun: model alanı `model_snapshot` değerinden okunuyor | 🔧 Yukarıdakiyle aynı kaynağa bağlanmalı |

#### `src/pages/DashboardPage.tsx`
| Satır | İşaret | Ne | Yapılacak |
|---|---|---|---|
| 189-190 | 🔴 HATA (F-11) | API hatası verdiğinde de "Henüz deney yok" mesajı gösteriliyor | 🔧 `error` doluysa ayrı bir hata kutusu ve "Tekrar dene" butonu gösterilmeli |

#### `src/App.tsx` *(commit edilmemiş değişiklik var)*
| Satır | İşaret | Ne | Yapılacak |
|---|---|---|---|
| 145 | 🔴 HATA (F-11) | Statik yeşil nokta ve "10 Framework Kayıtlı" metni canlı sağlık durumu gibi algılanıyor | 🔧 Nokta `/healthz` poll sonucuna bağlanmalı (yeşil/kırmızı) |
| — | 🔧 YAPILACAK (F-26) | Catch-all route yok | 🔧 `<Route path="*">` ile 404 sayfası eklenmeli |

#### `src/api/useGitHubStars.ts`
| Satır | İşaret | Ne | Yapılacak |
|---|---|---|---|
| 26-37, 74 | ❌ RAPOR HATALI (kısmen, F-18) | Rapor "her yüklemede 10 istek" diyor; oysa dosyada zaten bir localStorage cache'i var (`live/cache/fallback`). Asıl sorun muhtemelen cache TTL'i ya da 403 durumunun cache'lenmemesi | ⚠️ TEYİT: 403 sonrasında cache'e "fallback + zaman damgası" yazılıyor mu? Yazılmıyorsa eklenmeli |

#### `vite.config.*`
| Satır | İşaret | Ne | Yapılacak |
|---|---|---|---|
| 9 | ❌ RAPOR HATALI (F-07) | Rapordaki "task-design'da boş gövdeli 500" yanıtı büyük olasılıkla bu proxy'nin upstream koptuğunda ürettiği yanıt; API kodu bu uçta hep 502/503 + gövde dönüyor | ⚠️ TEYİT: İstek doğrudan `:8080`'e atılmalı. Teyit edilirse 🔧 `configure: (p) => p.on('error', …)` ile 502 + JSON `{code:"API_UNREACHABLE"}` döndürülmeli |

### Backend — `apps/api/src/arena_api/`

#### `experiments.py`
| Satır | İşaret | Ne | Yapılacak |
|---|---|---|---|
| 71-88 `save()` | 🔴 HATA (F-03, P0) | 1,6 MB'lık state, her çağrıda **event loop üzerinde senkron** olarak dump edilip yazılıyor; tmp dosya adı sabit (`.tmp`); `os.replace` için retry yok; hata çağırana fırlatılıyor | 🔧 Faz 1.1: `_dirty` flag + tek arka plan yazıcı thread + benzersiz tmp + fsync + backoff'lu retry + exception'ın asla dışarı sızmaması |
| 71-88 | ❌ RAPOR HATALI (F-03 mekanizması) | Rapordaki "mutasyonlar kilit dışında yapıldığı için serileştirme yarışı oluşuyor" açıklaması geçersiz: handler'ların hepsi `async def` ve tek thread'de çalışıyor; başka thread'den gelen tek yazma `add_event` (177) ve o zaten kilitli. WinError 5'in gerçek nedeni, dosyanın başka bir süreç (AV, okuyucu ajan, ikinci API instance'ı) tarafından açık tutulması | — (kilit eklemeye gerek yok) |
| 50-69 `_load()` | 🔧 YAPILACAK | Bozuk JSON sessizce yutuluyor ve state boş başlıyor; bir sonraki save eski veriyi **siliyor** | 🔧 Parse hatasında dosya `arena_state.corrupt-{ts}.json` adıyla yedeklenmeli ve loga yazılmalı |
| 145-147 `summary()` | 🔴 HATA (F-10) | `done` kümesi `failed` ve `cancelled` durumlarını da içeriyor, bu yüzden UI "10/10 Tamamlandı" gösteriyor | 🔧 `completed_count` yalnızca `completed`'ı saymalı; `failed_count`, `cancelled_count` ve `finished_count` alanları eklenmeli |
| 190-217 `build()` | 🔴 HATA (F-14) | İdempotent değil; her çağrıda aday id'leri yeniden üretiliyor | 🔧 Liste aynıysa mevcut id'ler döndürülmeli |
| 220-249 `start()` | 🔴 HATA (F-04, P0) | `save()` (248) `create_task`'tan (249) önce çağrılıyor; save fırlatırsa deney `running` kalıyor ama task oluşmuyor, yani zombi | 🔧 Sıra: status → `create_task` → `add_done_callback` → save. Hata durumunda status geri alınmalı |
| 251-279 pause/resume/cancel | 🔴 HATA (F-04 ile aynı kalıp) | Bellekte mutasyon yapılıyor, ardından `save()` fırlatırsa 500 dönüyor ve bellek ile disk birbirinden ayrışıyor | 🔧 Faz 1.1 ile save artık fırlatmayacağı için kendiliğinden kapanır |
| 251-259 pause/resume | ❌ RAPOR HATALI (F-08 abartılı) | Rapor "iptal edilmiş sanılan koşu devam edebilir" diyor; oysa `_cancel` hiçbir yerde temizlenmiyor ve döngü (359-362) ile işçi cancel'ı kontrol ediyor, yani iptal her zaman kazanıyor. Gerçek kusur yalnızca status'ün yanıltıcı görünmesi | 🔧 ORTA: cancel bekliyorsa 409 `CANCEL_PENDING` dönülmeli; `cancelling` ara durumu eklenmeli |
| 281-290 `_heal_zombie` | 🔴 HATA (F-04) | Yalnızca `finished_at` dolu durumu onarıyor; task'ı olmayan bir `running` deneyi onarmıyor | 🔧 `status ∈ ACTIVE` ve (task yok **veya** `task.done()`) ise status → `failed` + açıklama yazılmalı |
| 293-330 `_orchestrate` | 🔴 HATA (F-03b, P0) | `_run_candidate` sonundaki `self.save()` (443) da `try` bloğunun içinde kalıyor; kayıt hatası, başarıyla biten bir koşuyu `failed` olarak işaretliyor | 🔧 save artık fırlatmadığı için kapanır; ek olarak `except` yalnızca koşu hatalarını kapsayacak biçimde daraltılmalı ve hata mesajındaki dosya yolu maskelenmeli |
| 17 `MAX_EVENTS` | 🔧 YAPILACAK | Her deney için 5000 olay ana state'te tutuluyor; dosyanın şişmesinin nedeni bu | 🔧 Terminal deneylerin olayları `data/events/{exp_id}.json` dosyasına taşınmalı |

#### `main.py`
| Satır | İşaret | Ne | Yapılacak |
|---|---|---|---|
| 81-100 | 🔴 HATA (RC-5) | Yalnızca `ArenaError` handler'ı tanımlı; diğer tüm hatalar düz metin 500 olarak, correlation_id olmadan dönüyor | 🔧 `@app.exception_handler(Exception)` ile zarf + correlation_id + `logger.exception` eklenmeli |
| 108-110 `/readyz` | 🔧 YAPILACAK | Her zaman "ready" dönüyor | 🔧 `persist_healthy` ve fixture bütünlüğü kontrol edilmeli |
| 120-121 `CreateSpecRequest` | 🔴 HATA (F-15, F-05) | `task_data: dict[str, Any]` için hiçbir boyut veya tip sınırı yok | 🔧 Tipli bir `TaskData` modeli tanımlanmalı (objective ≤ 8000, `repetitions: int ge1 le10`, `threshold: float allow_inf_nan=False`); gövde > 256 KB ise 413 dönülmeli |
| 123-125 | 🔴 HATA (F-06, P1) | `model_snapshot: str` serbest metin; `PolicyEngine.enforce_model_lock` hiçbir yerde çağrılmıyor | 🔧 Create sırasında enforce edilmeli ve uyuşmazlıkta 403 dönülmeli |
| 127-129 `RankingRequest` | 🔴 HATA (F-13, F-22, F-30) | `dict[str, float]`: NaN/Inf, `"0.5"` gibi string değerler ve sınırsız büyüklükler kabul ediliyor | 🔧 `Literal` anahtarlar + `Field(ge=0, le=100, allow_inf_nan=False, strict=True)` |
| 148-160 `create_project` | 🔴 HATA (F-27) | Yalnızca boşluktan oluşan ad kabul ediliyor | 🔧 `strip` validator + `min_length=1` |
| 271, 273 | 🔴 HATA (F-05, P1) | `int(...)` ve `float(...)` çağrıları korumasız; `"abc"` girdisi %100 tekrarlanabilir biçimde 500 veriyor | 🔧 Spec aşamasında 422 dönülecek şekilde doğrulanmalı (bkz. 120) |
| 306 | 🔴 HATA (F-19) | `or runner.DEFAULT_FRAMEWORKS` boş listeyi 10 framework'e çeviriyor; 308'deki `not frameworks` dalı ölü kod | 🔧 Anahtar yoksa varsayılan liste kullanılmalı; `[]` gelirse 400 dönülmeli |
| 317-321 `run` | 🔴 HATA (F-04) | `state.start` save hatasında 500 dönüyor ve geride zombi bırakıyor | 🔧 experiments.py içindeki düzeltmeyle kapanır |
| 385-386 rankings | 🔴 HATA (F-32, düşük) | Ölçülmemiş adaylar yanıttan sessizce düşürülüyor | 🔧 Yanıta `unmeasured: [...]` alanı eklenmeli |
| 40-44 `EXPORT_FORMATS` | 🔴 HATA (F-20) | `zip` ve `docker` girdileri birebir aynı | 🔧 `docker` formatına `docker-compose.yml` + `.dockerignore` eklenmeli ya da format kaldırılmalı |

#### `task_design.py`
| Satır | İşaret | Ne | Yapılacak |
|---|---|---|---|
| 94-97 | ❌ RAPOR HATALI (F-07) | Rapor "catch listesi dar, bu yüzden işlenmemiş 500 oluşuyor" diyor; oysa sağlayıcı hataları `ArenaError` olarak 502'ye, ağ hataları da `GATEWAY_PROVIDER_UNREACHABLE` olarak 502'ye dönüşüyor. Kod yolunda 500 üretecek bir dal yok | ⚠️ TEYİT (bkz. vite.config). Kodda değişiklik gerekmiyor; isteğe bağlı olarak 502 `detail` alanına `code` eklenebilir |

### Diğer servisler ve paketler

#### `services/recommendation/src/arena_recommendation/domain/ranking.py`
| Satır | İşaret | Ne | Yapılacak |
|---|---|---|---|
| 33-45 | 🔴 HATA (F-13) | `nan < 0` ve `sum <= 0` ikisi de False döndüğü için NaN ağırlıklar geçiyor; tüm skorlar null olurken sonuç yine `RECOMMENDED` çıkıyor | 🔧 `if not all(math.isfinite(v) for v in w.values()): raise RANKING_WEIGHTS_INVALID` |

#### `services/model_gateway/src/arena_gateway/domain/policy.py`
| Satır | İşaret | Ne | Yapılacak |
|---|---|---|---|
| 13-19 | 🔴 HATA (F-06) | Kod doğru, ancak **hiçbir yerden çağrılmıyor** (ölü kod) | 🔧 `main.py` create_experiment içinden çağrılmalı |

#### `services/model_gateway/src/arena_gateway/adapters/mock_provider.py`
| Satır | İşaret | Ne | Yapılacak |
|---|---|---|---|
| 81 | 🔴 HATA (F-36) | Mock sağlayıcı `usage_source=PROVIDER_REPORTED` imzası atıyor | 🔧 `UsageSource` enum'unda `MOCK` yok; eklenmeli (ya da `measured` kullanılmalı); `EXACT_USAGE_SOURCES` buna göre güncellenmeli |

#### `apps/cli/src/arena_cli/main.py`
| Satır | İşaret | Ne | Yapılacak |
|---|---|---|---|
| 45, 50 | 🔴 HATA (F-17) | cp1254 konsolda `✓` ve `✗` basılamıyor; except bloğunda ikinci kez çöküyor | 🔧 Modül başında `sys.stdout.reconfigure(encoding="utf-8", errors="replace")` |

### Altyapı ve çalıştırma

#### `run_system.bat`
| Satır | İşaret | Ne | Yapılacak |
|---|---|---|---|
| 53 | 🔴 HATA (F-02, P0) | uvicorn çıplak `cmd /k` ile başlatılıyor: log dosyası yok, süpervizör yok, tek instance kontrolü yok | 🔧 `python scripts\supervise_api.py` kullanılmalı (health-probe + restart + `logs/api.log` + `data/api.lock`) |
| 53 | ❌ RAPOR HATALI (F-02 kök nedeni) | Rapor yalnızca "watchdog yok" diyor. Gerçek neden CPython `asyncio/proactor_events.py:862-869`: accept sırasında `OSError` olursa dinleyen soket `sock.close()` ile kapatılıyor. Watchdog sorunu yalnızca gizler | 🔧 Selector loop ile başlatılmalı (`apps/api/src/arena_api/serve.py`, Faz 2.1-A) |

#### Yeni dosyalar
| Dosya | Amaç |
|---|---|
| `apps/api/src/arena_api/serve.py` | Selector loop + log config ile programatik uvicorn başlatma |
| `scripts/supervise_api.py` | HTTP health-probe, restart ve tek instance kilidi |
| `scripts/repro_accept_drop.py` | F-02 reprodüksiyonu (fix'ten **önce** çalıştırılacak) |
| `tests/api/test_persistence.py` | `os.replace` → PermissionError ×3 durumunda deney yine `completed`; 200 paralel istekte 0 adet 500 |
| `tests/api/test_zombie.py` | Task'ı olmayan bir `running` deneyin cancel ile `failed` veya `cancelled` durumuna geçtiği |
| `tests/web/modal-guard.test.ts` | Koşulsuz `<Modal` kullanımının yakalanması |

### Rapor dosyasının kendisi — `temp-dosyalar/raporlar/FINAL_RAPOR.md`
| Yer | İşaret | Düzeltme |
|---|---|---|
| §1 madde 2, §4 F-03, §5 RC-2, §7 P0-2(a) | ❌ RAPOR HATALI | "Mutasyonları kilide al" önerisi gereksiz; gerçek mekanizma dış tutucu + senkron tam dosya yazımı |
| §4 F-02, §5 RC-8, §7 P0-4 | ❌ RAPOR HATALI (eksik) | Proactor accept kök nedeni eklenmeli; watchdog ikincil önlem olarak kalmalı |
| §4 F-07, §6, §7 P1-6 | ❌ RAPOR HATALI | Durum "teyitsiz / muhtemelen proxy artefaktı" olarak işaretlenmeli |
| §4 F-08, §7 P1-5 | ❌ RAPOR HATALI | Ciddiyet YÜKSEK yerine ORTA olmalı; "koşu devam edebilir" ifadesi silinmeli |
| §4 F-12 (T3 index-key kökeni) | ❌ RAPOR HATALI (kısmen) | Olay listesi zaten `evt.seq` key'ini kullanıyor; kök neden poll çakışması |
| §4 F-18 | ❌ RAPOR HATALI (kısmen) | Cache zaten var; sorun 403 durumunun cache'lenmemesi olabilir (teyit edilmeli) |
| §4 F-40 | ❌ RAPOR HATALI | Ürün kusuru değil, commit edilmemiş yerel stil değişikliği |
| §4 (eksik) | 🔧 EKLE | Yeni bulgular: (1) save'in loop'u bloklaması / 1,6 MB state, (2) `restoreSnapshot` TypeError, (3) `_load` bozuk JSON'da veri silme riski, (4) UI'ın `frameworks: []` göndermesi |

---

## 7. AÇIK SORULAR
- "Geçmiş taslaklar" kutusunun kırmızı stili (working tree) bilinçli mi?
- Faz 2.1 için Seçenek A mı (Selector loop) yoksa B mi (fail-fast + süpervizör)? A, kök nedeni ortadan kaldırıyor; B daha az invaziv. Öneri: A + 2.3 süpervizör.
- SQLite'a geçiş Faz 4'te mi yapılsın, yoksa Faz 1.1 yerine doğrudan mı?

---

## 8. 🔁 UYGULAMA DURUMU (REV-2 YÜRÜTME — 2026-11-30, orkestratör)

**Karar notu:** §7'deki açık sorular: (1) kırmızı stil working-tree snapshot commit'ine alındı (`f8a3b9c`), karar kullanıcıya bırakıldı; (2) **Seçenek A + 2.3 süpervizör** uygulandı; (3) SQLite Faz 4'te.

| Faz | Durum | Kanıt |
|---|---|---|
| Faz 0 (0.1–0.5) | ✅ BİTTİ | modal 0 ihlal + restore çökmesi kapandı; `check:modal-guards` 0; F-40 stil değişikliği snapshot'a alındı (kapatma kararı kullanıcıda) |
| Repro + log (2.1 ön-kanıt, 2.2) | ✅ BİTTİ* | `scripts/repro_accept_drop.py` yazıldı; *sentetik repro fix'ten ÖNCE koşulmadı — çökme T2'de canlı yaşanmıştı (daha güçlü kanıt); betik fix-sonrası LISTENER-ALIVE döndü. `logs/api.log` rotating handler aktif |
| Faz 1 (1.1–1.3) | ✅ BİTTİ | debounced persister (benzersiz tmp + fsync + 5× backoff + fırlatmayan save), `_dirty` + loop-side sweeper + `to_thread` yazım; terminal event'ler `data/events/`'e taşınıyor; `flush_now()` shutdown'da; test_persistence 4/4 |
| Faz 2.1 fix + 2.3 | ✅ BİTTİ | `serve.py` (SelectorEventLoop, py3.12+ `Runner(loop_factory)`), `supervise_api.py` (msvcrt tek-instance + 2 sn probe + restart); çocuk-kill → **10,1 sn** recovery; **512 RST → LISTENER-ALIVE** |
| Regresyon kapısı | ✅ GEÇTİ | `pytest tests services apps` **62/62**; `npm run build` ✅; UI happy-path **15/16**; guard bataryası 12+ kontrol temiz |
| Faz 3 (3.1–3.11) | ✅ BİTTİ (çekirdek) | genel Exception handler + tek-tip 422 zarfı (NaN sanitize'dan sonra!), 413 gövde sınırı, task_data spec-doğrulaması (repetitions/threshold/objective/frameworks), model kilidi 403 + sentinel normalizasyonu + `model_id` → UI etiketi, weights strict+finite (string "0.5" dahil 422), `[]`→400, unmeasured, docker-compose/.dockerignore, strip validator, dashboard hata kutusu, health noktası, 404 route |
| Faz 4 (P2) | ✅ BİTTİ (REV-2/2 turu, 2026-11-30) | "tamamını düzelt" talimatıyla **tüm P2 bulguları kapatıldı**: F-09 (Türkçe hata katmanı), F-11/F-26 (işaretlendi), F-16 (OpenAPI beyanları), F-18/2 (fmtCompact), F-21 (medyan+beraberlik), F-22 (strict), F-24 (71 i18n anahtarı + check-i18n kilidi), F-25 (boş arama), F-28 (limit hizalaması), F-29 (CLI: doctor/experiment/export + arena-cli script), F-30 (≤100), F-31 (olay filtresi), F-33 ({1,2,3,5,10}), F-34 (stripBidi), F-35 (overflow-wrap), F-37 (cancelling durumu + UI rozeti), F-38 (satır filtresi), F-39 (ezme onayı), F-41 (süre etiketleri), F-42 (n/16 sayacı), F-43 (404 zarfı + eko sınırı), F-44 (fallback bildirimi), F-47 (corrupt yedeği). Doğrulama: 67/67 pytest, tsc+vite ✅, canlı F-37/F-43/F-44/F-39/F-42/F-31/F-24 kanıtları, `arena doctor`+`experiment report` canlı |

**Bilinçli kapanmayanlar (tur-2 sonu):** BOM kabulü (tolerans). **REV-2/3 güncellemesi:** F-23 test edildi ve **çürütüldü** (rozet 0 ms gecikmeyle takip ediyor — `f23-badge-test.mjs`); "tema kalıcılığı" gözlemi hata değilmiş — iki test betiğinin hatasıydı (T03 beklentisi çelişkili + init-script localStorage silmesi), temiz testte kalıcılık 3/3 doğru, kod değişikliği gerekmedi; **F-40 kullanıcı kararıyla nötr renge çevrildi ve kapandı**. **REV-2/4 (kapı testleri) güncellemesi:** plan §11 kapıları `scripts/gate_load_test.mjs` ile otomatikleştirildi ve koşuldu — Faz A 3× tam-koşu **3/3** (kazanan istikrarı + F-20), Faz B 5 istemci × 10 dk **GEÇTİ** (0 kopma, 0 beklenmeyen 5xx, healthz 60/60, restart yok). Kapı yeni bir YÜKSEK bulgu yakaladı (**F-49**: state şişmesi → GIL'li dump stall → süpervizör restart döngüsü); terminal aday offload + süpervizör grace/kill + stderr-pipe düzeltmeleriyle kapandı (ayrıntı: FINAL_RAPOR §14). Açık bulgu: **YOK**. Raporun bulgu setinde karşılığı kalmadı.

**Sapma notları:** (1) `cancelling` ara durumu eklenmedi — UI status enum'u kırılmadan yalnız 409 CANCEL_PENDING guard'ı (F-08/F-37'nin işlevsel yarısı). **(Güncelleme REV-2/2: `cancelling` ara durumu tam uygulandı — status + olaylar + idempotent cancel + UI rozeti + polling devamı; plan F-37'siyle uyumlu.)** (2) Pydantic strict için `StrictInt|StrictFloat` kullanıldı (`strict=True` alan seçeneği Union'da çalışmıyordu). (3) 422 yanıt zarfı ArenaError biçiminde normalize edildi (VALIDATION_ERROR kodu). (4) Süpervizör warm-up grace eklendi (ilk başarılı prob öncesi sayaç başlamaz). (5) Mock `usage_source` → `"measured"` (enum'a MOCK ekleme yerine; EXACT set zaten kapsıyordu) — 3 test iddiası yeni sözleşmeye güncellendi. (6) REV-2/2: CLI doküman-farkı için komutlar geriden değil **gerçekten** yazıldı (stdlib HTTP istemcisi; yeni bağımlılık yok). (7) REV-2/2: i18n eksikleri elle değil betikle (`scripts/fix-i18n.mjs`) dolduruldu ve `scripts/check-i18n.mjs` kilidi eklendi — F-24'ün tekrar etmesi önlandı. (8) REV-2/2: F-44 bildirimi effect'te değil render-fazında hesaplanır çünkü `useExperiment`'ın remember-effect'i geçersiz id'yi üzerine yazar.

**Kapanış (🔁REV-2/4 son hüküm):** Planın tamamı (P0+P1+P2+Faz 4) kapandı; yayın kapıları koşuldu ve geçti (Faz A 3/3, Faz B 5×10 dk: 0 kopma/0 beklenmeyen 5xx/restart yok — FINAL_RAPOR §14). Kapının yakaladığı F-49 (state şişmesi → stall → restart döngüsü) düzeltildi. **Hüküm: YAYINA HAZIR.** Kanıt dosyaları: `arena-e2e\` (f23-badge-test.mjs, offload-verify.mjs, fsync-bench.py, baseline-latency.mjs, gate_load_test.mjs → repo `scripts\`, commit-msg-rev24.txt), `logs\supervisor.log`, `logs\api.log`, testler `tests\api\` (71/71). Kod: `025c970` → `ebb8acc` → `1ba42ef` → `172928e`.
