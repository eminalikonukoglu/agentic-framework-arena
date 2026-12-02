# Live Test Report — Agentic Framework Arena

**Date:** November 25, 2026
**Provider:** ivmeX/OpenCode server (`http://127.0.0.1:4096`, HTTP Basic auth)
**Model:** `genel` (Yapay Zeka Merkezi — behind `api.yapayzekamerkezi.tr`, OpenAI-compatible)
**Scope:** Connecting the Arena system to a real LLM + end-to-end live testing

---

## Round 3 — Re-run + Acceptance Threshold Correction (November 28, 2026)

Experiment `exp_01M88V9T1D5WCQGPQXVYZ3QYXE` (target text: "Summarize contracts", actual benchmark:
**doc-review**) was re-run. The results are in `data/arena_state.json`:

| Framework | Status | Token (tiktoken, derived) | conflict_F1 | Acceptance |
|---|---|---|---|---|
| langgraph | completed | 2,366 | 0.80 | **eligible: false** |
| google-adk | completed | 1,399 | 0.80 | **eligible: false** |
| crewai | completed | 2,177 | 0.80 | **eligible: false** |

**Important correction (note the different reading from the Round 2 table):** "completed" only means
that the orchestration finished without errors; **the acceptance threshold was not passed**. Because
the `task_data.threshold` field was left empty in the spec, the code default `DEFAULT_THRESHOLD = 0.90`
(consistent with the `doc-review` spec) was applied; since F1 0.80 < 0.90, all three candidates came
out `eligible: false`. Per ADR-007, these candidates cannot win the ranking. (The table in Round 2 is
a separate run; the token values differ.)

### Transient Error Observed During the Run and Its Permanent Fix

- The first re-run attempt landed in the very seconds when the OpenCode server was reloading its
  model registry; the workers reported the error as **failed + with an explicit error message** (the
  zombie check after the restart also worked correctly). Failures are recorded as a measured outcome
  — there is no retry (`runner.py`: "worker failure is a measured outcome").
- **Permanent fix:** `opencode_provider.py` (stateless path) no longer falls back to the server
  default when a model reference returns 404. It first retries twice with the same reference
  (2s/4s backoff); if the 404 persists it now **fails loudly** (`GATEWAY_MODEL_UNRESOLVED`)
  instead of silently switching models — the single-model lock (F-06) stays honest. Transient
  registry-reload windows no longer break runs, and a permanently wrong reference is surfaced
  to the user rather than silently re-pointed.
- **Snapshot consistency:** `experiments.start()` now refreshes the candidate's `code` field from
  the current skeleton on disk at the start of the run; the inconsistency between a stale snapshot
  left over from a previous run and the event stream can no longer occur.

---

## Round 2 — All Skeletons Connected to the Real LLM + tiktoken Token Counting

### Work Performed

1. **10/10 worker skeletons connected to the real LLM** (langgraph, google-adk, microsoft-af,
   openai-agents, crewai, agno, pydantic-ai, llama-agents, smolagents, mastra):
   - Documents are now read from the **benchmark fixture** via `spec.input_ref`
     (`benchmarks/fixtures/doc-review/public/*.txt`); the standalone export has an embedded-sample
     fallback.
   - **The conflict-detection step is now an LLM call** (`identify_conflicts` step; the system
     prompt requests a JSON-only schema); the response is extracted with robust JSON parsing
     (tolerant of code blocks and surrounding text).
   - Each framework retains its own paradigm structure (state graph, crew tasks, handoffs, event
     stream); LLM steps go through the ADR-0006 gateway.
2. **Token counting: tiktoken integrated** (openai/tiktoken, MIT-licensed, `o200k_base` BPE):
   - New module: `services/model_gateway/src/arena_gateway/domain/token_counter.py`
     (thread-safe lazy loading; gracefully falls back to the chars/4 heuristic when tiktoken is
     unavailable).
   - OpenCode adapter: since it does not report usage, tokens are now **`derived` tokens counted via
     BPE** (formerly: `estimated` chars/4).
   - LiveProviderAdapter: likewise performs `derived` counting when the provider does not report
     usage.
   - `tiktoken>=0.8.0` was added to the arena-gateway dependencies and to the API Dockerfile.
3. **MockProvider upgraded:** deterministic rule-based conflict analysis (date/budget regex
   grouping) — the unit tests on the mock path stayed meaningful and deterministic.

### Fixed During Testing

- The CrewAI `claims` payload was not recognized by the mock → the mock now supports both payload
  shapes (documents/claims).
- The `test_full_flow` / `test_export_is_standalone_and_runnable` expectations were updated to the
  new reality (under the mock, every framework finds 2 conflicts → all eligible; in the offline
  standalone shim, conflict_count=0).

### Live E2E Result (10 Frameworks × 1 Repetition, Real LLM) — 12/12 PASS

Benchmark duration: ~5 min (20 real LLM calls, sequential).

| Framework | Status | Token (tiktoken) | F1 | Quality |
|---|---|---|---|---|
| langgraph | completed | 1396 | 0.80 | 80.0 |
| google-adk | completed | 1514 | 0.80 | 80.0 |
| microsoft-af | completed | 1308 | 0.80 | 80.0 |
| openai-agents | completed | 1502 | 0.80 | 80.0 |
| crewai | completed | 1248 | 0.80 | 80.0 |
| agno | completed | 2063 | 0.80 | 80.0 |
| pydantic-ai | completed | 1289 | 0.80 | 80.0 |
| llama-agents | completed | 2340 | 0.80 | 80.0 |
| **smolagents** 🏆 | completed | **919** | 0.80 | 80.0 |
| mastra | completed | 1285 | 0.80 | 80.0 |

- Winner: **smolagents** (90.0) — fewest tokens at equal quality + fastest.
- **F1 = 0.8 is real model behavior:** the model found the 2 labeled conflicts (delivery date,
  budget) + reported the "sorumlu birim" (responsible unit) difference (Sistem Mühendisliği vs
  Yazılım Ekibi) as a 3rd conflict → precision 2/3, recall 2/2 → F1 0.80. The scores now measure
  real model quality.
- Token source: `derived` (tiktoken BPE count) — not the old `estimated` chars/4.
- Event stream: 98 events, with `model.completion` events present.
- Regression: **61/61 unit tests passed.**

---

## Round 1 — API Integration and Infrastructure Fixes

### Integration Performed

Since the OpenCode server does not serve an OpenAI-compatible `/v1/chat/completions` (uv 404), an
Arena-specific transport was added:

| File | Change |
|---|---|
| `services/model_gateway/src/arena_gateway/adapters/opencode_provider.py` | **NEW** — OpenCode server adapter. `POST /api/experimental/generate/text` + Basic auth. Reachability probe, ArenaError mappings. |
| `services/model_gateway/src/arena_gateway/factory.py` | **NEW** — Shared provider factory. Selects the `openai` / `opencode` transport via the `ARENA_PROVIDER_*` (benchmark) and `ARENA_DESIGN_*` (task design) prefixes. |
| `services/model_gateway/src/arena_gateway/runtime.py` | ModelGateway now constructs the provider through the factory (mock fallback preserved). |
| `apps/api/src/arena_api/task_design.py` | Task design now uses the factory → supports the OpenCode transport. |
| `.env.example`, `compose.yaml` | `ARENA_PROVIDER_TRANSPORT` / `ARENA_DESIGN_TRANSPORT` + additional OpenCode variables documented. |

### Bugs Found and Fixed in Round 1

1. **Model name mismatch (root cause):** the factory reads `ARENA_PROVIDER_MODEL`, but the
   environment had `ARENA_MODEL_ID` → workers failed with
   `ModelNotFoundError: mock-agent-model/mock-agent-model`. **Fix:** a legacy `ARENA_MODEL_ID`
   fallback was added.
2. **Threshold=0 bug:** `float(task.get("threshold") or DEFAULT_THRESHOLD)` — since `0.0` is
   falsy, the threshold was turning into 0.9. **Fix:** an explicit `None` check was put in place
   (`main.py`).

### Round 1 Live Test Result — 12/12 PASS

Full flow with the real LLM (separate uvicorn instance, port 8099, temporary state file):
task-design → project → spec → approval → experiment → build → run → 3 frameworks completed
(langgraph F1 1.0, crewai/openai-agents F1 0.67 — in that round the LLM step was only in review),
rankings (winner=crewai), and the event stream — all PASS.

---

## 4. Ongoing Usage

```bash
copy .env.example .env
# into .env:
#   ARENA_PROVIDER_API_KEY=<opencode-server-password>
#   ARENA_PROVIDER_TRANSPORT=opencode
#   ARENA_PROVIDER_BASE_URL=http://127.0.0.1:4096
#   ARENA_PROVIDER_MODEL=genel
#   ARENA_DESIGN_API_KEY=<opencode-server-password>
#   ARENA_DESIGN_TRANSPORT=opencode
#   ARENA_DESIGN_BASE_URL=http://127.0.0.1:4096
#   ARENA_DESIGN_MODEL=genel
run_system.bat
```

## 5. Remaining Known Gaps

- The Postgres / tool_broker / telemetry / builder services are still not connected (dead code).
- Loading `.env` via `run_system.bat` was added; in the live test the env was injected manually
  (the bat path was not separately verified by hand).
- tiktoken `o200k_base` may not be the actual tokenizer of the `genel` model → the counts are
  close estimates based on an OpenAI-class BPE; if the provider reports usage, `provider_reported`
  automatically takes precedence.
