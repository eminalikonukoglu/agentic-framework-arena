# REV-3 Dürüstlük Notu — Referans İşçi Simülasyonu

Tarih: 2026-11-30 · Kapsam: REV-3 Düzeltme Planı, Paket D (D3)

Bu not, benchmark koşularının ne olduğunu ve ne olmadığını açıkça beyan eder.

- **Koşular referans işçi simülasyonudur.** `runtimes/<id>/skeleton/main.py` altındaki
  işçiler, platformun `WorkerProtocol` sözleşmesini izleyen *yerleşik simülasyon*
  (`implementation: embedded-sim`) çalıştırır; gerçek upstream framework SDK'ları
  (LangGraph, CrewAI, ADK vb.) bu koşularda çağrılmaz ve içeri aktarılmaz.
- **Capability iddiaları kanıt düzeyiyle etiketlenmiştir.** `runtimes/*/manifest.yaml`
  içindeki `capabilities` değerleri `verified` değil `declared`'dır: değerler upstream
  dokümanından beyan edilir, bu platformda koşularla doğrulanmamıştır. Doğrulama
  (`verified`) yalnız platformun kendi sözleşme testlerinin geçtiği alanlar için
  kullanılabilir.
- **Gerçek SDK entegrasyonu ADR-004 kapsamındadır.** On framework'ün gerçek SDK'ları
  ile izole çalıştırma (subprocess/container) ve gerçek capability prob'ları bu ADR'nin
  gelecek çalışma kalemidir; o aşamaya kadar kazanan seçimi "simülasyon alanında
  ölçülmüş kanıt" olarak okunmalıdır.
- **Ölçüm dürüstlüğü korunur.** Token kullanımı yine Model Gateway usage ledger'ından
  gelen kesin değerlerdir; simülasyon iddiası ölçümlerin geçerliliğini değil, koşulan
  kodun hangi framework kodunu temsil ettiğini ilgilendirir.
