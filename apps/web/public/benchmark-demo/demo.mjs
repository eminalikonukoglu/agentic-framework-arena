const names = { langgraph: "LangGraph", "google-adk": "Google ADK" };

export function scoreRows(rows, weight) {
  const measured = rows.filter((row) => row.median_latency_ms !== null);
  const fastest = Math.min(...measured.map((row) => row.median_latency_ms));
  return rows.map((row) => {
    const passRate = row.attempted ? row.passed / row.attempted : 0;
    const speed = row.median_latency_ms === null ? 0
      : row.median_latency_ms === 0 ? 1 : fastest / row.median_latency_ms;
    const score = passRate === 0 ? 0 : (100 - weight) * passRate + weight * speed;
    return { ...row, score };
  }).sort((a, b) => b.score - a.score || a.framework.localeCompare(b.framework));
}

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

const show = (value) => value ?? "—";
const title = (framework) => names[framework] ?? framework;

function runDetail(run) {
  const details = element("details", undefined, "run");
  details.append(element("summary", `${title(run.framework)} · Run ${run.repetition} · ${run.passed ? "Pass" : "Fail"}`));
  const tokenCount = show(run.usage?.total_tokens);
  details.append(
    element("p", `${run.latency_ms} ms · ${run.latency_source} · Tokens ${tokenCount} (${run.usage_source})`),
    element("p", run.error ? `Error ${run.error}` : "Acceptance checks"),
    element("pre", JSON.stringify(run.checks, null, 2)),
    element("p", "Structured output"),
    element("pre", JSON.stringify(run.output, null, 2)),
    element("p", "Workflow trace"),
    element("pre", run.trace.map((event) =>
      [event.type, event.node ?? event.tool ?? event.step].filter(Boolean).join(" ")
    ).join("\n")),
  );
  return details;
}

function showDemo(report) {
  if (report.schema_version !== 1 || report.model_mode !== "scripted_mock") {
    throw new Error("Expected a version 1 offline run bundle.");
  }
  const get = (id) => document.getElementById(id);
  const task = get("task");
  const framework = get("framework");
  const weight = get("weight");
  const metadata = get("metadata");
  for (const item of report.tasks) task.add(new Option(item.title, item.id));
  for (const id of Object.keys(report.framework_versions)) framework.add(new Option(title(id), id));
  get("provenance").textContent = "Recorded LangGraph and Google ADK orchestration · Scripted mock model · Public synthetic fixtures";

  function render() {
    get("weightValue").textContent = `${weight.value}%`;
    const rows = scoreRows(report.summary.filter((row) => row.task_id === task.value), Number(weight.value));
    const tied = rows.length > 1 && Math.abs(rows[0].score - rows[1].score) < 0.05;
    get("ranking").textContent = !rows.length || rows[0].passed === 0
      ? "No passing candidate for this task."
      : tied ? "The leading scores are tied at this setting."
        : `${title(rows[0].framework)} leads at this weight setting.`;
    get("cards").replaceChildren(...rows.map((row) => {
      const card = element("article", undefined, "card");
      card.append(
        element("h3", `${title(row.framework)} ${report.framework_versions[row.framework]}`),
        element("p", row.score.toFixed(1), "score"),
        element("p", `${row.passed}/${row.attempted} passed · ${row.failed} failed`),
        element("p", `Median ${show(row.median_latency_ms)} ms · Range ${row.latency_range_ms?.join("–") ?? "—"} ms`),
        element("p", `Provider tokens ${show(row.median_tokens)} · ${row.usage_sources.join(", ")}`),
      );
      return card;
    }));
    get("runs").replaceChildren(...report.runs.filter((run) =>
      run.task_id === task.value && (!framework.value || run.framework === framework.value)
    ).map(runDetail));
    const chosen = report.tasks.find((item) => item.id === task.value);
    const values = {
      Campaign: report.campaign_id,
      Recorded: report.generated_at,
      Commit: report.source_commit,
      "Dirty checkout": report.source_dirty,
      "Fixture SHA-256": chosen?.sha256,
      "Dependency lock SHA-256": report.lock_sha256,
      "Run order": report.execution_order,
      "Timing scope": report.timing_scope,
      "Python / OS": `${report.python} / ${report.platform}`,
    };
    metadata.replaceChildren(...Object.entries(values).flatMap(([key, value]) => [
      element("dt", key), element("dd", String(show(value))),
    ]));
  }

  task.addEventListener("change", render);
  framework.addEventListener("change", render);
  weight.addEventListener("input", render);
  render();
  get("workbench").hidden = false;
}

if (typeof document !== "undefined") {
  fetch("runs.json").then((response) => {
    if (!response.ok) throw new Error(`Run data returned HTTP ${response.status}`);
    return response.json();
  }).then(showDemo).catch(() => {
    document.getElementById("provenance").textContent =
      "The recorded runs could not be loaded. Open this demo from its published URL or a local HTTP server.";
  });
}
