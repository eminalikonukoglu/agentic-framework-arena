// Bu dosya alt ajanlar tarafından doldurulur.
export const DICT_EXECUTION_ARENA: Record<string, string> = {
  // Dürüstlük notları + mock bandı (denetim düzeltmeleri)
  "Bu koşular ajanla üretilen framework'e özel işçi koduyla yürütülür; ancak uzman incelemesi bazı adaylarda yapılamadı (sağlayıcı/bütçe).": "These runs execute framework-specific worker code produced by an agent from your approved spec; however, expert review could not run for some candidates (provider/budget).",
  "Bu koşuların bir bölümü ajanla üretilen framework'e özel işçi koduyla, kalanı referans işçi simülasyonuyla yürütülür; uzman ajan her adayı gereksinimlere göre denetledi.": "Some of these runs execute framework-specific worker code produced by an agent, the rest run the reference worker simulation; the expert agent reviewed every candidate against the requirements.",
  "Bu koşuların bir bölümü ajanla üretilen kodla, kalanı referans simülasyonla yürütülür; uzman incelemesi bazı adaylarda yapılamadı (sağlayıcı/bütçe).": "Some of these runs execute agent-produced worker code, the rest run the reference simulation; expert review could not run for some candidates (provider/budget).",
  "⚠ Bu koşular yerleşik mock model ile koşuldu: token sayıları yaklaşık sayım, kalite metrikleri simüle modelden gelir. Gerçek model karşılaştırması için ARENA_PROVIDER_* anahtarlarını yapılandırın.": "⚠ These runs used the built-in mock model: token counts are approximate counters and quality metrics come from the simulated model. Configure ARENA_PROVIDER_* keys for a real model comparison.",
  "Bazı adaylarda kullanım kaynağı kesin değil (mock/tahminî): yaklaşık toplam": "Some candidates have a non-exact usage source (mock/estimated): approximate total",
  "Mock (yaklaşık sayım)": "Mock (approximate counting)",
  // PageHeader
  "AŞAMA 3 · ÇALIŞTIRMA ARENASI VE TELEMETRİ": "STAGE 3 · EXECUTION ARENA & TELEMETRY",
  "Çalıştırma Arenası": "Execution Arena",
  "Framework çalışmalarını ve ajan iletişim telemetrisini canlı izleyin.": "Watch framework runs and agent communication telemetry live.",
  "Her framework'ün yerel işçisi API üzerinden çalıştırılır. İlerleme, usage ledger kayıtlarındaki token kullanımı ve ajan telemetrisi gerçek çalıştırma olaylarından üretilir; kullanım kaynağı aday bazında gösterilir.": "Each framework runs in its own local worker via the API. Progress, token usage from the usage ledger records, and agent telemetry are generated from real run events; the usage source is shown per candidate.",

  // Actions & status bar
  "İşlem tamamlanamadı.": "The operation could not be completed.",
  "Oluşturuldu": "Created",
  "Hazır": "Ready",
  "Çalışıyor": "Running",
  "Duraklatıldı": "Paused",
  "İptal edildi": "Cancelled",
  "Toplam:": "Total:",
  "sn": "s",
  "❚❚ Duraklat": "❚❚ Pause",
  "▶ Sürdür": "▶ Resume",
  "■ İptal Et": "■ Cancel",
  "▶ Çalıştır": "▶ Run",
  "↻ Yeniden Çalıştır": "↻ Re-run",

  // Alerts
  "Deney hatası: ": "Experiment error: ",
  "Benchmark fixture bütünlük doğrulaması başarısız.": "Benchmark fixture integrity verification failed.",

  // Task & success criteria
  "Görev ve Başarı Kriterleri": "Task & Success Criteria",
  "Veri seti: ": "Dataset: ",
  " (etiketli çelişki: ": " (labeled conflicts: ",
  ") · ": ") · ",
  "Kabul eşiği: F1 ≥ ": "Acceptance threshold: F1 ≥ ",
  " · Tekrar: ": " · Repetitions: ",

  // Framework list
  "Framework'ler": "Frameworks",
  "sırada": "queued",

  // Selected framework detail
  "· Yerel Akış": "· Local Flow",
  "GEÇTİ": "PASSED",
  "KALDI": "FAILED",
  "Önbellek okuması (ledger)": "Cache read (ledger)",
  "Kullanım kaynağı": "Usage source",
  "Sağlayıcı raporu (tam)": "Provider-reported (exact)",
  "BPE türetilmiş": "BPE-derived",
  "Mock ölçümü": "Mock measurement",
  "Tahminî": "Estimated",
  "Karışık": "Mixed",
  "Kayıt yok": "No record",
  "İşleniyor": "Running",
  "Sırada": "Queued",
  "çalışma akışı": "run flow",
  "Ajan / Düğüm": "Agent / Node",
  "Bu framework adlandırılmış ajan/düğüm olayı üretmedi.": "This framework did not produce named agent/node events.",
  "Bu çalışma için henüz akış olayı yok.": "No flow events yet for this run.",
  "İlerleme": "Progress",
  "Token (ledger)": "Tokens (ledger)",
  "Süre (medyan)": "Duration (median)",
  "Hata: ": "Error: ",

  // Telemetry
  "⌁ Telemetri": "⌁ Telemetry",
  "Ajan İletişim Analizi": "Agent Communication Analysis",
  "Mesaj": "Messages",
  "Mesaj Akışı": "Message Flow",
  "Çizgi kalınlığı = mesaj hacmi": "Line thickness = message volume",
  "ajan iletişimi. Ayrıntılar aşağıdaki tabloda.": "agent communication. Details in the table below.",
  "mesaj": "messages",
  "No": "#",
  "Kaynak": "Source",
  "Hedef": "Target",
  "Bu framework ajanlar arası mesaj üretmedi (tek ajan/düğüm).": "This framework produced no inter-agent messages (single agent/node).",
  "Telemetri çalışma tamamlandığında oluşur.": "Telemetry is generated once the run completes.",

  // Live events
  "Canlı Olaylar": "Live Events",
  "● CANLI": "● LIVE",
  "KAYIT": "RECORD",
  "Henüz olay yok.": "No events yet.",

  // Network summary
  "Ağ Özeti": "Network Summary",
  "Toplam Mesaj": "Total Messages",
  "Toplam Handoff": "Total Handoffs",
  "İletişim Tokenı": "Communication Tokens",
  "Prompt / Yanıt (ledger)": "Prompt / Response (ledger)",
  "Aktif Ajan Sayısı": "Active Agents",
  "Ortalama Mesaj Boyutu": "Avg. Message Size",
  "Ajanlar": "Agents",
  "Gönderilen Mesaj": "Messages Sent",
  "Alınan Mesaj": "Messages Received",
  "Giden Token": "Outgoing Tokens",
  "Gelen Token": "Incoming Tokens",
  "Aktarılan Handoff": "Relayed Handoffs",
  "türetilmiş": "derived",
  "kesin": "exact",

  // F-37: pending-cancel window
  "İptal ediliyor": "Cancelling",
  "⏳ İptal ediliyor…": "⏳ Cancelling…",

  // F-41: the two different durations are now labeled
  "Duvar saati:": "Wall clock:",
  "Duvar saati süresi: deney başlangıcından bu ana kadar geçen gerçek süre": "Wall-clock time: real time elapsed since the experiment started",
  "Net koşu: ": "Net run: ",
  "Net koşu süresi (işçi süresi; duvar saatinden farklıdır)": "Net run duration (worker time; differs from wall clock)",

  // F-31: explicit framework filter for the live event stream
  "Framework filtresi": "Framework filter",
  "Tüm framework'ler": "All frameworks",

  // F-44: stale last-experiment fallback is announced
  "Kayıtlı son deney artık listede yok; en yeni deneye geçildi.": "The remembered last experiment is no longer in the list; switched to the newest one.",
  "Tümünü göster": "Show all",
  "Son 12 olay": "Last 12 events",
  "⤢ Detaylı Log": "⤢ Detailed Log",
  "Detaylı Log": "Detailed Log",
  "Deney ID:": "Experiment ID:",
  "Şartname:": "Spec:",
  "Seçili test:": "Selected test:",
  "Görev/Deney ID:": "Task/Experiment ID:",
  "Şartname ID:": "Spec ID:",
  "Model:": "Model:",
  "Model": "Model",
  "TEST": "TEST",
  "Framework": "Framework",

  // REV-3 E4: simülasyon şeffaflığı + bayat/silinmiş deney boş durumu
  "Bu koşular referans işçi simülasyonuyla yürütülür; gerçek SDK entegrasyonu ADR-004 kapsamındadır.":
    "These runs are executed with a reference-worker simulation; real SDK integration is covered by ADR-004.",
  "Bu koşular, onaylı şartnamenize göre ajanla üretilen framework'e özel işçi koduyla yürütülür; uzman ajan her adayı gereksinimlere göre denetledi.":
    "These runs execute framework-specific worker code produced by the agent from your approved specification; the expert agent audited every candidate against the requirements.",
  "Bu deney listede bulunamadı": "This experiment was not found in the list",
  "Deney silinmiş veya kalıcı arşive taşınmış olabilir. Aşağıdaki seçiciden başka bir deney seçin.":
    "The experiment may have been deleted or moved to the terminal archive. Pick another experiment from the selector below.",

  // D8: alan-uzmanı inceleme kartı ve aday rozetleri
  "Uzman İncelemesi": "Expert Review",
  "Gereksinimlere uygun": "Meets the requirements",
  "Revizyon gerekliydi": "Revision was required",
  "düzeltme turu uygulandı": "a repair round was applied",
  "İşçi kodu ajanla üretildi": "Worker code was produced by the agent",
  "ajan üretimi": "agent-built",
  "uzman onaylı": "expert-approved",
  "revizyon gerektirdi": "needs revision",
  "SDK koşumu": "SDK run",
  "Koşu gerçek framework SDK orkestrasyonuyla (pilot venv) yürütüldü; pipeline adımları referans iskeletin aynısıdır": "The run executed on real framework SDK orchestration (pilot venv); pipeline steps are identical to the reference skeleton",
  "Uzman incelemesi yapılamadı": "The expert review could not run",
  "Ajan üretimi referans iskeletle sınırlı kaldı": "Agent production fell back to the reference skeleton",
  "Gereksinim": "Requirement",
  "Karşılandı mı?": "Covered?",
  "Evet": "Yes",
  "Hayır": "No",
  "İşçi kodu onaylı şartnameye göre ajanla üretildi": "Worker code was produced by the agent from the approved specification",
};
