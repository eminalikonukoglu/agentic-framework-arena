# AFA yerel SDK pilotu ve önizleme planı

İlk hedef, LangGraph ve Google ADK iş akışlarının aynı görev, model çağrısı,
araç izinleri ve değerlendirme kurallarıyla çalıştığını doğrulamaktır. Anahtarsız
koşu SDK bağlantısını ve uçtan uca akışı sınar. Sağlayıcıyla yapılan koşu ayrıca
model çıktısı ve token kullanımını ölçer.

## İş paketleri ve kabul ölçütleri

| İş paketi | Uygulama | Kabul ölçütü |
|---|---|---|
| 1 · Yerel SDK'lar | LangGraph `StateGraph`, Google ADK `SequentialAgent` ve her tekrar için ayrı oturum. Pilot adaptörleri aynı adımları ve WorkerProtocol arayüzünü çağırır. | Kilitli SDK sürümleriyle iki akış da anahtarsız çalışır. Model çağrıları canlı modda ortak geçitten geçer. Varsayılan API deneyleri referans modunda çalışır. |
| 2 · Tekrarlanabilir paket | Görev dosyaları, SHA-256, kaynak sürümü, bağımlılık kilidi, model modu, tekrar sırası ve ham koşu satırları. | Aynı checkout ve komutla aynı görev hash'leri, aynı SDK sürümleri ve aynı offline görev çıktıları elde edilir. Süre koşu ortamına göre değişir. |
| 3 · Kurulumsuz demo | Statik HTML ve bağlı JSON. Görev ve SDK filtreleri, ayrıntılı koşu tablosu, ağırlık ayarları ve indirilebilir rapor. | GitHub Pages ve yerel statik HTTP sunucusunda API anahtarı olmadan çalışır. Mock modeli görünür şekilde belirtir. |
| 6 · Yeni görevler | Salt okunur sipariş kaydı sorgulama ve yapılandırılmış fatura verisi çıkarma. | Her görevin ayrı girdi, araç politikası ve beklenen çıktı ölçütleri vardır. Araç çağrısı zorunlu olan görevde çağrı yapılmadan sonuç kabul edilmez. |
| 7 · Ölçüm kaynağı | Her tekrar için başarı, gecikme, token kaynağı, araç izi, ölçüt sonuçları ve hata türü. | Başarılı ve başarısız tekrarlar görünür. Boş ölçümler null kalır. Medyan gecikme başarılı koşulardan hesaplanır ve payda gösterilir. |
| 8 · Paylaşılabilir rapor | Pilot için JSON, Markdown ve statik HTML. Mevcut API karşılaştırması için Markdown indirimi. | Rapor türü, görev, koşu modu ve ölçüm kaynağı görünür. HTML kaçışları sağlanır. API raporu özel görev metnini ve model cevaplarını dışarı çıkarmaz. |
| 9 · Adaptör kiti | SDK adaptörü şablonu, kayıt sözleşmesi ve kontrol komutları. | Bir geliştirici örnekten başlayarak üç adımı bağlayabilir ve mevcut protokol testlerini çalıştırabilir. |
| 10 · Kalıcı CI ve önizleme | Kilitli pilot koşusu, statik demo testi ve etikete bağlı önizleme iş akışı. Ruff borcu için regresyon kontrolü. | CI iki SDK'yı çalıştırır. Önizleme dosyaları sürüm etiketiyle üretilir ve canlı model sonuçlarıyla karıştırılmaz. |

## Deney tasarımı

1. Önce referans API, web, export ve mevcut CI davranışını kaynak checkout'ta doğrula.
2. Pilot görevlerini herkese açık, sentetik veriyle tanımla. Fatura ve sipariş
   görevlerinin doğruluk etiketleri yalnız değerlendirme aşamasına girer.
3. Framework sırasını her tekrarda değiştir. Her aday için yeni oturum aç ve
   aynı görev verisini, promptu, araç fonksiyonunu ve model çağrısı limitini kullan.
4. Offline SDK doğrulamasında model çıktısı fixture tarafından üretilir. Bu
   veriyle model kalitesi, maliyeti veya genel framework üstünlüğü çıkarılmaz.
5. Canlı pilotu açıkça seç. Sağlayıcı, model ve erişim yapılandırması tamamlanınca
   kalite ve gecikme ölçülerini ayrı raporla. Aynı anda çalışan başka işlerin
   gecikmeyi etkileyebileceğini kaydet.
6. Ham tekrarlardan geçme oranı ile başarılı koşuların medyanını hesapla.
   Ağırlıklı skor demo içindeki seçili ölçütleri açıklar. Aday aynı puandaysa
   eşit durumu göster.
7. Anahtarsız pilotu CI'da çalıştır ve rapor paketiyle statik demoyu doğrula.
   Bir sürüm etiketi yalnız doğrulanmış commit'e verilmelidir.

## Yayın ve veri sınırları

Pilot ayrı bir komut ve rapor şeması kullanır. Ana uygulamanın on referans worker'ı
çalışmaya devam eder. GitHub Pages yalnız paketle gelen sentetik görevleri ve
anahtarsız pilot sonuçlarını yayımlar. Canlı model raporlarını yayımlamadan önce
elde edilen model metnini, veri lisansını ve ölçüm yöntemini gözden geçir.
Bu önizlemede raporlar örneklem sayısını verir ve istatistiksel üstünlük iddiası
taşımaz.
