// Agentic Arena — mastra (TypeScript/Node.js) SDK köprüsü.
//
// Protokol (benchmarks/pilot/sdk_bridge.py ile birebir aynı semantik):
// - Girdi: stdin'den TEK JSON görev: {"run_id", "candidate_id", "experiment_id",
//   "repetition", "input_ref", "documents": [{"id","text"}...], "gateway_base_url"}.
// - Çıktı: stdout'a JSONL — önce ArenaEvent satırları (worker-sdk standart akışı),
//   EN SONDA tek ``sdk_run_summary`` satırı.
// - Olay alan sırası pydantic ArenaEvent.model_dump_json ile birebir:
//   event_id, experiment_id, phase, seq, timestamp, type, payload, run_id, candidate_id.
// - Özet anahtarları Python köprüsüyle aynı: type, output, error, sdk_versions,
//   sdk_import_ms, model_id, usage_records, usage_totals.
//
// Orkestrasyon dürüstlüğü: adımlar mastra'nın KENDİ workflow primitifleriyle
// (createWorkflow/createStep → .then zinciri → commit → createRun → start)
// yürütülür; sahte döngü yoktur. Model çağrıları gerçek mastra Agent hattından
// (Agent.generate → AI SDK model adaptörü → LanguageModelV2 mock) geçer; mock
// model ağ YOK kipinde deterministik davranır ve usage'ı KENDİ hesabıyla raporlar
// (usage_source: "mock" — Python MockProvider ile aynı dürüst etiket).
//
// Dürüstlük kuralları (mastra_contract.md):
// - .env okunmaz/yazdırılmaz: dotenv YÜKLENMEZ (kanıt: probe — @mastra/core import
//   anında .env auto-load ETMİYOR; canary değişkeni sızmadı). Yine de savunma
//   katmanı olarak telemetri kapatılır (ağ tarafı garanti altına alınır).
// - Ağ çağrısı YOK: model mock, usage_source "mock".
// - Ne yazıksa kurulu/koşan o beyan edilir: sdk_versions.mastra node_modules'taki
//   GERÇEK @mastra/core sürümünden okunur.

// Telemetri/ağ kapanışı import'lardan ÖNCE ayarlanır (mastra bu bayrağı tanır;
// izole imajda OTLP/postbag benzeri dış akış hiç denenmesin — çevrimdışı dürüstlük).
process.env.MASTRA_TELEMETRY_DISABLED = "true";

import { existsSync, readFileSync } from "node:fs";
import { randomBytes } from "node:crypto";
import { fileURLToPath } from "node:url";
import path from "node:path";

// ---------------------------------------------------------------- sabitler

// Python köprüsündeki _SYSTEM'in birebir aynısı (sdk_bridge.py).
const SYSTEM_IDENTIFY =
  "You are a precise document conflict auditor. Compare the given contract documents" +
  " and report every genuine factual contradiction (same subject, different stated values)." +
  ' Respond ONLY with JSON: {"conflicts": [{"aspect": "<topic>", "detail": "<short description>"}]}.';
// Python ModelGateway.complete'deki varsayılan sistem mesajı (system=None yolu).
const SYSTEM_DEFAULT = "You are a precise document analysis agent.";

// Python sdk_bridge._EMBEDDED_DOCUMENTS'in birebir aynısı (görevde belge yoksa).
const EMBEDDED_DOCUMENTS = [
  { id: "doc1", text: "Bölüm A: Proje Teslim Tarihi. Proje Faz 1 teslim tarihi 15 Ocak 2027 olarak kararlaştırılmıştır. Bütçe tavanı: 100.000 USD." },
  { id: "doc2", text: "Bölüm B: Takvim Güncellemesi ve Bütçe. Revizyon gereği Faz 1 teslim tarihi 28 Şubat 2027 olarak ertelenmiştir. Bütçe tavanı: 120.000 USD olarak güncellenmiştir." },
];

// ---------------------------------------------------------------- ID üretimi
// Python arena_kernel.ids.generate_id ile BİREBİR AYNI biçim:
// Crockford Base32 ULID (10 zaman + 16 rastgele karakter, alfabe sırası dahil).
const CROCKFORD_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";

function encodeCrockford(value, length) {
  const chars = [];
  for (let i = 0; i < length; i++) {
    chars.push(CROCKFORD_ALPHABET[Number(value & 0x1fn)]);
    value >>= 5n;
  }
  return chars.reverse().join("");
}

function generateUlid() {
  const timeMs = BigInt(Date.now());
  const timePart = encodeCrockford(timeMs, 10);
  // Python: secrets.randbits(80) — Node: 10 bayt = 80 bit kripto rastgelelik.
  const randInt = BigInt("0x" + randomBytes(10).toString("hex"));
  const randPart = encodeCrockford(randInt, 16);
  return timePart + randPart;
}

function generateId(prefix) {
  return `${prefix}_${generateUlid()}`;
}

// ------------------------------------------------- Python timestamp görseli
// pydantic v2 UTC görseli: 2026-12-03T11:24:19.805050Z (mikrosaniye, Z soneki).
// Node Date yalnız ms çözünürlüklüdür: µs = ms*1000 tam değerle yazılır (uydurma
// hassasiyet yok — ms ile ifade edilen an, µs biriminde dürüst gösterilir).
function isoTimestamp(date = new Date()) {
  const p = (n, w) => String(n).padStart(w, "0");
  const y = date.getUTCFullYear();
  const mo = p(date.getUTCMonth() + 1, 2);
  const d = p(date.getUTCDate(), 2);
  const h = p(date.getUTCHours(), 2);
  const mi = p(date.getUTCMinutes(), 2);
  const s = p(date.getUTCSeconds(), 2);
  const us = p(date.getUTCMilliseconds() * 1000, 6);
  return `${y}-${mo}-${d}T${h}:${mi}:${s}.${us}Z`;
}

// --------------------------------------------- Python json.dumps muadilleri
// Python json.dumps defaults: ayraçlar (", ", ": "), ensure_ascii=False.
// JS JSON.stringify kompakt olduğundan ayracı özenle taklit eden yazıcı gerekir.
function pyJsonValue(value, sortKeys, sep = { item: ", ", colon: ": " }) {
  if (value === null) return "null";
  if (value === undefined) throw new Error("pyJsonValue: undefined");
  if (typeof value === "boolean") return value ? "true" : "false";
  if (typeof value === "number") {
    if (!Number.isFinite(value)) throw new Error("pyJsonValue: sonsuz/sayı değil");
    return String(value);
  }
  if (typeof value === "string") return JSON.stringify(value);
  if (Array.isArray(value)) {
    return "[" + value.map((item) => pyJsonValue(item, sortKeys, sep)).join(sep.item) + "]";
  }
  if (typeof value === "object") {
    let entries = Object.entries(value);
    if (sortKeys) {
      // Python sort_keys=True: anahtarlar kod noktası sırasına göre sıralanır
      // (görev metinlerindeki anahtarlar ASCII — JS varsayılan sırala birebir).
      entries = entries.sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
    }
    return (
      "{" +
      entries.map(([k, v]) => JSON.stringify(k) + sep.colon + pyJsonValue(v, sortKeys, sep)).join(sep.item) +
      "}"
    );
  }
  throw new Error("pyJsonValue: desteklenmeyen tip: " + typeof value);
}

const SEP_SPACED = { item: ", ", colon: ": " }; // Python json.dumps default
const SEP_COMPACT = { item: ",", colon: ":" }; // pydantic model_dump_json

// Olay satırları pydantic model_dump_json: KOMPAKT ayraçlar.
const pyJsonCompact = (value) => pyJsonValue(value, false, SEP_COMPACT);
// Özet satırı Python json.dumps default: BOŞLUKLU ayraçlar.
const pyJsonSpaced = (value) => pyJsonValue(value, false, SEP_SPACED);
// Gateway kullanıcı mesajı: json.dumps(..., sort_keys=True) → sıralı anahtarlar.
const pyJsonSorted = (value) => pyJsonValue(value, true, SEP_SPACED);

// ------------------------------------------------- Python MockProvider aynası
// services/model_gateway/src/arena_gateway/adapters/mock_provider.py — birebir
// aynadaki; parite fixture'larla sabitlenir (public fixture diff'i kanıtı).
// Not: Python \b Unicode-farkındadır (\w = harf+basamak+_); JS \b ASCII'dir.
// Birebirlik için \b yerine eşdeğer lookaround kullanılır:
// baş: (?<![\p{L}\p{N}_]), son: (?![\p{L}\p{N}_]).
const DATE_RE = /(?<![\p{L}\p{N}_])[0-9]{1,2}\s+[A-ZÇĞİÖŞÜ][a-zçğıöşü]+\s+[0-9]{4}(?![\p{L}\p{N}_])/gu;
const MONEY_RE = /(?<![\p{L}\p{N}_])\d[\d.,]*\s*(?:USD|EUR|TRY|TL)(?![\p{L}\p{N}_])/giu;
// Python \d Unicode Nd'dir; JS \d yalnız [0-9]. Fixture ve değerlendirici anahtar
// kelimeleri ASCII basamaklıdır — [0-9] kullanıldı (fark kapsam dışı, yorum dürüst).

function deterministicConflicts(documents) {
  // Kural tabanlı çelişki denetimi: her konuya (tarih, tutar) ait farklı değerler
  // VARSA tek çelişki kaydı. Deterministik mock — Python ile parite sabitlenir.
  const dates = new Set();
  const amounts = new Set();
  for (const text of documents) {
    for (const match of text.matchAll(DATE_RE)) dates.add(match[0]);
    for (const match of text.matchAll(MONEY_RE)) amounts.add(match[0]);
  }
  // Python sorted(set(...)): kod noktası sırası. JS default sort UTF-16 birim
  // sırasıdır; bu veride (BMP, ASCII öndeki basamaklar) fark üretmez.
  const sortedDates = [...dates].sort();
  const sortedAmounts = [...amounts].sort();
  const conflicts = [];
  if (sortedDates.length >= 2) {
    conflicts.push({ aspect: "teslim tarihi", detail: "Tarihler çelişiyor: " + sortedDates.join(" vs ") });
  }
  if (sortedAmounts.length >= 2) {
    conflicts.push({ aspect: "bütçe", detail: "Tutarlar çelişiyor: " + sortedAmounts.join(" vs ") });
  }
  return conflicts;
}

// --------------------------------------------------- Python parser aynası
// benchmarks/pilot/sdk_bridge.py::_parse_conflict_list — birebir aynısı.
function parseConflictList(content) {
  let text = String(content).trim();
  if (text.startsWith("```")) {
    // Python: text.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    // (``` ile başlayan ama satır sonu olmayan içerik mock'ta imkânsızdır;
    // güvenli boşa düşer — köprüde çökertme yok.)
    const newlineIndex = text.indexOf("\n");
    const after = newlineIndex === -1 ? "" : text.slice(newlineIndex + 1);
    const fenceEnd = after.lastIndexOf("```");
    text = (fenceEnd === -1 ? after : after.slice(0, fenceEnd)).trim();
  }
  return parseConflictListInner(text);
}

function parseConflictListInner(text) {
  let data;
  try {
    data = JSON.parse(text);
  } catch {
    const start = text.indexOf("{");
    const end = text.lastIndexOf("}");
    if (start < 0 || end <= start) return [];
    try {
      data = JSON.parse(text.slice(start, end + 1));
    } catch {
      return [];
    }
  }
  if (Array.isArray(data)) return data.filter((item) => item !== null && typeof item === "object" && !Array.isArray(item));
  if (data !== null && typeof data === "object" && !Array.isArray(data)) {
    for (const key of ["conflicts", "discrepancies", "contradictions"]) {
      const value = data[key];
      if (Array.isArray(value)) {
        return value.filter((item) => item !== null && typeof item === "object" && !Array.isArray(item));
      }
    }
  }
  return [];
}

// ---------------------------------------------------------------- token sayacı
// Python arena_gateway.domain.token_counter aynası: tiktoken o200k_base (BPE);
// yüklenemezse chars/4'e kibarca düşer. Node karşılığı: js-tiktoken (aynı
// o200k_base rank'leri — çapraz kontrol probe'unda Python sayımlarıyla birebir).
import { getEncoding } from "js-tiktoken";

let _encoding;
let _encodingTried = false;
function getO200kEncoding() {
  if (!_encodingTried) {
    _encodingTried = true;
    try {
      _encoding = getEncoding("o200k_base");
    } catch {
      _encoding = null;
    }
  }
  return _encoding;
}

function countTokens(text) {
  if (!text) return 0;
  const encoding = getO200kEncoding();
  if (encoding !== null) {
    try {
      // Python encode(text, disallowed_special=()): özel diziler sıradan metin
      // gibi kodlanır — js-tiktoken varsayılanı da budur (allowedSpecial=[]).
      return encoding.encode(text).length;
    } catch {
      // savunmacı: sayım yüzünden bir çağrı düşmez (Python ile aynı kural)
    }
  }
  // chars/4 yedeği: Python len(str) kod noktası sayar → spread ile kod noktası.
  return Math.max(1, Math.ceil([...text].length / 4));
}

// ---------------------------------------------------------------- usage ledger
// Python arena_gateway.domain.usage_ledger.UsageLedger davranışının köprü
// kapsamındaki aynısı (RAM kayıtları + best-effort JSONL sink + agregasyon).
class UsageLedger {
  constructor(sinkPath) {
    this.records = [];
    this.sinkPath = sinkPath || null;
  }

  recordRequest({ runId, phase, model, usage }) {
    // Toplam DİZİ olamaz: prompt + completion (Python ledger kanonu).
    const totalTokens = usage.promptTokens + usage.completionTokens;
    // Maliyet yalnız GÜVENİLİR kaynakta hesaplanır; mock için cost=None kalır
    // (yanlış kesinlik olmasın — Python cost_allowed_for_source("mock")=False).
    const record = {
      requestId: generateId("req"),
      runId,
      phase,
      model,
      promptTokens: usage.promptTokens,
      completionTokens: usage.completionTokens,
      totalTokens,
      reasoningTokens: usage.reasoningTokens,
      cachedPromptTokens: usage.cachedPromptTokens,
      usageSource: usage.usageSource,
      cost: null,
      timestamp: new Date(),
    };
    this.records.push(record);
    this.appendSink(record);
    return record;
  }

  appendSink(record) {
    if (!this.sinkPath) return;
    try {
      const payload = {
        request_id: record.requestId,
        run_id: record.runId,
        phase: record.phase,
        model: record.model,
        prompt_tokens: record.promptTokens,
        completion_tokens: record.completionTokens,
        total_tokens: record.totalTokens,
        reasoning_tokens: record.reasoningTokens,
        cached_prompt_tokens: record.cachedPromptTokens,
        usage_source: record.usageSource,
        cost: record.cost,
        timestamp: isoTimestampPlus(record.timestamp),
      };
      const { appendFileSync, mkdirSync } = fsModule;
      mkdirSync(path.dirname(this.sinkPath), { recursive: true });
      // Python _append_sink json.dumps(..., ensure_ascii=False) default ayraç kullanır.
      appendFileSync(this.sinkPath, pyJsonSpaced(payload) + "\n", { encoding: "utf8" });
    } catch {
      // Python ile aynı: disk/kota yok — RAM ledger doğru, koşu sürer.
    }
  }

  exportRecords(runId) {
    const rows = [];
    for (const record of this.records) {
      if (record.runId !== runId) continue;
      rows.push({
        run_id: record.runId,
        phase: record.phase,
        model: record.model,
        prompt_tokens: record.promptTokens,
        completion_tokens: record.completionTokens,
        reasoning_tokens: record.reasoningTokens,
        cached_prompt_tokens: record.cachedPromptTokens,
        usage_source: record.usageSource,
        cost: record.cost,
      });
    }
    return rows;
  }

  runUsage(runId) {
    return aggregate(this.records.filter((r) => r.runId === runId));
  }
}

// Python datetime.isoformat() görseli: +00:00 sonekli (sink dosyası için).
function isoTimestampPlus(date) {
  const base = isoTimestamp(date);
  return base.slice(0, -1) + "+00:00";
}

function aggregate(records) {
  const totalPrompt = records.reduce((sum, r) => sum + r.promptTokens, 0);
  const totalCompletion = records.reduce((sum, r) => sum + r.completionTokens, 0);
  const totalTokens = records.reduce((sum, r) => sum + r.totalTokens, 0);
  const totalReasoning = records.reduce((sum, r) => sum + (r.reasoningTokens ?? 0), 0);
  const totalCached = records.reduce((sum, r) => sum + (r.cachedPromptTokens ?? 0), 0);
  const sources = new Set(records.map((r) => r.usageSource));
  let usageSource;
  if (sources.size === 0) usageSource = "unknown";
  else if (sources.size === 1) usageSource = [...sources][0];
  else usageSource = "mixed";
  // Mock kayıtlarda cost her zaman null → aggregate cost_source "unavailable".
  const priced = records.filter((r) => r.cost !== null && r.cost !== undefined);
  let costTotal = null;
  let costSource = null;
  if (records.length === 0) {
    costTotal = null;
    costSource = null;
  } else if (priced.length === records.length) {
    costTotal = Math.round(priced.reduce((sum, r) => sum + r.cost, 0) * 1e6) / 1e6;
    costSource = "catalog_estimate";
  } else if (priced.length > 0) {
    costTotal = null;
    costSource = "partial_coverage";
  } else {
    costTotal = null;
    costSource = "unavailable";
  }
  return {
    requests_count: records.length,
    prompt_tokens: totalPrompt,
    completion_tokens: totalCompletion,
    total_tokens: totalTokens,
    reasoning_tokens: totalReasoning,
    cached_prompt_tokens: totalCached,
    usage_source: usageSource,
    cost_usd_estimate: costTotal,
    cost_source: costSource,
    currency: costTotal !== null ? "USD" : null,
  };
}

// fs importu geç bağlanır (sink isteğe bağlıdır).
import * as fsModule from "node:fs";

// ------------------------------------------------------------ mock model (V2)
// mastra Agent'a bağlanan GERÇEK mock LanguageModelV2 (ai@5 ↔ @ai-sdk/provider@2
// spec). Python MockProvider'ın model tarafı aynası: aldığı prompt'tan belgeleri
// çözer, deterministik çelişki denetimi üretir, usage'ı KENDİ sayaçlarıyla
// raporlar (usage_source "mock" — sağlayıcı raporu DEĞİL, yaklaşık sayaç).
async function createMockModelBundle(modelId) {
  const { MockLanguageModelV2 } = await import("ai/test");

  const respond = async (options) => {
    // options.prompt: [{role:"system",content:str},{role:"user",content:[{type:"text",text}...]}]
    // Python MockProvider.complete: prompt_text = "".join(tüm mesaj içerikleri).
    const contents = [];
    let lastUserText = "";
    for (const message of options.prompt) {
      const text =
        typeof message.content === "string"
          ? message.content
          : (message.content ?? [])
              .filter((part) => part && part.type === "text" && typeof part.text === "string")
              .map((part) => part.text)
              .join("");
      contents.push(text);
      if (message.role === "user") lastUserText = text;
    }
    const promptText = contents.join("");

    // Mock davranışı: kullanıcı içeriği JSON'sa belgeleri çek; varsa deterministik
    // analiz, yoksa sabit Türkçe özet (Python MockProvider ile birebir).
    let documents = [];
    try {
      const payload = JSON.parse(lastUserText);
      if (payload !== null && typeof payload === "object" && !Array.isArray(payload)) {
        if (Array.isArray(payload.documents)) {
          documents = payload.documents.map((doc) => String(doc));
        } else if (Array.isArray(payload.claims)) {
          documents = payload.claims
            .filter((claim) => claim !== null && typeof claim === "object" && !Array.isArray(claim))
            .map((claim) => String(claim.claim ?? ""));
        }
      }
    } catch {
      documents = [];
    }

    const content =
      documents.length > 0
        ? pyJsonSpaced({ conflicts: deterministicConflicts(documents) })
        : "Analiz tamamlandı. Çelişkiler tespit edildi.";

    const promptTokens = countTokens(promptText);
    const completionTokens = countTokens(content);
    const usage = {
      inputTokens: promptTokens,
      outputTokens: completionTokens,
      totalTokens: promptTokens + completionTokens,
      reasoningTokens: 0, // mock'ta ayrı reasoning akışı üretilmez
      cachedInputTokens: 0,
    };
    return { content, usage };
  };

  const model = new MockLanguageModelV2({
    doGenerate: async (options) => {
      const { content, usage } = await respond(options);
      return {
        content: [{ type: "text", text: content }],
        finishReason: "stop",
        usage: {
          inputTokens: usage.inputTokens,
          outputTokens: usage.outputTokens,
          totalTokens: usage.totalTokens,
          reasoningTokens: usage.reasoningTokens,
          cachedInputTokens: usage.cachedInputTokens,
        },
        warnings: [],
      };
    },
    doStream: async (options) => {
      // Aynı davranışın akış temsili (mastra bazı yollarda stream'i seçebilir).
      const { simulateReadableStream } = await import("ai/test");
      const { content, usage } = await respond(options);
      return {
        stream: simulateReadableStream({
          chunkDelayInMs: 0,
          initialDelayInMs: 0,
          chunks: [
            { type: "response-metadata", id: "arena-mock-1", modelId },
            { type: "text-start", id: "t1" },
            { type: "text-delta", id: "t1", delta: content },
            { type: "text-end", id: "t1" },
            {
              type: "finish",
              finishReason: "stop",
              usage: {
                inputTokens: usage.inputTokens,
                outputTokens: usage.outputTokens,
                totalTokens: usage.totalTokens,
                reasoningTokens: usage.reasoningTokens,
                cachedInputTokens: usage.cachedInputTokens,
              },
            },
          ],
        }),
      };
    },
  });

  return model;
}

// ---------------------------------------------------------------- stdout/CLI

let consoleRedirected = false;
function redirectConsoleToStderr() {
  // Köprü stdout'u YALNIZ protokol satırları taşır (Python köprüsüyle aynı kural;
  // kütüphane çıktısı stderr'e — "stderr serbest").
  if (consoleRedirected) return;
  consoleRedirected = true;
  for (const level of ["log", "info", "warn", "error", "debug", "trace"]) {
    console[level] = (...args) => {
      try {
        process.stderr.write(args.map(formatArg).join(" ") + "\n");
      } catch {
        // sessiz: protokol akışını korumak her şeyden önemli
      }
    };
  }
}

function formatArg(arg) {
  if (typeof arg === "string") return arg;
  try {
    return JSON.stringify(arg);
  } catch {
    return String(arg);
  }
}

function failInvalidTask() {
  // Python köprüsünün ValueError yolu: tek satırlık özet + exit 2.
  // json.dumps(...) default ayraçlarla — pyJsonSpaced aynı görseli üretir.
  process.stdout.write(pyJsonSpaced({ type: "sdk_run_summary", error: "invalid stdin task JSON" }) + "\n");
  process.exit(2);
}

async function readStdinTask() {
  const chunks = [];
  for await (const chunk of process.stdin) chunks.push(chunk);
  const raw = Buffer.concat(chunks).toString("utf8");
  // Python sys.stdin.readline() karşılığı: İLK satır tek JSON görevdir.
  const firstLine = raw.split("\n", 1)[0];
  try {
    return JSON.parse(firstLine);
  } catch {
    failInvalidTask();
    return undefined; // erişilemez
  }
}

function parseFrameworkArg(argv) {
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (arg === "--framework") {
      const value = argv[i + 1];
      if (value !== "mastra") {
        process.stderr.write(`mastra köprüsü yalnız --framework mastra kabul eder (verilen: ${value ?? "yok"})\n`);
        process.exit(2);
      }
      return "mastra";
    }
    if (arg.startsWith("--framework=")) {
      const value = arg.slice("--framework=".length);
      if (value !== "mastra") {
        process.stderr.write(`mastra köprüsü yalnız --framework mastra kabul eder (verilen: ${value})\n`);
        process.exit(2);
      }
      return "mastra";
    }
  }
  // Flag verilmezse davranış aynıdır (girdi yine stdin'den görevdir).
  return "mastra";
}

function installedCoreVersion() {
  // Dürüstlük: sürüm node_modules'tan OKUNUR (koşan gerçek); uydurma yok.
  // Resolution: host kurulumunda node_modules köprünün YANINDADIR; imajda
  // (npm ci /app kökünde) yukarı walk-up ile bulunur — her iki düzeni de çözer.
  let dir = path.dirname(fileURLToPath(import.meta.url));
  for (;;) {
    const pkgPath = path.join(dir, "node_modules", "@mastra", "core", "package.json");
    if (existsSync(pkgPath)) {
      const pkg = JSON.parse(readFileSync(pkgPath, "utf8"));
      return String(pkg.version);
    }
    const parent = path.dirname(dir);
    if (parent === dir) {
      throw new Error("@mastra/core package.json bulunamadı (node_modules yok)");
    }
    dir = parent;
  }
}

// ---------------------------------------------------------------- ana akış

async function main() {
  redirectConsoleToStderr();
  parseFrameworkArg(process.argv.slice(2));
  const task = await readStdinTask();

  // RunSpec karşılığı alanlar (Python köprüsüyle aynı varsayılanlar).
  // Python: task["run_id"] yoksa KeyError → süreç çöker (traceback stderr, özet
  // YOK) — aşağıda aynı davranış runIdRaw kontrolüyle korunur.
  const runIdRaw = task.run_id;
  if (typeof runIdRaw === "undefined") {
    throw new Error("KeyError: 'run_id'");
  }
  const runId = String(runIdRaw);
  const candidateId = String(task.candidate_id ?? "can_bridge");
  const experimentId = String(task.experiment_id ?? "exp_bridge");
  const repetition = Number(task.repetition ?? 1);
  // Python: [dict(doc) for doc in task.get("documents") or _EMBEDDED_DOCUMENTS]
  // — belgeler ham geçirilir (alan türleri korunur; metinler adımların içinde
  // d["text"] ile okunur), boş/eksik gömülü belgelere düşer.
  const documents = (Array.isArray(task.documents) && task.documents.length ? task.documents : EMBEDDED_DOCUMENTS).map(
    (doc) => ({ id: doc.id, text: doc.text })
  );

  // Mock sağlayıcı model kimliği: Python gateway ile aynı çevre sözleşmesi.
  const modelId = process.env.ARENA_MODEL_ID || "mock-agent-model";

  // --- SDK import süresi: YALNIZ mastra modülleri ölçülür (Python preload gibi).
  const startedAt = performance.now();
  const workflowsModule = await import("@mastra/core/workflows");
  const agentModule = await import("@mastra/core/agent");
  const sdkImportMs = Math.round((performance.now() - startedAt) * 1000) / 1000;

  // --- Ledger + olay yazarı (WorkerProtocol karşılığı).
  const ledger = new UsageLedger(process.env.ARENA_USAGE_LEDGER || null);
  let seq = 0;

  function emitEvent(type, payload) {
    seq += 1;
    const event = {
      event_id: generateId("evt"),
      experiment_id: experimentId,
      phase: "benchmark",
      seq,
      timestamp: isoTimestamp(),
      type,
      payload,
      run_id: runId,
      candidate_id: candidateId,
    };
    return new Promise((resolve) => {
      process.stdout.write(pyJsonCompact(event) + "\n", resolve);
    });
  }

  // --- mastra Agent'lar + mock model (gerçek Agent → model hattı).
  const mockModel = await createMockModelBundle(modelId);
  const identifyAgent = new agentModule.Agent({
    name: "identify_conflicts",
    instructions: "",
    model: mockModel,
  });
  const reportAgent = new agentModule.Agent({
    name: "generate_report",
    instructions: "",
    model: mockModel,
  });

  async function protocolComplete(step, payload, { system, agent } = {}) {
    // Python WorkerProtocol.complete + ModelGateway.complete'in köprü karşılığı:
    // mesaj kurgusu aynı (sistem + sort_keys=True kullanıcı JSON'u), çağrı gerçek
    // mastra Agent hattından geçer, usage mock modelin kendi raporudur.
    // `agent` Python imzasındaki gibi olay etiketidir; Agent örneği etikete göre
    // seçilir (adım başına adlandırılmış Agent — mastra-native bağlama).
    const systemText = system || SYSTEM_DEFAULT;
    const userContent = pyJsonSorted({ step, ...payload });
    const agentInstance = agent === "generate_report" ? reportAgent : identifyAgent;
    const result = await agentInstance.generate(userContent, { system: systemText });
    const promptTokens = Number(result?.usage?.inputTokens ?? 0);
    const completionTokens = Number(result?.usage?.outputTokens ?? 0);
    const record = ledger.recordRequest({
      runId,
      phase: "benchmark",
      model: modelId,
      usage: {
        promptTokens,
        completionTokens,
        reasoningTokens: 0,
        cachedPromptTokens: 0,
        usageSource: "mock",
      },
    });
    const eventPayload = {
      step,
      model: modelId,
      request_id: record.requestId,
      prompt_tokens: record.promptTokens,
      completion_tokens: record.completionTokens,
      total_tokens: record.totalTokens,
      usage_source: record.usageSource,
    };
    if (agent !== undefined && agent !== null) eventPayload.agent = agent;
    await emitEvent("model.completion", eventPayload);
    return { content: String(result?.text ?? ""), request_id: record.requestId, model: modelId };
  }

  // --- doc-review adımları: adım adımları ve davranış Python build_steps'ten
  // birebir alınır (read_documents → identify_conflicts → generate_report).

  const z = await import("zod");
  const { createWorkflow, createStep } = workflowsModule;

  const readDocuments = createStep({
    id: "read_documents",
    inputSchema: z.object({ documents: z.array(z.record(z.string(), z.unknown())) }),
    outputSchema: z.object({ documents: z.array(z.record(z.string(), z.unknown())) }),
    execute: async ({ inputData }) => {
      await emitEvent("node.start", { node: "read_documents" });
      const stepDocuments = inputData.documents;
      await emitEvent("node.finish", { node: "read_documents", doc_count: stepDocuments.length });
      return { documents: stepDocuments };
    },
  });

  const identifyConflicts = createStep({
    id: "identify_conflicts",
    inputSchema: z.object({ documents: z.array(z.record(z.string(), z.unknown())) }),
    outputSchema: z.object({
      documents: z.array(z.record(z.string(), z.unknown())),
      conflicts: z.array(z.record(z.string(), z.unknown())),
    }),
    execute: async ({ inputData }) => {
      await emitEvent("node.start", { node: "identify_conflicts" });
      const response = await protocolComplete(
        "identify_conflicts",
        { documents: inputData.documents.map((doc) => doc.text) },
        { system: SYSTEM_IDENTIFY, agent: "identify_conflicts" }
      );
      const conflicts = parseConflictList(response.content);
      await emitEvent("node.finish", { node: "identify_conflicts", found: conflicts.length });
      return { documents: inputData.documents, conflicts };
    },
  });

  const generateReport = createStep({
    id: "generate_report",
    inputSchema: z.object({
      documents: z.array(z.record(z.string(), z.unknown())),
      conflicts: z.array(z.record(z.string(), z.unknown())),
    }),
    outputSchema: z.object({ output: z.record(z.string(), z.unknown()) }),
    execute: async ({ inputData }) => {
      await emitEvent("node.start", { node: "generate_report" });
      const review = await protocolComplete(
        "generate_report",
        { documents: inputData.documents.map((doc) => doc.text), conflicts: inputData.conflicts },
        { agent: "generate_report" }
      );
      const output = {
        task: "doc-review",
        conflict_count: inputData.conflicts.length,
        conflicts: inputData.conflicts,
        review: review.content,
        status: "completed",
      };
      await emitEvent("node.finish", { node: "generate_report" });
      return { output };
    },
  });

  const workflow = createWorkflow({
    id: "arena-doc-review",
    inputSchema: z.object({ documents: z.array(z.record(z.string(), z.unknown())) }),
    outputSchema: z.object({ output: z.record(z.string(), z.unknown()) }),
  });
  workflow.then(readDocuments).then(identifyConflicts).then(generateReport);
  workflow.commit();

  let output = null;
  let error = null;
  try {
    const run = await workflow.createRun();
    const result = await run.start({ inputData: { documents } });
    if (result && result.status !== "success") {
      const detail =
        typeof result.error === "object" && result.error !== null
          ? JSON.stringify(result.error)
          : result.error;
      throw new Error(`mastra workflow status: ${result.status}${detail ? ` (${detail})` : ""}`);
    }
    const values = result?.result ?? {};
    output = values.output ?? null;
  } catch (exc) {
    // Python ile aynı: başarısızlık ölçülen sonuçtur, çökertme yok.
    error = `${exc && exc.constructor ? exc.constructor.name : typeof exc}: ${exc && exc.message ? exc.message : String(exc)}`;
  }

  const summary = {
    type: "sdk_run_summary",
    output,
    error,
    sdk_versions: { mastra: installedCoreVersion() },
    sdk_import_ms: sdkImportMs,
    model_id: modelId,
    usage_records: ledger.exportRecords(runId),
    usage_totals: ledger.runUsage(runId),
  };
  await new Promise((resolve) => {
    process.stdout.write(pyJsonSpaced(summary) + "\n", resolve);
  });
  return error === null ? 0 : 1;
}

// Beklenmeyen hata yolu: Python köprüsüyle aynı — özet YOK, traceback stderr'e,
// sıfırdan-satırlı çıkış (try/catch içinde yakalanan workflow hataları zaten
// dürüst özetle gelir; bu yol yalnız kurulum/protokol dışı arızalar içindir).
process.on("uncaughtException", (exc) => {
  try {
    process.stderr.write(
      (exc && exc.stack ? exc.stack : String(exc)) + "\n"
    );
  } catch {
    // stderr bile yazılamıyorsa sessiz geç
  }
  process.exit(1);
});
process.on("unhandledRejection", (reason) => {
  const exc = reason instanceof Error ? reason : new Error(String(reason));
  process.stderr.write((exc.stack || String(exc)) + "\n");
  process.exit(1);
});

const exitCode = await main();
// Arka plan tutamaçları (telemetri vb.) olsa da çıkar: stdout akışı flush edildi.
process.exit(exitCode);
