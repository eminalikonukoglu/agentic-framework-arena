/** Pipeline sihirbazı kalıcılığı: sayfa yenilemelerine, sekme kapanışlarına ve tarayıcı
 *  yeniden başlatmalarına dayanıklı. REV-3 B1: tüm okuma yolları normalizeSnapshot'tan
 *  geçer — bozuk/eksik alanlı kayıtlar sayfayı çökertmez, güvenli varsayılanlara indirgenir. */

import { BLOCK_TYPES, EDGE_LABELS, type FlowBlock, type FlowEdge, type TaskFlow } from "../components/taskFlow";
import type { TaskQuestion } from "../components/TaskQuestionnaire";

const STORAGE_KEY = "arena.pipeline.v1";
const HISTORY_KEY = "arena.pipeline.history.v1";
const HISTORY_LIMIT = 10;

/** Adım beyaz listesi — sayfadaki TASK_STEPS anahtarlarıyla senkron tutulmalıdır.
 *  (Sayfa tipini buradan türetir; döngüsel içe aktarmayı önlemek için burada yaşar.) */
export const PIPELINE_STEP_KEYS = ["prompt", "pipeline", "criteria"] as const;

export interface PipelineSnapshot {
  step: string;
  objective: string;
  flow: TaskFlow;
  scopeQuestions: TaskQuestion[];
  clarification: string[][];
  benchmarkQuestions: TaskQuestion[];
  benchmark: string[][];
  scopeInstruction: string;
  benchmarkInstruction: string;
  selectedFw: string;
  demoLoaded: boolean;
  scopeContext: string;
  benchmarkContext: string;
  builtInNotice: boolean;
  /** Anketin "hangi sorudasın" bilgisi — sayfa yenilenince kaldığı sorudan devam etsin.
   *  Eski kayıtlarda yoktur; okuma tarafı 0 ile normalize eder. */
  scopeQuestionIndex: number;
  benchmarkQuestionIndex: number;
  /** B2: bu taslağın geçmiş girdisi kimliği — pushHistory aynı kimliği GÜNCELLER,
   *  kopya satır üretmez; tamamlanma silmesi kırılgan etiket eşleşmesine değil bu
   *  kimliğe dayanır. Eski kayıtlarda yoktur. */
  historyId?: string;
  /** B2: seçili framework listesi — yenileme sonrası seçim korunur. Eski kayıtlarda yoktur. */
  runNames?: string[];
}

export interface HistoryEntry {
  ts: number;
  label: string;
  /** B2: yeni kayıtlarda taşıdığı kimlik; id'siz eski kayıtlar etiketle bulunur. */
  id?: string;
  snapshot: PipelineSnapshot;
}

function readJson<T>(key: string): T | null {
  try {
    const raw = window.localStorage.getItem(key);
    if (!raw) return null;
    return JSON.parse(raw) as T;
  } catch {
    return null; // corrupted or unavailable storage: start fresh, never crash the page
  }
}

function writeJson(key: string, value: unknown): void {
  try {
    window.localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // B8: kota taşması / özel mod — geçmiş yazımında en eski girdiyi (dizi sonu,
    // çünkü en yeni başa eklenir) düşürüp TEK kez yeniden dener; yine başarısızsa
    // konsola uyarı yazar ve vazgeçer. Kalıcılık best-effort'tur; arayüz bellekte
    // çalışmayı sürdürür.
    if (key === HISTORY_KEY && Array.isArray(value) && value.length > 0) {
      try {
        window.localStorage.setItem(key, JSON.stringify(value.slice(0, -1)));
      } catch (retryError) {
        console.warn("Pipeline geçmişi depoya yazılamadı:", retryError);
      }
    }
  }
}

function asString(value: unknown): string {
  return typeof value === "string" ? value : "";
}

/** Negatif/ondalıklı/NaN olan soru indekslerini 0'a indirger (B1: indeksler). */
export function normalizeQuestionIndex(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) && value >= 0 ? Math.floor(value) : 0;
}

/** Akışı blok/kenar düzeyinde doğrular; eksik alanları güvenli varsayılanlarla doldurur.
 *  Her koşulda KİMLİKLİ bir akış döner (sayfadaki emptyFlow sözleşmesiyle aynı). */
function normalizeFlow(raw: unknown): TaskFlow {
  const source = (raw ?? {}) as Record<string, unknown>;
  const blocks: FlowBlock[] = [];
  if (Array.isArray(source.blocks)) {
    for (const item of source.blocks) {
      if (!item || typeof item !== "object") continue;
      const block = item as Record<string, unknown>;
      const type = asString(block.type);
      blocks.push({
        id: asString(block.id) || crypto.randomUUID(),
        // Bilinmeyen blok tipi "custom"a indirgenir (editör bilinmeyen tipi çizemez).
        type: (type in BLOCK_TYPES ? type : "custom") as FlowBlock["type"],
        label: asString(block.label),
        settings: asString(block.settings),
        x: typeof block.x === "number" && Number.isFinite(block.x) ? block.x : 0,
        y: typeof block.y === "number" && Number.isFinite(block.y) ? block.y : 0,
      });
    }
  }
  // B1: flow.edges fallback [] — bozuk/eksik kenar listesi boşa iner; ucu olmayan
  // ya da bilinmeyen tipli kenarlar atılır (kalanlar "normal" kabul edilir).
  const edges: FlowEdge[] = [];
  if (Array.isArray(source.edges)) {
    for (const item of source.edges) {
      if (!item || typeof item !== "object") continue;
      const edge = item as Record<string, unknown>;
      const from = asString(edge.from);
      const to = asString(edge.to);
      if (!from || !to) continue;
      const kind = asString(edge.kind);
      edges.push({
        from,
        to,
        kind: (kind in EDGE_LABELS ? kind : "normal") as FlowEdge["kind"],
      });
    }
  }
  return { id: asString(source.id) || crypto.randomUUID(), blocks, edges };
}

/** Soru/cevap çiftlerini SATIR HİZALAMASI korunarak normalize eder: bozuk bir soru
 *  satırı, cevabı ile birlikte atılır (indeks kayması yanıtları yanlış soruya
 *  yapıştırmasın diye); null/boş cevap satırları boş diziye iner. */
function normalizeQuestionAnswers(
  questionsRaw: unknown,
  answersRaw: unknown,
): { questions: TaskQuestion[]; answers: string[][] } {
  const questionsIn = Array.isArray(questionsRaw) ? questionsRaw : [];
  const answersIn = Array.isArray(answersRaw) ? answersRaw : [];
  const questions: TaskQuestion[] = [];
  const answers: string[][] = [];
  for (let index = 0; index < questionsIn.length; index++) {
    const row = questionsIn[index];
    if (!Array.isArray(row) || row.length === 0 || !row.every((part) => typeof part === "string")) continue;
    questions.push(row as unknown as TaskQuestion);
    const answerRow = answersIn[index];
    answers.push(Array.isArray(answerRow) ? answerRow.filter((value) => typeof value === "string") : []);
  }
  return { questions, answers };
}

/** B1: ham depo verisini PipelineSnapshot'a indirger; kayıt hiç kullanılamaz durumdaysa
 *  null döner. Arayan taraf null'da taze başlar — asla kısmi/bozuk nesne ile render yapılmaz. */
export function normalizeSnapshot(raw: unknown): PipelineSnapshot | null {
  if (!raw || typeof raw !== "object") return null;
  const source = raw as Record<string, unknown>;
  const flowRaw = (source.flow ?? null) as Record<string, unknown> | null;
  if (!flowRaw || !Array.isArray(flowRaw.blocks)) return null; // akışsız kayıt akış editöründe anlam ifade etmez
  const scope = normalizeQuestionAnswers(source.scopeQuestions, source.clarification);
  const benchmark = normalizeQuestionAnswers(source.benchmarkQuestions, source.benchmark);
  return {
    step: (PIPELINE_STEP_KEYS as readonly string[]).includes(asString(source.step))
      ? (asString(source.step) as PipelineSnapshot["step"])
      : "prompt",
    objective: asString(source.objective),
    flow: normalizeFlow(flowRaw),
    scopeQuestions: scope.questions,
    clarification: scope.answers,
    benchmarkQuestions: benchmark.questions,
    benchmark: benchmark.answers,
    scopeInstruction: asString(source.scopeInstruction),
    benchmarkInstruction: asString(source.benchmarkInstruction),
    selectedFw: asString(source.selectedFw),
    demoLoaded: Boolean(source.demoLoaded),
    scopeContext: asString(source.scopeContext),
    benchmarkContext: asString(source.benchmarkContext),
    builtInNotice: Boolean(source.builtInNotice),
    scopeQuestionIndex: normalizeQuestionIndex(source.scopeQuestionIndex),
    benchmarkQuestionIndex: normalizeQuestionIndex(source.benchmarkQuestionIndex),
    historyId: asString(source.historyId) || undefined,
    runNames: Array.isArray(source.runNames)
      ? (source.runNames as unknown[]).filter((name): name is string => typeof name === "string" && name.length > 0)
      : undefined,
  };
}

export function loadPipelineSnapshot(): PipelineSnapshot | null {
  return normalizeSnapshot(readJson<unknown>(STORAGE_KEY));
}

export function savePipelineSnapshot(snapshot: PipelineSnapshot): void {
  writeJson(STORAGE_KEY, snapshot);
}

export function clearPipelineSnapshot(): void {
  try {
    window.localStorage.removeItem(STORAGE_KEY);
  } catch {
    /* ignore */
  }
}

export function loadHistory(): HistoryEntry[] {
  const entries = readJson<unknown>(HISTORY_KEY);
  if (!Array.isArray(entries)) return [];
  const healed: HistoryEntry[] = [];
  for (const entry of entries) {
    if (!entry || typeof entry !== "object") continue;
    const record = entry as Record<string, unknown>;
    if (typeof record.ts !== "number") continue;
    // B1: geçmiş girdilerinin anlık görüntüleri de aynı normalize yolundan geçer;
    // kurtarılamayan girdi sessizce düşülür (liste asla bozuk kayıt içermez).
    const snapshot = normalizeSnapshot(record.snapshot);
    if (!snapshot) continue;
    healed.push({
      ts: record.ts,
      label: asString(record.label),
      id: asString(record.id) || undefined,
      snapshot,
    });
  }
  return healed;
}

/** Geçmişe anlık görüntü kaydeder (B2): snapshot'ta historyId varsa O girdi
 *  GÜNCELLENİR (kopya satır oluşmaz); id yoksa önce etiketle eski kayıt aranır
 *  (eski-format uyumluluğu — ilk push kaydı kimliklendirir), o da yoksa yeni
 *  kimlik üretilir. Kullanılan kimliği döndürür (sayfa bunu state'e yazar). */
export function pushHistory(snapshot: PipelineSnapshot, label: string): string {
  const entries = loadHistory();
  const id = snapshot.historyId
    ?? entries.find((entry) => entry.label === label)?.id
    ?? crypto.randomUUID();
  const previous = entries.find((entry) => entry.id === id);
  const rest = entries.filter((entry) => entry !== previous);
  rest.unshift({ ts: Date.now(), label, id, snapshot: { ...snapshot, historyId: id } });
  writeJson(HISTORY_KEY, rest.slice(0, HISTORY_LIMIT));
  return id;
}

/** Verilen kimlikteki (yoksa etiketteki) taslağı geçmişten siler — görev tamamlandığında
 *  çağrılır ki "Geçmiş taslaklar" kutusu bitmiş işi "kaldığın yerden devam" olarak
 *  göstermesin. B2: yeni kayıtlar kimlikle, id'siz eski kayıtlar etiketle eşleşir. */
export function removeHistoryEntry(idOrLabel: string): void {
  writeJson(HISTORY_KEY, loadHistory().filter((entry) => entry.id !== idOrLabel && entry.label !== idOrLabel));
}
