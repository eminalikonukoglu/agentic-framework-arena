import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { FRAMEWORKS_DATA, THEME } from "../data/mockData";
import { GenerationProgress, Modal } from "../components/UI";
import { showNotice } from "../components/Toast";
import { DesignAssistantPanel, type AssistResult } from "../components/DesignAssistant";
import { SuccessTestFlow } from "../components/SuccessTestFlow";
import { TaskQuestionnaire, OTHER_SENTINEL, type TaskQuestion } from "../components/TaskQuestionnaire";
import { TaskFlowEditor } from "../components/TaskFlowEditor";
import { emptyFlow, flowContext, makeTaskFlow, type TaskFlow } from "../components/taskFlow";
import { FRAMEWORK_PIPELINES } from "../data/frameworkRuns";
import {
  ApiError,
  FRAMEWORK_IDS,
  api,
  deleteUpload,
  isActive,
  post,
  rememberExperiment,
  stripBidi,
  uploadFile,
  type ExperimentStatus,
  type UploadInfo,
} from "../api/client";
import {
  PIPELINE_STEP_KEYS,
  clearPipelineSnapshot,
  loadHistory,
  loadPipelineSnapshot,
  normalizeSnapshot,
  pushHistory,
  removeHistoryEntry,
  savePipelineSnapshot,
  type HistoryEntry,
} from "../api/pipelineStorage";
import { BENCHMARK_QUESTIONS, CLARIFICATION_QUESTIONS, METRIC_DEFINITIONS } from "../data/taskQuestions";
import { useI18n } from "../i18n";

const SAMPLE_OBJECTIVES = [
  "Sözleşmeleri analiz et, teslim tarihi ve bütçe çelişkilerini bul ve kanıtlı rapor üret.",
  "Kaynak kod deposunu incele, gizli anahtar ve SQL enjeksiyon açıklarını CVE referanslarıyla raporla.",
  "Finansal tabloları ve son 30 günlük bültenleri karşılaştır, likidite risklerini modelle.",
  "REST API şemasına göre uç nokta sınır değerlerini test eden JSON senaryoları hazırla.",
];

/** "Kapsamlı Demo Görevi" görev tanımı: tuzaklı, çok kısıtlı sözleşme denetimi.
 *  Framework'leri kalite (çelişki F1 sayım disiplini), hız ve token eksenlerinde
 *  gerçekten ayırmak için tasarlandı; düz demo görevinden belirgin şekilde zor. */
const ADVANCED_DEMO_OBJECTIVE = `Kurumsal sözleşme denetimi (kapsamlı): 6 dokümanlık sözleşme dosyasını (ana sözleşme, takvim revizyonu, SLA taahhüdü, operasyon el kitabı ekleri, ödeme ve ceza koşulları, satın alma onay yazısı) çapraz okuyarak tüm GERÇEK çelişkileri tespit et ve kanıtlı bir denetim raporu üret.

Başarım koşulları:
1. Çıktı JSON: {"conflicts":[{"aspect","detail"}],"review","status":"completed"}.
2. Her çelişki: AYNI konuda iki farklı beyan (teslim tarihi, bütçe, sorumlu birim, SLA yanıt süresi, destek kapsamı, gecikme cezası, ödeme vadesi, sözleşme süresi, rapor sıklığı) ve hangi dokümanlardan geldiği.
3. Sahte çelişki yasağı — şunlar raporlanmaz: farklı konulardaki benzer değerler (Faz 1 vs Faz 2 teslim tarihi, bütçe vs teminat mektubu, uptime hedefi vs faturalandırma doğruluğu), para birimi farkı (USD bütçe vs EUR teminat), tutarlı aritmetik (birim fiyat × m² = toplam bedel), belge meta verisi (revizyon tarihleri, onay damgaları).
4. Deduplikasyon: aynı çelişkiyi birden çok doküman çiftiyle tekrar saymak yasak; her konudan tek kayıt.
5. Bir doküman diğerini "revizyonla güncellediğini" söylüyorsa bile değerler farklıysa ÇELİŞKİDİR.
6. Rapor bölümü: her çelişki için kanıt cümlesi, risk derecesi (yüksek/orta) ve çözüm önerisi; en sonda toplam çelişki sayısı.`;

// B1: adım anahtarlarının doğruluk kaynağı pipelineStorage'daki beyaz listedir;
// sayfa tipi oradan türetilir — normalizeSnapshot ile asla sürüklenmez.
type Step = (typeof PIPELINE_STEP_KEYS)[number];

const TASK_STEPS: readonly { key: Step; label: string }[] = [
  { key: "prompt", label: "1. Görev Tanımı ve Netleştirme" },
  { key: "pipeline", label: "2. Pipeline Oluştur" },
  { key: "criteria", label: "3. Başarı Kriteri Tasarımı" },
];

// B5: başlatma aşamalarının istemci tarafı zaman aşımları (ms).
// metadata / onay / deney kaydı: hafif kontrol-uçu yazmaları — 20 sn aşırı yük payı bırakır.
// build: işçi hazırlığı soğuk başlangıçta iskelet/paket kurulumuyla dakikalar sürebilir — 180 sn.
// run: uç nokta koşuyu arka plana alıp hemen döner — 60 sn pay yeterlidir.
const METADATA_TIMEOUT_MS = 20_000;
// D8: build artık üretim + uzman incelemesi (ve gerektiğinde tek düzeltme turu)
// içerir — sağlayıcı yavaşsa aday başına ~dk'lar; 10 dk tavan aşımda dürüst
// hata gösterir (sunucu tarafındaki çalışma 202 sonrası sürmeye devam eder).
const BUILD_TIMEOUT_MS = 600_000;
const RUN_TIMEOUT_MS = 60_000;
// Deney durum kontrolü: amaç yalnızca durum öğrenmek olan kısa okuma.
const RESUME_CHECK_TIMEOUT_MS = 10_000;

// ---- B5: başlatma zinciri resume ilerlemesi (sessionStorage — sekme kapanınca temizlenir) ----

interface LaunchProgress {
  /** İlerlemenin ait olduğu görev: taskData özeti — görev değiştiyse bayat ilerleme atılır. */
  fingerprint: string;
  projectId?: string;
  specId?: string;
  /** Onay isteği için gerekli: spec oluşturulurken dönen kanonik özet. */
  specHash?: string;
  experimentId?: string;
}
const LAUNCH_PROGRESS_KEY = "arena.pipeline.launchProgress.v1";

function readLaunchProgress(): LaunchProgress | null {
  try {
    const raw = window.sessionStorage.getItem(LAUNCH_PROGRESS_KEY);
    if (!raw) return null;
    const parsed: unknown = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object" || typeof (parsed as LaunchProgress).fingerprint !== "string") return null;
    return parsed as LaunchProgress;
  } catch {
    return null; // bozuk ilerleme: zincir sıfırdan kurulur
  }
}

function saveLaunchProgress(progress: LaunchProgress): void {
  try {
    window.sessionStorage.setItem(LAUNCH_PROGRESS_KEY, JSON.stringify(progress));
  } catch {
    /* özel mod/kota: resume best-effort, zincir sıfırdan da kurulabilir */
  }
}

function clearLaunchProgress(): void {
  try {
    window.sessionStorage.removeItem(LAUNCH_PROGRESS_KEY);
  } catch {
    /* ignore */
  }
}

/** B2: isimsiz görev etiketlerinin çakışmasını önleyen 8 haneli djb2 özeti
 *  (kriptografik iddiası yoktur; yalnız etiket ayrımı için). */
function hashPrefix(text: string): string {
  let hash = 5381;
  for (let index = 0; index < text.length; index++) hash = (Math.imul(hash, 33) ^ text.charCodeAt(index)) >>> 0;
  return hash.toString(16).padStart(8, "0");
}

/** B4: serbest metinden pozitif tam sayı çeker ("%90"→90, "3 tekrar"→3).
 *  Eşik YALNIZCA yüzde olarak yorumlanır: "0.9" gibi ondalıklı girişte ilk rakam
 *  grubu ("0") alınır — %0.9 karışıklığı yerine aralık dışı (0<v≤100) reddi üretilir;
 *  backend'in D4 normalizasyonu ile aynı kural. */
function parsePositive(raw: string | undefined, kind: "percent" | "count"): number | null {
  const digits = (raw ?? "").match(/\d+/)?.[0];
  if (!digits) return null;
  const value = Number.parseInt(digits, 10);
  if (!Number.isFinite(value)) return null;
  if (kind === "percent") return value > 0 && value <= 100 ? value : null;
  return value > 0 ? value : null;
}

/** D7: onaylanacak kabul kriteri kümesi — backend _CRITERIA_KEYS ile birebir aynı
 *  alan listesi. Onay isteği bu kümeyi taşır; sunucu kanonik özetleri karşılaştırır. */
const CRITERIA_KEYS = [
  "acceptanceRule",
  "successCriteria",
  "benchmarkPlan",
  "repetitions",
  "threshold",
  "expectedConflicts",
  "uploads",
] as const;

function criteriaSubsetOf(data: Record<string, unknown>): Record<string, unknown> {
  const subset: Record<string, unknown> = {};
  for (const key of CRITERIA_KEYS) {
    const value = data[key];
    if (value !== undefined && value !== null) subset[key] = value;
  }
  return subset;
}

export function TaskPipelinePage() {
  const { t } = useI18n();
  const navigate = useNavigate();
  const restored = useMemo(() => loadPipelineSnapshot(), []);
  // normalizeSnapshot adımı beyaz listeye indirger (B1) — Step'e daraltma güvenlidir.
  const [step, setStep] = useState<Step>((restored?.step ?? "prompt") as Step);
  const [objective, setObjective] = useState(restored?.objective ?? "");
  // normalizeSnapshot akışı her zaman kimlikli ve blok-dizili döndürür (B1).
  const [flow, setFlow] = useState<TaskFlow>(restored?.flow ?? emptyFlow());
  const [scopeQuestions, setScopeQuestions] = useState<readonly TaskQuestion[]>(restored?.scopeQuestions ?? []);
  const [benchmarkQuestions, setBenchmarkQuestions] = useState<readonly TaskQuestion[]>(restored?.benchmarkQuestions ?? []);
  const [generating, setGenerating] = useState(false);
  const [generationError, setGenerationError] = useState("");
  const [benchmarkContext, setBenchmarkContext] = useState(restored?.benchmarkContext ?? "");
  const [scopeContext, setScopeContext] = useState(restored?.scopeContext ?? "");
  // B1: normalize sonrası selectedFw boş kalabilir (bozuk kayıt) — || ile varsayılana iner.
  const [selectedFw, setSelectedFw] = useState(restored?.selectedFw || FRAMEWORKS_DATA[0]?.name || "");
  const [clarification, setClarification] = useState<string[][]>(restored?.clarification ?? []);
  const [benchmark, setBenchmark] = useState<string[][]>(restored?.benchmark ?? []);
  const [scopeInstruction, setScopeInstruction] = useState(restored?.scopeInstruction ?? "");
  const [benchmarkInstruction, setBenchmarkInstruction] = useState(restored?.benchmarkInstruction ?? "");
  const [demoLoaded, setDemoLoaded] = useState(restored?.demoLoaded ?? false);
  // Hangi demo varyantının yüklendiği: yalnız düğme etiketi/devre dışı bırakma için
  // (anlık görüntüye yazılmaz; sayfa yenilendiğinde varsayılan "basic" zararsızdır).
  const [demoVariant, setDemoVariant] = useState<"basic" | "advanced">("basic");
  // B2: framework seçimi kalıcıdır; eski kayıtta alan yoksa tüm liste seçili gelir.
  const [runNames, setRunNames] = useState<string[]>(() => restored?.runNames ?? FRAMEWORKS_DATA.map(({ name }) => name));
  const [builtInNotice, setBuiltInNotice] = useState(restored?.builtInNotice ?? false);
  const [launching, setLaunching] = useState(false);
  const [launchStage, setLaunchStage] = useState("");
  const [launchError, setLaunchError] = useState("");
  // B2: bu taslağın geçmiş girdisi kimliği — pushHistory aynı kimliği günceller.
  const [historyId, setHistoryId] = useState<string | undefined>(restored?.historyId);
  // Anketin aktif sorusu: normalizeSnapshot indeksleri zaten 0-tabanlı tam sayıya indirger.
  const [scopeQuestionIndex, setScopeQuestionIndex] = useState(restored?.scopeQuestionIndex ?? 0);
  const [benchmarkQuestionIndex, setBenchmarkQuestionIndex] = useState(restored?.benchmarkQuestionIndex ?? 0);

  const [history, setHistory] = useState<HistoryEntry[]>(() => loadHistory());
  const [codeModalOpen, setCodeModalOpen] = useState(false);
  // ---- F-feature: görev testleri için veri yükleme ----
  // Yüklenen belgeler deneyin girdisini oluşturur; beklenen çelişki sayısı
  // beyan edilirse etiketli skorlama, edilmezse dürüst "etiketsiz" mod çalışır.
  const [uploads, setUploads] = useState<UploadInfo[]>([]);
  const [uploadingDocs, setUploadingDocs] = useState(false);
  const [uploadError, setUploadError] = useState("");
  const [expectedConflictsInput, setExpectedConflictsInput] = useState("");
  // Arenayı başlatan düğme satırı: anketin son sorusundan tıklanınca ilerleme buraya kaydırılır.
  const launchRowRef = useRef<HTMLDivElement | null>(null);
  // ---- Ajan incelemesi (tasarım + kriter aşamaları): ajan eksikleri bildirir,
  // geliştirilmiş taslak üretir; uygulama kullanıcı onayına bağlıdır. ----
  const [assist, setAssist] = useState<AssistResult | null>(null);
  const [assistBusy, setAssistBusy] = useState(false);
  const [assistError, setAssistError] = useState("");
  const [assistApplied, setAssistApplied] = useState(false);
  // D7: onay = kabul kriterleri onayı — kullanıcı onay kutusuyla açıkça imzalar.
  const [criteriaConfirmed, setCriteriaConfirmed] = useState(false);
  // Sorular üretildikten sonra görev-metni kartı gizlenir; "Görevi Netleştir" ekranı devralır.
  // Kullanıcı metni güncellemek isterse başlıktaki düzenle düğmesi kartı geri açar.
  const [promptEditorOpen, setPromptEditorOpen] = useState(false);

  // B3/B5: mountedRef — unmount sonrası setState/navigate çağrılarını korur.
  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);
  // B5: başlatma zincirinde bulunulan aşama; catch'teki "aşama: mesaj" öneki bunu kullanır.
  const stageRef = useRef("");
  // B2: son push'ta kullanılan geçmiş hedefi — id varsa id, yoksa (eski kayıt) etiket.
  // Tamamlanma silmesi BU ref'i kullanır; tamamlama anında historyLabel()'ı yeniden
  // hesaplamak (demo yükleme/metin düzenleme yolu) böylece kapanır.
  const historyLabelRef = useRef<string>(
    restored ? restored.historyId ?? (restored.objective.trim().replace(/\s+/g, " ") || "İsimsiz görev") : "",
  );

  // ---- Dayanıklılık: sayfa yenilense, sekme kapansa, tarayıcı kapanansa bile kaldığın yerden devam ----
  // completedRef: görev başarıyla başlatıldığında true olur; artık eski taslak
  // diske geri yazılmaz (250 ms'lik gecikmiş zamanlayıcı eski adımı geri getirmesin).
  const completedRef = useRef(false);
  useEffect(() => {
    if (completedRef.current) return;
    const timer = window.setTimeout(() => {
      // B3: zamanlayıcı ilk satırda tamamlanma bayrağını yeniden kontrol eder —
      // 250 ms penceresinde başlatma tamamlandıysa eski adım diske geri yazılmaz.
      if (completedRef.current) return;
      savePipelineSnapshot({
        step, objective, flow,
        scopeQuestions: [...scopeQuestions], clarification,
        benchmarkQuestions: [...benchmarkQuestions], benchmark,
        scopeInstruction, benchmarkInstruction, selectedFw, demoLoaded,
        scopeContext, benchmarkContext, builtInNotice,
        scopeQuestionIndex, benchmarkQuestionIndex,
        historyId, runNames,
      });
    }, 250);
    return () => window.clearTimeout(timer);
  }, [step, objective, flow, scopeQuestions, clarification, benchmarkQuestions, benchmark,
      scopeInstruction, benchmarkInstruction, selectedFw, demoLoaded, scopeContext, benchmarkContext, builtInNotice,
      scopeQuestionIndex, benchmarkQuestionIndex, historyId, runNames]);

  // Yeni bir soru seti üretildiğinde / demo yüklendiğinde geçmişe anlık görüntü kaydet.
  // B2: ref başlangıçta restored sorulardan doldurulur — mount'ta yeniden push olmaz.
  const historyKey = useRef(restored?.scopeQuestions.length ? JSON.stringify(restored.scopeQuestions) : "");
  // Geçmiş girdisinin etiketi: push ve canlı-taslak karşılaştırması aynı etiketi kullanır.
  // Bilinçli olarak KISALTILMAZ — 90 karakterde ortadan kesme "yarım kalmış" görüntüsü veriyordu;
  // uzun metin listede CSS ile iki satıra kırpılarak "…" ile gösterilir.
  // B2: etiket boşsa çakışmayı önlemek için soru-seti özetinin ilk 8 karakteri etikete
  // eklenir — iki isimsiz taslak birbirinin kaydını ezmesin.
  const historyLabel = (questions: readonly TaskQuestion[]) => {
    const base = objective.trim().replace(/\s+/g, " ");
    return base || `İsimsiz görev · ${hashPrefix(JSON.stringify(questions))}`;
  };
  useEffect(() => {
    if (!scopeQuestions.length) return;
    const key = JSON.stringify(scopeQuestions);
    if (historyKey.current === key) return;
    historyKey.current = key;
    // B2: aynı görev üzerinde yenilenen soru setleri MEVCUT girdiyi günceller (aynı kimlik);
    // görev metni değiştiyse yeni yolculuktur → yeni kimlik (eski taslak korunur).
    const label = historyLabel(scopeQuestions);
    const previousObjective = historyId
      ? loadHistory().find((entry) => entry.id === historyId)?.snapshot.objective
      : undefined;
    const sameJourney = previousObjective !== undefined
      && previousObjective.trim().replace(/\s+/g, " ") === objective.trim().replace(/\s+/g, " ");
    const usedId = pushHistory(
      {
        step, objective, flow,
        scopeQuestions: [...scopeQuestions], clarification,
        benchmarkQuestions: [...benchmarkQuestions], benchmark,
        scopeInstruction, benchmarkInstruction, selectedFw, demoLoaded,
        scopeContext, benchmarkContext, builtInNotice,
        scopeQuestionIndex, benchmarkQuestionIndex,
        historyId: sameJourney ? historyId : undefined, runNames,
      },
      label,
    );
    historyLabelRef.current = usedId;
    setHistoryId(usedId);
    setHistory(loadHistory());
    // eslint-disable-next-line react-hooks/exhaustive-deps -- snapshot yalnızca yeni soru setinde alınır
  }, [scopeQuestions]);

  // Yeni soru seti üretilince (ya da yüklenen taslakla gelince) giriş kartı yeniden gizlenir.
  useEffect(() => {
    setPromptEditorOpen(false);
  }, [scopeQuestions]);

  // Yeni kriter seti = yeni sözleşme: önceki onay imzası geçersizdir.
  useEffect(() => {
    setCriteriaConfirmed(false);
  }, [benchmarkQuestions]);

  // Görev/akış bağlamı değişince ajan incelemesi bayatlar; panel temizlenir.
  useEffect(() => {
    setAssist(null);
    setAssistApplied(false);
    setAssistError("");
  }, [scopeContext, benchmarkContext]);

  function restoreSnapshot(entry: HistoryEntry) {
    // B1: restore da normalizeSnapshot'tan geçer — bozuk taslak sayfayı çökertmez.
    const s = normalizeSnapshot(entry.snapshot);
    if (!s) {
      showNotice(t("Taslak yüklenemedi — kayıt bozuk."));
      return;
    }
    // step beyaz listededir (normalize garantisi) — Step daraltması güvenlidir.
    setStep(s.step as Step);
    setObjective(s.objective);
    setFlow(s.flow);
    setScopeQuestions(s.scopeQuestions);
    setClarification(s.clarification);
    setBenchmarkQuestions(s.benchmarkQuestions);
    setBenchmark(s.benchmark);
    setScopeInstruction(s.scopeInstruction);
    setBenchmarkInstruction(s.benchmarkInstruction);
    setSelectedFw(s.selectedFw || FRAMEWORKS_DATA[0]?.name || "");
    setDemoLoaded(s.demoLoaded);
    setScopeContext(s.scopeContext);
    setBenchmarkContext(s.benchmarkContext);
    setBuiltInNotice(s.builtInNotice);
    setScopeQuestionIndex(s.scopeQuestionIndex);
    setBenchmarkQuestionIndex(s.benchmarkQuestionIndex);
    setRunNames(s.runNames ?? runNames); // eski kayıtta runNames yok: mevcut seçim korunur
    setHistoryId(s.historyId ?? entry.id);
    // Aynı taslağın restore sonrası yeniden geçmişe eklenmesini engelle
    historyKey.current = s.scopeQuestions.length ? JSON.stringify(s.scopeQuestions) : "";
    // B2: ref'ler tazelenir — yeniden push olmasa bile tamamlanma silmesi doğru kaydı bulur.
    historyLabelRef.current = s.historyId ?? entry.id ?? historyLabel(s.scopeQuestions);
    showNotice(t("Taslak yüklendi — kaldığın yerden devam edebilirsin."));
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function resetTask() {
    // [7-01] launch-progress self-heal: yarı kalmış resume ilerlemesi de temizlenir;
    // aksi halde sunucu state'i boşaldığında sticky hata dönüşü kaçınılmazdı.
    clearLaunchProgress();
    clearPipelineSnapshot();
    historyKey.current = "";
    // B2: yeni görev yeni yolculuktur — eski geçmiş hedefi ve kimliği düşülür.
    historyLabelRef.current = "";
    setHistoryId(undefined);
    setStep("prompt");
    setObjective("");
    setFlow(emptyFlow());
    setScopeQuestions([]);
    setClarification([]);
    setBenchmarkQuestions([]);
    setBenchmark([]);
    setScopeInstruction("");
    setBenchmarkInstruction("");
    setDemoLoaded(false);
    setDemoVariant("basic");
    setScopeContext("");
    setBenchmarkContext("");
    setBuiltInNotice(false);
    setScopeQuestionIndex(0);
    setBenchmarkQuestionIndex(0);
    setGenerationError("");
    setAssist(null);
    setAssistApplied(false);
    setAssistError("");
    setCriteriaConfirmed(false);
  }


  const activeStep = TASK_STEPS.findIndex(({ key }) => key === step);
  const nodes = flow.blocks.map(({ label }) => label);
  const taskFlow = flowContext(flow);
  const clarified = scopeQuestions.length === 10 && scopeQuestions.every((_, index) => (clarification[index]?.length ?? 0) > 0);
  const scopeNeedsRefresh = !demoLoaded && scopeQuestions.length > 0
    && scopeContext !== JSON.stringify([objective.trim(), taskFlow]);
  // B4: satır doluluğu ile sayısal çözümleme AYRI tutulur — hepsi yanıtlanmış ama
  // eşiği çözümlenemeyen taslak "hazır" sayılmaz ve amber gerekçe gösterilir.
  const benchmarkAnswered = benchmarkQuestions.length === 10 && benchmarkQuestions.every((_, index) => (benchmark[index]?.length ?? 0) > 0);
  const framework = FRAMEWORKS_DATA.find(({ name }) => name === selectedFw);
  const pipeline = FRAMEWORK_PIPELINES[selectedFw];
  // B4/B6: çoklu slotlarda TÜM seçimler korunur; "Diğer açık ama boş" sentinel'i
  // gösterime ve backend'e sızmaz (TaskQuestionnaire'ın OTHER_SENTINEL sözleşmesi).
  const multiSlot = (row: readonly string[] | undefined) => (row ?? []).filter((value) => value !== OTHER_SENTINEL).join(", ");
  const scope = scopeQuestions.map(([question], index) => ({ question, answer: multiSlot(clarification[index]) }));
  // Seçili framework'lerin backend kimlikleri: bilinmeyen ad elenir; boşsa start API'si 400 döndürür.
  const runIds = runNames.map((name) => FRAMEWORK_IDS[name]).filter(Boolean);
  const runConfig = {
    framework: selectedFw,
    objective,
    pipeline: pipeline?.nodes,
    taskFlow,
    scope,
    scopeInstruction,
  };
  const currentBenchmarkContext = JSON.stringify(runConfig);
  // B4: sayısal alanlar TEK normalize yolundan geçer — gösterim (kabul kuralı satırı ve
  // SuccessTestFlow) ile backend'e gönderilen taskData AYNI değerleri kullanır.
  const parsedThreshold = parsePositive(benchmark[5]?.[0], "percent");
  const parsedTestCount = parsePositive(benchmark[2]?.[0], "count");
  const parsedRepetitions = parsePositive(benchmark[7]?.[0], "count");
  const benchmarkPlan = {
    source: multiSlot(benchmark[0]),
    scenarios: multiSlot(benchmark[1]),
    testCount: parsedTestCount !== null ? String(parsedTestCount) : "",
    reference: multiSlot(benchmark[3]),
    hardGate: multiSlot(benchmark[6]),
    repetitions: parsedRepetitions !== null ? String(parsedRepetitions) : "",
    measurements: multiSlot(benchmark[8]),
    reporting: multiSlot(benchmark[9]),
    instruction: benchmarkInstruction,
  };
  const successCriteria = {
    metric: benchmark[4]?.[0] ?? "",
    // B4: gösterim normalize değerden gelir ("%90" → 90 → yeniden "%90" olarak basılır).
    threshold: parsedThreshold !== null ? `%${parsedThreshold}` : "",
    verification: multiSlot(benchmark[3]),
  };
  // B4: çözümlenemeyen/aralık dışı sayısal alan başlatmayı kilitler ve buton yanında
  // amber gerekçe üretir (yalnız satır doluyken denetlenir; boş satır zaten "yanıtla" uyarısı verir).
  const numericReasons: string[] = [];
  if (benchmarkAnswered) {
    if (parsedThreshold === null) numericReasons.push(t("Kabul eşiği yüzde olmalı: 0'dan büyük, 100'den küçük eşit bir sayı yazın (örn. %90)."));
    if (parsedTestCount === null) numericReasons.push(t("Test örneği sayısı 0'dan büyük bir tam sayı olmalı."));
    if (parsedRepetitions === null) numericReasons.push(t("Tekrar sayısı 0'dan büyük bir tam sayı olmalı."));
  }
  const benchmarkReady = benchmarkAnswered && numericReasons.length === 0;
  const acceptanceRule = {
    metric: successCriteria.metric,
    calculation: METRIC_DEFINITIONS[successCriteria.metric],
    zeroDenominator: "fail",
    operator: ">=",
    // B4: normalize edilmiş yüzde (0<v≤100); backend D4 doğrulaması aynı kuralı uygular.
    // ?? 0 yalnız TS null-tipi içindir — benchmarkReady false iken başlatma zaten engellenir.
    minimumPercent: parsedThreshold ?? 0,
    mandatoryFailure: benchmarkPlan.hardGate,
    sampleCount: parsedTestCount ?? 0,
    repetitions: parsedRepetitions ?? 0,
  };

  async function generateDesign(mode: "scope" | "benchmark", instruction = "", preserveNodes = false) {
    if (generating) return;
    setGenerationError("");
    setGenerating(true);
    try {
      const submittedObjective = objective.trim() || nodes.filter((node) => node.trim()).join(" → ");
      const response = await fetch("/v1/task-design", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: AbortSignal.timeout(300_000), // K1: sunucu genel bütçesi 280 sn — istemci daha uzun bekleyip sunucunun kendi 502'sini görebilsin
        body: JSON.stringify({
          mode,
          objective: submittedObjective,
          nodes,
          graph: taskFlow,
          instruction,
          // D8: sağlayıcı yoksa sunucu görev-özgü heuristic taslak üretir
          // (yerleşik jenerik set değil) — source alanıyla dürüst işaretlenir.
          allowFallback: true,
          context: [
            ...scope.filter(({ answer }) => answer).map(({ question, answer }) => `${question} ${answer}`),
            ...(mode === "benchmark"
              // B6: bağlam metinleri sentinel'siz kurulur — "Diğer açık ama boş" model bağlamına sızmaz.
              ? [scopeInstruction, `${selectedFw}: ${pipeline?.nodes.join(" → ") ?? ""}`, ...benchmarkQuestions.flatMap(([question], index) => (benchmark[index]?.length ?? 0) > 0 ? [`${question} ${multiSlot(benchmark[index])}`] : [])].filter(Boolean)
              : []),
          ],
        }),
      });
      let draft = await response.json().catch(() => null);
      if (response.status === 503) {
        // Beklenmedik 503 (fallback üretimi de başarısız oldu): yerleşik sete düş,
        // dürüst bildirim ver.
        const builtIn = mode === "scope" ? CLARIFICATION_QUESTIONS : BENCHMARK_QUESTIONS;
        draft = {
          nodes: nodes.filter((node) => node.trim()).length >= 2
            ? nodes
            : ["input:Görevi al", "agent:Görevi işle", "validate:Çıktıyı doğrula", "output:Sonucu teslim et"],
          questions: builtIn.map(([question, ...options]) => ({ question, options })),
        };
        setBuiltInNotice(true);
      } else if (!response.ok || !draft) {
        throw new Error(typeof draft?.detail === "string" ? draft.detail : t("Tasarım isteği tamamlanamadı."));
      } else {
        setBuiltInNotice(draft?.source === "heuristic");
      }
      // B6: yanıt doğrulaması — soru listesi yoksa ilerletme; TypeError yerine anlaşılır hata.
      if (!Array.isArray(draft?.questions)) {
        throw new Error(t("Model yanıtı soru listesi içermedi."));
      }
      if (mode === "scope") {
        const questions: TaskQuestion[] = draft.questions.map(({ question, options }: { question: string; options: string[] }) => [question, ...options]);
        const nextFlow = preserveNodes ? flow : makeTaskFlow(draft.nodes);
        setFlow(nextFlow);
        setObjective(submittedObjective);
        setScopeContext(JSON.stringify([submittedObjective, flowContext(nextFlow)]));
        setScopeQuestions(questions);
        setClarification([]);
        setScopeInstruction(instruction);
        setBenchmarkQuestions([]);
        setBenchmark([]);
        setDemoLoaded(false);
        setScopeQuestionIndex(0);
      } else {
        const exactSlots = [2, 4, 5, 6, 7];
        const questions: TaskQuestion[] = draft.questions.map(
          ({ question, options }: { question: string; options: string[] }, index: number) =>
            exactSlots.includes(index) ? BENCHMARK_QUESTIONS[index]! : [question, ...options],
        );
        setBenchmarkQuestions(questions);
        setBenchmark([]);
        setBenchmarkInstruction(instruction);
        setBenchmarkContext(currentBenchmarkContext);
        setStep("criteria");
        setBenchmarkQuestionIndex(0);
      }
    } catch (error) {
      // B6: AbortSignal.timeout DOMException(name="TimeoutError") fırlatır — kullanıcıya
      // tarayıcının İngilizce mesajı yerine anlaşılır Türkçe zaman aşımı bildirimi.
      if (error instanceof DOMException && error.name === "TimeoutError") {
        setGenerationError(t("Tasarım isteği zaman aşımına uğradı."));
      } else {
        setGenerationError(error instanceof SyntaxError || error instanceof TypeError
          ? t("Görev tasarımı API’sine bağlanılamadı.")
          : error instanceof Error ? error.message : t("Tasarım oluşturulamadı."));
      }
    } finally {
      setGenerating(false);
    }
  }

  /** Ajan incelemesi: görevi/tasarımı/kriterleri denetler, geliştirme önerir. */
  async function runAssist(mode: "scope" | "benchmark") {
    if (assistBusy || generating || launching) return;
    setAssistBusy(true);
    setAssistError("");
    setAssist(null);
    setAssistApplied(false);
    try {
      const submittedObjective = objective.trim() || nodes.filter((node) => node.trim()).join(" → ");
      const response = await fetch("/v1/task-design/assist", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: AbortSignal.timeout(240_000), // sunucu bütçesi 220 sn — istemci daha uzun bekler
        body: JSON.stringify({
          mode,
          objective: submittedObjective,
          nodes,
          graph: taskFlow,
          questions: (mode === "scope" ? scopeQuestions : benchmarkQuestions).map(
            ([question, ...options]) => ({ question, options }),
          ),
          answers: (mode === "scope" ? clarification : benchmark).map((row) =>
            (row ?? []).filter((value) => value !== OTHER_SENTINEL),
          ),
          instruction: mode === "scope" ? scopeInstruction : benchmarkInstruction,
          context: [
            ...scope.filter(({ answer }) => answer).map(({ question, answer }) => `${question} ${answer}`),
          ],
        }),
      });
      const body = await response.json().catch(() => null);
      if (!response.ok) {
        throw new Error(typeof body?.detail === "string" ? body.detail : t("Agent incelemesi tamamlanamadı."));
      }
      if (!body || !body.summary) {
        throw new Error(t("Agent yanıtı beklenen biçimde değildi."));
      }
      setAssist(body as AssistResult);
    } catch (error) {
      setAssistError(
        error instanceof DOMException && error.name === "TimeoutError"
          ? t("Agent incelemesi zaman aşımına uğradı.")
          : error instanceof Error
            ? error.message
            : t("Agent incelemesi tamamlanamadı."),
      );
    } finally {
      setAssistBusy(false);
    }
  }

  /** Ajan önerisini uygula: taslak soruları/akışı devralır, yanıtlar temizlenir. */
  function applyAssist(mode: "scope" | "benchmark") {
    const draft = assist?.draft;
    if (!draft || !Array.isArray(draft.questions)) return;
    if (mode === "scope") {
      const questions: TaskQuestion[] = draft.questions.map(
        ({ question, options }: { question: string; options: string[] }) => [question, ...options],
      );
      const nextFlow = makeTaskFlow(draft.nodes?.filter((node) => node.trim()).length ? draft.nodes : nodes);
      setFlow(nextFlow);
      setScopeContext(JSON.stringify([objective.trim(), flowContext(nextFlow)]));
      setScopeQuestions(questions);
      setClarification([]);
      setDemoLoaded(false);
      setScopeQuestionIndex(0);
    } else {
      // Sayısal yuvalar arayüz sözleşmesidir: count/threshold/gate/tekrar
      // soruları ayrıştırılabilir kalıcı setle sabitlenir (generateDesign ile aynı).
      const exactSlots = [2, 4, 5, 6, 7];
      const questions: TaskQuestion[] = draft.questions.map(
        ({ question, options }: { question: string; options: string[] }, index: number) =>
          exactSlots.includes(index) ? BENCHMARK_QUESTIONS[index]! : [question, ...options],
      );
      setBenchmarkQuestions(questions);
      setBenchmark([]);
      setBenchmarkQuestionIndex(0);
    }
    setAssistApplied(true);
    setAssist(null);
    showNotice(t("Agent önerisi uygulandı — güncel soruları yanıtlayın."));
  }

  async function launchArena() {
    // Buton her zaman tıklanabilir: eksik koşul varsa sessizce kilitlenmek yerine bildirim ver.
    if (launching) return;
    if (!benchmarkReady) {
      // B4: sayısal alan çözümlenemediyse gerekçe öncelikli bildirilir.
      showNotice(numericReasons.length ? numericReasons.join(" ") : t("Arenayı başlatmak için önce 10 kriter sorusunun tamamını yanıtla."));
      return;
    }
    // D7: onay = kabul kriterleri onayı — imza yoksa arena başlamaz.
    if (!criteriaConfirmed) {
      showNotice(t("Önce kabul kriterlerini onayla: özet kartındaki onay kutusunu işaretle."));
      launchRowRef.current?.scrollIntoView({ behavior: "smooth", block: "center" });
      return;
    }
    if (!runIds.length) {
      showNotice(t("Başlatmak için en az bir framework seçin."));
      return;
    }
    // Yükleme kartı doğrulaması: boş olmayan ama sayı olmayan etiket girişi zinciri durdurur.
    if (expectedConflictsInput.trim() && parsedExpectedConflicts === null) {
      showNotice(t("Beklenen çelişki sayısı geçersiz: 0 veya daha büyük bir tamsayı girin ya da alanı boş bırakın."));
      return;
    }
    // Onay artık ayrı bir adım değil: bu tıklama kriterleri onaylar VE arenayı başlatır.
    setLaunching(true);
    setLaunchError("");
    // Kullanıcı anketin son sorusunda tıkladıysa ilerleme satırlarını görünür yap.
    launchRowRef.current?.scrollIntoView({ behavior: "smooth", block: "center" });
    // B5: aşama etiketi ref'te tutulur; catch mesajı "aşama: mesaj" biçiminde önekle gelir.
    stageRef.current = "";
    // Aşamayı hem UI'ya hem ref'e yazar; unmount sonrası setState yapmaz.
    const advanceStage = (message: string) => {
      stageRef.current = message;
      if (mountedRef.current) setLaunchStage(message);
    };
    // Başlatma tamamlandı: depolama temizliği React yaşam döngüsünden bağımsız yapılır
    // (unmount olmuş olsa bile bayat taslak kalmasın); navigate ve setState mountedRef ile korunur.
    function finishLaunch(id: string) {
      rememberExperiment(id); // resume yolunda da garanti — localStorage yazımı idempotenttir
      clearLaunchProgress();
      completedRef.current = true;
      clearPipelineSnapshot();
      // B2: silme, tamamlama anında yeniden hesaplanan etikete değil push'ta kullanılan
      // kimliğe/etikete (ref) dayanır — demo yükleme/metin düzenleme yolu yanlış kayıt silemez.
      removeHistoryEntry(historyLabelRef.current);
      if (mountedRef.current) {
        setHistory(loadHistory());
        // Çalıştırma arka planda sürer: hemen arenaya geç, ilerlemeyi orada canlı izle.
        navigate("/execution-arena", { state: { experimentId: id } });
      }
    }
    try {
      const taskData = {
        objective,
        frameworks: runIds,
        taskFlow,
        scope,
        scopeInstruction,
        benchmarkPlan,
        successCriteria,
        acceptanceRule,
        // B4: gönderim, gösterimin kullandığı AYNI normalize değerden beslenir.
        // Yedek değerler yalnız TS null-tipi içindir (benchmarkReady false iken zaten engelli).
        repetitions: parsedRepetitions ?? 1,
        threshold: parsedThreshold !== null ? parsedThreshold / 100 : 0.9,
        // F-feature: yüklenen görev verisi + beyanlı etiket (varsa) + eşzamanlılık
        // genişliği (varsayılan 5: biten aday slotu anında sonraki adaya devreder).
        ...(uploads.length ? { uploads: uploads.map((doc) => doc.id) } : {}),
        ...(parsedExpectedConflicts !== null ? { expectedConflicts: parsedExpectedConflicts } : {}),
      };
      // D7: onay isteğine eklenen kanıt — kriter kümesinin ta kendisi.
      const criteriaSubset = criteriaSubsetOf(taskData);
      // Resume ilerlemesi yalnız AYNI görev için geçerlidir: taskData değiştiyse bayat ilerleme atılır.
      const fingerprint = hashPrefix(JSON.stringify(taskData));
      const progress = readLaunchProgress();
      const usable = progress?.fingerprint === fingerprint ? progress : null;
      if (progress && !usable) clearLaunchProgress();

      let projectId = usable?.projectId;
      let specId = usable?.specId;
      let specHash = usable?.specHash;
      let experimentId = usable?.experimentId;
      // Bayat/kaybolmuş ilerlemeyi tamamen çöpe atar — zincir baştan kurulur.
      const discardProgress = () => {
        projectId = undefined;
        specId = undefined;
        specHash = undefined;
        experimentId = undefined;
        clearLaunchProgress();
      };

      if (experimentId) {
        // Yeniden tıklama: deney kaydı varsa eksik adımlar tamamlanır; canlı deneyde
        // zincir hiç çalıştırılmaz (çift koşu yolu kapalı).
        advanceStage(t("Deney kaydı kontrol ediliyor…"));
        try {
          const existing = await api<{ status: ExperimentStatus }>(`/v1/experiments/${experimentId}`, { timeoutMs: RESUME_CHECK_TIMEOUT_MS });
          if (isActive(existing.status)) {
            finishLaunch(experimentId);
            return;
          }
          if (existing.status === "created" || existing.status === "built") {
            // Kayıt var: metadata/onay/kayıt adımları atlanır; build TEKRAR çağrılır —
            // F-14 gereği aynı framework listesiyle build idempotenttir (adaylar korunur),
            // liste değiştiyse adaylar yeniden kurulur (kullanıcının ara değişikliği uygulanır).
            advanceStage(t("Framework işçileri ajanla üretiliyor ve uzman incelemesinden geçiyor…"));
            await post(`/v1/experiments/${experimentId}/build`, undefined, { timeoutMs: BUILD_TIMEOUT_MS });
            advanceStage(t("Çalıştırma başlatılıyor…"));
            await post(`/v1/experiments/${experimentId}/run`, undefined, { timeoutMs: RUN_TIMEOUT_MS });
            finishLaunch(experimentId);
            return;
          }
          // Terminal durumdaki (tamamlanmış/iptal/başarısız) kayıt yeniden koşulmaz: taze zincir.
          discardProgress();
        } catch (error) {
          // Kayıt sunucuda yoksa (restart vb.) ilerleme çöpe gider, zincir baştan kurulur.
          // Spec kaydı da büyük olasılıkla silinmiştir — bayat specId ile approve 404'a düşmesin.
          if (error instanceof ApiError && error.status === 404) {
            discardProgress();
          } else {
            throw error;
          }
        }
      }

      if (specId && !specHash) {
        // Tutarlılık: hash'siz şartname ilerlemesi onaylanamaz — taze zincir kurulur.
        discardProgress();
      }

      if (!specId) {
        advanceStage(t("Proje ve görev şartnamesi oluşturuluyor…"));
        if (!projectId) {
          const project = await post<{ id: string }>("/v1/projects", { name: objective.trim().slice(0, 80) || t("Görev") }, { timeoutMs: METADATA_TIMEOUT_MS });
          projectId = project.id;
          saveLaunchProgress({ fingerprint, projectId });
        }
        const spec = await post<{ id: string; spec_hash: string }>(`/v1/projects/${projectId}/specs`, { task_data: taskData }, { timeoutMs: METADATA_TIMEOUT_MS });
        specId = spec.id;
        specHash = spec.spec_hash;
        saveLaunchProgress({ fingerprint, projectId, specId, specHash });
      }

      // Onay = KABUL KRİTERLERİ onayı: kullanıcı özeti gördü ve kutuyu imzaladı;
      // sunucu onay isteğiyle kriter kümesini kanıtlayıcı biçimde doğrular.
      advanceStage(t("Kabul kriterleri onaylanıyor…"));
      await post(
        `/v1/specs/${specId}/approve?expected_hash=${encodeURIComponent(specHash!)}`,
        { criteria: criteriaSubset },
        { timeoutMs: METADATA_TIMEOUT_MS },
      );
      saveLaunchProgress({ fingerprint, projectId, specId, specHash });

      advanceStage(t("Deney kaydı açılıyor…"));
      const experiment = await post<{ id: string }>("/v1/experiments", { spec_id: specId }, { timeoutMs: METADATA_TIMEOUT_MS });
      experimentId = experiment.id;
      // B5: deney OLUŞTURULDUĞU anda hatırlanır — run başarısız olsa bile deney arenada görünür.
      rememberExperiment(experimentId);
      saveLaunchProgress({ fingerprint, projectId, specId, specHash, experimentId });

      advanceStage(t("Framework işçileri ajanla üretiliyor ve uzman incelemesinden geçiyor…"));
      await post(`/v1/experiments/${experimentId}/build`, undefined, { timeoutMs: BUILD_TIMEOUT_MS });

      advanceStage(t("Çalıştırma başlatılıyor…"));
      await post(`/v1/experiments/${experimentId}/run`, undefined, { timeoutMs: RUN_TIMEOUT_MS });

      finishLaunch(experimentId);
    } catch (error) {
      if (mountedRef.current) {
        const message = error instanceof ApiError ? error.message : t("Deney başlatılamadı.");
        // B5: "aşama: mesaj" — hangi adımın takıldığı mesajın başında görünür (sondaki "…" kırpılır).
        const stage = stageRef.current.replace(/…\s*$/, "");
        setLaunchError(stage ? `${stage}: ${message}` : message);
      }
    } finally {
      if (mountedRef.current) {
        setLaunching(false);
        setLaunchStage("");
      }
    }
  }

  function loadDemoTask() {
    setBuiltInNotice(false);
    setObjective(SAMPLE_OBJECTIVES[0]!);    const demoFlow = makeTaskFlow(["input:Sözleşmeleri al", "llm:Tarih ve bütçe bilgilerini çıkar", "validate:Çelişkileri doğrula", "output:Kanıtlı rapor oluştur"]);
    demoFlow.edges.push({ from: demoFlow.blocks[2]!.id, to: demoFlow.blocks[1]!.id, kind: "feedback" });
    setFlow(demoFlow);
    setSelectedFw("LangGraph");
    setClarification(CLARIFICATION_QUESTIONS.map(([, option]) => [option!]));
    setScopeQuestions(CLARIFICATION_QUESTIONS);
    setBenchmarkQuestions(BENCHMARK_QUESTIONS);
    setBenchmark(BENCHMARK_QUESTIONS.map((_, index) => [[
      "Etiketli örnekler", "Normal, sınır ve hata durumları", "30", "Referans cevap", "F1 skoru",
      "%90", "Geçersiz çıktı biçimi", "3", "Süre ve token kullanımı", "Her iki şekilde",
  ][index]!]));
    setScopeInstruction("");
    setBenchmarkInstruction("");
    setDemoLoaded(true);
    setDemoVariant("basic");
    setScopeQuestionIndex(0);
    setBenchmarkQuestionIndex(0);
    setGenerationError("");
  }

  /** "Kapsamlı Demo Görevi": tuzaklı 6 dokümanlık sözleşme denetimi. Düz demodan
   *  farkı: 9 adımlı akış (çapraz doküman eşleştirme + tuzak filtresi + dedup
   *  + kanıtlı rapor) ve çok kısıtlı görev tanımı — tüm metriklerde ayrıştırır. */
  function loadAdvancedDemoTask() {
    setBuiltInNotice(false);
    setObjective(ADVANCED_DEMO_OBJECTIVE);
    const advancedFlow = makeTaskFlow([
      "input:6 sözleşme dokümanını al",
      "retrieve:Dokümanları bölüm/paragraf düzeyinde ayrıştır",
      "llm:Dokümanlar arası beyan tablosu çıkar (konu → değer → kaynak)",
      "llm:Aynı konuda farklı beyanları çelişki adayı olarak eşleştir",
      "condition:Tuzak filtresi: farklı konu / para birimi / tutarlı aritmetik / belge meta verisi",
      "merge:Çelişki adaylarını birleştir ve tekrarları ayıkla (deduplikasyon)",
      "validate:JSON şemasını ve toplam çelişki sayacını doğrula",
      "llm:Her çelişkiye kanıt cümlesi, risk derecesi ve çözüm önerisi ekle",
      "output:Kanıtlı denetim raporunu oluştur",
    ]);
    // Tuzak filtresi "temiz" diye geri çevirdiği adaylar beyan tablosuna döner;
    // şema/sayaç doğrulaması geçemezse eşleştirme adımı yeniden koşar.
    advancedFlow.edges.push(
      { from: advancedFlow.blocks[4]!.id, to: advancedFlow.blocks[2]!.id, kind: "no" },
      { from: advancedFlow.blocks[6]!.id, to: advancedFlow.blocks[3]!.id, kind: "feedback" },
    );
    setFlow(advancedFlow);
    setSelectedFw("LangGraph");
    setClarification(CLARIFICATION_QUESTIONS.map(([, option]) => [option!]));
    setScopeQuestions(CLARIFICATION_QUESTIONS);
    setBenchmarkQuestions(BENCHMARK_QUESTIONS);
    setBenchmark(BENCHMARK_QUESTIONS.map((_, index) => [[
      "Etiketli örnekler", "Normal, sınır ve hata durumları", "30", "Referans cevap", "F1 skoru",
      "%90", "Geçersiz çıktı biçimi", "3", "Süre ve token kullanımı", "Her iki şekilde",
    ][index]!]));
    setScopeInstruction("");
    setBenchmarkInstruction("");
    setDemoLoaded(true);
    setDemoVariant("advanced");
    setScopeQuestionIndex(0);
    setBenchmarkQuestionIndex(0);
    setGenerationError("");
  }

  // ---- F-feature: veri yükleme işleyicileri ----
  async function handleUpload(files: FileList | null) {
    if (!files || !files.length) return;
    setUploadingDocs(true);
    setUploadError("");
    try {
      const added: UploadInfo[] = [];
      for (const file of Array.from(files)) {
        // İstemci tarafı erken reddi: tip + boyut (backend 256 KB üst sınırı uygular).
        const okType = /\.(txt|md|json|csv)$/i.test(file.name);
        if (!okType) {
          setUploadError(`${file.name}: ${t("yalnızca .txt, .md, .json ve .csv dosyaları kabul edilir.")}`);
          continue;
        }
        if (file.size === 0 || file.size > 256 * 1024) {
          setUploadError(`${file.name}: ${t("dosya boş veya 256 KB sınırını aşıyor.")}`);
          continue;
        }
        added.push(await uploadFile(file));
      }
      if (added.length) setUploads((prev) => [...prev, ...added]);
    } catch (error) {
      setUploadError(error instanceof Error ? error.message : t("Dosya yüklenemedi."));
    } finally {
      setUploadingDocs(false);
    }
  }

  async function handleRemoveUpload(id: string) {
    try {
      await deleteUpload(id);
      setUploads((prev) => prev.filter((doc) => doc.id !== id));
    } catch (error) {
      setUploadError(error instanceof Error ? error.message : t("Yükleme silinemedi."));
    }
  }

  const parsedExpectedConflicts = (() => {
    const trimmed = expectedConflictsInput.trim();
    if (!trimmed) return null;
    const value = Number.parseInt(trimmed, 10);
    return Number.isFinite(value) && value >= 0 ? value : null;
  })();

  return (
    <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr)", gap: 18 }}>
      {/* Sayfa başlığı kaldırıldı (kullanıcı tercihi); yalnız eylem düğmeleri sağ üstte kalır.
          B3: başlatma sürerken yolculuk kimliğini değiştiren işlemler (sıfırlama/demo) kilitlenir. */}
      <div style={{ display: "flex", justifyContent: "flex-end", gap: 8, flexWrap: "wrap" }}>
        <button type="button" className="arena-btn" onClick={resetTask} disabled={generating || launching}>{t("Yeni Görev")}</button>
        <button type="button" className="arena-btn" onClick={loadDemoTask} disabled={demoLoaded || generating || launching}>{demoLoaded ? t("Demo görev yüklendi") : t("Demo Görevi Yükle")}</button>
        <button
          type="button"
          className={`arena-btn ${demoVariant === "advanced" ? "" : "arena-btn-primary"}`}
          title={t("Tuzaklı, 6 dokümanlık sözleşme denetimi: framework'leri tüm metriklerde ayıran zor benchmark.")}
          onClick={loadAdvancedDemoTask}
          disabled={generating || launching || demoVariant === "advanced"}
        >
          {demoVariant === "advanced" ? t("Kapsamlı demo yüklendi") : t("Kapsamlı Demo Görevi")}
        </button>
      </div>

      <nav className="arena-grid-3" aria-label={t("Görev tasarımı adımları")}>
        {TASK_STEPS.map(({ key, label }, index) => {
          const reachable = demoLoaded || index <= activeStep;
          return (
            <button
              key={key}
              type="button"
              className={`arena-btn ${key === step ? "arena-btn-primary" : ""}`}
              aria-current={key === step ? "step" : undefined}
              disabled={generating || launching}
              title={reachable ? undefined : t("Önce bu adımı tamamla; tamamlanmadan sonraki adım açılmaz.")}
              onClick={() => {
                if (!reachable) {
                  showNotice(t("Bu adım önceki adım tamamlanmadan açılmaz. Önce görevi tanımla ve netleştirme sorularını yanıtla."));
                  return;
                }
                if (key === "criteria" && (!benchmarkQuestions.length || (!demoLoaded && benchmarkContext !== currentBenchmarkContext))) {
                  if (generating) return;
                  showNotice(t("Kriter soruları hazırlanıyor — gerçek model çağrısı yapılıyor, tamamlanınca adım açılacak."));
                  // B6: yeniden üretim mevcut benchmark talimatını korur.
                  void generateDesign("benchmark", benchmarkInstruction);
                } else {
                  setStep(key);
                }
              }}
            >
              {t(label)}
            </button>
          );
        })}
      </nav>

      {/* B7: builtInNotice artık görünür — AI sağlayıcısı yokken yerleşik akışın kullanıldığı
          dürüstçe bildirilir; yalnız ilgili adımlarda (görev tanımı / kriterler) gösterilir. */}
      {builtInNotice && (step === "prompt" || step === "criteria") && (
        <p
          role="status"
          style={{
            margin: 0,
            padding: "10px 14px",
            border: "1px solid var(--accent-amber)",
            borderLeftWidth: 3,
            borderRadius: 8,
            backgroundColor: "var(--accent-amber-soft, rgba(249, 168, 37, 0.08))",
            color: "var(--accent-amber-ink)",
          }}
        >
          {t("AI sağlayıcısı yapılandırılmadığı için sorular görev metninizden türetildi (yerleşik kural). Soruları ve yanıtları düzenleyebilirsiniz.")}
        </p>
      )}

      {generationError && <p role="alert">{generationError}</p>}
      <GenerationProgress visible={generating} note={t("Gerçek model çağrısı yapılıyor; büyük görevlerde 1-2 dakika sürebilir. Bu adım tamamlanmadan sonraki adım açılmaz — sayfayı kapatırsan bile kayıt tutulur.")} />

      {history.length > 0 && (
        <details
          className="arena-card arena-card-pad"
          open
          style={{ backgroundColor: "var(--panel-alt, rgba(127, 127, 127, 0.05))", borderColor: "var(--border)" }}
        >
          <summary style={{ color: "var(--text-primary, #1f2328)", fontWeight: 600 }}>{t("Geçmiş taslaklar")} ({history.length}) — {t("kaldığın yerden devam et")}</summary>
          <ul style={{ display: "grid", gap: 8, margin: "12px 0 0", padding: 0, listStyle: "none" }}>
            {history.map((entry) => (
              <li key={entry.id ?? entry.ts} style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 10, padding: "8px 10px", border: "1px solid var(--accent-cyan-line)", borderRadius: 8 }}>
                <span style={{ flex: "1 1 240px", overflowWrap: "anywhere", display: "-webkit-box", WebkitBoxOrient: "vertical", WebkitLineClamp: 2, overflow: "hidden" }}>{entry.label}</span>
                <small style={{ color: THEME.cyan }}>{new Date(entry.ts).toLocaleString("tr-TR")}</small>
                <button type="button" className="arena-btn" disabled={generating || launching} onClick={() => restoreSnapshot(entry)}>{t("Yükle")}</button>
                <button
                  type="button"
                  className="arena-btn"
                  disabled={generating || launching}
                  title={t("Bu taslağı geçmişten sil (görev tamamlandıysa artık gerekmiyor).")}
                  onClick={() => {
                    // B2: yeni kayıtlarda kimlik, id'siz eski kayıtlarda etiketle silinir.
                    removeHistoryEntry(entry.id ?? entry.label);
                    // Silinen taslak o an düzenlenen görevin kendisiyse canlı taslağı da temizle.
                    if ((entry.id && entry.id === historyId) || entry.label === historyLabel(entry.snapshot.scopeQuestions)) {
                      clearPipelineSnapshot();
                    }
                    setHistory(loadHistory());
                    showNotice(t("Taslak geçmişten silindi."));
                  }}
                >
                  {t("Sil")}
                </button>
              </li>
            ))}
          </ul>
        </details>
      )}

      {step === "prompt" && (
        <>
        {/* Her görev akışının kimliği vardır: burada görünür, taslaklarda/geçmişte korunur. */}
        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          <span style={{ fontSize: 11, fontWeight: 700, color: THEME.subtle, textTransform: "uppercase", letterSpacing: "0.07em" }}>{t("Akış ID")}</span>
          <code className="arena-mono" style={{ fontSize: 11.5, color: THEME.text, backgroundColor: THEME.panelAlt, border: `1px solid ${THEME.line}`, borderRadius: 6, padding: "3px 8px" }}>{flow.id}</code>
          <button
            type="button"
            className="arena-btn"
            style={{ padding: "3px 10px", fontSize: 11 }}
            title={t("Kopyala")}
            onClick={() => {
              try {
                navigator.clipboard?.writeText(flow.id);
              } catch {
                /* pano erişilemezse yoksay */
              }
              showNotice(t("Akış ID kopyalandı."));
            }}
          >
            {t("Kopyala")}
          </button>
        </div>
        <TaskFlowEditor flow={flow} onChange={setFlow} disabled={generating} />
        {(!scopeQuestions.length || promptEditorOpen) && (
        <section className="arena-card arena-card-pad">
          <label htmlFor="task-objective">{t("Framework Arena'ya ne yaptırmak istiyorsunuz?")}</label>
          <textarea id="task-objective" className="arena-textarea" style={{ width: "100%", margin: "10px 0" }} rows={5} maxLength={8000} disabled={generating} value={objective} onChange={(event) => setObjective(stripBidi(event.target.value))} />
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginBottom: 18 }}>
            {SAMPLE_OBJECTIVES.map((sample) => (
              <button type="button" className="arena-btn" key={sample} disabled={generating} onClick={() => setObjective(sample)}>{t(sample).slice(0, 48)}…</button>
            ))}
          </div>
          {/* F-feature: görev testleri için veri yükleme kartı.
              Yüklenen belgeler koşum girdisini oluşturur; beklenen çelişki sayısı
              beyan edilirse etiketli F1, edilmezse dürüst etiketsiz mod kullanılır. */}
          <section
            aria-label={t("Görev verisi yükle")}
            style={{
              margin: "0 0 18px",
              padding: "12px 14px",
              border: `1px dashed ${THEME.line}`,
              borderRadius: 8,
              backgroundColor: THEME.panelAlt,
            }}
          >
            <div style={{ display: "flex", flexWrap: "wrap", gap: 10, alignItems: "center" }}>
              <strong style={{ fontSize: 13 }}>{t("Görev verisi yükle")}</strong>
              <span style={{ color: THEME.muted, fontSize: 12 }}>
                {t("Denetlenecek belgeleri (.txt, .md, .json, .csv — en fazla 256 KB) ekleyin; koşum girdisi bu belgelerden oluşur.")}
              </span>
            </div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginTop: 10, alignItems: "center" }}>
              <label className="arena-btn" style={{ cursor: uploadingDocs ? "wait" : "pointer" }}>
                {uploadingDocs ? t("Yükleniyor…") : t("Dosya Seç")}
                <input
                  type="file"
                  multiple
                  accept=".txt,.md,.json,.csv"
                  style={{ display: "none" }}
                  disabled={uploadingDocs || launching}
                  onChange={(event) => {
                    void handleUpload(event.target.files);
                    event.target.value = "";
                  }}
                />
              </label>
              <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 12.5, color: THEME.muted }}>
                {t("Beklenen çelişki sayısı (isteğe bağlı etiket):")}
                <input
                  type="number"
                  min={0}
                  style={{ width: 90, padding: "4px 8px", border: `1px solid ${THEME.line}`, borderRadius: 6, backgroundColor: "transparent", color: "inherit" }}
                  value={expectedConflictsInput}
                  placeholder={t("örn. 7")}
                  disabled={launching}
                  onChange={(event) => setExpectedConflictsInput(stripBidi(event.target.value))}
                />
              </label>
            </div>
            {uploads.length > 0 && (
              <ul style={{ listStyle: "none", margin: "10px 0 0", padding: 0, display: "grid", gap: 6 }}>
                {uploads.map((doc) => (
                  <li
                    key={doc.id}
                    style={{
                      display: "flex",
                      alignItems: "center",
                      gap: 10,
                      fontSize: 12.5,
                      padding: "6px 10px",
                      border: `1px solid ${THEME.line}`,
                      borderRadius: 6,
                      backgroundColor: THEME.panel,
                    }}
                  >
                    <span style={{ overflowWrap: "anywhere" }}>{doc.filename}</span>
                    <span style={{ color: THEME.muted }}>{(doc.size / 1024).toFixed(1)} KB</span>
                    <span style={{ color: THEME.muted, fontFamily: "monospace", fontSize: 11 }}>{doc.sha256.slice(0, 12)}…</span>
                    <button
                      type="button"
                      className="arena-btn"
                      style={{ marginLeft: "auto", padding: "2px 10px" }}
                      disabled={launching}
                      onClick={() => void handleRemoveUpload(doc.id)}
                    >
                      {t("Kaldır")}
                    </button>
                  </li>
                ))}
              </ul>
            )}
            {uploadError && (
              <p role="alert" style={{ margin: "8px 0 0", color: "var(--danger, #e5484d)", fontSize: 12.5 }}>
                {uploadError}
              </p>
            )}
          </section>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
            <button
              type="button"
              className="arena-btn arena-btn-primary"
              disabled={generating || objective.trim().length < 3}
              onClick={() => {
                // F-39: elle kurulan akışı sessizce ezme — onay sor ve "akışı koru" yolunu öner.
                const hasManualWork = flow.blocks.length > 0 || nodes.some((node) => node.trim());
                if (hasManualWork && !window.confirm(t("Mevcut akışınız yenisiyle değiştirilecek. Devam edilsin mi? (Elle kurduğunuz akışı korumak için 'Akışa Göre Soruları Oluştur' düğmesini kullanın.)"))) {
                  return;
                }
                void generateDesign("scope", scopeInstruction);
              }}
            >
              {t("Promptu Gönder ve Akış Oluştur")}
            </button>
            <button type="button" className="arena-btn" disabled={generating || nodes.filter((node) => node.trim()).length < 2} onClick={() => void generateDesign("scope", scopeInstruction, true)}>
              {t("Akışa Göre Soruları Oluştur")}
            </button>
            {scopeQuestions.length > 0 && (
              <button type="button" className="arena-btn" disabled={generating} onClick={() => setPromptEditorOpen(false)}>
                {t("Vazgeç")}
              </button>
            )}
          </div>
        </section>
        )}

        {scopeQuestions.length > 0 && (
        <section className="arena-card arena-card-pad">
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center", justifyContent: "space-between" }}>
            <h2 className="arena-card-title" style={{ margin: 0 }}>{t("Görevi Netleştir")}</h2>
            {!promptEditorOpen && (
              <button type="button" className="arena-btn" disabled={generating} onClick={() => setPromptEditorOpen(true)}>
                {t("✎ Görev Metnini Düzenle")}
              </button>
            )}
          </div>
          {/* Görev metni: anket gövdesinden ayrık, küçük ve soluk bir "alıntı" kutusunda */}
          <div
            style={{
              margin: "10px 0 0",
              padding: "8px 12px",
              backgroundColor: THEME.panelAlt,
              border: `1px solid ${THEME.line}`,
              borderLeft: `3px solid ${THEME.cyan}`,
              borderRadius: 8,
              fontSize: 12.5,
              lineHeight: 1.5,
              color: THEME.muted,
              display: "-webkit-box",
              WebkitBoxOrient: "vertical",
              WebkitLineClamp: 4,
              overflow: "hidden",
              overflowWrap: "anywhere",
            }}
          >
            {objective}
          </div>
          <TaskQuestionnaire
            key={JSON.stringify(scopeQuestions)}
            questions={scopeQuestions}
            answers={clarification}
            multiple
            initialIndex={scopeQuestionIndex}
            onIndexChange={setScopeQuestionIndex}
            onAnswer={(index, selected) => setClarification((previous) => Object.assign([...previous], { [index]: [...selected] }))}
            instruction={scopeInstruction}
            onInstruction={(instruction) => void generateDesign("scope", instruction, true)}
            disabled={generating || launching}
            onFinished={() => {
              if (!clarified) {
                showNotice(t("Pipeline'a geçmek için 10 netleştirme sorusunun tamamına cevap ver (boş 'Diğer' de olur)."));
                return;
              }
              if (scopeNeedsRefresh) {
                showNotice(t("Görev veya akış değişti; önce 'Akışa Göre Soruları Oluştur' ile soruları güncelle."));
                return;
              }
              setStep("pipeline");
            }}
            finishedLabel={t("Pipeline Oluşturmaya Geç →")}
          />
          <DesignAssistantPanel
            title={t("Tasarım Ajan İncelemesi")}
            description={t("Ajan görev tanımını, akışı ve netleştirme sorularını inceler: belirsiz adım, görevden kopuk jenerik soru, eksik uç durum gibi eksikleri bildirir ve geliştirilmiş bir taslak önerir. Uygulamak sana bağlıdır.")}
            runLabel={t("Tasarımı Agent ile İncele")}
            result={assist}
            running={assistBusy}
            error={assistError}
            disabled={generating || launching}
            onRun={() => void runAssist("scope")}
            onApply={() => applyAssist("scope")}
            onDismiss={() => setAssist(null)}
          />
          {assistApplied && (
            <p role="status" style={{ margin: 0, color: THEME.green, fontSize: 12.5 }}>
              {t("Ajan önerisi uygulandı — netleştirme sorularını yeniden yanıtla.")}
            </p>
          )}
          {scopeNeedsRefresh && (
            <div style={{ display: "flex", flexWrap: "wrap", gap: 10, alignItems: "center" }}>
              <p role="status" style={{ margin: 0 }}>{t("Görev veya akış değişti. Devam etmek için soruları güncelleyin.")}</p>
              {/* B6: uyarı bandı doğrudan ÇALIŞAN bir düğme taşır — akış korunur, yalnız sorular yenilenir. */}
              <button type="button" className="arena-btn" disabled={generating || launching} onClick={() => void generateDesign("scope", scopeInstruction, true)}>
                {t("Soruları Güncelle")}
              </button>
            </div>
          )}
          <div style={{ display: "flex", gap: 8, marginTop: 16 }}>
            <button type="button" className="arena-btn arena-btn-primary" disabled={generating || !clarified || scopeNeedsRefresh || nodes.filter((node) => node.trim()).length < 2} onClick={() => setStep("pipeline")}>{t("Pipeline'ı Oluştur →")}</button>
          </div>
        </section>
        )}
        </>
      )}

      {step === "pipeline" && framework && pipeline && (
        <>
          <div className="arena-framework-detail-grid">
            <nav className="arena-card arena-card-pad" aria-label={t("Framework akışları")} style={{ display: "grid", gap: 8 }}>
              {FRAMEWORKS_DATA.map(({ name }) => (
                <button key={name} type="button" aria-pressed={name === selectedFw} className={`arena-btn ${name === selectedFw ? "arena-btn-primary" : ""}`} onClick={() => setSelectedFw(name)}>{name}</button>
              ))}
            </nav>
            <section className="arena-card arena-card-pad">
              <h2 className="arena-card-title">{framework.name} {t("Akış Şeması")}</h2>
              <ol className="task-pipeline-flow">
                {pipeline.nodes.map((node) => <li key={node}>{node}</li>)}
              </ol>
              <h3 className="arena-card-title">{t("Framework Bilgileri")}</h3>
              <p>{framework.architecture} · v{framework.version}</p>
              <p>{pipeline.desc}</p>
              <details>
                <summary>{t("Görev kapsamı ve netleştirme yanıtları")}</summary>
                <p>{objective}</p>
                <dl>{scope.map(({ question, answer }) => <div key={question}><dt>{question}</dt><dd>{answer}</dd></div>)}</dl>
                {scopeInstruction && <p>{t("Ek kapsam talimatı:")} {scopeInstruction}</p>}
              </details>
              <h3 className="arena-card-title" style={{ marginTop: 16 }}>{t("Kod İskeleti")}</h3>
              <pre className="arena-mono task-code-skeleton">{`import json

def run_task(execute_pipeline):
    config = json.loads(
${JSON.stringify(runConfig, null, 2).split("\n").slice(0, 14).map((line) => `        ${JSON.stringify(line + "\n")}`).join("\n")}
        ...
    )
    return execute_pipeline(config)`}</pre>
              <button type="button" className="arena-btn" style={{ marginTop: 8 }} onClick={() => setCodeModalOpen(true)}>{t("⤢ İskeletin Tamamını Genişlet")}</button>
              <h3 className="arena-card-title">{t("Çalıştırmada Ölçülecek Değerler")}</h3>
              <p style={{ color: THEME.muted }}>{t("Çalışma süresi, token kullanımı ve benchmark sonucu çalıştırma sonrasında belirlenir.")}</p>
            </section>
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
            <button
              type="button"
              className="arena-btn arena-btn-primary"
              disabled={generating}
              onClick={() => {
                if (generating || launching) return;
                if (benchmarkQuestions.length && (demoLoaded || benchmarkContext === currentBenchmarkContext)) {
                  setStep("criteria");
                } else {
                  showNotice(t("Kriter soruları hazırlanıyor — gerçek model çağrısı yapılıyor, bu adım tamamlanınca açılacak."));
                  // B6: yeniden üretim mevcut benchmark talimatını korur.
                  void generateDesign("benchmark", benchmarkInstruction);
                }
              }}
            >{t("Başarı Kriteri Tasarımı →")}</button>
          </div>
          {codeModalOpen && (
          <Modal wide title={t("Kod İskeleti — Tam Görünüm")} onClose={() => setCodeModalOpen(false)}>
            <pre className="arena-mono" style={{ overflow: "auto", fontSize: 12, lineHeight: 1.5 }}>{`import json

def run_task(execute_pipeline):
    config = json.loads(
${JSON.stringify(runConfig, null, 2).split("\n").map((line) => `        ${JSON.stringify(line + "\n")}`).join("\n")}
    )
    return execute_pipeline(config)`}</pre>
          </Modal>
          )}
        </>
      )}

      {step === "criteria" && (
        <section className="arena-card arena-card-pad">
          <h2 className="arena-card-title">{t("Görev Benchmarkı Tasarımı")}</h2>
          <p>{objective}</p>
          <TaskQuestionnaire
            key={JSON.stringify(benchmarkQuestions)}
            questions={benchmarkQuestions}
            answers={benchmark}
            multiple={(index) => ![2, 4, 5, 7].includes(index)}
            initialIndex={benchmarkQuestionIndex}
            onIndexChange={setBenchmarkQuestionIndex}
            onAnswer={(index, selected) => setBenchmark((previous) => Object.assign([...previous], { [index]: [...selected] }))}
            instruction={benchmarkInstruction}
            onInstruction={(instruction) => void generateDesign("benchmark", instruction)}
            disabled={generating || launching}
            onFinished={() => {
              if (!benchmarkReady) {
                // B4: sayısal alan çözümlenemediyse gerekçe öncelikli bildirilir.
                showNotice(numericReasons.length ? numericReasons.join(" ") : t("Önce 10 kriter sorusunun tamamını yanıtla (boş 'Diğer' de olur)."));
                return;
              }
              // D7: onay = kabul kriterleri onayı — imza yoksa arena başlamaz.
              if (!criteriaConfirmed) {
                showNotice(t("Önce kabul kriterlerini onayla: özet kartındaki onay kutusunu işaretle."));
                launchRowRef.current?.scrollIntoView({ behavior: "smooth", block: "center" });
                return;
              }
              void launchArena();
            }}
            finishedLabel={t("Onayla ve Arenayı Başlat →")}
          />
          <SuccessTestFlow criteria={successCriteria} benchmark={benchmarkPlan} />
          {benchmarkReady && (
            <section
              className="arena-card arena-card-pad"
              aria-label={t("Onaylanacak kabul kriterleri")}
              style={{ borderColor: criteriaConfirmed ? THEME.green : THEME.amber, margin: "16px 0 0" }}
            >
              <h3 className="arena-card-title" style={{ marginTop: 0 }}>{t("Onaylanacak Kabul Kriterleri")}</h3>
              <dl style={{ display: "grid", gridTemplateColumns: "auto 1fr", gap: "6px 14px", margin: 0, fontSize: 12.5 }}>
                <dt style={{ color: THEME.muted }}>{t("Ana ölçüt")}</dt>
                <dd style={{ margin: 0 }}>{successCriteria.metric || "—"}</dd>
                <dt style={{ color: THEME.muted }}>{t("Hesaplama")}</dt>
                <dd style={{ margin: 0, overflowWrap: "anywhere" }}>{acceptanceRule.calculation || "—"}</dd>
                <dt style={{ color: THEME.muted }}>{t("Kabul eşiği")}</dt>
                <dd style={{ margin: 0 }}>{acceptanceRule.metric || "F1"} ≥ %{acceptanceRule.minimumPercent}</dd>
                <dt style={{ color: THEME.muted }}>{t("Zor geçiş koşulu")}</dt>
                <dd style={{ margin: 0, overflowWrap: "anywhere" }}>{acceptanceRule.mandatoryFailure || "—"}</dd>
                <dt style={{ color: THEME.muted }}>{t("Test planı")}</dt>
                <dd style={{ margin: 0 }}>{acceptanceRule.sampleCount} {t("örnek × örnek başına")} {acceptanceRule.repetitions} {t("tekrar")}</dd>
                <dt style={{ color: THEME.muted }}>{t("Girdi kaynağı")}</dt>
                <dd style={{ margin: 0, overflowWrap: "anywhere" }}>{benchmarkPlan.source || "—"}</dd>
                <dt style={{ color: THEME.muted }}>{t("Senaryo kapsamı")}</dt>
                <dd style={{ margin: 0, overflowWrap: "anywhere" }}>{benchmarkPlan.scenarios || "—"}</dd>
                <dt style={{ color: THEME.muted }}>{t("Beklenen sonuç")}</dt>
                <dd style={{ margin: 0, overflowWrap: "anywhere" }}>{benchmarkPlan.reference || "—"}</dd>
                <dt style={{ color: THEME.muted }}>{t("Ek ölçümler")}</dt>
                <dd style={{ margin: 0, overflowWrap: "anywhere" }}>{benchmarkPlan.measurements || "—"}</dd>
                <dt style={{ color: THEME.muted }}>{t("Raporlama")}</dt>
                <dd style={{ margin: 0, overflowWrap: "anywhere" }}>{benchmarkPlan.reporting || "—"}</dd>
              </dl>
              <p style={{ color: THEME.muted, fontSize: 12, margin: "10px 0 0" }}>
                {t("Onay bu kriterleri şartnameye sabitler: onaydan sonra kriterler değişirse deney açılmaz ve kriterler yeniden onaylanmak zorundadır.")}
              </p>
              <label style={{ display: "flex", gap: 8, alignItems: "flex-start", marginTop: 12, fontSize: 13, cursor: launching ? "wait" : "pointer" }}>
                <input
                  type="checkbox"
                  style={{ marginTop: 3 }}
                  checked={criteriaConfirmed}
                  disabled={launching}
                  onChange={(event) => setCriteriaConfirmed(event.target.checked)}
                />
                <span>
                  <strong>{t("Kabul kriterlerini onaylıyorum.")}</strong>{" "}
                  <span style={{ color: THEME.muted, fontSize: 12 }}>
                    {t("Yukarıdaki kriterleri okudum; görev tasarımıyla uyumlu ve ölçülebilir olduklarını kabul ediyorum.")}
                  </span>
                </span>
              </label>
            </section>
          )}
          <DesignAssistantPanel
            title={t("Kriter Tasarımı Ajan İncelemesi")}
            description={t("Ajan kabul kriteri sorularını ve eşiğini görevine göre denetler: ölçülemez eşik, eksik zorunlu geçiş koşulu, görevden kopuk soru gibi eksikleri bildirir ve geliştirilmiş kriter seti önerir.")}
            runLabel={t("Kriterleri Agent ile İncele")}
            result={assist}
            running={assistBusy}
            error={assistError}
            disabled={generating || launching}
            onRun={() => void runAssist("benchmark")}
            onApply={() => applyAssist("benchmark")}
            onDismiss={() => setAssist(null)}
          />
          {assistApplied && (
            <p role="status" style={{ margin: 0, color: THEME.green, fontSize: 12.5 }}>
              {t("Ajan önerisi uygulandı — kriter sorularını yeniden yanıtlayıp onaylayın.")}
            </p>
          )}
          <fieldset style={{ border: "none", padding: 0, margin: "16px 0 0" }}>
            <legend className="arena-card-title">{t("Çalıştırılacak framework'ler")} ({runNames.length}/{FRAMEWORKS_DATA.length})</legend>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
              {FRAMEWORKS_DATA.map(({ name }) => {
                const on = runNames.includes(name);
                return (
                  <button
                    key={name}
                    type="button"
                    aria-pressed={on}
                    disabled={launching}
                    className={`arena-btn ${on ? "arena-btn-primary" : ""}`}
                    onClick={() => setRunNames((prev) => (on ? prev.filter((n) => n !== name) : [...prev, name]))}
                  >
                    {name}
                  </button>
                );
              })}
            </div>
          </fieldset>
          {benchmarkReady && !criteriaConfirmed && (
            <p role="status" style={{ margin: 0, color: "var(--accent-amber-ink)", fontSize: 12.5 }}>
              {t("Başlatmadan önce yukarıdaki kabul kriterlerini onay kutusuyla imzala.")}
            </p>
          )}
          <div ref={launchRowRef} style={{ display: "flex", gap: 8, marginTop: 16, flexWrap: "wrap", alignItems: "center" }}>
            <button type="button" className="arena-btn" disabled={generating} onClick={() => setStep("pipeline")}>{t("← Akışa Dön")}</button>
            <button
              type="button"
              className="arena-btn arena-btn-success"
              disabled={generating || launching}
              onClick={() => void launchArena()}
            >
              {launching ? t("Başlatılıyor…") : t("Kriterleri Onayla ve Arenayı Başlat")}
            </button>
            {!benchmarkAnswered && !launching && <span role="status" style={{ color: "var(--accent-amber-ink)" }}>{t("Önce 10 kriter sorusunun tamamını yanıtla (boş 'Diğer' de olur).")}</span>}
            {/* B4: hepsi yanıtlanmış ama sayısal alan çözümlenememişse amber gerekçe buton yanında görünür. */}
            {!launching && numericReasons.length > 0 && <span role="status" style={{ color: "var(--accent-amber-ink)" }}>{numericReasons.join(" ")}</span>}
            {!runIds.length && !launching && <span role="status" style={{ color: "var(--accent-amber-ink)" }}>{t("Başlatmak için en az bir framework seçin.")}</span>}
            {launching && <span role="status" style={{ color: THEME.cyan }}>{launchStage || t("Deney hazırlanıyor…")}</span>}
          </div>
          {launchError && (
            <>
              <p role="alert" style={{ color: THEME.red, margin: "0 0 4px" }}>{launchError}</p>
              {/* B5: aşama önekli hatanın yardımcı metni — resume davranışını açıklar. */}
              <p style={{ color: THEME.muted, margin: 0, fontSize: 12 }}>
                {t("Hatanın başındaki aşama, başlatmanın hangi adımında takıldığını gösterir; yeniden denediğinizde tamamlanan adımlar tekrar istenmez.")}
              </p>
            </>
          )}
        </section>
      )}
    </div>
  );
}
