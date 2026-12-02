// Typed client for the Arena control-plane API (proxied through /v1).

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

function messageFrom(body: unknown, fallback: string): string {
  if (body && typeof body === "object") {
    const { message, detail } = body as { message?: unknown; detail?: unknown };
    if (typeof message === "string" && message) return message;
    if (typeof detail === "string" && detail) return detail;
    if (Array.isArray(detail) && detail.length) {
      return detail.map((d) => (d && typeof d === "object" && "msg" in d ? String((d as { msg: unknown }).msg) : String(d))).join("; ");
    }
  }
  return fallback;
}

/** İstek başına opsiyonlar (E1): istemci tarafı zaman aşımı. */
export interface ApiOptions {
  /** İsteğin en fazla bekleyeceği süre (ms) — AbortSignal.timeout ile uygulanır. */
  timeoutMs?: number;
}

type ApiInit = RequestInit & ApiOptions & { json?: unknown };

// E1(d): bağlantı hatasındaki port ipucu sabit kopya değildir; VITE_API_PORT ile
// yapılandırılabilir (geliştirme proxy'si ARENA_API_URL kullanır; tanımsızsa 8080 kalır).
const ENV = (import.meta as unknown as { env?: Record<string, string | undefined> }).env;
const API_PORT_HINT = ENV?.VITE_API_PORT || "8080";

export async function api<T>(path: string, init?: ApiInit): Promise<T> {
  const { json, timeoutMs, ...rest } = init ?? {};
  let response: Response;
  try {
    response = await fetch(path, {
      ...rest,
      // E1(a): sarkan isteklerin UI'yı süresiz bekletmemesi için isteğe bağlı zaman aşımı.
      signal: timeoutMs ? AbortSignal.timeout(timeoutMs) : rest.signal,
      headers: { ...(json !== undefined ? { "Content-Type": "application/json" } : {}), ...rest.headers },
      body: json !== undefined ? JSON.stringify(json) : rest.body,
    });
  } catch (e) {
    // Zaman aşımı, bağlantı kurulamamasından ayrıştırılır (arayan aşama öneki ekleyebilir).
    if (e instanceof DOMException && e.name === "TimeoutError") {
      throw new ApiError("Arena API isteği zaman aşımına uğradı.", 0);
    }
    throw new ApiError(`Arena API’sine bağlanılamadı. Sunucunun (${API_PORT_HINT}) çalıştığından emin olun.`, 0);
  }
  const text = await response.text();
  let body: unknown = null;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = null;
    }
  }
  if (!response.ok) throw new ApiError(messageFrom(body, `İstek başarısız (${response.status}).`), response.status);
  // E1(d): 2xx + boş gövde sessizce null'a düşmesin — açık ApiError ver.
  if (!text) throw new ApiError("Sunucu boş yanıt döndü.", response.status);
  return body as T;
}

export const post = <T>(path: string, json?: unknown, opts?: ApiOptions) =>
  api<T>(path, { method: "POST", json: json ?? {}, ...opts });

// F-34: U+202A–U+202E ve U+2066–U+2069 (bidi yön denetim karakterleri) metnin ekrandaki
// yönünü fiilen ters çevirebilir (spoofing vektörü); kullanıcı metninden temizlenir.
const BIDI_CONTROL = /[\u202A-\u202E\u2066-\u2069]/g;
export const stripBidi = (value: string) => value.replace(BIDI_CONTROL, "");

// ---- Domain types (mirror apps/api) ----

export type ExperimentStatus =
  | "created"
  | "built"
  | "running"
  | "paused"
  | "cancelling" // F-37: cancel requested, terminal transition still pending
  | "completed"
  | "cancelled"
  | "failed";
export type CandidateStatus = "ready" | "queued" | "running" | "completed" | "failed" | "cancelled";

export interface Metrics {
  quality: number;
  speed: number;
  token: number;
  reliability: number;
}

export interface Evaluation {
  schema_pass: boolean;
  conflict_f1: number;
  precision: number;
  recall: number;
  predicted_conflicts: number | null;
  labeled_conflicts: number;
  eligible: boolean;
  /** Zor kabul kuralı (mandatoryFailure) herhangi bir tekrarda çıktıyla eşleşti (backend additive). */
  mandatory_failure_hit?: boolean;
  threshold: number;
}

export interface TelemetryLink {
  from: string;
  to: string;
  messages: number;
  tokens: number;
  handoffs: number;
  /** Exact provider/ledger-reported token portion (ADR-0006). */
  exact_tokens?: number;
  /** Payload-volume portion counted with the BPE tokenizer (derived, not LLM consumption). */
  derived_tokens?: number;
}

/** D8: alan-uzmanı ajanın üretim sonrası inceleme kararı (build aşaması). */
export interface ExpertReview {
  verdict?: "approved" | "needs_revision";
  summary?: string;
  findings?: { severity: string; area: string; note: string }[];
  coverage?: { requirement: string; covered: boolean; note?: string }[];
  repair_rounds?: number;
  mode?: string;
  reason?: string;
}

export interface Candidate {
  id: string;
  experiment_id: string;
  framework_id: string;
  status: CandidateStatus;
  /** Aday kodun kaynağı: ajanla üretilen ya da referans iskelet. */
  code_source?: "agent-refined" | "reference-skeleton";
  /** Üretim ajanı devreye giremediyse dürüst gerekçe. */
  refine_note?: string;
  /** Alan-uzmanı inceleme kararı (verdict + bulgular + gereksinim karşılama). */
  expert_review?: ExpertReview | null;
  /** B: yürütme modu — "sdk" (gerçek framework orkestrasyonu) veya "reference". */
  execution_mode?: "sdk" | "reference" | string;
  /** B: SDK koşumu ayrıntısı (gerçek SDK sürümleri, import süresi). */
  sdk?: {
    sdk_versions?: Record<string, string>;
    sdk_import_ms?: number;
    child_model_id?: string;
    note?: string;
  };
  metrics: Metrics | null;
  evaluation: Evaluation | null;
  usage: {
    total_tokens: number;
    prompt_tokens?: number;
    completion_tokens?: number;
    reasoning_tokens?: number;
    cached_prompt_tokens?: number;
    requests?: number;
    source: string;
    /** True when every value is exact (provider-reported or BPE-derived); false for estimated or mock counters. */
    exact?: boolean;
    note: string;
  } | null;
  duration_ms?: number;
  measured?: {
    repetitions: number;
    successes: number;
    successful_median_duration_ms?: number | null;
    runs?: {
      repetition: number;
      execution_ok: boolean;
      acceptance_passed: boolean;
      duration_ms: number;
      tokens: number | null;
      usage_source: string;
    }[];
  } | null;
  progress: { repetitions_done: number; repetitions_total: number };
  telemetry: { agents: string[]; links: TelemetryLink[] };
  event_count: number;
  error: string | null;
}

export interface Fixture {
  benchmark_id: string;
  integrity_verified: boolean;
  labeled_conflicts: number;
}

/** Backend'in summary/detail yanıtlarında gönderdiği aday sayıları (E1c/E4). */
export interface ExperimentCounts {
  /** Başarıyla tamamlanan aday sayısı (başarısızlar SAYILMAZ). */
  completed_count: number;
  failed_count: number;
  cancelled_count: number;
  /** completed + failed + cancelled: biten tüm adaylar. */
  finished_count: number;
  total_count: number;
}

export interface ExperimentSummary extends ExperimentCounts {
  id: string;
  spec_id: string;
  status: ExperimentStatus;
  objective: string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  frameworks: string[];
  model_snapshot: string;
}

export interface Experiment {
  id: string;
  spec_id: string;
  status: ExperimentStatus;
  objective: string;
  model_snapshot: string;
  repetitions: number;
  threshold: number;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  error: string | null;
  fixture?: Fixture;
  event_count: number;
  candidate_details: Candidate[];
  /** Backend detail() yanıtı summary bloğunu da gömer (E4: sayaç buradan okunur). */
  summary?: ExperimentCounts;
}

export interface ArenaEvent {
  seq: number;
  ts: string;
  framework_id: string | null;
  type: string;
  payload: Record<string, unknown>;
}

export interface RankedCandidate {
  candidate_id: string;
  framework_id: string;
  total_score: number;
  breakdown: Metrics;
}

export interface Ranking {
  status: "RECOMMENDED" | "NO_ELIGIBLE_CANDIDATES";
  message?: string;
  winner: string | null;
  ranked: RankedCandidate[];
  /** Hard gate (şema/F1) geçemeyen adayların framework id'leri. */
  ineligible: string[];
  /** Ölçüldü ama asgari kalite barajının altında kalanlar. */
  below_quality: string[];
  /** F-32: koşusu tamamlanmadığı için ölçüm üretilmeyenler (cancelled/failed). */
  unmeasured: string[];
  min_quality: number;
}

export interface ExportRecord {
  id: string;
  candidate_id: string;
  experiment_id: string;
  framework_id: string;
  format: "zip" | "docker" | "poetry";
  filename: string;
  files: string[];
  size_bytes: number;
  sha256: string;
  secrets_found: number;
  created_at: string;
}

export interface RuntimeInfo {
  framework_id: string;
  manifest: string;
  source: string;
  dockerfile: string;
  version: string | null;
  manifest_errors: string[];
}

export interface Verification {
  framework_id: string;
  verification_status: "verified" | "failed";
  manifest_valid: boolean;
  manifest_errors: string[];
  smoke_test: { passed: boolean; error: string | null; events: number; duration_ms: number };
}

export interface SystemStatus {
  api: string;
  frameworks: number;
  fixture: Fixture;
  design_model_configured: boolean;
  experiments: number;
  /** Backend'in doğruladığı ve kilitlediği gerçek model kimliği (F-06). */
  model_id?: string;
}

// ---- Framework naming (UI display name <-> backend id) ----

export const FRAMEWORK_IDS: Record<string, string> = {
  "LangGraph": "langgraph",
  "Google ADK": "google-adk",
  "OpenAI Agents": "openai-agents",
  "CrewAI": "crewai",
  "Pydantic AI": "pydantic-ai",
  "Agno": "agno",
  "LlamaAgents": "llama-agents",
  "Smolagents": "smolagents",
  "Mastra": "mastra",
  "Microsoft AF": "microsoft-af",
};

const NAMES_BY_ID = Object.fromEntries(Object.entries(FRAMEWORK_IDS).map(([name, id]) => [id, name]));
export const frameworkName = (id: string) => NAMES_BY_ID[id] ?? id;

// ---- Last experiment memory ----

const LAST_KEY = "arena.lastExperimentId";
export const rememberExperiment = (id: string) => {
  try {
    localStorage.setItem(LAST_KEY, id);
  } catch {
    /* storage unavailable */
  }
};
export const lastExperimentId = (): string | null => {
  try {
    return localStorage.getItem(LAST_KEY);
  } catch {
    return null;
  }
};

export const isActive = (status: ExperimentStatus | undefined) =>
  status === "running" || status === "paused" || status === "cancelling";

export const STATUS_LABEL: Record<ExperimentStatus, string> = {
  created: "Oluşturuldu",
  built: "Hazır",
  running: "Çalışıyor",
  paused: "Duraklatıldı",
  cancelling: "İptal ediliyor", // F-37
  completed: "Tamamlandı",
  cancelled: "İptal edildi",
  failed: "Başarısız",
};

// ---- Uploads (F-feature: görev testleri için veri yükleme) ----

export interface UploadInfo {
  id: string;
  filename: string;
  size: number;
  sha256: string;
  created_at: string;
}

/** Ham gövde yüklemesi: gövde dosya baytları, dosya adı percent-encoded X-Filename
 *  başlığında (HTTP başlıkları ASCII'dir; Türkçe dosya adları bozulmasın diye). */
export async function uploadFile(file: File, opts?: ApiOptions): Promise<UploadInfo> {
  return api<UploadInfo>("/v1/uploads", {
    method: "POST",
    body: file,
    headers: { "X-Filename": encodeURIComponent(file.name) },
    timeoutMs: opts?.timeoutMs ?? 30000,
  });
}

export const listUploads = (opts?: ApiOptions) => api<UploadInfo[]>("/v1/uploads", opts);

export const deleteUpload = (id: string, opts?: ApiOptions) =>
  api<{ id: string; deleted: boolean }>(`/v1/uploads/${id}`, { method: "DELETE", ...opts });
