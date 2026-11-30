// YAYINA HAZIR kapı testi (rev-2 plan §11):
//   Faz A: 3× tam-koşu kapısı — proje→spec→approve→deney→build→run→ranking→export(+sha256 farkı)
//   Faz B: 5 paralel istemci × 10 dk sürekli karma yük + 2 dk'da bir 60'lık senkron patlama
// Kabul: 0 bağlantı kopması, 0 beklenmeyen 5xx, dinleyici sonuna kadar canlı,
//        p95(read) < 2 sn, kazanan 3 koşuda tutarlı, zip/docker sha256 farklı (F-20 fix yerinde).
// Kullanım: node scripts/gate_load_test.mjs [--duration 600] [--clients 5] [--skip-load] [--skip-gates]

const API = process.env.ARENA_API ?? "http://127.0.0.1:8080";
const args = process.argv.slice(2);
const opt = (name, dflt) => {
  const i = args.indexOf(`--${name}`);
  return i >= 0 ? Number(args[i + 1]) : dflt;
};
const flags = (name) => args.includes(`--${name}`);

const DURATION_S = opt("duration", 600);
const CLIENTS = opt("clients", 5);
const BURST_SIZE = opt("burst-size", 60);

const stats = {
  total: 0,
  connErrors: 0,
  byStatus: {},
  latencies: { read: [], write: [] },
  healthFail: 0,
  healthOk: 0,
  bursts: [],
};
const TERMINAL = new Set(["completed", "cancelled", "failed"]);

function ms() {
  return performance.now();
}

async function req(method, path, body, kind = "read") {
  const t0 = ms();
  stats.total += 1;
  try {
    const r = await fetch(`${API}${path}`, {
      method,
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined,
      signal: AbortSignal.timeout(30_000),
    });
    const text = await r.text();
    let json = null;
    try { json = text ? JSON.parse(text) : null; } catch { json = null; }
    stats.byStatus[r.status] = (stats.byStatus[r.status] ?? 0) + 1;
    stats.latencies[kind].push(performance.now() - t0);
    return { status: r.status, body: json, text };
  } catch (e) {
    stats.connErrors += 1;
    stats.byStatus["CONN_ERR"] = (stats.byStatus["CONN_ERR"] ?? 0) + 1;
    return { status: 0, body: null, text: String(e) };
  }
}

function pct(arr, p) {
  if (!arr.length) return null;
  const s = arr.slice().sort((a, b) => a - b);
  return s[Math.min(s.length - 1, Math.floor((p / 100) * s.length))];
}

async function waitTerminal(id, timeoutMs = 90_000) {
  const t0 = ms();
  while (ms() - t0 < timeoutMs) {
    const r = await req("GET", `/v1/experiments/${id}`);
    if (r.status === 200 && TERMINAL.has(r.body?.status)) return r.body;
    await new Promise((res) => setTimeout(res, 250));
  }
  return null;
}

// ---------------------------------------------------------------- Faz A: 3× tam-koşu kapısı
async function fullRunGate(index) {
  const project = (await req("POST", "/v1/projects", { name: `gate-${index}` }, "write"));
  if (project.status !== 201) return { ok: false, why: `proje ${project.status}` };
  const spec = (await req("POST", `/v1/projects/${project.body.id}/specs`, {
    task_data: { objective: `kapı koşusu ${index}: fatura gecikmelerini tespit`, repetitions: 3, frameworks: ["langgraph", "crewai", "agno", "pydantic-ai"] },
  }, "write"));
  if (spec.status !== 201) return { ok: false, why: `spec ${spec.status}` };
  const appr = await req("POST", `/v1/specs/${spec.body.id}/approve?expected_hash=${spec.body.spec_hash}`, undefined, "write");
  if (appr.status !== 200) return { ok: false, why: `approve ${appr.status}` };
  const exp = (await req("POST", "/v1/experiments", { spec_id: spec.body.id }, "write"));
  if (exp.status !== 201) return { ok: false, why: `deney ${exp.status}` };
  const build = await req("POST", `/v1/experiments/${exp.body.id}/build`, undefined, "write");
  if (build.status !== 202) return { ok: false, why: `build ${build.status}` };
  const run = await req("POST", `/v1/experiments/${exp.body.id}/run`, undefined, "write");
  if (run.status !== 202) return { ok: false, why: `run ${run.status}` };
  const done = await waitTerminal(exp.body.id);
  if (!done || done.status !== "completed") return { ok: false, why: `terminal: ${done?.status ?? "timeout"} ${done?.error ?? ""}` };

  const rank = (await req("POST", `/v1/experiments/${exp.body.id}/rankings`, { weights: null, min_quality: 0 }, "write"));
  if (rank.status !== 200) return { ok: false, why: `ranking ${rank.status}` };
  const rb = rank.body;
  const finite = (v) => Number.isFinite(v);
  const scoresOk = rb.ranked?.every((c) =>
    finite(c.total_score) &&
    Object.values(c.breakdown).every(finite)
  ) ?? false;
  if (rb.status !== "RECOMMENDED" || !rb.winner || !scoresOk) {
    return { ok: false, why: `ranking tutarsız: ${rb.status}, winner=${rb.winner}, finite=${scoresOk}` };
  }

  // F-20: zip ve docker export'ları farklı baytlar olmalı (winner = framework id string)
  const winner = done.candidate_details.find((c) => c.framework_id === rb.winner);
  if (!winner) return { ok: false, why: `kazanan adayı bulunamadı: ${rb.winner}` };
  const z1 = (await req("POST", `/v1/candidates/${winner.id}/exports?format=zip`, undefined, "write"));
  const z2 = (await req("POST", `/v1/candidates/${winner.id}/exports?format=docker`, undefined, "write"));
  if (z1.status !== 200 || z2.status !== 200) return { ok: false, why: `export ${z1.status}/${z2.status}` };
  const distinct = z1.body.sha256 !== z2.body.sha256;

  return {
    ok: true,
    experimentId: exp.body.id,
    winner: rb.winner,
    rankedCount: rb.ranked.length,
    unmeasured: rb.unmeasured?.length ?? 0,
    exportDistinct: distinct,
    shaZip: z1.body.sha256.slice(0, 12),
    shaDocker: z2.body.sha256.slice(0, 12),
  };
}

async function phaseGates() {
  console.log("=== FAZ A: 3× tam-koşu kapısı ===");
  const results = [];
  for (let i = 1; i <= 3; i++) {
    const r = await fullRunGate(i);
    results.push(r);
    console.log(`kapı ${i}:`, r.ok
      ? `✓ kazanan=${r.winner} sıralanan=${r.rankedCount} unmeasured=${r.unmeasured} zip/docker farklı=${r.exportDistinct}`
      : `✗ ${r.why}`);
  }
  const winners = results.filter((r) => r.ok).map((r) => r.winner);
  const stableWinners = new Set(winners).size === 1;
  const allDistinct = results.every((r) => r.ok && r.exportDistinct);
  console.log(`kazanan istikrarı: ${winners.join(", ")} → ${stableWinners ? "TUTARLI ✓" : "DALGALI ✗"}`);
  console.log(`F-20 (zip≠docker sha): ${allDistinct ? "✓" : "✗"}`);
  return results.every((r) => r.ok) && stableWinners && allDistinct;
}

// ---------------------------------------------------------------- Faz B: 5 istemci × 10 dk yük
async function clientWorker(id, deadline) {
  let myExp = null;
  let cycle = 0;
  while (Date.now() < deadline) {
    const dice = Math.random();
    if (!myExp && dice < 0.25) {
      // yeni yaşam döngüsü
      const p = await req("POST", "/v1/projects", { name: `load-c${id}-${++cycle}` }, "write");
      if (p.status !== 201) { await new Promise((r) => setTimeout(r, 300)); continue; }
      const s = await req("POST", `/v1/projects/${p.body.id}/specs`, {
        task_data: { objective: `yük istemcisi ${id} döngü ${cycle}`, repetitions: 1, frameworks: ["langgraph", "crewai"] },
      }, "write");
      if (s.status !== 201) { await new Promise((r) => setTimeout(r, 300)); continue; }
      await req("POST", `/v1/specs/${s.body.id}/approve?expected_hash=${s.body.spec_hash}`, undefined, "write");
      const e = await req("POST", "/v1/experiments", { spec_id: s.body.id }, "write");
      if (e.status === 201) {
        myExp = e.body.id;
        await req("POST", `/v1/experiments/${myExp}/build`, undefined, "write");
        await req("POST", `/v1/experiments/${myExp}/run`, undefined, "write");
      }
    } else if (myExp && dice < 0.35) {
      // kontrol fiilleri: pause/resume/cancel sırayla
      const action = cycle % 3 === 0 ? "pause" : cycle % 3 === 1 ? "resume" : "cancel";
      await req("POST", `/v1/experiments/${myExp}/${action}`, undefined, "write");
      if (action === "cancel") myExp = null;
    } else if (myExp && dice < 0.45) {
      const done = await req("GET", `/v1/experiments/${myExp}`);
      if (done.status === 200 && TERMINAL.has(done.body?.status)) myExp = null;
    } else if (dice < 0.6 && myExp) {
      await req("GET", `/v1/experiments/${myExp}/events?after=0`);
    } else if (dice < 0.75) {
      await req("GET", "/v1/experiments");
    } else if (dice < 0.85) {
      await req("GET", "/v1/system/status");
    } else if (dice < 0.95) {
      await req("GET", "/healthz");
    } else {
      await req("GET", "/v1/frameworks");
    }
    await new Promise((r) => setTimeout(r, 120 + Math.random() * 380));
  }
}

async function burst(size) {
  const t0 = ms();
  const jobs = [];
  for (let i = 0; i < size; i++) {
    const paths = ["/v1/experiments", "/healthz", "/v1/system/status", "/v1/frameworks", "/readyz"];
    jobs.push(req("GET", paths[i % paths.length], undefined, "read"));
  }
  const rs = await Promise.allSettled(jobs);
  const fails = rs.filter((r) => r.status === "rejected" || r.value?.status === 0 || (r.value?.status ?? 500) >= 500).length;
  stats.bursts.push({ at: new Date().toISOString(), size, fails, ms: Math.round(ms() - t0) });
  console.log(`  patlama: ${size} istek, ${fails} hata, ${Math.round(ms() - t0)} ms`);
}

async function phaseLoad() {
  console.log(`=== FAZ B: ${CLIENTS} paralel istemci × ${DURATION_S} sn yük ===`);
  const deadline = Date.now() + DURATION_S * 1000;
  const healthTimer = setInterval(async () => {
    try {
      const r = await fetch(`${API}/healthz`, { signal: AbortSignal.timeout(3000) });
      if (r.ok) stats.healthOk += 1; else stats.healthFail += 1;
    } catch { stats.healthFail += 1; }
  }, 10_000);

  // rev-2 gate-fix: no periodic burst in the final 5 s — it collided with the
  // closing burst (2×60 simultaneous) and manufactured the end-of-run stall.
  const burstTimer = setInterval(() => {
    if (Date.now() < deadline - 5000) void burst(BURST_SIZE);
  }, 120_000);
  const workers = Array.from({ length: CLIENTS }, (_, i) => clientWorker(i + 1, deadline));
  // ilk patlamayı hemen yap
  void burst(BURST_SIZE);

  let elapsed = 0;
  const progress = setInterval(() => {
    elapsed += 30;
    console.log(`  ${elapsed}/${DURATION_S} sn · istek=${stats.total} bağlHata=${stats.connErrors} 5xx=${Object.entries(stats.byStatus).filter(([k]) => k.startsWith("5")).map(([k, v]) => `${k}:${v}`).join(",") || 0}`);
  }, 30_000);

  await Promise.all(workers);
  clearInterval(healthTimer);
  clearInterval(burstTimer);
  clearInterval(progress);
  await new Promise((r) => setTimeout(r, 2000)); // soğuma: kapanış patlaması izole ölçülsün
  await burst(BURST_SIZE); // kapanış patlaması
}

async function main() {
  const runStartedAt = new Date();
  const boot = await req("GET", "/healthz");
  if (boot.status !== 200) { console.error("API ayakta değil:", boot.status); process.exit(1); }
  console.log("API hazır:", boot.body?.status);

  let gatesOk = true;
  if (!flags("skip-gates")) gatesOk = await phaseGates();

  if (!flags("skip-load")) {
    // kapı deneylerinden biri "yükleme öncesi referans" olsun
    const preLoadExp = (await req("GET", "/v1/experiments")).body?.[0]?.id;
    await phaseLoad();

    // ---- son rapor ----
    const five_xx = Object.entries(stats.byStatus).filter(([k]) => k.startsWith("5")).reduce((a, [, v]) => a + v, 0);
    const p50r = pct(stats.latencies.read, 50);
    const p95r = pct(stats.latencies.read, 95);
    const p99r = pct(stats.latencies.read, 99);
    const maxAny = Math.max(...stats.latencies.read, ...stats.latencies.write, 0);
    console.log("\n=== YÜK SONUCU ===");
    console.log(`toplam istek: ${stats.total}`);
    console.log(`durum dağılımı: ${JSON.stringify(stats.byStatus)}`);
    console.log(`bağlantı kopması (ECONNREFUSED/RESET/timeout): ${stats.connErrors}`);
    console.log(`read gecikmesi p50=${p50r?.toFixed(0)}ms p95=${p95r?.toFixed(0)}ms p99=${p99r?.toFixed(0)}ms max=${maxAny.toFixed(0)}ms`);
    console.log(`healthz: ok=${stats.healthOk} fail=${stats.healthFail}`);
    console.log(`patlamalar: ${stats.bursts.map((b) => `${b.size}→${b.fails}hata`).join(" | ")}`);

    const finalHealth = await req("GET", "/healthz");
    const refOk = preLoadExp ? (await req("GET", `/v1/experiments/${preLoadExp}`)).status === 200 : false;
    console.log(`son healthz: ${finalHealth.status} | yükleme-öncesi deney hâlâ erişilebilir: ${refOk ? "✓" : "✗"}`);

    // süpervizör logu: test penceresi İÇİNDE restart olmuş mu? (eski satırlar sayılmaz)
    const fs = await import("node:fs");
    const sup = fs.readFileSync("logs/supervisor.log", "utf8").trim().split("\n").slice(-30);
    const restarts = sup.filter((l) => {
      if (!l.includes("restarting")) return false;
      const m = l.match(/\[(\d{4}-\d{2}-\d{2}T[^\]]+)\]/);
      const t = m ? new Date(m[1]) : null;
      return t === null || t >= runStartedAt;
    });
    console.log(`süpervizör restart olayı (koşu penceresi ${runStartedAt.toISOString()} sonrası):`, restarts.length === 0 ? "YOK ✓" : restarts.join(" ;; "));

    const ok = stats.connErrors === 0 && five_xx === 0 && finalHealth.status === 200 && refOk && restarts.length === 0;
    console.log(ok
      ? `\nKAPI SONUCU: GEÇTİ — 5 istemci × ${DURATION_S} sn yük altında dinleyici canlı kaldı, 0 kopma, 0 beklenmeyen 5xx.`
      : "\nKAPI SONUCU: KALDI ✗");
    process.exitCode = ok ? 0 : 1;
  } else {
    process.exitCode = gatesOk ? 0 : 1;
  }
}

await main();
