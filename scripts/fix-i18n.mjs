// F-24 + REV-2: eksik t() anahtarlarını ilgili sözlük dosyalarına ekler.
// Kural: TR metin anahtar; EN karşılığı değer. Mevcut anahtarlar korunur.
import fs from "node:fs";

const ADDITIONS = {
  "dict-shared.ts": {
    "Sayfa bulunamadı": "Page not found",
    "Aradığınız sayfa mevcut değil veya taşınmış olabilir.": "The page you are looking for does not exist or has moved.",
    "Framework Arena": "Framework Arena",
  },
  "dict-dashboard.ts": {
    "Henüz deney yok. Görev Stüdyosu": "No experiments yet. Task Studio",
    "Henüz ölçülmüş değerlendirme yok. Görev Stüdyosu": "No measured evaluation yet. Task Studio",
    "Tekrar Dene": "Retry",
    "Deney listesi alınamadı:": "Could not fetch the experiment list:",
    "Kayıtlı Framework": "Registered framework",
    "Aday Framework": "Candidate framework",
    "Her framework": "Each framework",
  },
  "dict-execution-arena.ts": {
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
  },
  "dict-comparison-lab.ts": {
    "Aynı görevi, aynı modelle 10 farklı framework": "The same task, 10 different frameworks, the same model",
    "F1 skoru, token verimliliği ve hız ölçütlerine göre en iyi framework": "The best framework by F1 score, token efficiency, and speed",
    "Tüm framework": "All frameworks",
    "Tüm kayıtlı framework": "All registered frameworks",
    "Seçilen adayın pipeline": "The selected candidate's pipeline",
  },
  "dict-framework-hub.ts": {
    "Aramanızla eşleşen framework yok.": "No framework matches your search.",
  },
  "dict-task-pipeline.ts": {
    "Yeni Görev": "New Task",
    "Geçmiş taslaklar": "Past drafts",
    "kaldığın yerden devam et": "pick up where you left off",
    "Yükle": "Load",
    "Pipeline": "Pipeline",
    "Görev veya akış değişti; önce ": "The task or flow changed; first ",
    "Pipeline Oluşturmaya Geç →": "Go to Pipeline Creation →",
    "⤢ İskeletin Tamamını Genişlet": "⤢ Expand Full Skeleton",
    "⤢ Geniş Görünüm": "⤢ Wide View",
    "Akış — Geniş Görünüm": "Flow — Wide View",
    "Geniş görünüm salt okunurdur; düzenlemek için kapatıp ana tuvali kullanın.": "Wide view is read-only; close it and use the main canvas to edit.",
    "Arenayı başlatmak için önce 10 kriter sorusunun tamamını yanıtla.": "To launch the arena, first answer all 10 criteria questions.",
    "Arenayı başlatmak için önce ": "To launch the arena, first ",
    "Proje ve görev şartnamesi oluşturuluyor…": "Creating project and task specification…",
    "Şartname onaylanıyor…": "Approving specification…",
    "Deney kaydı açılıyor…": "Opening experiment record…",
    "Framework işçileri hazırlanıyor…": "Preparing framework workers…",
    "Çalıştırma başlatılıyor…": "Starting the run…",
    "Önce bu adımı tamamla; tamamlanmadan sonraki adım açılmaz.": "Complete this step first; the next step stays locked until then.",
    "Bu adım önceki adım tamamlanmadan açılmaz. Önce görevi tanımla ve netleştirme sorularını yanıtla.": "This step unlocks only after the previous one completes. First define the task and answer the clarification questions.",
    "Kriter soruları hazırlanıyor — gerçek model çağrısı yapılıyor, tamamlanınca adım açılacak.": "Preparing criteria questions — a real model call is in progress; the step unlocks when it completes.",
    "Gerçek model çağrısı yapılıyor; büyük görevlerde 1-2 dakika sürebilir. Bu adım tamamlanmadan sonraki adım açılmaz — sayfayı kapatırsan bile kayıt tutulur.": "A real model call is in progress; large tasks may take 1-2 minutes. The next step stays locked until this completes — your record is kept even if you close the page.",
    "Kriter soruları hazırlanıyor — gerçek model çağrısı yapılıyor, bu adım tamamlanınca açılacak.": "Preparing criteria questions — a real model call is in progress; this step unlocks when it completes.",
    "Kod İskeleti — Tam Görünüm": "Code Skeleton — Full View",
    "Önce 10 kriter sorusunun tamamını yanıtla (boş ": "First answer all 10 criteria questions (empty ",
    "Kriterler onaylandı — şimdi framework": "Criteria approved — now the framework",
    "Kriterler hazır — ": "Criteria ready — ",
    "Kriterleri Onayla →": "Approve Criteria →",
    "Çalıştırılacak framework": "Frameworks to run",
    "Başlatmak için en az bir framework seçin.": "Select at least one framework to start.",
    "Deney hazırlanıyor…": "Preparing the experiment…",
    "Taslak yüklendi — kaldığın yerden devam edebilirsin.": "Draft loaded — you can pick up where you left off.",
    "Seçilen adayın pipeline": "The selected candidate's pipeline",
    "Mevcut akışınız yenisiyle değiştirilecek. Devam edilsin mi? (Elle kurduğunuz akışı korumak için 'Akışa Göre Soruları Oluştur' düğmesini kullanın.)": "Your current flow will be replaced by the generated one. Continue? (To keep your manually built flow, use 'Generate Questions from Flow'.)",
    "Uzaklaş": "Zoom out",
    "Yaklaş": "Zoom in",
    "Sığdır": "Fit",
    "Gerçek Boyut": "Actual Size",
    "Blok limiti: akışta en fazla 16 blok olabilir": "Block limit: a flow can hold at most 16 blocks",
  },
};

const base = "apps/web/src/i18n";
let added = 0;
for (const [file, entries] of Object.entries(ADDITIONS)) {
  const p = `${base}/${file}`;
  let src = fs.readFileSync(p, "utf8");
  for (const [key, value] of Object.entries(entries)) {
    const escapedKey = key.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    if (new RegExp(`^\\s*"${escapedKey}"\\s*:`, "m").test(src)) continue;
    const entry = `  ${JSON.stringify(key)}: ${JSON.stringify(value)},\n`;
    const idx = src.lastIndexOf("};");
    if (idx === -1) throw new Error(`closing brace not found in ${file}`);
    src = src.slice(0, idx) + entry + src.slice(idx);
    added += 1;
  }
  fs.writeFileSync(p, src, "utf8");
}
console.log(`added ${added} i18n entries`);
