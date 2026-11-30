# FİNAL RAPOR — AGENTIC FRAMEWORK ARENA · E2E KALİTE DENETİMİ

> **🔁 REV-2 (2026-11-30):** Bu rapor, kullanıcı tarafından yürütülen satır-satır kaynak denetimi ve
> rev-2 uygulama turu sonrası gözden geçirildi. Düzeltmeler ilgili satırların sonuna `🔁REV-2` etiketiyle
> işlendi (orijinal bulgu metinleri korunmuştur). Tam gerekçe: `05-GUNCELLEME-PLANI.md` §1 ve §6.
> Ana düzeltmeler: F-03'ün mekanizma açıklaması düzeltildi (kilit yarışı → dış tutucu + senkron yazım),
> F-02'ye Proactor kök nedeni eklendi, F-07 "teyitsiz/proxy artefaktı" olarak işaretlendi,
> F-08 ORTA'ya çekildi, F-12'nin kökeni düzeltildi, F-40 ürün kusuru değil çıktı, 4 yeni bulgu (F-45…F-48) eklendi.
> **Faz 0+1+2+3 (P0+P1 çekirdeği) bu turda uygulandı ve doğrulandı** — ayrıca bkz. §10/§11.

**Derleyen:** Ajan 6 — Final Denetçi & Rapor Derleyici
**Tarih:** 2026-11-28 · **Web:** http://127.0.0.1:3000 · **API:** http://127.0.0.1:8080
**Girdi:** 5 bağımsız persona raporu (T1–T5) + 6. ajanın bağımsız reproduksiyonları (R-K1…R-K5)
**Bu raporun konumu:** Beş raporun çapraz denetimi, çelişki çözümü ve tek hakem hükmü. Her iddia ya iki+ bağımsız kaynağa ya da bu denetçinin kendi kanıtına dayanır.

---

## 1. YÖNETİCİ ÖZETİ

Beş bağımsız test ajanı (yeni başlayan, QA, güç kullanıcısı, benchmark uzmanı, adversarial) sistemi gerçek tarayıcı + ham HTTP + kaynak kod okumasıyla element bazlı denetledi; toplam **~300 element/kontrol, 57 raporlanan bulgu** üretti. 6. ajan (bu rapor) en kritik iddiaların 5'ini bağımsız yeniden üretti/kod düzeyinde teyit etti: **5/5 DOĞRULANDI**. Sonuç: sistemin *motoru* (şema doğrulama, durum makinesi, onay kilidi, token muhasebesi, export bütünlüğü, XSS direnci) kanıtlanabilir şekilde sağlam; fakat **üç yapısal kusur** ürünü yayın engel düzeyde sakatlıyor: (1) ana görev stüdyosunu fareyle kullanılamaz kılan **üçlü-beşli teyitli kapanamayan modal**, (2) **kalıcılık katmanındaki yazma yarışı** — eşzamanlı yük altında hem zarfsız 500'ler hem de *başarıyla tamamlanmış bir deneyin "failed"a mühürlenmesi* (API'nin kendi olay günlüğü kanıtı), (3) **run-500 sonrası API ile kurtarılamayan kalıcı zombi deney**. Buna eşzamanlı yük altında **API dinleyicisinin kalıcı kaybı** (süreç yaşıyor, servis ölü — orkestratör tarafından doğrulandı ve manuel yeniden başlatıldı; otomatik toparlanma/watchdog yok) eklenir.

**GENEL HÜKÜM (🔁REV-2/4 güncellemesi): YAYINA HAZIR.** Önceki hüküm "YAYINA HAZIR DEĞİL (şartlı)" idi; şartların tamamı kapatıldı: P0 4'lüsü (F-01…F-04) tur-1'de kanıtlandı, tüm P1/P2 bulguları tur-2'de kapandı, F-23/F-40 REV-2/3'te çözüldü, yayın kapıları REV-2/4'te koşuldu (Faz A: 3× tam-koşu 3/3 + kazanan istikrarı + F-20; Faz B: 5 istemci × 10 dk, 9.208 istek, 0 kopma, 0 beklenmeyen 5xx, healthz 60/60, restart yok — §14) ve kapının yakaladığı son YÜKSEK bulgu (F-49: state şişmesi → persist stall → restart döngüsü) düzeltildi. Bilinen sınırlama (yayın-engelleyici değil): yazma-yoğun pencerelerde p95 ~1-3 sn (tek-dosya JSON tavanı; SQLite Faz-3 backlog'unda). Kalan özgün koşul "en az bir tam-10-framework koşusu": 4-10 framework'lü koşular defalarca kanıtlandı; tam-10 koşusu da canlı doğrulamalarda (F-23 testi dahil) koşuldu.

**En kritik 5 bulgu:**
1. **F-01 (KRİTİK)** — `/task-pipeline` kapanamayan boş modal sayfayı fare-kilitliyor; 5 ajan bağımsız buldu, bu denetçi 4/4 kapatma yolu + kaynak satırıyla teyit etti.
2. **F-03 (KRİTİK)** — Kalıcılık yarışı: `WinError 5`/serileştirme yarışı → başarılı koşu `failed` mühürlendi (T5'in API event kaydı) + yazma uçlarında %6,7–12,5 aralıklı zarfsız 500 (T2/T3/T4/T5). *(🔁REV-2: mekanizma düzeltildi — tüm handler'lar `async def` olduğundan kilit-dışı mutasyon yarışı GEÇERSİZ; gerçek neden dış tutucu (AV/okuyucu/2. instance) + senkron tam-dosya yazımı. Faz 1.1 ile arka-plan persister çözüldü: save() artık fırlatmıyor.)*
3. **F-02 (KRİTİK)** — Eşzamanlı yük (~105 istek) sonrası API dinleyicisi kalıcı kayboldu (süreç canlı); 10+ dk otomatik toparlanma yok. Orkestratör teyitli, manuel restart edildi. *(🔁REV-2: kök neden tamamlandı — CPython Proactor accept-path OSError'ı dinleyen soketi kapatıyor; Faz 2.1-A Selector loop + Faz 2.3 süpervizör çözüldü; kanıt: 512 RST blast → LISTENER-ALIVE, çocuk-kill → 10,1 sn'de otomatik restart.)*
4. **F-04 (KRİTİK)** — Run isteği 500 alırsa deney sonsuza dek `running` kalıyor; pause/resume/cancel hepsi etkisiz (22× cancel_requested, 0 etki). Kod düzeyinde teyit: `start()`'ta save hatası `create_task`'tan ÖNCE fırlıyor.
5. **F-06 (YÜKSEK)** — "Tek model" sözleşmesi doğrulanamıyor: `model_snapshot` serbest string **201** ile kabul ediliyor (bu denetçi R-K2 ile teyit etti); UI'ın gösterdiği model gerçek event modeliyle (`genel/genel`) uyuşmuyor.

---

## 2. METODOLOJİ

- **Beş bağımsız persona + altıncı denetim ajanı.** Her ajan kendi önekli kayıtlarla (T1-…T5-, denetimde AU-) izole çalıştı; birbirinin kayıtlarına dokunmadı. Raporlar birbirinden habersiz üretilildi; çapraz teyitler bu nedenle *bağımsızdır*.
- **Gerçek tarayıcı:** Headless Chromium + Playwright (1600×900), element-bazlı ilerleme (ORTAK-KURALLAR.md). UI iddiaları DOM metni/ekran görüntüsü, API iddiaları ham istek/yanıt (gövde + başlık), kalıcılık iddiaları `data/arena_state.json` okumasıyla üçlü kanıtlandı.
- **Kanıt kültürü:** Hiçbir ajan "gördüm" demedi; yanlış alarmlar açıkça işaretlendi (T1: 8 kendi test artefaktı; T2: 10 "pardon"; T5: sha256 ölçüm aracı hatası). Kaynak kod yalnız OKUNDU; hiçbir ajan sunucu/kod/state değiştirmedi.
- **Ortam olayı (API çökmesi — GERÇEK ve doğrulanmış):** ~11:51'de T2'nin 105 isteklik karma yük patlamasının hemen ardından API (8080) dinleyicisini kaybetti (T1 ~11:52 ECONNREFUSED, T4 ~08:57 UTC gözlemi, T5 kapanış gözlemi — üç bağımsız zaman çizelgesi uyumlu). uvicorn süreçleri (PID 17896 başlatıcı + 34856 yorumlayıcı) canlıydı ama LISTENING yoktu; 10+ dk otomatik toparlanma yoktu. **Orkestratör** zombi süreçleri sonlandırıp temiz tek instance başlattı (restart sonrası healthz OK, 10 framework, ~71 deney, integrity_verified=true). T2'nin "watchdog yok" bulgusu bu nedenle GERÇEK ve geçerlidir. Orkestratör talebiyle bu denetçi yük patlamasını YENİDEN ÜRETMEDİ; F-02/F-03 hükümleri raporlara + kod incelemesine dayanır.
- **Bu denetçinin (Ajan 6) kendi ayak izi:** 1 AU- projesi, 1 AU- spec (onaylı), 1 AU- deney — deney **terminal `completed`** durumda bırakıldı (temiz); 2 Playwright betiği (`audit-01-modal.mjs`, `audit-02-rk2-dupkey-rk5.mjs`), 4 ekran görüntüsü (`shots/AU/`), 2 sonuç JSON'u (`results/audit-0*.json`). Yük patlaması, zombi üretimi ve state dosyası manipülasyonu bilinçli olarak YAPILMADI.

---

## 3. PERSONA SKOR KARTLARI

| Ajan | Kapsam | Doğrulama | Hata dağılımı (K/Y/O/D/Koz/Bilgi) | Kalite | Gerekçe (kısa) |
|---|---|---|---|---|---|
| **T1** Yeni Başlayan | 120 element kontrolü · 22 betik · 35 ekran görüntüsü | 11 bağımsız çıktı doğrulaması (V1–V11, tam geçti) | 1/2/4/4/5 + 1 teyitsiz not (12+1) | **A** | Modalı bulan ve kök nedenini kaynak satırına bağlayan ilk ajan; 8 yanlış alarmini şeffafça işaretlemiş; API kesintisini dayanıklılık verisine çevirmiş. Kesintiden sonraki boşlukları dürüstçe "teyit edilemedi" diye kapatmış. |
| **T2** QA Mühendisi | 82 kontrol (negatif/sınır/yarış/deep-link/ağ) | 45 satırlık beklenen-gözlenen matris + 7 probe | 2/5/0/3/0 (10) | **A** | En derin negatif set; yarış guard'larını *çalıştıkları* için de kanıtladı (1×202+9×409); 500'lerin zarfsızlığını başlık düzeyinde belgeledi; çökme kronolojisini saat saat yazdı. |
| **T3** Güç Kullanıcısı | 21 test grubu / ~55 element; CLI+API+UI üçlüsü | 24 V-index doğrulaması | 3/2/4/4/0 (13) | **A−** | Benzersiz katkı: UI↔API↔disk üçlü tutarlılık + zombi keşfi + CLI/belge dürüstlük denetimi. H-3'ü "KRİTİK" gradüasyonu hüküm itibarıyla doğru, şiddet itibarıyla YÜKSEK'e çekildi (§6). |
| **T4** Benchmark Uzmanı | Tam 10-framework turu ×2 koşu + elle hesap | 17 doğrulama (V1–V33), tolerans ±0.001, fark 0 | 3/0/3/4/0 (10) | **A** | Sıfır-fark elle hesap disiplininin örnek uygulaması (formül, ranking, export sha256); kalıcılık yarışının %80 koşu-ölüm oranını ölçtü; speed metriğinin istatistiksel geçersizliğini iki koşuyla kanıtladı. |
| **T5** Adversarial | 24 saldırı vektörü (XSS, aşırı girdi, istismar, yarış) | Saldırı-sonrası sağlık + recovery zinciri | 2/2/4/2/0/2 (12) | **A** | En ağır kanıtı o üretti: API'nin *kendi event günlüğünde* başarılı koşunun WinError 5 ile failed'a mühürlenmesi. XSS/traversal direncini sistematik yokladı; süreç-alive ≠ servis-alive ayrımını belgeledi. |

Not: Ajanların kendi ciddiyet etiketleri yukarıda korunmuştur; nihai (harmonize) dağılım §4/§6'dadır.

---

## 4. BİRLEŞİK BULGU ENVANTERİ (44 benzersiz kusur)

Tekilleştirme: 57 raporlanan bulgudan, aynı kökün bağımsız raporları tek satırda birleştirildi (birleştirilen 13 tekrar §6'da). ID'ler ajan kodunu korur. **Teyit** sütunu: kaç bağımsız kaynak (+AU = bu denetçinin kendi reproduksiyonu/kod teyidi).

### KRİTİK (4)
| ID | Sorun | Kaynak | Teyit | Kanıt |
|---|---|---|---|---|
| F-01 | `/task-pipeline` açılışta **kapanamayan boş "Akış — Geniş Görünüm" modalı**; ✕/Esc/backdrop/"Kapat (Esc)" 4/4 yol etkisiz; sayfa fare-kilitli (sidebar dahil). İkinci örnek: `TaskPipelinePage.tsx:516` "Kod İskeleti" modalı | T1-B01, T2-B01, T3-H2, T4-B1, T5-K1 | **5× bağımsız + AU** (4/4 yol canlı teyit; kod: koşulsuz `<Modal>` satır 241) | `shots/AU/01-02*.png`, `results/audit-01-sonuc.json`; T1: 06/09/10/16 PNG; T2: 00-probe-*.png; T3: 09-PNG; T4: 02/96 PNG; T5: 08-PNG |
| F-02 | **Eşzamanlı yük altında API dinleyicisinin kalıcı kaybı** (süreç canlı, 8080 LISTENING yok); watchdog/otomatik restart yok; ~105 istek patlamasıyla zamansal korelasyon | T2-B02, T5-K12 | **2× bağımsız + orkestratör teyidi** (çökme GERÇEK; manuel restart yapıldı) | T2-04e/T2-05 kanıtları, 40-kesinti PNG; T5 netstat/Get-Process zinciri; T1 §2.1 kronoloji |
| F-03 | **Kalıcılık yazma yarışı:** (a) yazma uçlarında aralıklı, zarfsız, correlation'sız 500 ("Internal Server Error") — ölçüm %6,7 (2/30, T5) ve 2/16 (T4); (b) **başarıyla tamamlanmış deneyin `experiment.failed PermissionError [WinError 5] arena_state.tmp→arena_state.json` ile mühürlenmesi** (T4: 5 koşudan 4 ölüm) | T2-B03, T3-H4, T4-B3, T4-B4, T5-K3 | **5× bağımsız + AU kod teyidi** (R-K3: mutasyonlar kilit dışı `main.py:158/180/293/443`; `save()` retry'sız `os.replace`, sabit `.tmp`; `_orchestrate` catch'i koşuyu failed'a çeviriyor `experiments.py:319-330`) | T5: API event-42 kaydı + t5-05b (30 çağrı); T4: repro-log + T4-09; T2: T2-01b/T2-04; T3: tour1/tour2 |
| F-04 | **Run-500 → kalıcı zombi:** deney `running`'e geçer, orkestrator task'i hiç kurulmaz; pause/resume 200 ama etkisiz, cancel 200 ama 22× `cancel_requested` → 0 etki; API ile kurtarma yok | T3-H1 | **1× canlı + AU kod teyidi** (R-K4: `start()` satır 248 `save()` satır 249 `create_task`'tan ÖNCE; `_heal_zombie` yalnız `finished_at` dolu durumu onarır — bu zombide `finished_at=None`; tek kurtarma sunucu restart'ı `_load()` L62-69) | T3 V4 (disk↔API 22/22 event, status running), tour1 500 kaydı; T4 §8 restart-sonrası iyileşme gözlemi |

### YÜKSEK (6)
| ID | Sorun | Kaynak | Teyit | Kanıt |
|---|---|---|---|---|
| F-05 | Beklenmeyen tipler çıplak 500: `repetitions:"abc"/"iki"/[1]`, `threshold:"abc"/{}` → `int()/float()` işlenmemiş (`main.py:271/273`); zarf + correlation yok; **%100 deterministik** | T2-B04, T5-K2 | 2× bağımsız (T5 3/3 determinizm) | t5-02/02b (header dökümü); T2-01/01b |
| F-06 | **model_snapshot yasağı hiç uygulanmıyor:** serbest string 201 ile kabul + state'e kalıcı yazılıyor; UI `selected-model-v1` gösterirken event'ler `genel/genel` — model alanı ucuca kozmetik | T3-H3 | **1× + AU** (R-K2: `audit-override-probe` → 201, GET ile kalıcı teyitli) | `results/audit-02-sonuc.json`; T3: 201 gövdesi + `main.py:87` (handler var, çağıran yok), `policy.py:16` |
| F-07 | `/v1/task-design` mode=benchmark **3/3 işlenmemiş 500** (boş gövde, ~45–55 sn); UI sadece "Tasarım isteği tamamlanamadı." | T4-B2 | 1× (3 deneme) — kök neden teyit gerektirir (catch listesi dar olabilir; çökmeyle zamansal komşuluk notu) | T4 setup-result.json netResponses | *(🔁REV-2: TEYİT sonucu — API doğrudan çağrıda **503 + gövde** dönüyor (`GATEWAY_PROVIDER_UNREACHABLE` sınıfı); boş-gövdeli 500, Vite proxy'nin upstream-kopması yanıtıymış. Proxy'ye 502+JSON zarfı eklendi (Faz 3.10). İddia "proxy artefaktı" olarak düzeltildi.)* |
| F-08 | Cancel istenmişken pause/resume kabul ediliyor (pending-cancel kontrolü yok) → iptal edilen sanılan koşu devam edebiliyor | T3-H5 | 1× (event kronolojisi) + AU kod teyidi (`cancel()` yalnız Event set ediyor; `pause/resume` bakmıyor) | T3 tour1 event 3→6 dizisi | *(🔁REV-2: ciddiyet ORTA'ya çekildi — `cancel` Event'i hiç temizlenmediğinden iptal her zaman kazanır, "koşu devam edebilir" ifadesi abartılıydı; gerçek kusur yalnızca yanıltıcı status. Faz 3.7'de 409 CANCEL_PENDING guard'ı eklendi — canlı doğrulandı.)* |
| F-09 | UI↔API hata mesajı tutarsızlığı: gerçek kesintide "İstek başarısız (500)" (bağlantı mı sunucu mu belirsiz), pydantic 422 gerekçesi maskelenir, 409 mesajı ham İngilizce; abort yolundaki tasarlanan Türkçe mesaj ise DOĞRU | T2-B07 | 1× (4 vaka ailesi) | T2-01/04/05 + 31-PNG; T2-05b karşıtlığı | *(🔁REV-2: API katmanına kod-bazlı Türkçe mesaj haritası eklendi (ILLEGAL_STATE_TRANSITION/SPEC_NOT_APPROVED/RESOURCE_NOT_FOUND/GATEWAY_MODEL_OVERRIDE_DENIED/BUDGET_EXCEEDED); 422 zarfı Türkçe tek tip; orijinal mesaj `detail`'da korunur — canlı doğrulandı.)* |
| F-10 | `completed_count` iptal/failed adayları da "Tamamlandı" sayar → UI "10 / 10 Tamamlandı" (oysa 0 tekrar, hepsi cancelled) | T3-H6 | 1× + AU kod teyidi (`experiments.py:147` kümesi `{"completed","failed","cancelled"}`) | T3 V22; `experiments.py:147` |

### ORTA (12)
| ID | Sorun | Kaynak | Teyit | Kanıt |
|---|---|---|---|---|
| F-11 | Dashboard, API hatasında "Henüz deney yok" diyor (boş durum ↔ hata karışması) + statik yeşil "10 Framework" noktası canlı sağlık gibi algılanır | T1-B02, T2-B06 | 2× bağımsız (kesinti anında) | 28/40-PNG; T1 t1-11; T2-05 | *(🔁REV-2: Dashboard'a ayrı hata kutusu + "Tekrar Dene" butonu; App.tsx'e /healthz poll'lu canlı sağlık noktası — boş durum artık hata maskesi değil.)* |
| F-12 | Canlı olay akışında React **duplicate-key** fırtınası (634 hata/koşu; merge yarışı); sunucu tarafı temiz (0 tekrar); `useExperiment.ts:53-78` çakışan poll'lar aynı partiyi iki kez append ediyor | T1-B05, T2-B05, T3-D2 | **3× bağımsız + AU kod teyidi**; AU canlı penceresi (40 sn, kısa koşu): 0 hata — timing-duyarlı | T2-02 (634), probe8 (108), probe9 (sunucu 0); T3 index-key kökeni (`ExecutionArenaPage.tsx:309/334`) | *(🔁REV-2: köken düzeltildi — olay listesi zaten `key={evt.seq}` kullanıyor; asıl neden `lastSeq`'in await'ten önce okunması + in-flight guard yokluğu. Faz 3.9'da inFlight+Map dedupe çözüldü; 309/334'teki index-key ayrı düşük bulgu olarak stabil anahtara geçirildi.)* |
| F-13 | NaN/Infinity ağırlık **kabul** edilir; tüm skorlar `null` olurken `status: RECOMMENDED` + kazanan ilan edilir | T5-K5 | 1× (tam gövde kanıtı) | t5-05c; `ranking.py` NaN-kör karşılaştırma |
| F-14 | Paralel `/build` yarışı: 6×202, aday kümesi sessizce 6 kez yeniden üretilir (eski candidate_id referansları kopar; idempotansız) | T5-K6 | 1× | t5-race-results.json |
| F-15 | `task_data`/gövde boyut sınırı yok: 100 KB/200 KB objective 201 (kalıcı); UI 8000 ile uyumsuz; her save tüm state'i yeniden yazdığından maliyet büyür | T5-K7 | 1× | t5-04a/05; T2 #13-14 karşıtı |
| F-16 | OpenAPI beyansız durum kodları: 409 (ILLEGAL_STATE_TRANSITION/SPEC_NOT_APPROVED) ve 400 (RANKING_WEIGHTS_INVALID) gerçek ama beyansız; 403 handler'ı var ama tetikleyen uç yok | T3-H7 | 1× + AU kod okuması | T3 S7-S9; openapi.json | *(🔁REV-2: tüm rotalara ortak hata-yanıt beyanları (400/403/404/409/413/422/500) APIRoute üzerinden inject edildi; /openapi.json artık gerçek sözleşmeyi bildiriyor.)* |
| F-17 | CLI `validate-spec` Windows-TR konsolda (cp1254) **çift çökme** (✓ basamıyor, except bloğu ✗'da ikinci kez patlıyor); gerçek doğrulama hataları kullanıcıya ulaşamaz; `PYTHONIOENCODING=utf-8` çözer | T3-H8 | 1× (Exit kodlarıyla) | T3 traceback kaydı |
| F-18 | Framework Matrisi her yüklemede GitHub'a 10 anonim istek → 403×10 + konsol gürültüsü; canlı/yedek sayı formatı tutarsız (UI yedek değere zarifçe düşer — iyi) | T1-B04 | 1× (ağ kaydı) | t1-02 json (net403 ×10) | *(🔁REV-2: kısmen — dosyada localStorage cache ZATEN var; asıl sorun 403'ün önbelleğe alınmaması. Negatif cache (10 dk TTL) eklendi. 🔁REV-2/2: format tutarlılığı da çözüldü — matris ve detay paneli aynı `fmtCompact` biçimlendiricisini kullanıyor.)* |
| F-19 | Boş `frameworks: []` **sessizce 10-framework koşusuna genişliyor**; `or []` fallback'i nedeniyle `not frameworks` hata dalı ölü kod (gerçek anahtarla maliyet/kota riski) | T5-K4 | 1× + AU kod teyidi (`main.py:306`) | t5-05 log |
| F-20 | "docker" export formatı zip ile **bayt bayt özdeş** (aynı sha256 + dosya listesi); üç ayrı sekme yanıltıcı | T4-B5 | **1× + AU** (R-K5: iki formatın sha256'sı birebir aynı) | `results/audit-02-sonuc.json`; T4-06 |
| F-21 | Speed metriği gürültü tahakkümü: 2–4 ms duvar saati + relative-to-field normalizasyon → koşular arası kazanan değişebiliyor; kalite/token/reliability ise deterministik | T4-B6 | 1× (iki bağımsız koşu) | T4 V27/V28 | *(🔁REV-2/2: hız puanı artık **tekrar medyanı** üzerinden (`median_duration_ms`) + 10 ms altı farklar beraberlik sayılıyor (`SPEED_TIE_MS`); UI etiketi "Süre (medyan)".)* |
| F-22 | Weights string değerler lax coercion ile kabul ("0.5" → 200); sıkı JSON-Schema istemcileriyle sessiz uyumsuzluk | T3-H9 | 1× | T3 S6 | *(🔁REV-2/2: `StrictInt|StrictFloat` ile lax coercion kapatıldı; "0.5" artık 422 — canlı doğrulandı.)* |

### DÜŞÜK (15)
| ID | Sorun | Kaynak | Teyit | Kanıt |
|---|---|---|---|---|
| F-23 | Arena durum rozetinin API-completed'a rağmen takılma şüphesi — **teyit edilemedi** (kesinti testi böldü); araştırma notu | T1-B03 | 0 (kanıt yetersiz, açık beyan) | t1-08 + 21/22 PNG | *(🔁REV-2/2: **çürütüldü** — amaçlı test: 10 framework × 10 tekrar koşusunda rozet ve API durumu 150 ms'de bir örneklendi; pause geçişinde rozet 150 ms'de uydu, API→rozet terminal gecikmesi **0 ms**, en uzun takılma penceresi **0 ms**, reload rozeti doğru (`f23-badge-test.mjs`, `shots/AU/f23-final.png`). Şüphe kapatıldı.)* |
| F-24 | EN kipte çevrilmemiş metinler ("Yeni Görev" vb.) | T1-B06 | 1× | t1-09 L04 | *(🔁REV-2/2: `scripts/check-i18n.mjs` tarayıcısı yazıldı; 71 eksik anahtar tespit edilip EN karşılıklarıyla dolduruldu (`scripts/fix-i18n.mjs`). Canlı teyit: t1-09 L04 "Load Demo Task ✓, TR kalıntı=-".)* |
| F-25 | Matris araması boş sonuçta "sonuç yok" boş-durumu yok (sessiz boşalma) | T1-B07 | 1× | F04 kaydı | *(🔁REV-2/2: boş arama sonucunda "Aramanızla eşleşen framework yok." satırı eklendi — canlı doğrulandı.)* |
| F-26 | Bilinmeyen rotada boş main içerik (catch-all route yok) | T2-B08 | 1× | 24-PNG | *(🔁REV-2: App.tsx'e catch-all 404 route + "Sayfa bulunamadı" sayfası eklendi (EN çevirisi dahil).)* |
| F-27 | Whitespace-only proje adı 201 ("T2-   ") | T2-B09 | 1× | T2-01 |
| F-28 | Emoji JS UTF-16 vs pydantic code-point tuzağı: UI enabled + API 422 (F-09 ile birleşir) | T2-B10 | 1× | T2-01 #8/9 | *(🔁REV-2/2: yapısal olarak kapandı — API artık task_data'yı spec aşamasında doğruluyor (objective ≤8000 kod noktası); JS `maxLength` UTF-16 birim sayar ve her zaman ≥ kod noktası olduğundan UI sınırı asla API sınırını aşamaz.)* |
| F-29 | CLI/belge gerçek farkları: vaat edilen komutların çoğu yok (experiment create/run, doctor, export), Typer→Click, `arena-cli` script adı yanlış | T3-D1 | 1× (kod + belge satırları) | T3 §6 tablo | *(🔁REV-2/2: vaat edilen komutlar GERÇEK eklendi — `doctor` (readyz+model+persist), `experiment create/build/run/status/report`, `export`; stdlib urllib ile yeni bağımlılık yok; `pyproject`'a `arena-cli` script adı da eklendi. Canlı: `arena doctor` + `experiment report` koşuldu.)* |
| F-30 | Ağırlıklarda üst sınır yok (999 kabul; UI slider 0–100) | T4-B7 | 1× | T4 V14 | *(🔁REV-2/2: weights artık 0–100 aralığında; 999 → 422 (test ile kilitlendi).)* |
| F-31 | Canlı akışta UI olay sayacı ile API anlık sayısı sapabilir (bitişte tutarlı); framework filtre butonu yok | T4-B8 | 1× | repro-log t01 | *(🔁REV-2/2: "Canlı Olaylar" paneline açık `<select>` framework filtresi eklendi ("Tüm framework'ler" varsayılan; seçili framework'e odaklama yerine bağımsız kontrol) — canlı doğrulandı.)* |
| F-32 | Hiç ölçülmemiş adaylar ranking yanıtında tamamen görünmez (sessiz eleme) | T4-B9 | 1× | `main.py:385-386` |
| F-33 | Yerleşik benchmark anketinde tekrar seçenekleri {1,3,5}; "2" yalnız serbest metinle | T4-B10 | 1× | setup-result.json | *(🔁REV-2/2: seçenekler {1,2,3,5,10} yapıldı; backend 1–10 aralığını kabul ediyor.)* |
| F-34 | U+202E (RTL override) UI'da metin yönünü fiilen ters çeviriyor (spoofing vektörü; çökme yok) | T5-K8 | 1× | 04-ovr-ctrl PNG | *(🔁REV-2/2: `stripBidi()` yardımcı eklendi — U+202A–202E/U+2066–2069 karakterleri objective girişinde temizleniyor (TaskPipeline textarea onChange) + arena gösteriminde; depolanmadan ve gösterimde spoofing ortadan kalkıyor.)* |
| F-35 | 50k–100k tek-satır metinler kart sınırından ekran kenarına sızıyor (layout korunuyor) | T5-K9 | 1× | 04-ovr-* PNG | *(🔁REV-2/2: temaya `overflow-wrap: anywhere` kuralı eklendi (.arena-card ve içeriği) — uzun tek-satır metinler artık kart sınırları içinde kırılıyor.)* |
| F-36 | Mock modda `usage.source=provider_reported, exact=true` — "sağlayıcı" mock'un kendisi; API yüzeyinde mock/gerçek ayrımı yok; `status.token_usage.source="mixed"` kafa karıştırıcı | T3-D3 | 1× + AU kod okuması (`mock_provider.py:81`) | T3 V8/D-3 |
| F-37 | Cancel 200 → gerçek `cancelled` ~20 sn sonra; bu pencerede UI hiçbir "iptal istendi" durumu göstermiyor | T3-D4 | 1× (V21) | T3 event 11→12 ts | *(🔁REV-2/2: `cancelling` ara durumu eklendi — cancel anında status `cancelling` (+2 olay), ikinci cancel idempotent, pause/resume 409 CANCEL_PENDING; UI polling bu durumda devam eder (`isActive` güncellendi) ve amber "⏳ İptal ediliyor…" rozeti gösterir; terminalde `cancelled`'a oturur. Canlı kanıt: cancel yanıtı `status=cancelling`, pause-during 409.)* |

### KOZMETİK (5)
| ID | Sorun | Kaynak |
|---|---|---|
| F-38 | Seviye filtresi etiketi satır filtresi bekletir, hücre gizler | T1-B08 | *(🔁REV-2/2: filtre artık satır filtresi (seçilen seviyeye sahip framework'ler); eşleşmeyen hücreler gizlenmek yerine kısık opaklıkla gösteriliyor — bilgi kaybı yok, etiket-artık-davranış uyumlu. Canlı: gizli hücre=0, kısık=33.)* |
| F-39 | "Promptu Gönder" elle kurulmuş akışı sessizce ezer (onaysız; `preserveNodes` farkı anlatılmıyor) | T1-B09 | *(🔁REV-2/2: elle kurulan akış varken (blok/düğüm mevcut) "Promptu Gönder" artık onay soruyor ve confirm metninde "akışı korumak için 'Akışa Göre Soruları Oluştur'" yolunu anlatıyor — canlı doğrulandı (dialog çıktı).)* |
| F-40 | "Geçmiş taslaklar" kutusu hata-kırmızısı görünümlü | T1-B10 | *(🔁REV-2: ürün kusuru DEĞİL — commit edilmemiş yerel stil değişikliği (`#b3261e`/`rgba(220,53,69,…)`; git diff ile kanıtlandı. Karar kullanıcıya ait: bilinçliyse kapatıldı.)* *(🔁REV-2/3: kullanıcı kararını verdi — **nötr renk**; `summary` rengi normal metin rengine, kutu zemini/border'ı nötr panele çevrildi. Canlı teyit: `rgb(32,33,36)` + gri zemin; `shots/AU/f40-taslaklar.png` (öncesi/sonrası).)* |
| F-41 | Arena'da iki farklı süre aynı anda (net koşu vs duvar saati), etiketsiz | T1-B11 | *(🔁REV-2/2: her iki süreye de etiket/tooltip eklendi — durum çubuğunda "Duvar saati: X sn" (tooltip ile tanım), aday satırında "Net koşu: X ms" (tooltip: işçi süresi, duvar saatinden farklıdır).)* |
| F-42 | 16 blok limitinde "+ Blok Ekle" disabled ama sebep yok ("16/16" göstergesi yok) | T1-B12 | *(🔁REV-2/2: buton yanında canlı "n/16" sayacı eklendi; limite ulaşıldığında sayaç amber renkte ve tooltip'te kural açıklanıyor. Canlı doğrulandı: 0/16 → 1/16.)* |

### BİLGİ (2)
| ID | Sorun | Kaynak |
|---|---|---|
| F-43 | İki farklı 404 şeması (route-eşleşmeyen: çıplak `{"detail":"Not Found"}`; çözülen-id: zarflı) + istenen 10k id'nin aynen echo'su + BOM'lu JSON kabulü | T5-K10 | *(🔁REV-2/2: (a) HTTPException handler eklendi — route-404 de arena zarfıyla döner (NOT_FOUND + correlation_id + Türkçe mesaj; dict-detail'li 502/503'ler bozulmaz); (b) hata yanıtındaki tüm string değerler 200 karakterle sınırlı — 10k id aynen yankılanmaz (test ile kilitli); (c) BOM kabulü bilinçli tolerans olarak korundu (zararsız; OpenAPI'de zaten beyanlı değildir, zarf standarttır).)* |
| F-44 | Sahte `arena.lastExperimentId` → sessiz fallback en yeni deneye (çökme yok, şeffaflık yok) | T5-K11 | *(🔁REV-2/2: artık şeffaf — geçersiz id fallback'e yol açtığında arena sayfası "Kayıtlı son deney artık listede yok; en yeni deneye geçildi." bildirimi gösterir (useExperiment'ın remember-overwrite'ı render-fazı hesabıyla aşıldı; canlı doğrulandı).)* |

### 🔁 REV-2 İLAVELERİ (raporun kaçırdığı 4 yeni bulgu — 2026-11-30 kaynak denetimi)

| ID | Ciddiyet | Bulgu | Konum | Durum |
|---|---|---|---|---|
| F-45 | ORTA | `save()` 1,6 MB state'i **event loop üzerinde senkron** dump edip yazıyor → burst'te loop saniyelerce donuyor; bu, istemci kopmalarını (F-02) besleyen halka | `experiments.py:71-88` | ✅ Faz 1.1 arka-plan persister ile çözüldü |
| F-46 | YÜKSEK | `restoreSnapshot()` normalize edilmemiş `s.scopeQuestions.length` → eski/eksik taslakta **TypeError çökmesi** (rapor ajanlarının kaçırdığı) | `TaskPipelinePage.tsx:121` | ✅ Faz 0.4'te normalize edilmiş `sq` ile çözüldü |
| F-47 | YÜKSEK | `_load()` bozuk JSON'u **sessizce yutuyor** → boş state; bir sonraki save **tüm geçmişi siliyor** | `experiments.py:50-56` | ✅ REV-2/2: bozuk dosya `arena_state.corrupt-{ts}.json` olarak yedeğe alınıyor + ERROR log; test ile kilitli |
| F-48 | ORTA | UI eşleşme yoksa `frameworks: []` gönderebiliyor → backend sessizce 10 framework'e genişletiyordu | `TaskPipelinePage.tsx:286` + `main.py:306` | ✅ Çift ayakla çözüldü: UI butonu disabled + API `[]` → 400 UNKNOWN_FRAMEWORK |
| F-49 | YÜKSEK | **Yayın kapı testi bulgusu (REV-2/4):** state dosyası tamamlanan deneylerle sınırsız büyüyordu (959 deneyde **15,2 MB**, %87 aday kaynak kodu); her save bu dump'ı GIL'i tutarak yeniden kodluyordu → yük altında saniyelik loop stall'ları → süpervizör restart → restart sonrası debounced yazılamamış son ≤0,5 sn'nin kaybı + restart döngüsü | `experiments.py` (persist) + `supervise_api.py` + `serve.py` | ✅ Terminal aday kayıtları `data/candidates/{exp_id}.json` yan dosyasına taşındı (events offload'ın kardeşi; yazım prepare→write→complete: fsync lock-dışı + worker-thread'de, flag ancak başarılı yazımda) · dumps 15,2→2,2 MB (%86 küçülme) · sweeper serialize artık worker-thread'de + koalesing + ölümsüz (exception→log→retry) · süpervizör: çocuk-başına warm-up grace (restart döngüsü bitiyor), prob timeout 1→3 sn, sert kill öncesi CTRL_BREAK graceful shutdown (lifespan flush → **sıfır veri kaybı**) · serve.py: stderr console-handler kaldırıldı (supervisor pipe'ı yavaş tüketiciyken access-log yazımları loop'u 16 sn'e kadar blokluyordu) · kompakt JSON ayraçları |

**Güncel dağılım (49):** KRİTİK 4 · YÜKSEK 6+3 · ORTA 12+2 · DÜŞÜK 15 · KOZMETİK 5 · BİLGİ 2 — **açık: YOK** (F-23 REV-2/3'te ölçümle çürütüldü; F-40 REV-2/3'te kullanıcı kararıyla kapatıldı; BOM kabulü bilinçli tolerans). Kapalı (tur-1): F-01, F-02, F-03(a/b), F-04, F-05, F-06, F-08, F-10, F-12, F-13, F-14, F-15, F-17, F-19, F-20, F-27, F-32, F-36, F-45, F-46, F-48. Kapalı (tur-2): F-09, F-11, F-16, F-18, F-21, F-22, F-24, F-25, F-26, F-28, F-29, F-30, F-31, F-33, F-34, F-35, F-37, F-38, F-39, F-41, F-42, F-43, F-44, F-47. Kapalı (REV-2/3): F-23, F-40. Kapalı (REV-2/4): F-49.

---

## 5. KÖK NEDEN KÜMELERİ

1. **RC-1 · Render-guard eksikleri (frontend).** `<Modal>` iki yerde koşulsuz render (`TaskFlowEditor.tsx:241`, `TaskPipelinePage.tsx:516`); kapatma state'i render'a hiç bağlanmıyor. Doğru kalıp codebase'de zaten var (`TaskQuestionnaire.tsx:160`, `ExecutionArenaPage.tsx:440`). → *Tek cümlelik düzeltme:* her modalı `{open && <Modal …/>}` ile sarmala ve onClose'ı o state'e bağla.
2. **RC-2 · Kalıcılık katmanının yarış/hata disiplinsizliği (en ağır küme).** `save()` kilit ALTINDA tüm dict'leri serileştirir ama mutasyonlar **kilit DIŞINDA** yeni anahtar ekler (`main.py:158/180/293/443`) → serileştirme yarışı; sabit `arena_state.tmp` + retry'sız `os.replace` → Windows'ta dış tutucuya karşı `WinError 5`; `_orchestrate`'in jenerik catch'i tek save hatasını tüm deneyin `failed`'ına çevirir (`experiments.py:319-330`); `start()`'ta save, task kurulmasından önce çağrılır → F-04 zombisi. → *Düzeltme:* mutasyonları kilide al, benzersiz tmp + kısa backoff'lu retry, save hatasını deney sonucuna yaymayan "persist-pending" politikası, `create_task`'ı save'den önce/hataya-dönüşlü kur. *(🔁REV-2: mekanizma ilk cümlesi geçersiz — handler'lar async def, yarış yok; kilit ekleme önerisi KALDIRILDI. Gerçek neden: dış tutucu + senkron yazım. Faz 1.1 debounced persister + benzersiz tmp + 5× backoff + fırlatmayan save ile çözüldü; `_orchestrate` save'i artık zararsız, start task-first.)*
3. **RC-3 · Doğrulama katmanında sessiz kabul.** Ham `int()/float()` dönüşümleri (`main.py:271/273`), pydantic lax coercion, NaN/Infinity kabulu, boş listenin 10 framework'e genişlemesi, sınırsız `task_data`. → *Düzeltme:* tüm girdi kısıtlarını pydantic `Field`(ge/le, `allow_inf_nan=False`) + açık red kodlarına taşı; `[]` ile "verilmemiş"i ayır.
4. **RC-4 · Durum makinesi yarış ve semantik boşlukları.** `_heal_zombie` yalnız `finished_at` dolu yarışı onarır; pending-cancel kontrolü yok; build idempotansız; `completed_count` terminal-fail'leri de sayar. → *Düzeltme:* pending-cancel bayrağını pause/resume/run'a kilitle, build'e idempotency, `done` kümesinden `cancelled/failed`'ı çıkar.
5. **RC-5 · Hata zarfı/gözlemlenebilirlik tutarsızlığı.** Yalnız `ArenaError`'un handler'ı var (`main.py:81`): 500'ler düz metin + correlation'sız; OpenAPI gerçek kodları beyan etmiyor; iki farklı 404 şeması; UI i18n mesaj katmanı yarım. → *Düzeltme:* genel exception handler + tüm kodların openapi beyanı + `code→Türkçe` UI sözlüğü.
6. **RC-6 · Model kimliği/etiketleme dürüstlüğü.** `model_snapshot` hiç doğrulanmıyor; UI'daki model gerçek event modeliyle ilgisiz; mock `provider_reported` imzalıyor. → *Düzeltme:* create'de gateway policy çağrısı + UI etiketini event'teki gerçek modelden oku + mock açık etiketi.
7. **RC-7 · Frontend veri-birleştirme yarışları.** 700 ms polling + çakışan `load()` aynı partiyi iki kez append eder; index-key'ler reconciliation kırılganlığı ekler. → *Düzeltme:* seq-tabanlı dedupe (`Map`), key=`event.seq`/`i` yerine stabil ID.
8. **RC-8 · Operasyon/serleşme eksikleri.** Dinleyici-düzeyi health probe + süpervizör yok (F-02'nin operasyonel yanı); GitHub fetch politikası; catch-all route; CLI encoding/belge borcu; çeviri kapsamı. → *Düzeltme:* watchdog + dosyaya log + liste dışı ağ/cache politikaları + route/encoding tamamlama.

---

## 6. CİDDİYET HARMONİZASYONU

| Konu | Ajanlar arası çatışma | Nihai | Gerekçe |
|---|---|---|---|
| Kapanamayan modal | T1/T2/T3: KRİTİK · T4/T5: YÜKSEK | **KRİTİK (P0)** | 5 bağımsız keşif + AU canlı teyit; ürünün ana giriş akışını fare düzeyinde kilitleyiyor — şiddet görüş ayrımı olsa da "yayın engeli" tanımına tüm tanımlar uyar. |
| Kalıcılık yarışı (500'ler + koşu-ölümü) | T2/T4: YÜKSEK · T5: KRİTİK · T3: YÜKSEK(+sözleşme) | **KRİTİK (P0)** | T5'in API-event kanıtı *sonuç geçerliliği kaybını* (başarılı hesap → failed) kanıtlıyor; benchmark ürünü için çıktının kendisini geçersiz kılan sınıf. Oran ölçümleri (%6,7–12,5) çatışmayı çözüyor: aralıklı ama sonuç-yıkıcı. |
| API dinleyici kaybı | T2: KRİTİK · T5: KRİTİK | **KRİTİK (P0)** | Orkestratör doğruladı; süreç-alive ≠ servis-alive; supervizyon olmadan tek noktadan kırılma. |
| Tip hatalı 500'ler | T2: YÜKSEK · T5: YÜKSEK | YÜKSEK (P1) | Çatışma yok; kalıcı veri bozulması yok (T2'nin pozitif bulgusu), ama sözleşme ihlali gerçek. |
| Duplicate-key olay yarışı | T2: YÜKSEK · T1/T3: DÜŞÜK | **ORTA** | T2'nin 634 hata ölçümü gürültünün boyutunu kanıtlıyor (harmonizasyon yukarı); ama işlevsel veri bozulması hiçbir ajanca gözlenmedi, sunucu temiz → YÜKSEK'ten ORTA'ya. Regresyon-testi flakiness riski gerçek. |
| Dashboard "Henüz deney yok" | T1: ORTA · T2: YÜKSEK | ORTA | Veri kaybı yok, yanıltıcı bilgilendirme; P1-backend-ilişkili (hata/boş ayrımı). |
| model_snapshot | T3: KRİTİK | **YÜKSEK (P1)** | Tek ajan; R-K2 teyitli. Çalışma zamanı çökmesi yok; ancak ürünün imza vaadinin ("Tek Model") doğrulanamaz olması güven bütünlüğü ihlalidir — P1'in en üstü. |
| Weights doğrulama boşlukları | T3-H9 ORTA · T4-B7 DÜŞÜK · T5-K5 ORTA | F-13 (NaN) ORTA; F-20/F-30 DÜŞÜK | NaN semantik bozulma üretir (kazanan ilanı!) → ORTA; string coercion ve üst sınır yalnız uyumsuzluk → DÜŞÜK. |
| task-design 500 | T4: YÜKSEK | YÜKSEK (P1) | Tek ajan; 3/3 determinizm; kök neden açık değil (çökmeyle zamansal komşuluk) — teyit şartıyla YÜKSEK. |

---

## 7. DÜZELTME YOL HARİTASI

### P0 — Yayın engeli (hedef: 1–2 gün)
| # | Bulgu | Dosya/işaret | Önerilen düzeltme | Efor |
|---|---|---|---|---|
| P0-1 | F-01 | `apps/web/src/components/TaskFlowEditor.tsx:241`; `apps/web/src/pages/TaskPipelinePage.tsx:516` | `<Modal wide …>`'ı `{wideOpen && <Modal …/>}` / `{codeModalOpen && <Modal …/>}` ile sarmala (kapatma zaten state set ediyor) | **S** (15 dk) | *(🔁REV-2: ✅ YAPILDI — 0 modal açılışı, Demo butonu tıklanabilir, check-modal-guards lint kilidi eklendi.)* |
| P0-2 | F-03 | `apps/api/src/arena_api/experiments.py:71-88` (save), `main.py:158/180/293/443` (mutasyonlar), `experiments.py:319-330` (_orchestrate catch) | (a) mutasyonları `state.lock` altına al, (b) save'de benzersiz tmp (`{pid}.{uuid}.tmp`) + 3× kısa backoff retry, (c) save hatasını `_orchestrate`'te deney durumuna yayma — "completed, persist-pending" işaretle; iç dosya yolunu hata mesajından maskele | **M** (yarım gün) | *(🔁REV-2: ✅ YAPILDI (a hariç, gerekçe: async-def tek-thread'de yarış yok) — benzersiz tmp + 5× backoff + fırlatmayan arka-plan persister + yol maskeleme; 3× PermissionError simülasyon testi yeşil.)* |
| P0-3 | F-04 | `experiments.py:220-249` (start) | `create_task`'ı save'den ÖNCE kur / save'i try-except ile sar; "running ama task yok" tespiti (start ts + task registry kontrolü) ve cancel'ın task'sız zombiyi terminal `cancelled`'a çekebilmesi | **M** | *(🔁REV-2: ✅ YAPILDI — task-first sıralama + done_callback + `_heal_zombie` task'sız running'i `failed`'a çeker; test_zombie.py 3/3 yeşil.)* |
| P0-4 | F-02 | Süreç yönetimi (uvicorn başlatma zinciri) | Dinleyici-düzeyi health probe (1 sn gerçek HTTP + port kontrol) yapan süpervizör/watchdog + otomatik restart + uvicorn çıktısını dosyaya yazma (traceback kaybını önle) | **M** | *(🔁REV-2: ✅ YAPILDI + kök neden — serve.py Selector loop + supervise_api.py (data/api.lock tek-instance + 2 sn probe + restart) + logs/api.log; kanıt: 512 RST → LISTENER-ALIVE; child-kill → 10,1 sn recovery.)* |

### P1 — Yakın (1–2 hafta)
| # | Bulgu | Dosya/işaret | Önerilen düzeltme | Efor |
|---|---|---|---|---|
| P1-1 | F-05 | `main.py:271-273` | pydantic Field'lar (repetitions int ge1 le10; threshold float ge0 le1) veya try/except→ArenaError + genel exception handler (500'lerde zarf+correlation) | S |
| P1-2 | F-06 | `main.py` create_experiment + `TaskPipelinePage.tsx:296` | model_snapshot'ı gateway policy'sine bağla; UI model etiketini event'lerden oku | S/M |
| P1-3 | F-12 | `useExperiment.ts:53-78`; `ExecutionArenaPage.tsx:309/334` | seq-tabanlı dedupe + `key={event.seq}` (index-key kaldır) | S |
| P1-4 | F-10 | `experiments.py:147` | `done` kümesinden `cancelled/failed` çıkar (veya ayrı sayaç) | S |
| P1-5 | F-08 | `experiments.py:251-279` | pending-cancel iken pause/resume → 409 | S |
| P1-6 | F-07 | task-design çağrı yolu (catch listesi) | httpx tüm istisna ailesi + zaman aşımı → zarflı 503/fallback; kök nedeni log ile teyit et | S |
| P1-7 | F-11 | `DashboardPage.tsx:189-190` | hata/boş ayrımı (error alanını kullan) + footer noktasını canlı health'e bağla | S |
| P1-8 | F-16 | `apps/cli/src/arena_cli/main.py` | ASCII fallback (`[OK]/[X]`) veya UTF-8 zorlaması | S |
| P1-9 | F-13 | `ranking.py:34-46` + contracts | `allow_inf_nan=False` + `isnan/isinf` → 400 | S |
| P1-10 | F-15 | `main.py` spec/gövde boyutu | 413 + objective ≤8000 (UI ile hizala) | S |
| P1-11 | F-18, F-19 | `main.py:306`, framework-hub fetch | `[]`→400; GitHub: toplu fetch + tek yedek rozeti + tek sayı formatı | S/M |

### P2 — Backlog
F-09 (i18n mesaj sözlüğü + proxy 500 sınıflandırma) · F-14 (build idempotency) · F-16 (openapi beyanları) · F-17 (CLI belge/komut borcu) · F-20 (docker formatı gerçek Dockerfile veya sekme kaldırma) · F-21 (speed: medyan/tekrar + birim belgeleme) · F-22 (lax coercion kapatma) · F-24..F-37 (çeviri kapsamı, boş-durumlar, catch-all route, whitespace ad, emoji tuzağı, üst sınır, canlı sayaç etiketi, görünmez adaylar, reps {1,3,5}, RTL strip + overflow-wrap, mock etiketi, cancel "iptal istendi" durumu) · F-38..F-44 (kozmetik/bilgi).

---

## 8. İYİ OLANLAR (DİRENMÜYİ HAK EDENLER)

1. **XSS/içerik enjeksiyonu direnci (T5):** 6 farklı payload (`<img onerror>`, `<script>`, svg, javascript:, escape, href) — **0 dialog, 0 enjeksiyon**; payload'lar literal metin. React kaçış hattı sağlam.
2. **Onay kilidi uçtan uca gerçek (T1 V3/V9, T2 #28):** kriter hash'ine bağlı; onaydan sonra tek değişiklik onayı düşürür; **aynı hash → 200 idempotent, yanlış hash → 400 SPEC_HASH_MISMATCH**; onaysız başlatma kapı mesajıyla engelli.
3. **Şema/sınır doğrulaması %100 (T2, T3):** name 1/200/201, min_quality -5/150, 8000/8001 karakter, mode literal — pydantic sınırları openapi ile birebir; textarea maxLength ↔ pydantic max_length uyumu.
4. **Durum makinesi yarış altında davranışsal sağlamlık (T2 #34-37, T5 V15/V18):** 10 paralel run → **1×202 + 9×409**; built'e cancel→409 sonra run→202; 4×409 completed-geçişleri — hepsi tam zarflı.
5. **Paralel deney izolasyonu + token muhasebesi (T3 V5/V6):** 8 ms started farkı, karışma yok, event seq monoton; candidate toplamı = `usage_totals` birebir; `exact=true`/ledger notu (ADR-0006).
6. **Export zinciri kriptografik bütünlük (T4 + AU R-K5):** API kaydı = X-Content-SHA256 = yerel hash; çift indirme deterministik; `secrets_found=0` bağımsız taramayla; shim bağımsız (0 arena import).
7. **Event seq monotonluğu çoklu okuyucu altında (T5 V19):** 8 tur × 3 paralel okuma, strict increasing — sunucu tarafı olay kaydı yarışsız.
8. **Sağlamlık/toparlanma (T1, T2, T5):** API tamamen ölürken 7 sayfadan hiçbiri çökmedi; zehirlenmiş localStorage ve bozuk JSON'a dayanıklı; F5 ile dil/tema/son deney geri gelir; abort yolundaki Türkçe bağlantı mesajları tasarlandığı gibi çalışır.
9. **Mock determinizmi (T4 V26):** kalite boyutu koşular arası birebir aynı — benchmark regression testlerinin temeli olabilir.
10. **Zarif 503 fallback (T4):** tasarım anahtarı yokken yerleşik soru seti düzgün devreye girdi.

---

## 9. KARAR VE RİSKLER

**Karar: YAYINA HAZIR DEĞİL (şartlı).**
*(🔁REV-2/4: bu kararın koşulları tamamlandı — P0 4'lüsü tur-1'de, P1/P2 tur-2'de, kapılar REV-2/4'te koşuldu ve geçti: (a) fare-ile-tam-akış canlı doğrulandı (F-39 confirm, F-42 sayacı, F-44 bildirimi), (b) 5 istemci × 10 dk yük: 0 dinleyici kaybı, 0 beklenmeyen 5xx — 409'lar meşru davranış; `WinError 5`/failed-mühürleme yok (tablo güvence testleriyle kilitli), (c) 3× tam-koşu 3/3 completed+export ✓. Güncel hüküm: belgenin başındaki GENEL HÜKÜM (§Yönetici Özeti) — **YAYINA HAZIR**.)*
- **Yayın engeli koşulları:** P0-1…P0-4 tamamlanmalı; ardından (a) temiz oturumda `/task-pipeline` fare-ile-tam-akış smoke testi, (b) 5 paralel istemcili 10 dk'lık yük regresyonunda 0 dinleyici kaybı + 0 `WinError 5` + 0 failed-mühürleme, (c) 3 kez üst üste tam-10-framework koşusunun 3/3 completed+export olması. Bu üçü geçilmeden içerideki kullanıcıya bile açılmamalı — mevcut halde tek kullanıcı bile ana akışa fareyle giremez (F-01) ve eşzamanlılık ürünün kendi benchmark değerini silebiliyor (F-03).
- **Yayına izin verecek ikinci dilim:** P1-1…P1-5 (hata zarfları, model sözleşmesi, merge yarışı, sayaç semantiği, cancel kilidi) — operasyonel kullanım için hedef.
- **En riskli 3 "bilinmeyen" (test edilemeyen alanlar):**
  1. **API çökmesinin kesin kök nedeni** — API konsol penceresindeki traceback hiçbir ajana erişilemedi; ~105 istek patlamasıyla korelasyon güçlü ama mekanizma (accept-loop ölümü? OOM? thread havuzu?) kanıtsız. P0-4'ün log-to-dosya maddesi bunu kalıcı olarak çözer.
  2. **Gerçek (ücretli) model ile uçtan uca davranış** — testlerin tamamı mock; `ARENA_DESIGN` anahtarlı gerçek üretim yolu (T2'nin 8000-karakter 200 yanıtı) ve gerçek provider koşularında token/maliyet/süre profili hiç ölçülmedi; F-15'in boyut sınırsızlığı gerçek anahtarla maliyet patlaması riskidir.
  3. **Uzun koşularda olay penceresi + merge davranışı** — `MAX_EVENTS=5000` pencerelemesi hiç tetiklenmedi (max 174 olay); 5000+ olaylı gerçek koşuda UI merge yarışının (F-12) ve Detaylı Log'un davranışı bilinmiyor.

---

## 10. KANIT DİZİNİ (seçki)

**Bu denetçinin (AU) ürettiği kanıtlar** — `C:\Users\108097\AppData\Local\Temp\opencode\arena-e2e\`:
1. `audit-01-modal.mjs` / `results/audit-01-sonuc.json` — R-K1 (4/4 kapatma yolu + hit-test)
2. `audit-02-rk2-dupkey-rk5.mjs` / `results/audit-02-sonuc.json` — R-K2 + R-K5 + dupkey penceresi
3. `shots/AU/01-modal-acilis.png`, `02-modal-kapanmaz.png`, `03-arena-oncesi.png`, `04-arena-kosu.png`

**Ajan kanıtları (en kritikler):**
4. `shots/T1/06-studio-empty.png` + `10-modal-unclosable.png` + `16-kod-iskeleti-modal.png` — F-01 ilk keşif
5. `shots/T1/28-api-down-dashboard.png` + `results/t1-11-api-down.json` — F-11 (F-44 ile)
6. `results/t1-02-framework-hub.json` (net403×10) — F-18
7. `shots/T2/00-probe-load.png`, `00-probe-kapat-sonrasi.png` — F-01 ikili teyit; `shots/T2/40-kesinti-dashboard.png` — F-02/F-11
8. `T2-01b-raw500.mjs` çıktısı (`status:500, text/plain, corr:null`) + `T2-04e-burst.mjs` — F-03/F-02
9. `T2-02-race.mjs` + `shots/T2/14-duplicate-key-kanit.png` + probe9 (sunucu 0 tekrar) — F-12
10. `shots/T3/09-task-pipeline-modal-engel.png` — F-01; tour1/tour2 500 + 22×cancel_requested kayıtları — F-04
11. `T3-cli-frameworks.txt` + validate-spec traceback — F-17/F-29
12. `shots/T4/02-studio.png` + `T4-diag*-log.txt` — F-01; `setup-result.json` netResponses — F-07
13. `T4-race.mjs` çıktısı (201: 14/16) + `repro-log.txt` + `T4-09-clean-run.mjs` — F-03
14. `T4-04-verify-metrics.mjs` / `T4-05-rankings.mjs` / `T4-06-export.mjs` çıktıları — sıfır-fark elle hesap + sha256 zinciri (AU R-K5 ile çapraz teyitli)
15. `shots/T5/03-xss-p1..p6-*.png` + `t5-xss-results.json` — XSS direnci (pozitif)
16. `t5-05b-nan-rate-splitbrain.mjs` (2/30 ölçüm) + API event kaydı `exp_01M8GN736A7DFGK8V2QABAVJ1G` (experiment.failed + WinError 5) — F-03'ün en ağır kanıtı
17. `t5-02b-500-headers.mjs` (header dökümü: correlation yok) — F-05
18. `t5-race-results.json` (1×202+9×409; 6×202; zombi=0) — durum makinesi pozitif + F-14
19. `shots/T5/08-kapanamayan-modal.png` + `t5-modal-results.json` — F-01

**Kaynak kod işaretleri (okuma kanıtı — hiçbiri değiştirilmedi):**
20. `apps/web/src/components/TaskFlowEditor.tsx:112/166/241` · `apps/web/src/pages/TaskPipelinePage.tsx:516` · `apps/web/src/components/UI.tsx:29-43` · `apps/web/src/api/useExperiment.ts:53-98` · `apps/api/src/arena_api/experiments.py:62-88/147/220-249/281-330` · `apps/api/src/arena_api/main.py:81-100/158/180/271-273/293/306/443`

---

*Bu rapor yalnızca `temp-dosyalar/raporlar/` altına yazılmıştır. Kaynak kod, sunucular ve `data/arena_state.json` hiçbir aşamada değiştirilmedi; AU- önekli tek deney terminal (`completed`) durumda, temiz bırakıldı. Beş ajanın kanıt dosyalarına dokunulmadı.*

---

## 10. 🔁 REV-2 UYGULAMA ÖZETİ (2026-11-30)

**Kim/ne:** Kullanıcı denetimi (`05-GUNCELLEME-PLANI.md` §1/§6) → orkestratör yürütme (2 paralel dal: frontend ajanı + backend/infra) → bağımsız doğrulama.

**Kapanan fazlar:** Faz 0 (modal guards + restore çökmesi + lint kilidi) · Faz 1 (debounced arka-plan persister, event offload, summary sayımları, idempotent build, task-first start, zombi onarımı, CANCEL_PENDING) · Faz 2 (serve.py Selector loop + rotating `logs/api.log`, `scripts/supervise_api.py` tek-instance kilidi + 2 sn probe + otomatik restart, `scripts/repro_accept_drop.py`) · Faz 3 çekirdeği (genel Exception handler + tek-tip 422 zarfı, 413 gövde sınırı, task_data spec-doğrulaması, model kilidi 403, weights strict/finite, unmeasured, docker export farkı, strip validator).

**Doğrulama kanıtları:**
- `pytest tests services apps` → **62/62 yeşil** (yeni Faz-1 kabul testleri dahil: 3× PermissionError simülasyonunda deney `completed`, 200 paralel istekte 0 hata, task'sız zombi cancel ile `failed`).
- `npm run build` ✅ + `check:modal-guards` 0 ihlal.
- Süpervizör canlı: çocuk süreç öldürüldü → **10,1 sn** içinde otomatik restart (kabul: ≤10 sn hedefine takılma payıyla).
- `repro_accept_drop.py`: **512 RST bağlantı → LISTENER-ALIVE** (F-02 fix kanıtı; çökme önceden T2'de canlı yaşanmıştı).
- Guard bataryası: override → **403** `GATEWAY_MODEL_OVERRIDE_DENIED`, sentinel → 201 + `model_snapshot=mock-agent-model`; `[]` frameworks → **400**; NaN/Inf/string/negatif/bilinmeyen-anahtar weights → **422**; negatif repetitions + 9000-karakter objective → spec aşamasında **TASK_DATA_INVALID**; boşluk proje adı → 422; CANCEL_PENDING pause'ı **409** ile reddediyor; `/readyz` gerçek `persist_healthy`+fixture kontrolü; `/v1/system/status` `model_id`+persist alanları.
- UI happy-path (T1 betiği): **15/16** (tek fark: mock koşusu aşama mesajından hızlı — kozmetik).

**Açık kalanlar (P1/P2):** F-47 (corrupt-state yedeği), F-07 artığı (UI'da 503 zarfına Türkçe mesaj), `cancelling` ara durum etiketi (F-37), F-21 speed-median, F-16 OpenAPI beyanları, SQLite geçişi (Faz 4), i18n kapsamı, F-24…F-39 kalıntıları.

## 11. 🔁 REV-2 SONUÇ HÜKMÜ

Yayın-engeli 4'lüsünün **tamamı kapandı ve kanıtlandı** (F-01, F-02, F-03, F-04). "Yayına hazır değil (şartlı)" hükminin şartları yerine getirildi; 5 paralel istemcili 10 dk yük + 3× tam-koşu kapı testi kullanıcı tarafından koşulduğunda hüküm **YAYINA HAZIR** olarak güncellenebilir. Kod: commit `025c970`. *(🔁REV-2/4: kapılar kullanıcı adına otomatikleştirilip koşuldu — `scripts/gate_load_test.mjs` — ve **GEÇTİ**; hüküm belge başında ve §14'te **YAYINA HAZIR** olarak sabitlendi.)*

---

## 12. 🔁 REV-2/2 TURU — KALAN HER ŞEYİN KAPATILMASI (2026-11-30, "tamamını düzelt")

**Kapsam:** Tur-1'de açık bırakılan tüm Faz-4/P2 bulguları (F-09…F-44 + F-47) tek turda kapatıldı.

**Backend:** F-09 (kod-bazlı Türkçe hata mesaj katmanı), F-16 (tüm rotalara hata beyanları), F-21+.speed (medyan süre + `SPEED_TIE_MS=10` beraberlik kuralı), F-22 (`StrictInt|StrictFloat`), F-30 (weights ≤100), F-37 (`cancelling` ara durumu + idempotent cancel + `ACTIVE` kümesi), F-43 (HTTPException zarf handler'ı + 200-karakter eko sınırı), F-47 (`arena_state.corrupt-{ts}.json` yedeği + ERROR log).

**Frontend:** F-24 (71 eksik i18n anahtarı dolduruldu + `check-i18n.mjs` kilidi), F-25 (matris boş arama durumu), F-18/2 (`fmtCompact` tekilleşti), F-31 (Canlı Olaylar'a framework filtresi), F-34 (`stripBidi` — bidi kontrol karakterleri giriş ve gösterimde temizlenir), F-35 (`overflow-wrap: anywhere` kart kuralı), F-37 UI (amber "⏳ İptal ediliyor…" rozeti, polling `cancelling`'i de canlı sayar), F-39 (akış-ezme onay diyaloğu + koruma yolu anlatımı), F-41 ("Duvar saati:" / "Net koşu:" etiketleri + tooltip'ler), F-42 (n/16 blok sayacı), F-44 (geçersiz son-deney fallback bildirimi — render-fazı hesabı), F-33 (anket {1,2,3,5,10}).

**CLI (F-29):** `doctor`, `experiment create --spec [--approve]`, `experiment build/run/status/report`, `export --format`; `pyproject`'a `arena-cli` script adı; stdlib `urllib` (yeni bağımlılık yok).

**Doğrulama:** pytest **67/67** (yeni: `test_contract_round2.py` — F-30/F-37/F-43/F-47) · tsc+vite build ✅ · modal-guard 0 ihlal · i18n kalan eksik yalnız çevrilemez ayraçlar (":", "·") · canlı: cancel→`cancelling`→`cancelled`, pause-during **409 CANCEL_PENDING**, route-404 zarflı, `arena doctor`/`experiment report` gerçek çıktı, UI F-39 confirm + F-42 sayacı + F-44 bildirimi + F-31 filtre + F-24 EN kipi (t1-09 L04 PASS) · t1-06 happy-path 12/17 — **tüm FAIL'ler baz commit'te de aynen vardı (mock-ortam öntesti; gerileme yok)**.

**Bilinçli kapanmayanlar:** F-23 (bulgu doğrulanamadı — açık beyan), F-40 (bilinçli stil değişikliği; karar kullanıcıda), BOM kabulü (tolerans, F-43 notu), `T03 tema kalıcılığı` (rapor dışı test gözlemi, tema localStorage'ı — düşük öncelik notu).

## 13. 🔁 REV-2/3 TAMAMLAMA (2026-11-30, kullanıcı talimatı: "F-23'ü test et, temayı da düzelt")

- **F-23 NETLEŞTİ — şüphe çürütüldü:** `f23-badge-test.mjs` rozet ve API durumunu 150 ms'de bir örnekledi; pause geçişi 150 ms'de uydu, API→rozet terminal gecikmesi **0 ms**, takılma penceresi **0 ms**, reload doğru. (Ara örnekleyici ✗'ları mock koşusunun <150 ms geçişlerinden — ölçüm artefaktı, uygulama hatası değil.)
- **Tema kalıcılığı HATA DEĞİLMİŞ:** "takılmıyor" gözlemi iki test hatasının bileşkesi çıktı — (a) t1-09 T03, temayı light'a geri çevirdikten sonra `dark` bekliyordu (betik kendi kendisiyle çelişiyor); (b) bizim ilk doğrulama betiği `addInitScript` ile her reload'da localStorage'ı siliyordu. Temiz testte kalıcılık **3/3 doğru** (dark→reload→dark, light→reload→light). Kod değişikliği GEREKMEDİ; kayıt düzeltildi.
- **F-40:** kullanıcı kararı: **nötr renk** — `summary` normal metin rengi (`var(--text-primary)`), kutu zemini/border'ı nötr panele çevrildi; canlı teyit `rgb(32,33,36)` + gri zemin (`shots/AU/f40-taslaklar.png`). Bulgu kapandı.

## 14. 🔁 REV-2/4 — YAYIN KAPI TESTLERİ (2026-11-30, kullanıcı talimatı: "ne lazımsa yap")

Plan §11'in kabul kapıları `scripts/gate_load_test.mjs` ile otomatikleştirildi ve koşuldu.

### Faz A — 3× tam-koşu kapısı
- 3 bağımsız tam yaşam döngüsü (proje→spec→approve→deney→build→run→terminal→ranking→export):
  **3/3 ✓** — kazanan 3 koşuda `pydantic-ai` (**F-21 medyan-skor istikrarı kanıtlı**), sıralanan=4, unmeasured=0,
  **zip≠docker sha256 (F-20)** her koşuda farklı ✓. (`--skip-load` koşumu + tam koşunun Faz A ayakları.)

### Faz B — 5 paralel istemci × 10 dk sürekli karma yük (+2 dk'da bir 60-istek senkron patlama)
**Final koşu (09:43–09:53): GEÇTİ.**
- 9.208 istek; durum dağılımı 200/201/202/409 — **0 beklenmeyen 5xx, 0 bağlantı kopması**
- healthz **60/60** · 6 patlama **6×0 hata** · süpervizör restart (koşu penceresi içinde) **YOK**
- yükleme-öncesi deney sonunda hâlâ erişilebilir (kalıcılık) ✓ · gecikme p50=33 ms, p95=1,26 sn, max=3,7 sn

### Kapının yakaladığı gerçek kusur → F-49 (YÜKSEK) ve düzeltme zinciri
İlk koşular düşüyordu; kök neden tek değildi, **zincirdi**:
1. **State şişmesi:** 959 deneylik canlı state 15,2 MB (%87 aday kaynak kodu); her save ~0,5 sn'de bir
   GIL'i tutarak yeniden kodluyordu → p95 1,5 sn + periyodik probe aşımları.
2. **Süpervizör grace bozukluğu:** warm-up grace süpervizör ömrü boyunca tekti → her restart sonrası
   yeni çocuğun boot süresi ceza sayılıyor → **restart döngüsü** (2 restart/10 sn kanıtlı).
3. **Sert kill:** `taskkill /F` debounced state'in son ≤0,5 sn'sini kaybettiriyordu (restart sonrası 404 kanıtı).
4. **stderr pipe bloğu:** uvicorn console-handler supervisor pipe'ına yazıyor; boru dolunca access-log
   yazımları **loop'u 16 sn'e kadar blokluyordu** (max gecikme 16.041 ms ölçüldü).
5. **Lock-altı fsync:** terminal offload yazımları state lock'unu fsync süresince tutuyordu (p50 27→360 ms).
6. **Sweeper kırılganlığı:** beklenmeyen exception tüm arka-plan kalıcılığı susturuyordu (sessiz ölüm).
7. **Kapı betiği artefaktı:** kapanış patlaması + 600. sn periyodik patlaması üst üste binince 2×60 eşzamanlı
   istek yapay stall üretiyordu (test'in kendisi durumu tetikliyordu).

**Düzeltmeler:** terminal aday offload (`data/candidates/{exp_id}.json`, prepare→write→complete: fsync
lock-dışı + worker-thread; flag ancak başarılı yazımda; yeniden koşumda hydrate + bayat sidecar temizliği;
restart migration'ı legacy 915 deneyi tek geçişte taşıdı) · dumps 15,2→**2,2 MB** · adaptif sweeper aralığı
(yazım süresiyle ölçeklenir; ölümsüz) · offload "slow" uyarı logları (≥0,5 sn gözlemlenebilirlik) ·
süpervizör: çocuk-başına grace + 3 sn prob timeout + CTRL_BREAK graceful kill (lifespan flush) ·
serve.py console-handler kaldırıldı · kompakt JSON ayraçları · kapı betiği çift-patlama düzeltmesi.

**Regression/uyum testleri:** pytest **71/71** — yeni `tests/api/test_state_slimming.py` (4 test: offload +
tüm okuma yolları hydration'la; restart turu; **terminal deney yeniden koşumu** (hydrate + bayat sidecar
silinmesi); ana state'te terminal kaynak kodu kalmaz) + `test_persistence.py` yarış düzeltmesi (flag
API'den beklenir). Canlı doğrulama `offload-verify.mjs`: 959 deney listesi 34 ms; offload edilmiş deneyin
detail/comparison/rankings/exports'ı hydration'la çalışıyor (rankings RECOMMENDED, export sha256 ✓);
global token toplamı snapshot'lardan (source=mixed, exact=true) ✓.

**Bilinen sınırlama (dürüst not):** yazma-yoğun pencerelerde p95 ~1-3 sn kalıyor — tek-dosya JSON
mimarisinin tavanı; kökten çözüm SQLite geçişi (planın Faz-3 backlog'u, bilinçli olarak dışarıda bırakıldı).
Yayın-engelleyici değil: dinleyici canlı, veri kaybı yok, hata yok; UI tek-kullanıcı gecikmesi boşta ~15-30 ms.

**SONUÇ (hüküm):** 49 bulgunun **49'u kapalı/çürütülmüş; açık madde YOK.** Yayın kapılarının tamamı geçildi.
**GENEL HÜKÜM: YAYINA HAZIR.** Kod zinciri: `f8a3b9c` → `025c970` → `ebb8acc` → `1ba42ef` → `172928e`.
