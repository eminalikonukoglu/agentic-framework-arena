# AFA native SDK pilot

The pilot executes LangGraph `StateGraph` and Google ADK `SequentialAgent` workflows
against three public fixtures. The main AFA application continues to run its reference
workers. The pilot has an isolated Python lock so SDK dependencies stay separate
from the application environment.

## Run from the repository root

Use Python 3.12 and uv. The first run downloads the dependencies.

```bash
uv run --project benchmarks/pilot --python 3.12 --locked python -m benchmarks.pilot --repetitions 3
```

The default command uses scripted model responses. It invokes both real SDKs and the
local read-only tool. It produces measured wall-clock latency, with provider token
counts left empty. Use `--task order-lookup` to select a fixture, repeat `--task` to
select several, or use `--output` to choose a bundle directory.

For a live-provider run, set `ARENA_PROVIDER_API_KEY` and `ARENA_PROVIDER_MODEL`
in your process environment. Configure `ARENA_PROVIDER_BASE_URL` and
`ARENA_PROVIDER_TRANSPORT` for an alternate endpoint. Run with `--live` and use
a separate directory for the results. Live mode sends only the selected public
task input and tool result to the configured provider. It makes at most two model
calls per SDK, task and repetition.

```bash
uv run --project benchmarks/pilot --python 3.12 --locked python -m benchmarks.pilot --live --task doc-review --repetitions 3 --output data/live-pilot
```

## Fixtures and measurements

| Fixture | Operation | Acceptance |
|---|---|---|
| `doc-review` | Classify two contract contradictions | Exact boolean fields and values |
| `order-lookup` | Request the named read-only tool on a synthetic order | Exact order fields, values and an executed tool lookup |
| `invoice-json` | Extract typed invoice fields | Exact ID, currency and integer amounts in cents |

Each workflow has its own state. Run order alternates across repetitions. SDK imports happen
before timing. Elapsed time includes graph compilation or session setup, tool work and
model execution. Summary medians use passing runs with the denominator shown.
Per-run records retain rejected output and the fixture checks that failed. Offline
latency measures this process on the recorded host. Inspect repeated live runs
before drawing conclusions about a provider, model, or framework.

The bundle includes `runs.json`, Markdown and HTML reports, the isolated dependency
lock and the public fixtures. JSON records SDK versions, code commit, dirty checkout
status, fixture hashes and the token source. Provider responses are carried as parsed JSON
when usable. Review live outputs before sharing the bundle.

## Demo and release

Open the [interactive demo](https://eminalikonukoglu.github.io/agentic-framework-arena/).
To serve the checked-in recording locally, run
`python -m http.server 8000 --directory apps/web/public` and open
`http://localhost:8000/benchmark-demo/`. Weighting controls change the score shown in
the browser. The recording and report files remain available for inspection.

The repository CI verifies both SDKs and the demo. The Pages workflow builds a fresh
keyless recording for deployment. The CI workflow also creates a GitHub prerelease
when a `v*-preview.*` tag passes all jobs. Preview assets include the verified pilot
bundle.

## Add an adapter

Start with the [adapter kit](adapter-kit/README.md). The
[implementation plan](../../docs/plans/native-benchmark-preview.md) defines the
measurement and release criteria.
