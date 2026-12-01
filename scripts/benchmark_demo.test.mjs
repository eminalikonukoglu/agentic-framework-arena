import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { scoreRows } from "../apps/web/public/benchmark-demo/demo.mjs";

const file = process.env.AFA_DEMO_RUNS
  ?? new URL("../apps/web/public/benchmark-demo/runs.json", import.meta.url);

test("the demo bundle is an offline recording and includes all tasks and runs", async () => {
  const report = JSON.parse(await readFile(file, "utf8"));
  assert.equal(report.schema_version, 1);
  assert.equal(report.execution, "native_sdk");
  assert.equal(report.model_mode, "scripted_mock");
  assert.equal(report.tasks.length, 3);
  assert.equal(Object.keys(report.framework_versions).length, 2);
  assert.equal(report.runs.length, 3 * 2 * report.repetitions);
  assert.ok(report.runs.every((run) => run.passed && run.usage === null));
});

test("weighting preserves ties and leaves failed candidates unranked", () => {
  const slow = { framework: "slow", passed: 2, attempted: 2, median_latency_ms: 10 };
  const fast = { framework: "fast", passed: 2, attempted: 2, median_latency_ms: 5 };
  const failed = { framework: "failed", passed: 0, attempted: 2, median_latency_ms: null };
  assert.deepEqual(scoreRows([slow, fast, failed], 0).map((row) => row.score), [100, 100, 0]);
  assert.deepEqual(scoreRows([slow, fast, failed], 50).map((row) => row.score), [100, 75, 0]);
  assert.equal(scoreRows([slow, fast], 50)[0].framework, "fast");
});
