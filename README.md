# AFA — Agentic Framework Arena

AFA is an open-source workbench for comparing agent workflow designs on your own task. Review the results against your criteria and export a selected workflow.

[Try the offline demo](#quick-start-windows) · [Framework catalog](#framework-catalog) · [Contribute](CONTRIBUTING.md)

**Current status.** The main app's ten catalog entries are refined into framework-specific worker code by a build-time agent (and audited by a domain-expert agent) whenever the design provider is configured; every candidate can then be executed through **its own real framework SDK** (LangGraph's graph engine, CrewAI Flows, mastra Workflows, …) via isolated per-framework bridges. The offline app uses a deterministic mock model. All ten workers run inside isolated OCI images (default backend since 2026-12-03, [ADR-0004](docs/adr/0004-runtime-isolation-versioned-oci.md)); the separate native SDK pilot runs LangGraph and Google ADK on three public tasks with scripted model responses or an explicitly configured live provider.

[Open the interactive pilot demo](https://eminalikonukoglu.github.io/agentic-framework-arena/) · [Run the native SDK pilot](benchmarks/pilot/README.md) · [Read the benchmark plan](docs/plans/native-benchmark-preview.md)

![Concept diagram of the AFA workflow](images/AFA-10-GitHub-Visuals/01-architecture.png)

*Concept artwork illustrating the intended workflow.*

## How it works

1. The task is described in natural language (or imported); ambiguities are resolved
   with clarifying questions and locked into an approved task spec. Approval is
   explicitly an **acceptance-criteria sign-off**: the criteria are summarized,
   confirmed, hashed into the spec, and re-verified when the experiment opens.
2. The experiment prepares a reference worker for each selected catalog entry, and
   an agent refines each one into framework-specific worker code grounded in the
   approved requirements; a second, domain-expert agent then reviews every
   candidate against those requirements (one repair round on blockers).
3. All candidates run with the same model, data, tools, and budget.
4. Quality, latency, tokens, and reliability are measured; candidates that pass the
   hard criteria are ranked with the user's weights.
5. The selected workflow can be exported as a standalone project.

### Guiding rules

- **Single repo** — upstream framework repos are not cloned into the workspace.
- **One API key, one model** — planning, code generation, all pipelines, and
  evaluation hit the same model; no hidden fallbacks.
- **Metric provenance** — reference-worker scores describe the selected
  simulation. Catalog capability declarations describe upstream frameworks.

## Architecture

```
apps/            User-facing applications
  api/           FastAPI control plane (experiments, runs, rankings, exports)
  web/           React + Vite web UI (5 pages: Task Pipeline → Arena → Comparison Lab → Framework Hub → Export)
  cli/           arena-cli command-line interface
services/        Domain services (pure-Python packages, src layout)
  experiment_controller/  Experiment lifecycle & orchestration
  model_gateway/          Single-provider LLM gateway, budget, usage ledger
  tool_broker/            Shared tool broker with ACL checks
  builder/                Clarifier, security watchdog, coding harness
  telemetry/              Idempotent event store
  evaluation/             Hard-gate evaluation engine
  recommendation/         Weighted, eligibility-gated ranking
  artifact_exporter/      Secret-free standalone project export
packages/        Shared libraries
  kernel/                 arena_kernel: ULID, clock, errors, hashing, log redaction
  contracts/              arena_contracts: schemas, usage records, protocol types
  worker-sdk/             arena_worker_sdk: stdio JSONL WorkerProtocol
  shared-tool-sdk/        arena_tool_sdk: ToolContract wrappers + ACL
runtimes/        One worker skeleton per framework (10 total), each with a manifest
registry/        framework-catalog.yaml (the 10-framework catalog)
```

The control plane never imports framework code; framework code lives only under
`runtimes/<id>/` and talks to the platform exclusively through `WorkerProtocol`.

> **Honest status note:** `services/experiment_controller`, `services/tool_broker`
> and `services/telemetry` exist as tested domain packages but are not yet wired
> into the control plane — orchestration, evaluation and event persistence live in
> `apps/api` today. `make contracts` GENERATES typed Python/TypeScript
> contracts from the JSON Schemas (`scripts/generate_contracts.py`, drift-locked
> by tests; see ADR-0013). The database archive (SQLAlchemy schema +
> `ARENA_DATABASE_URL`/`DATABASE_URL`) mirrors terminal experiments to a
> queryable store (SQLite tested end-to-end; PostgreSQL driver optional and not
> required for local runs). Worker isolation is real: every framework worker runs
> in its own OCI image (default backend, [ADR-0004](docs/adr/0004-runtime-isolation-versioned-oci.md))
> — remaining honest gaps are the local-only registry, non-SPDX SBOM records and
> `declared` (not platform-verified) capability claims.

## Quick start (Windows)

Prerequisites: **Python 3.12+** (a real interpreter — not the Microsoft Store stub),
**Node 24**, and [uv](https://docs.astral.sh/uv/).

Three steps from a fresh clone:

```bat
:: 1) Install dependencies (uv creates .venv from uv.lock)
pip install uv
python -m uv sync --locked

:: 2) Configure your provider — interactive wizard picks one of 7 transports,
::    writes ARENA_PROVIDER_* and ARENA_DESIGN_* into .env, then verifies the
::    provider with one live test call ("OK"):
uv run --package arena-cli arena setup
::    Non-interactive alternative:
uv run --package arena-cli arena setup --transport openai --api-key sk-... --model gpt-4o-mini
::    Re-verify the current .env anytime (CI/doctor-friendly):
uv run --package arena-cli arena setup --check

:: 3) Run — the script verifies dependencies and waits for API health first
run_system.bat
```

Step 3 without the batch script: `python -m uvicorn ...` equivalent is the
supervised launcher `python scripts\supervise_api.py` (API on `:8080`) plus the
web UI (`cd apps\web && npm run dev -- --host 127.0.0.1 --port 3000`);
`run_system.bat` wires both, plus PYTHONPATH and dependency checks, for you.

### Providers

Pick any of the 7 supported transports in `arena setup`; full env-var matrix,
key sources, subscription prerequisites (`codex login` / `claude login`) and
pricing notes live in [docs/providers.md](docs/providers.md):

| Transport | Kind | Example model | Needs |
|---|---|---|---|
| `openai` | API key | `gpt-4o-mini` | platform.openai.com key |
| `anthropic` | API key | `claude-sonnet-4-5` | console.anthropic.com key |
| `gemini` | API key | `gemini-2.5-pro` | Google AI Studio key |
| `chatgpt-subscription` | Subscription (OAuth) | `gpt-4.1` | ChatGPT session token file |
| `codex-subscription` | Subscription (OAuth) | `gpt-4.1` | `codex login` → `~/.codex/auth.json` |
| `claude-subscription` | Subscription (OAuth) | `claude-sonnet-4-5` | `claude login` → `~/.claude/.credentials.json` |
| `opencode` | Local server | *(server default)* | local OpenCode server + password |

`arena doctor` prints a compact OK/FAIL table for `.env`, API `/healthz`+`/readyz`,
web port 3000, LLM endpoint reachability and the framework skeletons.

`run_system.bat` loads `.env`, wires up `PYTHONPATH` for every local package,
ensures `.venv` exists (it runs `uv sync` for you on a fresh clone), starts the API
on `http://localhost:8080` and the web UI on `http://localhost:3000`, **waits for
`/healthz` to answer 200**, and only then opens the browser. If the API never turns
healthy you get an error banner pointing at `logs\api.log` instead of a
false-success message.

In the web UI, open **Task Pipeline**, choose **Load Demo Task**, and follow the
task approval and execution steps. The demo exercises the workflow from sample
documents to comparison and export. Results describe the reference simulation.

Key environment variables (see [.env.example](.env.example) for the full list;
put real values in your local `.env`, never in the repo):

- `ARENA_PROVIDER_API_KEY` — benchmark model credential. When set, workers call the
  real model; when empty they run against the deterministic offline mock.
- `ARENA_PROVIDER_TRANSPORT` — one of 7 transports (`openai` default; see the
  provider table above and [docs/providers.md](docs/providers.md)).
- `ARENA_MODEL_ID` — the single model all pipelines share (e.g. `gpt-4o-mini`).
- `ARENA_DESIGN_API_KEY` / `ARENA_DESIGN_MODEL` — optional key for AI-assisted task
  design, agent-driven question/criteria review, framework-specific worker
  production during build, and the domain-expert review pass; falls back to
  built-in templates when unset.
- `ARENA_STATE_FILE` — control-plane state file (default `./data/arena_state.json`).
- `ARENA_SDK_EXECUTION` — `auto` (default): all ten framework candidates run
  through their own real SDK bridge when the per-framework probe succeeds
  (9 Python venvs + the mastra Node bridge), otherwise the
  run honestly falls back to the reference path (`sdk.fallback` event);
  `off` disables the SDK path entirely.
- `ARENA_SDK_BACKEND` — `oci` (default, 2026-12-03): SDK runs execute inside
  the isolated worker image; `venv` keeps runs in the pinned bridge venvs
  (see the isolated-images section below).
- `ARENA_RUN_TOKEN_BUDGET` — per-run token budget enforced by the live
  TokenBudgetManager (default 100000, `0` disables; overruns fail loudly).
- `ARENA_MODEL_PRICES` — optional JSON overriding the built-in price catalog
  (costs are labeled `catalog_estimate`; mock usage keeps cost `null`).
- `ARENA_LOG_FILE` — durable JSONL log sink (secrets redacted before write).
- `ARENA_DATABASE_URL` (or `DATABASE_URL`) — optional experiment archive
  (SQLite/PostgreSQL via SQLAlchemy). Off by default; `/readyz` reports it.

### Docker Compose alternative

```bash
docker compose --profile core up -d --build
# API: http://localhost:8000 - Web UI: http://localhost:3000
```

This starts PostgreSQL, the API, the web UI, and an OTel collector. Reference
workers execute inside the API process; real-SDK runs use the isolated
per-framework OCI images from ADR-0004 (built with
`scripts/build_worker_image.ps1`), not the Compose sandbox. With this stack the
API's `DATABASE_URL` enables the experiment archive (terminal experiments +
candidate metric summaries mirrored to PostgreSQL); locally without Compose the
archive stays off unless you set `ARENA_DATABASE_URL` yourself. If port 5432 is
taken by another project, override the host port with `ARENA_PG_PORT` (e.g.
5433) — the arena's own test container (`arena-pg`) uses this pattern user-level
via Docker, no admin required.

## Model gateway: transports & token counting

The full transport matrix (env vars, credential sources, subscription
prerequisites, pricing notes) lives in [docs/providers.md](docs/providers.md).

- **OpenAI transport (default):** an OpenAI-compatible `/chat/completions` endpoint.
  Configure with `ARENA_PROVIDER_BASE_URL` and `ARENA_MODEL_ID`.
- **OpenCode transport:** when the platform credential lives inside an
  [OpenCode](https://opencode.ai) server instead of being handed to the arena,
  set `ARENA_PROVIDER_TRANSPORT=opencode` to route completions through the
  server's one-shot generate endpoint with HTTP Basic auth (the API key is the
  server password; optional extras: `ARENA_PROVIDER_OPENCODE_USER`,
  `ARENA_PROVIDER_OPENCODE_PROVIDER_ID`).
- **Exact token usage (ADR-0006):** the canonical usage ledger in the model gateway
  records provider-reported tokens for every physical LLM call — no estimates.
  When a provider does not report usage, tokens are *derived* with
  [tiktoken](https://github.com/openai/tiktoken) (`o200k_base` BPE encoding)
  over the exact wire payload, degrading to a heuristic only if tiktoken is
  unavailable.

## Running tests

PowerShell:

```powershell
$paths = @(
  "packages\kernel\src",
  "packages\contracts\python\src",
  "packages\worker-sdk\python\src",
  "packages\shared-tool-sdk\src",
  "services\experiment_controller\src",
  "services\model_gateway\src",
  "services\tool_broker\src",
  "services\builder\src",
  "services\telemetry\src",
  "services\evaluation\src",
  "services\recommendation\src",
  "services\artifact_exporter\src",
  "apps\api\src",
  "apps\cli\src"
)
$env:PYTHONPATH = ($paths -join ";")
python -m pytest tests packages services apps -q
```

The `PYTHONPATH` is required because the packages use a `src` layout without a
single editable root install. `run_system.bat` sets the same value for you.

Other useful commands: `make lint` (ruff + mypy), `make format`, `make contracts`
(generates typed Python/TypeScript contracts from the JSON Schemas, drift-locked by tests).

## Isolated worker images (ADR-0004)

All ten framework workers run inside isolated OCI images, built user-level
with Docker (no admin required), and are pushed to a **local OCI registry**
(`arena-registry`, `127.0.0.1:5555`, registry:2) — the manifests'
`image_digest` fields carry the real pushed digests and `lockfile_sha256` pins
each bridge lockfile (`uv.lock` for the nine Python venv bridges,
`package-lock.json` for the mastra Node bridge). mastra (TypeScript) runs
through its own Node bridge (`benchmarks/bridges/mastra/node_bridge.mjs`),
which speaks the same stdin-JSON → JSONL protocol as the Python bridges; its
image installs the pinned `@mastra/core` with `npm ci` against the committed
lockfile (no lockless fallback).

```powershell
powershell -File scripts/build_worker_image.ps1   # builds all 10 images
python scripts/record_image_sbom.py               # writes artifacts/oci/*.sbom.json
python -m pytest tests/oci -q                     # isolation + e2e proofs (honest skips)
```

**Since 2026-12-03 the default backend is `oci`**: runs execute inside the
isolated image and the run record reports `execution_mode: "sdk-oci"` (image
id + isolation flags included). Isolated containers have **no network**, so
model calls are honestly labeled `usage_source: mock`; when Docker or the
image is unavailable the run falls back to the venv path with a note and is
never mislabeled as `sdk-oci` (that fallback is what makes the default safe —
`tests/api/test_container_executor.py`). Set `ARENA_SDK_BACKEND=venv` to keep
runs in the pinned pilot venv (`execution_mode: "sdk"`) instead. An indicative
measurement (`artifacts/oci/backend_overhead.json`, single machine, langgraph
× 3, mock provider) showed no wall-time penalty for the container path
(median ~4.7 s vs ~17.3 s for venv) — this is a decision input, not a
benchmark claim. Honest scope: the registry is still local (an authenticated
remote registry + CI push is separate work) and SBOM records are honest
pip/npm inventories, not SPDX/CycloneDX documents.

## Framework catalog

![Framework race — who builds the best agent pipeline?](images/AFA-10-GitHub-Visuals/02-framework-race.png)

*Concept artwork for the ten-entry catalog.*

| Framework | Upstream language | Upstream paradigm |
|---|---|---|
| [LangGraph](https://github.com/langchain-ai/langgraph) | Python | State / graph |
| [Google ADK](https://github.com/google/adk-python) | Python | Hierarchical agents / workflow |
| [Microsoft Agent Framework](https://github.com/microsoft/agent-framework) | Python | Agent / executor / workflow |
| [OpenAI Agents SDK](https://github.com/openai/openai-agents-python) | Python | Agent loop / handoff |
| [CrewAI](https://github.com/crewAIInc/crewAI) | Python | Crew / role / task / flow |
| [Agno](https://github.com/agno-agi/agno) | Python | Agent / Team / Workflow |
| [Pydantic AI](https://github.com/pydantic/pydantic-ai) | Python | Typed agent / dependency / graph |
| [LlamaAgents](https://github.com/run-llama/llama-agents) | Python | Event-driven async workflow |
| [Smolagents](https://github.com/huggingface/smolagents) | Python | Code / tool-calling agent |
| [Mastra](https://github.com/mastra-ai/mastra) | TypeScript | Agent / workflow |

## Visual tour

These concept images show illustrative scores, timing, and costs.

| Live comparison concept | Benchmark lab concept |
|---|---|
| ![Live comparison](images/AFA-10-GitHub-Visuals/04-live-comparison.png) | ![Benchmark lab](images/AFA-10-GitHub-Visuals/07-benchmark-lab.png) |

| Recommendation and export concept |
|---|
| ![From comparison to recommendation](images/AFA-10-GitHub-Visuals/09-recommendation.png) |

## Project documentation

| Document | Contents |
|---|---|
| [Technical Development Plan](docs/plans/technical-development-plan.md) | Product requirements, architecture, data model, API, telemetry, evaluation, acceptance tests — *what and why* |
| [Build Plan](docs/plans/build-plan.md) | Phase-by-phase implementation order, work packages, engineering standards, CI/CD — *how and in which order* |
| [Live Test Report](docs/plans/live-test-report.md) | Notes from a live end-to-end run |

Every document above is also available in Turkish under [`docs/plans/tr/`](docs/plans/tr/).

## Roadmap

| Phase | Name | Target |
|---|---|---|
| F0 | Foundation — repo, contracts, CI | `v0.1.0` |
| F1 | Single Model Core — gateway, budget, usage ledger | `v0.2.0` |
| F2 | Pilot runtimes — LangGraph + Google ADK | `v0.3.0` |
| F3 | Builder & requirements | `v0.4.0` |
| F4 | Telemetry, evaluation & recommendation | `v0.5.0` |
| F5 | Five-runtime alpha | `v0.6.0` |
| F6 | Ten-runtime beta | `v0.7.0` |
| F7 | Release hardening — first complete release | `v1.0.0` |
| F8 | Plugins | `v1.1.0` |

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for contribution rules and
[SECURITY.md](SECURITY.md) for reporting vulnerabilities.

## License

[MIT](LICENSE)
