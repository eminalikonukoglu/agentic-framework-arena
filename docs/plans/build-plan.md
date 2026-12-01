# Build Plan — Agentic Framework Arena

> A phase-by-phase implementation plan describing **in which order, to which engineering standards, and through which acceptance gates** the product defined in the Technical Development Plan is to be built.

**Document:** Build (construction) plan — implementation order, work packages, engineering standards, traceability
**Version:** 1.0
**Date:** 24 November 2026
**Source:** [Technical Development Plan](./technical-development-plan.md) — referred to in this document as **TDP §x.y**
**Status:** Pre-implementation plan. The files, commands, services, and tables named here have not been written yet. No calendar or duration estimates are given (TDP §18.1).

---

## Contents

0. [How to use this document](#0-how-to-use-this-document)
1. [Engineering principles and standards](#1-engineering-principles-and-standards)
2. [Target repository structure](#2-target-repository-structure)
3. [Phase map](#3-phase-map)
4. [Phase 0 — Foundation](#4-phase-0--foundation)
5. [Phase 1 — Single Model Core](#5-phase-1--single-model-core)
6. [Phase 2 — Pilot runtimes (LangGraph + Google ADK)](#6-phase-2--pilot-runtimes-langgraph--google-adk)
7. [Phase 3 — Builder and requirements](#7-phase-3--builder-and-requirements)
8. [Phase 4 — Telemetry, evaluation and recommendation](#8-phase-4--telemetry-evaluation-and-recommendation)
9. [Phase 5 — Five-runtime alpha](#9-phase-5--five-runtime-alpha)
10. [Phase 6 — Ten-runtime beta](#10-phase-6--ten-runtime-beta)
11. [Phase 7 — Release hardening (V1)](#11-phase-7--release-hardening-v1)
12. [Phase 8 — Plugins](#12-phase-8--plugins)
13. [Runtime addition recipe](#13-runtime-addition-recipe)
14. [Tracking and traceability matrices](#14-tracking-and-traceability-matrices)
15. [CI/CD evolution](#15-cicd-evolution)
16. [Risks and mitigation](#16-risks-and-mitigation)
17. [Getting started: first PR sequence](#17-getting-started-first-pr-sequence)
18. [Glossary](#18-glossary)

---

## 0. How to use this document

- **The TDP tells you the "what and why"; this document tells you the "how and in which order."** If they conflict, the product decisions in the TDP (D01–D12, TDP §1.3) take precedence. Technical choices in this document (library, protocol, directory) are changed only via an ADR.
- **Identity system:**

  | Prefix | Meaning | Source |
  |---|---|---|
  | `F0`–`F8` | Phase | This document §3 |
  | `F3.7` | Intra-phase work package | This document §4–§12 |
  | `E01`–`E14` | Epic | TDP §18.2 |
  | `AC01`–`AC28` | V1 acceptance test | TDP §18.3 |
  | `D01`–`D12` | Immutable product decision | TDP §1.3 |
  | `ADR-NNN` | Architecture decision record | `docs/adr/` |

- **Every phase is written with the same template:** Purpose · Prerequisites · Scope / out of scope · Work packages · Technical design notes · Tests · Exit gate · Risks.
- **Phase gate rule:** A phase does not close until every item on its exit gate is satisfied. Work on the next phase may start in parallel, but no change merged into `main` may turn the gate tests of a closed phase red.
- **Work package = one or a few PRs.** The "Acceptance" column in the work-package tables defines the tests that must be present in that package's PRs.

---

## 1. Engineering principles and standards

### 1.1 Architectural principles

1. **Framework-independent control plane (ADR-001).** No code under `apps/`, `services/`, or `packages/` may import any of the 10 compared frameworks. Framework code lives only inside `runtimes/<id>/` and in its own image. The rule is enforced in CI by an `import-linter` contract.
2. **Ports & adapters (hexagonal).** Every service consists of the following layers, and the direction of dependencies always points inward:

   ```text
   api  ──►  application  ──►  domain
    │            │
    └──► adapters ──► ports (Protocol)  ◄── application
   ```

   - `domain`: pure business rules; no I/O, clock, randomness, or framework.
   - `application`: use cases (`ApproveSpec`, `ReserveBudget`); operates through the ports.
   - `ports`: `typing.Protocol` interfaces (`ProviderAdapter`, `LedgerRepository`, `Clock`).
   - `adapters`: concrete implementations such as Postgres, LiteLLM, Docker, OTel.
   - `api`: FastAPI routers and DTO mapping; contains no business rules.
   - `main.py`: composition root — dependencies are wired only here.
3. **Contracts are the single source of truth (ADR-013).** Python and TypeScript types are **generated** from the JSON Schema files under `packages/contracts/schemas/`. There are no hand-copied DTOs. The freshness of generated code is verified in CI.
4. **Modular monolith + security-boundary services (ADR-016).** Task Studio, Experiment Controller, Evaluation, Recommendation, and Exporter run as libraries inside the same API process. Model Gateway, Tool Broker, Runtime Manager, and Telemetry Processor are separate processes/containers, because their authorization and security boundaries differ (secrets, Docker socket, sandbox network).
5. **Immutable experiment records.** The approved spec, frozen candidate, run result, and usage records are append-only. A change means a new revision (TDP §4.2, §8.5).
6. **Never fabricate what was not measured.** The distinction `measured / provider_reported / derived / estimated / unsupported / unknown` is carried into the type system as an enum. `None`, `0`, and `unknown` are never used interchangeably (TDP §10.2).
7. **Fail closed.** Unclear policy, missing capability, unreachable gateway, or evaluator → `blocked`/`partial`. There is no model fallback in any layer (D04, TDP §16.2).

### 1.2 Clean code rules

| Rule | Application | Enforced by |
|---|---|---|
| Intent-revealing names | No abbreviations: `reserve_budget`, `usage_ledger`; booleans use `is_/has_/can_` | Review, ruff `N` |
| Single responsibility | A function does one thing; cyclomatic complexity ≤ 10 | ruff `C901` |
| Type safety | Python `mypy --strict`; TS `strict: true`; `Any`/`any` only with a justified comment | mypy, tsc, typescript-eslint |
| Pure domain | No I/O in the domain; `Clock`, `IdGenerator`, `Random` injected as ports | import-linter |
| Error handling | Domain errors are `ArenaError` subclasses + catalog codes; `except Exception` only in boundary layers | ruff `BLE`, `TRY` |
| No magic numbers | Limits come from settings or the TaskSpec; constants named and declared `Final` | ruff `PLR2004` |
| Comments explain the "why" | Google-style docstrings on the public API; no "what" comments | ruff `D` |
| TODO discipline | Only in the `TODO(#issue)` form | ruff `TD`, `FIX` |
| Mandatory timeouts | Explicit timeout on every external call; no blocking I/O on the async path | ruff `ASYNC`, review |
| Secret hygiene | No real keys in code or tests; a log processor performs redaction | gitleaks, test |
| Structured logging | structlog JSON; event names in dot.case; `correlation_id` mandatory | test |
| Early return | Guard clauses instead of deeply nested `if`s | Review |
| Immutable data | Domain models are `frozen=True` Pydantic/dataclass | Review |
| New dependency | Justification + license in the PR description; a copyleft license requires an ADR | dependency-review |

### 1.3 Languages and toolchain

| Area | Choice | Notes |
|---|---|---|
| Python | 3.12 (control plane) | 3.12/3.13 in runtime images depending on framework support |
| Python packaging | uv workspace | Each runtime is a **separate** uv project with its own `uv.lock`; not a workspace member (D08) |
| Python lint/format | ruff (lint + format) | One tool, one configuration (`pyproject.toml`) |
| Python typing | mypy `--strict` | Pydantic plugin enabled |
| Python tests | pytest, pytest-asyncio, hypothesis, testcontainers | Postgres integration tests run against a real container |
| Node | Node.js 24 LTS, pnpm workspace | The Mastra runtime is outside the workspace, with its own `pnpm-lock.yaml` |
| Web | TypeScript strict, Vite, React, React Router, TanStack Query, Tailwind + shadcn/ui, @xyflow/react, Apache ECharts | TDP §3 |
| TS lint/format | ESLint (typescript-eslint, eslint-plugin-boundaries) + Prettier | |
| TS tests | Vitest, Testing Library, Playwright | |
| API | FastAPI, Pydantic v2, pydantic-settings | |
| Database | PostgreSQL 17, SQLAlchemy 2 (async), Alembic, psycopg 3 | SQLite only for unit-test convenience (TDP §14.1) |
| Logging | structlog | JSON output, redaction processor |
| Telemetry | OpenTelemetry SDK (Python/JS), OTel Collector contrib, Grafana Tempo, Prometheus | GenAI semconv version pinned in the manifest |
| Containers | Docker Engine + Compose v2 | Hardened profile: gVisor `runsc` |
| Security | gitleaks, Trivy, Syft (SBOM), cosign, pip-audit, `pnpm audit` | |
| Architecture rules | import-linter (Python), eslint-plugin-boundaries (TS) | |
| Code generation | datamodel-code-generator, json-schema-to-typescript, openapi-typescript | |
| Git hooks | pre-commit | ruff, mypy (changed packages), prettier, eslint, gitleaks, commit message check |
| Task runner | `Makefile` (TDP §15) | `scripts/` equivalents that do not require `make` on Windows |
| Dependency updates | Renovate | Grouping: control plane / web / each runtime separately |

Library versions are not pinned in this table; lockfiles and Renovate manage them.

### 1.4 Naming conventions

| Item | Format | Example |
|---|---|---|
| Framework ID | kebab-case | `google-adk`, `llama-agents` |
| Python distribution / import name | `arena-<name>` / `arena_<name>` | `arena-gateway` / `arena_gateway` |
| TS package | `@arena/<name>` | `@arena/contracts` |
| Service directory | snake_case (TDP §15) | `services/model_gateway` |
| Web page directory | kebab-case | `src/pages/task-studio` |
| Event type | `group.action` (dot.case) | `llm.usage`, `candidate.frozen` |
| DB table / column | snake_case; plural tables | `model_requests.usage_source` |
| REST path | `/v1/<plural-resource>`; kebab-case | `/v1/settings/model-connection` |
| Resource ID | Type prefix + ULID | `exp_01JDX…`, `run_01JDX…`, `evt_01JDX…` |
| Environment variable | `ARENA_<SERVICE>_<NAME>` | `ARENA_GATEWAY_REQUEST_TIMEOUT_MS` |
| Error code | `DOMAIN_REASON` (UPPER_SNAKE) | `GATEWAY_MODEL_OVERRIDE_DENIED` |
| Field with a unit | Unit inside the name | `timeout_ms`, `size_bytes`, `max_seconds` |
| Git branch | `<type>/<phase>-<topic>` | `feat/f1-budget-reservation` |

### 1.5 Test strategy

| Layer | Location | Coverage | When it runs |
|---|---|---|---|
| Unit | `<package>/tests/unit/` | Domain, pure functions, state machine | Every PR |
| Integration | `<package>/tests/integration/` | Postgres (testcontainers), HTTP, Docker | Every PR |
| Contract | `tests/contract/` | JSON Schema compliance, OpenAPI, worker protocol | Every PR |
| Worker conformance | `tests/contract/worker_conformance/` | Same suite across 10 runtimes | `runtime-matrix` |
| Security | `tests/security/` | Egress, file system, traversal, redaction, model override | Fast subset every PR; full suite nightly |
| Benchmark integrity | `tests/benchmark_integrity/` | Metric, statistics, ranking golden fixtures | Every PR |
| E2E | `tests/e2e/` | Playwright + compose, end-to-end experiment | `main` and release |

- **Golden fixtures** (`tests/fixtures/golden/*.json`) pin the expected metric/ranking outputs. Changing them requires separate approval via CODEOWNERS.
- **Coverage thresholds:** domain packages ≥ 90% lines; metric, statistics, ranking, and usage calculations ≥ 95% branches; overall ≥ 80%. A PR that lowers a threshold is red.
- **Real LLM:** the CI default is the deterministic `MockProvider`. Real-model tests run only nightly/manually and on a budget; secrets are never given to fork PRs (TDP §18.4).
- **Property-based testing:** state machine transitions, budget reservation, interval union, and normalization are tested with hypothesis.

### 1.6 Git workflow and versioning

- **Trunk-based:** `main` is protected (mandatory review, green CI, linear history). Branches are short-lived.
- **Conventional Commits:** scope = package or service. Examples: `feat(gateway): reject model override with 403`, `fix(telemetry): dedupe usage events by request_id`.
- **PR rules:** one logical change; target ≤ ~400 lines of diff; PR template (purpose, TDP reference, test evidence, security impact); at least one approval; squash merge.
- **SemVer and phase tags:**

  | Phase | Tag | Meaning |
  |---|---|---|
  | F0 | `v0.1.0` | Skeleton and contracts |
  | F1 | `v0.2.0` | Single-model core |
  | F2 | `v0.3.0` | Two runtimes |
  | F3 | `v0.4.0` | Builder |
  | F4 | `v0.5.0` | Telemetry + evaluation |
  | F5 | `v0.6.0` | Alpha (5 runtimes) |
  | F6 | `v0.7.0` | Beta (10 runtimes) |
  | F7 | `v1.0.0` | First completed product release |
  | F8 | `v1.1.0` | Plugins |

- **CHANGELOG:** Keep a Changelog format; every user-visible PR adds a line under `Unreleased`.
- **GitHub organization:** Milestone = phase. Label set: `phase:F0…F8`, `epic:E01…E14`, `prio:P0|P1`, `area:<service>`, `type:feat|fix|docs|chore|security`.

### 1.7 General Definition of Done

For every work package:

- [ ] Code, tests, type check, and lint green.
- [ ] Public interfaces have docstrings; the package `README.md` is up to date.
- [ ] If a contract changed: schema version bumped, code regenerated, compatibility test passing.
- [ ] If the new behavior emits events: added to the event dictionary (`packages/contracts/schemas/events/`).
- [ ] Security impact assessed against the TDP §16.1 threat table; a `tests/security/` test added if needed.
- [ ] Relevant AC test added or updated.
- [ ] CHANGELOG line added.
- [ ] If an architectural choice was made, an ADR was written.

---

## 2. Target repository structure

The tree in TDP §15 is the baseline. Additions clarified during construction are marked `(+)`.

```text
agentic-arena/
├── README.md
├── LICENSE
├── CONTRIBUTING.md
├── SECURITY.md
├── CODE_OF_CONDUCT.md                (+)
├── CHANGELOG.md
├── .editorconfig                     (+)
├── .gitattributes                    (+)
├── .gitignore
├── .env.example
├── .pre-commit-config.yaml           (+)
├── renovate.json                     (+)
├── pyproject.toml                    (+) uv workspace root, ruff/mypy/pytest settings
├── uv.lock                           (+)
├── package.json                      (+) pnpm workspace root
├── pnpm-workspace.yaml               (+)
├── tsconfig.base.json                (+)
├── compose.yaml
├── Makefile
├── apps/
│   ├── web/                          React + TS (10 pages, TDP §13)
│   ├── api/                          FastAPI control plane (modular monolith entry point)
│   └── cli/                          (+) `arena` CLI (Typer); API client only
├── services/
│   ├── task_studio/
│   ├── experiment_controller/
│   ├── builder/                      clarifier, architect, specialists, knowledge_base,
│   │                                 coding_harness, reviewer, repair
│   ├── runtime_manager/
│   ├── model_gateway/
│   ├── tool_broker/
│   ├── telemetry/                    adapters, event_processor, usage_ledger,
│   │                                 aggregators, exporters
│   ├── evaluation/
│   ├── recommendation/
│   └── artifact_exporter/
├── runtimes/                         10 frameworks; each an independent project (§2.2)
├── registry/
│   ├── framework-catalog.yaml
│   ├── releases/
│   └── update_manager/
├── packages/
│   ├── contracts/
│   │   ├── schemas/                  (+) JSON Schema — single source of truth
│   │   ├── python/                   (+) generated `arena_contracts`
│   │   └── typescript/               (+) generated `@arena/contracts`
│   ├── kernel/                       (+) `arena_kernel`: ids, clock, errors, logging, settings, hashing
│   ├── worker-sdk/
│   │   ├── python/                   (+)
│   │   └── typescript/               (+) for Mastra
│   └── shared-tool-sdk/
├── benchmarks/
│   ├── fixtures/
│   ├── tasks/
│   ├── evaluators/
│   └── fault_injection/
├── plugins/
│   ├── sdk/
│   └── example-custom/
├── infra/
│   ├── otel/
│   ├── tempo/
│   ├── prometheus/
│   ├── postgres/
│   └── sandbox/
├── scripts/                          (+) platform-independent equivalents of the Makefile targets
├── tests/
│   ├── contract/
│   ├── security/
│   ├── benchmark_integrity/
│   ├── e2e/
│   └── fixtures/golden/              (+)
├── docs/
│   ├── architecture/
│   ├── adr/
│   ├── getting-started/
│   └── framework-guides/
├── docs/plans/                         planning documents (this file and the TDP)
└── .github/
    ├── workflows/                    ci.yml, runtime-matrix.yml, release.yml, security.yml
    ├── ISSUE_TEMPLATE/               (+)
    ├── PULL_REQUEST_TEMPLATE.md      (+)
    └── CODEOWNERS                    (+)
```

**Test placement:** Unit and integration tests live inside the respective package (`services/<name>/tests/`), so each package is testable on its own. The root `tests/` contains only cross-package tests (contract, security, benchmark integrity, e2e). For this reason, the root `tests/unit` and `tests/integration` directories from TDP §15 have been moved into the packages.

### 2.1 Python service internal structure template

All `services/*` follow the same skeleton. Example: Model Gateway.

```text
services/model_gateway/
├── pyproject.toml                    # distribution: arena-gateway
├── README.md                         # responsibilities, boundaries, ports, configuration
├── src/arena_gateway/
│   ├── __init__.py
│   ├── domain/                       # model lock, budget rules, usage calculations (pure)
│   ├── application/                  # HandleModelRequest, ReserveBudget, SettleUsage
│   ├── ports/                        # ProviderAdapter, LedgerRepository, Clock (Protocol)
│   ├── adapters/                     # litellm_provider.py, mock_provider.py, postgres_ledger.py
│   ├── api/                          # FastAPI routers, DTO mapping
│   ├── settings.py                   # pydantic-settings, ARENA_GATEWAY_* variables
│   └── main.py                       # composition root
└── tests/
    ├── unit/
    └── integration/
```

The `import-linter` contract enforces the following layer order for every service: `api → application → domain`, `adapters → ports`; `domain` imports neither internal layers nor any I/O library.

### 2.2 Runtime directory template

```text
runtimes/langgraph/
├── README.md                         # native paradigm, coverage, known limits
├── Dockerfile                        # non-root, pinned base digest, multi-stage build
├── manifest.yaml                     # TDP §6.2; placeholders are filled in by the build
├── pyproject.toml                    # only this framework + arena-worker-sdk
├── uv.lock                           # lock specific to this runtime
├── worker/
│   ├── main.py                       # worker-sdk entrypoint; RunSpec → native execution
│   └── telemetry_mapper.py           # native event → ArenaEvent
├── skeleton/                         # hand-written, verified native starter project
├── specialist/                       # specialist agent prompt pack (versioned, §7 F3.8)
│   ├── system.md
│   ├── primitives.yaml               # list of allowed native primitives
│   └── native-evidence.yaml          # native-usage evidence demanded by the static gate
├── examples/                         # reference list of version-compatible official examples
└── tests/
    ├── smoke/
    └── capability/                   # a test for every `verified` capability in the manifest
```

The specialist prompt pack is kept in the runtime directory; `services/builder/specialists/` contains only the framework-independent specialist engine. This way, adding a new runtime or plugin does not change the core code (F8 gate).

### 2.3 Out-of-repo working data

User data is not written into the repository tree; it is kept under `ARENA_DATA_DIR` (default `./data`, listed in `.gitignore`):

```text
data/
├── secrets/                          # master key (0600), encrypted connection secrets
├── postgres/                         # compose volume
├── artifacts/sha256/<ab>/<hash>      # content-addressed artifact store
├── docs-snapshots/<framework>/<version>/
├── spool/                            # telemetry staging queue
└── projects/<id>/experiments/<id>/candidates/<id>/attempts/<n>/
```

### 2.4 Deployment view

| Component | Process / container | Networks | Privileges |
|---|---|---|---|
| web | `web` | control | — |
| api (+ task_studio, experiment_controller API, evaluation, recommendation, exporter) | `api` | control | DB read/write; **no** Docker socket |
| controller job worker | `controller` | control | Job queue |
| runtime_manager | `runtime-manager` | control, sandbox | Limited Docker API access (sole authorized service) |
| model_gateway | `gateway` | sandbox, egress | Secret decryption; egress to the provider |
| tool_broker | `tool-broker` | sandbox | Read-only dataset, artifact writes |
| telemetry processor | `telemetry` | control, sandbox | Event writes |
| otel-collector | `otel-collector` | control, sandbox | — |
| postgres | `postgres` | control | — |
| tempo, prometheus | `observability` profile | control | — |
| framework workers | ephemeral containers | sandbox only (`internal: true`) | No secrets; non-root; read-only rootfs |

Port publishing is bound to `127.0.0.1` only (TDP §16.2). The `sandbox` network is closed to the internet; a worker can reach only the gateway, tool broker, and collector.

---

## 3. Phase map

| Phase | Name | Purpose | Epics | ACs closed | Tag |
|---|---|---|---|---|---|
| F0 | Foundation | Repo, contracts, state machine, job queue, CI, compose | E01, E12 | — (basis) | `v0.1.0` |
| F1 | Single Model Core | Secrets, model probe, gateway, policy, budget, usage ledger, tool broker | E03, E04 | AC03, AC12 (mock), AC26 (partial) | `v0.2.0` |
| F2 | First runtimes | Worker SDK, runtime manager, registry, LangGraph + ADK | E02, E04 | AC04 (partial), AC23 | `v0.3.0` |
| F3 | Builder & requirements | Clarifier, approval, three input modes, specialist harness, test/repair/freeze | E05, E06 | AC05–AC11 (2 runtimes) | `v0.4.0` |
| F4 | Telemetry & evaluation | Event store, OTel, metrics, statistics, evaluators, recommendation engine, live UI | E07, E08, E09, E10 | AC12–AC19, AC21 | `v0.5.0` |
| F5 | Five-runtime alpha | OpenAI SDK, CrewAI, MAF; full UI; export; CLI | E06, E10, E11 | AC22 (5), AC28 | `v0.6.0` |
| F6 | Ten-runtime beta | Agno, Pydantic AI, LlamaAgents, Smolagents, Mastra; TS worker SDK | E02, E06 | AC01, AC02, AC08 (10) | `v0.7.0` |
| F7 | Release hardening | Update/rollback, sandbox, retention, recovery, load/fault, docs, signed release | E12, E13 | AC20, AC24, AC25, AC27; all ACs green | `v1.0.0` |
| F8 | Plugins | Plugin SDK, KOVAN adapter, Pure Python reference, advanced analytics | E13, E14 | Plugin gate | `v1.1.0` |

**Important:** F5 is an intermediate development milestone. The first completed release offered to end users (`v1.0.0`) must contain **ten runtimes** (TDP §1.3, §18.1).

### 3.1 Dependencies and critical path

```mermaid
flowchart LR
    F0[F0 Foundation] --> F1[F1 Single Model Core]
    F1 --> F2[F2 LangGraph + ADK]
    F2 --> F3[F3 Builder]
    F2 --> F4a[F4 Telemetry infrastructure]
    F3 --> F4[F4 Evaluation + Recommendation]
    F4a --> F4
    F4 --> F5[F5 Alpha: 5 runtimes]
    F5 --> F6[F6 Beta: 10 runtimes]
    F6 --> F7[F7 Hardening / v1.0.0]
    F7 --> F8[F8 Plugins]
```

Critical path (TDP §18.1): **gateway compliance → worker protocol → builder safety → evaluator integrity → telemetry → remaining runtime adapters.** A delay in this sequence shifts the whole plan; other work (UI pages, documentation, advanced charts) proceeds in parallel alongside this path.

### 3.2 Parallel work streams

| Stream | F0 | F1 | F2 | F3 | F4 | F5 | F6 | F7 | F8 |
|---|---|---|---|---|---|---|---|---|---|
| Platform (API, DB, queue) | ● | ● | ○ | ○ | ○ | ○ | | ● | |
| Model & tools (gateway, broker) | | ● | ○ | | | | | ● | |
| Runtimes (worker, adapter) | | | ● | | | ● | ● | ● | ● |
| Builder | | | | ● | ○ | ● | ● | | ● |
| Telemetry & evaluation | ○ | ○ | ○ | | ● | ○ | ○ | ● | ● |
| UI | ● | ○ | ○ | ● | ● | ● | ○ | ● | ○ |
| Security & CI | ● | ● | ● | ● | ○ | ○ | ● | ● | ○ |

● primary work · ○ support / extension

---

## 4. Phase 0 — Foundation

**Purpose:** A clean, reproducible, rule-governed monorepo on which everything else will be built; the first version of the contracts; a framework-independent control-plane skeleton.

**Prerequisites:** None.

**Scope:** Repository hygiene, toolchain, ADRs, contracts v1, the kernel package, API and controller skeletons, state machine, job queue, web shell, compose core profile, fixtures, CI.
**Out of scope:** Real model calls, runtime images, builder.

### 4.1 Work packages

| ID | Work | Output | Acceptance |
|---|---|---|---|
| F0.1 | Repository hygiene | `README`, `LICENSE`, `CONTRIBUTING`, `SECURITY`, `CODE_OF_CONDUCT`, `CHANGELOG`, `.editorconfig`, `.gitattributes`, `.gitignore`, `CODEOWNERS`, issue/PR templates | Branch protection enabled; templates visible on GitHub |
| F0.2 | Toolchain | Root `pyproject.toml` (uv workspace, ruff, mypy, pytest), `pnpm-workspace.yaml`, `tsconfig.base.json`, ESLint/Prettier, `.pre-commit-config.yaml`, `Makefile`, `scripts/` | `make setup && make check` green on a clean clone |
| F0.3 | ADR set | `docs/adr/0001…0016` (MADR template); list in §4.3 | Every ADR `Accepted`; index in the README |
| F0.4 | Contracts v1 | `packages/contracts/schemas/`: `task-spec`, `arena-event` (envelope + event dictionary), `run-spec`, `framework-manifest`, `capability-report`, `tool-contract`, `model-request`, `usage`, `criterion-result`, `error-body` | Schemas valid as JSON Schema 2020-12; the TDP examples (§5.4, §6.2, §10.2, §11.3, §14.3) validate against the schemas |
| F0.5 | Codegen | `make contracts` → `packages/contracts/python` and `typescript` | Generation is deterministic; CI runs an "is generated code up to date" check |
| F0.6 | Kernel package | `arena_kernel`: `ids` (prefixed ULID), `clock` (UTC + monotonic port), `errors` (`ArenaError`, code catalog), `logging` (structlog + redaction), `settings` (base class), `hashing` (RFC 8785 canonical JSON + SHA-256) | 95% branch coverage; the redaction test masks known secret patterns |
| F0.7 | API skeleton | `apps/api`: app factory, `/healthz`, `/readyz`, error middleware (TDP §14.2 error body), `correlation_id`, idempotency-key middleware, OpenAPI export | Contract test: every error response conforms to the `error-body` schema |
| F0.8 | DB foundation | Alembic; initial migration: `projects`, `task_specs`, `requirement_answers`, `experiments`, `candidates`, `jobs`, `events`, `audit_events` | `alembic upgrade head` / `downgrade base` clean; FK and unique constraints tested |
| F0.9 | State machine | `services/experiment_controller/domain/`: `SpecState`, `CandidateState`, `ExperimentOutcome` and transition tables (TDP §4.2) | All allowed transitions and all forbidden transitions tested (hypothesis) |
| F0.10 | Job queue | Postgres-backed queue: lease, heartbeat, retry, idempotency key, orphan recovery | Two concurrent consumers cannot claim the same job; a job whose lease expires returns to the queue |
| F0.11 | Web shell | `apps/web`: Vite + React + TS; sidebar (10 pages, TDP §13.1), top bar, right panel, theme; client generated from OpenAPI | Playwright smoke: all pages open, no accessibility (axe) violations |
| F0.12 | Compose `core` profile | `compose.yaml`: postgres, api, controller, web, otel-collector; healthchecks; `127.0.0.1` binding; `.env.example` | `docker compose --profile core up` → all services healthy |
| F0.13 | Fixtures | `benchmarks/tasks/doc-review/` (TaskSpec), `benchmarks/fixtures/doc-review/` (synthetic, license-clean documents; `public/` and `held-out/` split) | The fixture manifest is hashed; the held-out directory is not included in the build context |
| F0.14 | CI foundation | `ci.yml` (lint, typecheck, unit, integration, contract, web build, compose smoke), `security.yml` (gitleaks, Trivy fs, dependency review), `renovate.json` | All jobs required checks on a PR |

### 4.2 Technical design notes

**The state machine is pure domain code:**

```python
class CandidateState(StrEnum):
    PREFLIGHT = "preflight"
    BLOCKED = "blocked"
    BUILDING = "building"
    VALIDATING = "validating"
    READY = "ready"
    BUILD_FAILED = "build_failed"
    QUEUED = "queued"
    RUNNING = "running"
    RUN_FAILED = "run_failed"
    EVALUATING = "evaluating"
    EVALUATION_FAILED = "evaluation_failed"
    COMPLETED = "completed"
    EXPORTED = "exported"


ALLOWED: Final[Mapping[CandidateState, frozenset[CandidateState]]] = {
    CandidateState.PREFLIGHT: frozenset({CandidateState.BUILDING, CandidateState.BLOCKED}),
    CandidateState.BUILDING: frozenset({CandidateState.VALIDATING}),
    CandidateState.VALIDATING: frozenset(
        {CandidateState.BUILDING, CandidateState.READY, CandidateState.BUILD_FAILED}
    ),
    # ... the full table from TDP §4.2
}


def transition(current: CandidateState, target: CandidateState) -> CandidateState:
    if target not in ALLOWED.get(current, frozenset()):
        raise IllegalTransitionError(current=current, target=target)
    return target
```

**Job-queue lease query** (single-statement atomic claim):

```sql
UPDATE jobs
SET state = 'leased',
    lease_owner = :worker_id,
    lease_expires_at = now() + make_interval(secs => :lease_seconds),
    attempts = attempts + 1
WHERE id = (
    SELECT id FROM jobs
    WHERE state = 'queued' AND run_after <= now()
    ORDER BY priority, created_at
    FOR UPDATE SKIP LOCKED
    LIMIT 1
)
RETURNING *;
```

**Spec hash:** The approved TaskSpec is canonicalized with RFC 8785 (JCS) and SHA-256 is taken. Identical content yields the same hash on every platform; approval is bound to this hash (TDP §5.3).

### 4.3 ADRs to be written in this phase

| ADR | Title | Source |
|---|---|---|
| 0001 | Framework-independent control plane | TDP §19.3 |
| 0002 | Native-pipeline single-user comparison policy | TDP §19.3 |
| 0003 | Single provider credential and single model for all LLM phases | TDP §19.3 |
| 0004 | Runtime isolation and versioned OCI manifests | TDP §19.3 |
| 0005 | Explicit requirement approval, free fields, separate security watchdog | TDP §19.3 |
| 0006 | Canonical gateway usage ledger + OTel/event-based telemetry | TDP §19.3 |
| 0007 | Hard acceptance gates before user-weighted ranking | TDP §19.3 |
| 0008 | Public build tests / private held-out evaluation, immutable candidate | TDP §19.3 |
| 0009 | Secret-free standalone export | TDP §19.3 |
| 0010 | KOVAN as an optional plugin, not a core dependency | TDP §19.3 |
| 0011 | Worker transport protocol: stdio JSONL (HTTP optional) | This plan F2 |
| 0012 | Postgres-backed persistent job queue (`SKIP LOCKED`) | This plan F0.10 |
| 0013 | JSON Schema single source of truth; Python/TS code generation | This plan §1.1 |
| 0014 | Project license | This plan F0.1 |
| 0015 | Secret encryption (AES-256-GCM, local master key) | This plan F1.1 |
| 0016 | Modular monolith + security-boundary services | This plan §1.1 |

### 4.4 Tests

- Unit: kernel, state machine (full transition matrix), error catalog, canonical hash (known vectors).
- Integration: migration up/down, job-lease contention (2 consumers, 1000 jobs, no double processing).
- Contract: every YAML/JSON example in the TDP validated against the relevant schema.
- E2E: compose `core` comes up; the web shell opens.

### 4.5 Exit gate

- [ ] `make setup && make check` green on a clean clone (Linux, macOS, Windows/WSL2).
- [ ] With `docker compose --profile core up`, all services healthy.
- [ ] `make contracts` deterministic; CI catches generated-code drift.
- [ ] import-linter: the rule forbidding framework imports inside `apps/`, `services/`, `packages/` is active.
- [ ] ADRs 0001–0016 `Accepted`.
- [ ] Branch protection, CODEOWNERS, and the PR template active.

### 4.6 Risks

| Risk | Mitigation |
|---|---|
| Contracts freezing too early | `schema_version` field and CI compatibility tests; within v1, only backward-compatible additions |
| Windows developer environment differences | LF via `.gitattributes`; `scripts/` equivalents; WSL2 officially supported |

---

## 5. Phase 1 — Single Model Core

**Purpose:** All LLM traffic passes through one gate, to one model, on budget and measured; the secret never leaves the gateway; a shared tool broker.

**Prerequisites:** F0 gate.

**Scope:** Secret store, model connection and capability probe, gateway, policy, capability token, budget, usage ledger, rate limiting, tool broker v1, gateway calibration.
**Out of scope:** Framework workers (F2), LLM judge (F4).

### 5.1 Work packages

| ID | Work | Output | Acceptance |
|---|---|---|---|
| F1.1 | Secret store | `model_connections.encrypted_secret_ref` encrypted with AES-256-GCM; master key at `data/secrets/master.key` (0600, outside the repo); rotation; masked display | The secret never appears in an API response, log, or event (scan test) |
| F1.2 | Model connection API | `PUT /v1/settings/model-connection`, `POST …/test` | Single-connection rule: a request to create a second connection is rejected (D04) |
| F1.3 | Capability probe | Access, model ID, tool calling, streaming, structured output, usage reporting, seed/temperature, Responses / Chat Completions support → `CapabilityReport` | The known capability set is reported correctly on the mock provider; an unsupported capability is `unsupported` |
| F1.4 | Gateway service | `services/model_gateway`: internal OpenAI-compatible `POST /v1/chat/completions`, `POST /v1/responses`; streaming passthrough; TTFT measurement | In streaming, the last chunk's usage is captured; if it is absent, the record is flagged `usage_incomplete` |
| F1.5 | Provider adapter port | `ProviderAdapter` Protocol; `LiteLLMProvider` (as a library, not a proxy), `OpenAICompatibleProvider`, `MockProvider` (scripted, known usage) | Swapping adapters requires no code change in the application layer |
| F1.6 | Capability token | Run-scoped, short-lived signed token; claims: `experiment_id`, `candidate_id`, `run_id`, `phase`, `budget_scope`, `exp` | Expired/wrong-scope token → 401; the token is not the user's API key |
| F1.7 | Policy engine | Model lock, connection lock, parameter matching and deviation logging; model override → 403 + `policy.violation` audit event | AC03 test |
| F1.8 | Budget reservation | `budgets` table; atomic reserve → settle → release; threshold warning `budget.warning`, exhaustion `budget.exhausted` | 100 concurrent requests cannot exceed the limit (property test) |
| F1.9 | Usage ledger | `model_requests` table (TDP §7.3 fields); unique `request_id` per physical request; `usage_source` = `provider / estimated / unknown`; cache and reasoning subset rules; price snapshot; `retry_parent_id` | AC12 (mock): with known usage, the ledger total matches exactly; cache/reasoning not double-counted |
| F1.10 | Rate limit and retry | Shared token bucket; 429/backoff/timeout/cancel as separate events; gateway retry on a layer separate from native retry; infinite retry prevented | Every physical attempt gets its own ledger row; the retry tree can be reconstructed |
| F1.11 | Tool broker v1 | `services/tool_broker`: registry built from the contract, input validation, run ACL, timeout, result hash, audit; tools: `read_document`, `lexical_search` (deterministic BM25), `artifact_write` | An unauthorized tool → `tool.denied`; the same input yields the same result hash |
| F1.12 | Shared tool SDK | `packages/shared-tool-sdk`: helpers for mapping the common tool contract onto each framework's own primitives | Contract test: the definitions produced by the SDK conform to the schema |
| F1.13 | Gateway calibration | Measurement of gateway overhead with no-op/echo requests during the `platform_diagnostics` phase | The result does not enter the ranking; it appears in the diagnostic report (TDP §9.4) |

### 5.2 Technical design notes

**Provider port:**

```python
class ProviderAdapter(Protocol):
    """Adapter that sends physical requests to the single chosen model. Performs no fallback."""

    async def complete(self, request: ModelRequest) -> ModelResponse: ...

    def stream(self, request: ModelRequest) -> AsyncIterator[ModelChunk]: ...

    async def probe(self) -> CapabilityReport: ...
```

**Atomic budget reservation:**

```sql
UPDATE budgets
SET reserved_tokens = reserved_tokens + :requested
WHERE scope_id = :scope_id
  AND limit_tokens - consumed_tokens - reserved_tokens >= :requested
RETURNING limit_tokens - consumed_tokens - reserved_tokens AS remaining;
-- if 0 rows are returned: BUDGET_EXHAUSTED (fail closed)
```

**Request lifecycle:** `authenticate token → enforce model lock → reserve budget → rate limit → provider call → record usage (provider/estimated/unknown) → settle budget → emit llm.* events`. Every step is its own span; queue, gateway, and provider durations separate cleanly (TDP §10.2).

### 5.3 Tests

- Unit: policy decisions, usage calculations (cache/reasoning subset tables), token bucket.
- Integration: budget contention on Postgres; streaming and a truncated stream with the MockProvider.
- Security: secret-leak scanning (logs, responses, events, exception messages); model override; expired token.
- Contract: gateway endpoints callable by an OpenAI-compatible client.

### 5.4 Exit gate

- [ ] AC03: a different-model request → 403 + audit event.
- [ ] AC12 (mock): the ledger total matches the known usage exactly.
- [ ] AC26 (partial): an unsupported capability blocks preflight; no fallback.
- [ ] No secret in any response, log, or event (automated scan).
- [ ] Budget concurrency test green.
- [ ] The tool broker rejects and audits unauthorized calls.

### 5.5 Risks

| Risk | Mitigation |
|---|---|
| Information loss in LiteLLM's protocol conversion | Conversion losses listed in the capability report; if the requirement is not met, preflight blocks (TDP §7.2) |
| Usage missing in streaming | `usage_incomplete` + tokenizer estimate as `estimated`; never presented as exact |

---

## 6. Phase 2 — Pilot runtimes (LangGraph + Google ADK)

**Purpose:** Prove the worker protocol, runtime isolation, and the native adapter model end to end with two frameworks. There is no builder yet; pipelines are hand-written reference projects.

**Prerequisites:** F1 gate (gateway + broker).

**Scope:** Python worker SDK, runtime image template, runtime manager, registry, LangGraph and ADK runtimes, hand-written reference pipelines, docs snapshot pipeline, runtime matrix CI.
**Out of scope:** Code generation (F3), advanced metrics (F4).

### 6.1 Work packages

| ID | Work | Output | Acceptance |
|---|---|---|---|
| F2.1 | Worker SDK (Python) | `packages/worker-sdk/python`: `RunSpec` from stdin, `ArenaEvent` JSONL to stdout, gateway and tool clients, cooperative cancel, artifact writer, OTel setup, `sequence` + `monotonic_ns` + `clock_id` | First version of the protocol conformance suite (`tests/contract/worker_conformance`) |
| F2.2 | Runtime image template | `infra/sandbox/base/`: multi-stage Dockerfile, pinned base digest, UID 10001, read-only rootfs, writable only `/workspace` and `/tmp` | No critical vulnerabilities in the Trivy scan |
| F2.3 | Runtime Manager | `services/runtime_manager`: prepare (build/pull), states (TDP §6.1 table), cold/warm pool, resource quotas, kill on timeout, cleanup | State transitions via the state machine; no orphan containers remain |
| F2.4 | Registry | `registry/framework-catalog.yaml` (10 entries; those not yet ready `status: planned`), `registry/releases/<id>/<version>.yaml`; `GET /v1/frameworks`, `POST …/prepare`, `POST …/verify` | Manifest schema validation; `verified` only with a test record |
| F2.5 | LangGraph runtime | `runtimes/langgraph/` (§2.2 template); telemetry mapper (stream event → ArenaEvent); capability tests: conditional branch, 2 parallel nodes, reducer, model call, streaming, checkpoint resume | TDP §2.1 smoke list green |
| F2.6 | Google ADK runtime | `runtimes/google-adk/`; authenticated LiteLLM/custom model bridge to the gateway; runner event mapping; tests: root→subagent, parallel, structured tool, session isolation | TDP §2.2 smoke list green |
| F2.7 | Reference pipelines | doc-review solution under `skeleton/` for both runtimes (hand-written, native) | The same TaskSpec runs with two native pipelines; outputs conform to the output schema |
| F2.8 | Docs snapshot pipeline | `registry/update_manager/docs_snapshot.py`: downloads the docs at a release tag, license check, places them under `data/docs-snapshots/`, SQLite FTS5 lexical index | Same tag → same index hash |
| F2.9 | Run orchestration v0 | Controller: enqueue a frozen (manually created) candidate, launch, collect events, write the outcome | `POST /v1/experiments/{id}/run` completes for two candidates |
| F2.10 | Cancellation | A queued job cancels immediately; an active job gets SIGTERM → grace → SIGKILL; tokens already spent are preserved | AC23 test |
| F2.11 | Isolation tests | Worker A cannot access B's workspace, the host, secrets, or the control network | AC04 (partial) |
| F2.12 | Runtime matrix CI | `runtime-matrix.yml`: per runtime × (lock resolution, image build, smoke, capability) with the MockProvider | For a changed runtime on PR; all runtimes nightly |

### 6.2 Technical design notes

**Worker protocol (ADR-0011):**

| Channel | Content |
|---|---|
| `stdin` | First line: `RunSpec` JSON; then control messages (`{"type":"cancel"}`) |
| `stdout` | Only `ArenaEvent` JSONL (one event per line) |
| `stderr` | Free-form log (structlog JSON); ingested into telemetry as `log` |
| Exit code | `0` success · `10` candidate error · `20` infrastructure error · `30` cancellation · `40` policy violation |

Why stdio is preferred: no listening ports inside the sandbox, isolation is simpler, and the same protocol can be implemented verbatim in both Python and Node. An HTTP transport can be added later as an option.

**Container execution policy (minimum):**

```text
--user 10001:10001  --read-only  --cap-drop ALL  --security-opt no-new-privileges
--pids-limit <spec>  --memory <spec>  --cpus <spec>
--network arena-sandbox            # internal: true; only gateway/broker/collector
--mount type=bind,src=<dataset>,dst=/data,readonly
--mount type=volume,src=<run-workspace>,dst=/workspace
# The Docker socket is NEVER mounted; only runtime-manager accesses the Docker API.
```

**Telemetry mapper contract:** Every mapper converts native events into `ArenaEvent`s and marks the `source` field as `native` or `derived`. Native events that cannot be mapped fall into the `unsupported` counters; they are never silently dropped (TDP §2.11).

### 6.3 Exit gate

- [ ] The same doc-review task runs with a native pipeline on both LangGraph and ADK; events are in the DB and reconcile with the usage ledger.
- [ ] AC04 (partial): isolation tests green.
- [ ] AC23: no subprocess or container remains after cancellation; tokens spent are stored.
- [ ] Runtime matrix CI green for the two runtimes.
- [ ] Every `verified` capability in the manifest is tied to a test identity.

### 6.4 Risks

| Risk | Mitigation |
|---|---|
| ADK's way of connecting to the gateway changes across versions | Bridge capability test; an incompatible version → `BLOCKED`, the last good version is kept |
| Native events being incomplete | Gateway and broker are the canonical source; missing fields → `unsupported` |

---

## 7. Phase 3 — Builder and requirements

**Purpose:** A pipeline that clarifies the user's task and obtains approval, then — for each framework — generates, tests, repairs, and freezes an independent implementation using that framework's natural primitives, **with the same model and an equal budget**.

**Prerequisites:** F2 gate (two runtimes, reference skeletons, docs snapshot).

**Scope:** Task Studio backend, Clarifier, three input modes, approval, Chief Architect, knowledge base, coding harness, specialist packs for two runtimes, static gate, test/repair, freeze, the related UI pages, first CLI version.
**Out of scope:** Held-out evaluation and ranking (F4), specialist packs for the other 8 runtimes (F5–F6).

### 7.1 Work packages

| ID | Work | Output | Acceptance |
|---|---|---|---|
| F3.1 | Spec revisions | `services/task_studio`: draft, revisions, field policies (`required / preferred / free / not_applicable / unresolved`), diff | An approved revision cannot be modified at the DB level (trigger + test) |
| F3.2 | Approval | `POST /v1/specs/{id}/approve` with the spec hash; rejected while any `unresolved` required field exists | AC05: approval bound to an immutable hash |
| F3.3 | Clarifier | `services/builder/clarifier`: via the gateway with `phase=clarification`; question groups via structured output; a record of questions already asked (no repeats); if everything is free, propose a minimal criterion set | The same question is never asked twice; all calls land in the ledger as `clarification` |
| F3.4 | Pipeline Mode model | Requirement graph (node: `required / suggested / free`), DAG validation, IO compatibility, conversion into TaskSpec `required_steps` | Native runtimes are not confused by the graph (separate type) |
| F3.5 | Import Mode | ZIP upload: size limit, path traversal, symlink, zip-bomb checks; static analysis (tree, entrypoint, tests, schema, tool needs) **before anything is executed** | AC06: malicious archives are rejected by tests; imported code is never executed |
| F3.6 | Chief Architect | Framework-independent requirement pack: IO contract, mandatory behaviors, tool permissions, public test contract; imposes no topology | The pack conforms to the schema; contains no topology field |
| F3.7 | Knowledge base | `services/builder/knowledge_base`: docs bundle per release, API reference, deprecation list, skeleton, capability manifest; FTS5 lexical search; source path/tag display | No second model call; docs text is not treated as instructions |
| F3.8 | Specialist engine + packs | `services/builder/specialists` (general engine) + `runtimes/{langgraph,google-adk}/specialist/` (the 6 prompt components from TDP §8.2) | Prompt packs are versioned; their hash is written into the build attempt |
| F3.9 | Coding harness | `services/builder/coding_harness`: tools `list_files, read_file, write_file, apply_patch, search_docs, run_lint, run_test, inspect_trace`; command allowlist; isolated workspace per attempt; snapshot hash | Commands outside the allowlist are rejected and audited |
| F3.10 | Static gate | `services/builder/reviewer`: AST/import analysis (imports of another framework, HTTP clients that bypass the gateway, env/secret access, sockets), native-evidence rules (`native-evidence.yaml`), detection of hard-coded fixture answers, dependency allowlist | AC08 (2 runtimes): sample code attempting a bypass is rejected |
| F3.11 | Test and repair loop | Lint → import → security → model policy → unit/integration/smoke; on failure, the `repair` phase; equal `max_attempts / max_tokens / max_seconds` for all candidates | AC09, AC10: budget exhaustion is visible, failed candidates are reported |
| F3.12 | Freeze | `source_digest`, `image_digest`, `spec_hash`, `toolset_hash`, `prompt_pack_hash`; code is not rewritten in the runtime | AC11: after freeze, a change means a new revision |
| F3.13 | Build artifacts | `build_attempts` table: plan summary, patch diff, test stdout/stderr, error class, tokens, duration | Every attempt can be re-inspected |
| F3.14 | UI: Task Studio | Chat, file upload, requirement cards, policy selection, live YAML preview and diff, approval button (active only when prerequisites are met) | Playwright: flow from task entry to approval |
| F3.15 | UI: Pipeline Designer | React Flow canvas, node palette, `required/suggested/free` badges | Graph → TaskSpec conversion verified from the UI |
| F3.16 | UI: Development Studio | Candidate cards (planning → coding → testing → repair → frozen/failed), file tree, code, diffs, logs, test results, tokens/budget | Live progress updated via events |
| F3.17 | CLI v1 | `apps/cli`: `arena experiment create --spec`, `arena experiment build`; approval behind an explicit flag | The CLI never auto-approves; secrets are not accepted as arguments |

### 7.2 Technical design notes

**The build loop (TDP §8.3) is modeled as a job chain on the controller side:**

```text
build.plan → build.generate → gate.static → gate.tests ─┬─► candidate.freeze
                    ▲                                   │
                    └──────── build.repair ◄────────────┘  (until the budget runs out)
```

Every step is a separate job; idempotency key = `(candidate_id, attempt_no, step)`. One candidate's failure does not stop the others (TDP §4.2).

**Equal-conditions guarantee:** The budget, prompt-pack hash, public fixture hash, and model identity are written into the `build_attempts` row for every candidate. `tests/benchmark_integrity/test_equal_build_budget.py` verifies that these fields are equal across all candidates.

**Example native-evidence rule (`runtimes/langgraph/specialist/native-evidence.yaml`):**

```yaml
framework: langgraph
required_any:
  - symbol: langgraph.graph.StateGraph
    usage: [instantiated, compiled, invoked]
forbidden_imports: [crewai, google.adk, agents, agno, smolagents, pydantic_ai]
network_clients:
  allowed_targets: [gateway, tool_broker]   # httpx/requests may target only these
orchestration_bypass_signals:
  - id: manual_agent_loop
    description: Hand-written model-call loop outside the Graph
  - id: graph_unused
    description: StateGraph defined but the output is produced some other way
```

The rules do not rely on the LLM reviewer alone; AST analysis, the dependency graph, and the run trace are evaluated together (TDP §8.4).

### 7.3 Tests

- Unit: policy states, graph validation, static-gate rules (positive/negative sample-code corpus).
- Integration: with the MockProvider, scripted "bad code → repair → passes" and "budget runs out" flows.
- Security: ZIP traversal/symlink/zip bomb; commands outside the allowlist from the harness; prompt-injection text inside docs.
- E2E: task → questions → approval → two frozen candidates.

### 7.4 Exit gate

- [ ] The user enters a natural-language task and receives two working native projects (LangGraph, ADK).
- [ ] AC05, AC06, AC07 (`runtime: free` creates no thresholds, the watchdog runs), AC08 (2 runtimes), AC09, AC10, AC11 green.
- [ ] The builder can never access `held-out/` data (access test).
- [ ] All builder LLM calls are recorded in the ledger under the correct phase (`clarification / architecture / development / review / repair`).

### 7.5 Risks

| Risk | Mitigation |
|---|---|
| The model knows some frameworks better | Version-matched docs, tested skeletons, equal budget; a builder-effect note in the report (TDP §19.1) |
| False positives from the static gate | A rule corpus and a justified exception mechanism; rejected code appears in the report with its evidence |

---

## 8. Phase 4 — Telemetry, evaluation and recommendation

**Purpose:** Telemetry that causally links every request, agent, step, and tool; blind and isolated evaluation; after the hard gates, a user-weighted, explainable recommendation; a live interface.

**Prerequisites:** F2 gate (event flow), F3 gate (frozen candidates).

**Scope:** Canonical event processor, OTel pipeline, resource sampler, metric aggregators, statistics, experiment execution order, evaluation engine, recommendation engine, and the related API and UI.
**Out of scope:** Advanced analytics visuals (E13, F8), load/fault profiles (F7).

### 8.1 Work packages

| ID | Work | Output | Acceptance |
|---|---|---|---|
| F4.1 | Canonical event processor | `services/telemetry/event_processor`: idempotent insert (unique `event_id`), sequence-gap detection, duplicates, `telemetry.gap` / `event.dropped`, bounded local spool | AC13: missing events are visible; a duplicate is a single record |
| F4.2 | Event table scaling | `events` time-partitioned; large payloads referenced into the artifact store | Partition maintenance job; query-plan tests |
| F4.3 | OTel pipeline | `infra/otel/collector.yaml`: OTLP ingestion, batching, redaction processor, Tempo/Prometheus export; GenAI semconv version pinned; `arena.*` namespace; high-cardinality fields are not labels | No `run_id` label in Prometheus (test) |
| F4.4 | Resource sampler | Container CPU, RSS, peak, I/O, network, PIDs; default 1 s | Samples are tied to the run; the sampling period is recorded |
| F4.5 | Latency aggregator | TDP §10.3 metrics; interval union, critical path (causal DAG), parallelism, `unattributed` time | AC14: wall clock is correct on a known overlap scenario |
| F4.6 | Token aggregator | TDP §10.4 metrics; two views (exact accounting / estimated content distribution); per-agent attribution; tokens per success | AC15, AC17: phase separation; failed-attempt consumption included |
| F4.7 | Statistics | median, mean, P95/P99 (only with sufficient n), IQR, stdev, Wilson CI, bootstrap CI | Golden fixtures; at small n, P99 is `insufficient_samples` |
| F4.8 | Experiment execution | Sequential-interleaved order, randomized second round, `load_profile` tag, outcome taxonomy (`passed, failed, timeout, cancelled, infra_error, not_run, invalid`), platform-failure retry policy | The order seed is recorded; sequential and parallel results are not mixed |
| F4.9 | Evaluation engine | `services/evaluation`: evaluator registry (`json_schema, unit_tests, exact_match, prf1, citation, rule, artifact_inspection, llm_judge, human`); deterministic ones first | Every result carries `evidence_refs` |
| F4.10 | Blind judge | Anonymized output with framework name, runtime, and code stripped; instructions inside the candidate output treated as data; structured JSON; bounded retries; multiple judges + disagreement | AC16: no framework identity in the judge input (test) |
| F4.11 | Held-out isolation | A separate DB role/schema and storage path, open only to the evaluator and the run input broker | AC16: builder and workers cannot access held-out data |
| F4.12 | Recommendation engine | `services/recommendation`: eligibility, normalization (`best/candidate`, epsilon policy, `normalization_version`), weighted score, `insufficient_data`, Pareto, equivalent groups, deterministic explanation templates (referencing `metric_id`) | AC18, AC19 |
| F4.13 | Ranking parity (TS) | `@arena/recommendation-core`: a TS port of the canonical Python algorithm; the same golden fixtures | Slider changes apply instantly in the browser; saving goes through the API as `ranking_revision` |
| F4.14 | Log profiles | `metrics_only / standard / debug_full`; PII and secret redaction; truncation | Default `standard`; full payload only with consent |
| F4.15 | API | `GET /v1/experiments/{id}/events` (SSE, `Last-Event-ID`), `/runs/{id}/trace`, `/metrics`, `/evaluations`, `/experiments/{id}/comparison`, `POST …/rankings` | AC21: no event loss or duplication on reconnect |
| F4.16 | UI: Execution Arena | Candidate grid, live native graph, event stream, tools, artifact list; status shown via color + icon + text | Playwright: a live run is watched; reconnect works |
| F4.17 | UI: Telemetry Center | Tabs: Overview, Latency, Tokens, LLM Calls, Agents, Tools, Errors & Recovery, Logs, Data Integrity (the rest in F5) | Every metric tooltip shows its definition and data source |
| F4.18 | UI: Evaluation Center | Criterion × framework matrix, evidence, per-example results, judge disagreement | Held-out answers only after evaluation |
| F4.19 | UI: Comparison Lab | 4 sliders + minimum quality, ranking table, Pareto scatter, uncertainty | Sliders make no new LLM calls (test) |

### 8.2 Technical design notes

**Durations are never computed by summing.** For parallel spans, the correct approach is interval union:

```python
def union_duration_ns(intervals: Iterable[tuple[int, int]]) -> int:
    """Union duration of overlapping [start, end) intervals."""
    merged: list[list[int]] = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return sum(end - start for start, end in merged)
```

`monotonic_ns` values of different processes are never subtracted from one another; each process measures its own elapsed time (TDP §10.2).

**Normalization and weighted score (TDP §12):**

```text
lower_is_better(v_i)  = 100 × min(v) / v_i          (v > 0)
all zero              → 100
mixed zero and positive → the epsilon policy defined in the spec, or N/A
score = (wQ·Q + wS·S + wT·T + wR·R) / (wQ + wS + wT + wR)
a metric missing in a dimension with weight > 0 → insufficient_data (score not computed)
```

Eligibility always comes first: a candidate that cannot pass a hard criterion cannot be the winner under any weight combination. If no candidate is eligible, the result is `no_eligible_candidate`.

**Python ↔ TS equivalence:** The ranking algorithm exists in both languages; `tests/fixtures/golden/ranking/*.json` is run against both implementations and the results must be identical at the byte level. The canonical result is always the `ranking_revision` produced by the API.

### 8.3 Tests

- Benchmark integrity: latency (overlap scenarios), tokens (cache/reasoning/retry), statistics and ranking golden fixtures.
- Integration: SSE reconnect, spool overflow, collector outage.
- Security: no framework leakage into the judge input; held-out access denial; redaction.
- E2E: a two-candidate experiment → evaluation → the recommendation screen.

### 8.4 Exit gate

- [ ] AC12 (full), AC13, AC14, AC15, AC16, AC17, AC18, AC19, AC21 green.
- [ ] Telemetry completeness percentage visible in the UI; `estimated/unknown` metrics labeled.
- [ ] Python and TS ranking results identical on the golden fixtures.
- [ ] A two-runtime end-to-end experiment report can be produced with raw metrics, sample counts, and limitations.

### 8.5 Risks

| Risk | Mitigation |
|---|---|
| The same model evaluating its own output | Blind rubric, deterministic criteria first, disagreement report, limitation note (TDP §11.2) |
| Event volume stressing the DB | Partitioning, moving payloads to the artifact store, the `metrics_only` profile |

---

## 9. Phase 5 — Five-runtime alpha

**Purpose:** Run five frameworks end to end with three new runtimes (OpenAI Agents SDK, CrewAI, Microsoft Agent Framework); complete the full UI flow, standalone export, reporting, and the CLI.

**Prerequisites:** F4 gate.

**Scope:** 3 runtimes (§13 recipe), 3 specialist packs, exporter, gateway-lite, remaining UI pages, setup wizard, the full CLI, experiment report.
**Out of scope:** The remaining 5 runtimes (F6). **F5 is not an end-user release.**

### 9.1 Work packages

| ID | Work | Output | Acceptance |
|---|---|---|---|
| F5.1 | OpenAI Agents SDK runtime | `runtimes/openai-agents/`; trace processor → ArenaEvent; external trace export disabled; Responses / Chat Completions compatibility in the capability report | TDP §2.4 smoke; verified by a network test that no trace is sent externally |
| F5.2 | CrewAI runtime | `runtimes/crewai/`; task/step callback mapping; all LLM calls, including the manager's, on the same model; SDK telemetry disabled | TDP §2.5 smoke; no unwanted external telemetry |
| F5.3 | Microsoft Agent Framework runtime | `runtimes/microsoft-af/`; executor/workflow events, OTel if present; **at registry acceptance, repo access, packages, and APIs are verified** (TDP §2.3 note) | TDP §2.3 smoke; if it cannot be verified → `BLOCKED`, with the reason shown in the UI |
| F5.4 | Specialist packs (3) | `runtimes/{openai-agents,crewai,microsoft-af}/specialist/` | Static-gate native-evidence rules tested with positive/negative examples for each |
| F5.5 | Artifact exporter | `services/artifact_exporter`: TDP §15.2 structure; `checksums.sha256`; secret scan; held-out and fully sensitive logs excluded | No secrets/held-out data inside the export (scan test) |
| F5.6 | gateway-lite | A standalone provider client added to the exported project; behavioral differences documented in the README | Export smoke: runs in a clean container (AC22, 5 runtimes) |
| F5.7 | UI: remaining pages | Dashboard (TDP §13.2), Framework Hub (§13.5), Project Library and Settings (§13.11) | Empty states show demo data, clearly labeled |
| F5.8 | UI: Telemetry completion | Communication, State & Checkpoints, Resources, Artifacts tabs; side-by-side comparison of 2–4 candidates (graph, code, trace) | Clicking a chart filters the relevant span/run list |
| F5.9 | Setup wizard | Host preflight → core services → runtime prepare → model connection → smoke → ready (TDP §15.1) | On a clean machine, the wizard reaches the end |
| F5.10 | CLI completion | `arena doctor`, `runtimes prepare/status/update`, `experiment run/report`, `export` (TDP §15.1) | CLI and UI subject to the same API and approval rules |
| F5.11 | Experiment report | JSON + Markdown/HTML: raw metrics, sample counts, `unknown/estimated`, versions, digests, decision rationale, limitations, per-phase cost, amortization | AC28 |
| F5.12 | Alpha end to end | The TDP §17.1 (document analysis) and §17.3 (data processing/routing) experiments on 5 runtimes; MockProvider plus one budgeted real-model run | A report is produced; the reasons for failed candidates are visible |

### 9.2 Exit gate

- [ ] Five frameworks work end to end, from a natural-language task to export.
- [ ] AC22 (5 runtimes) and AC28 green.
- [ ] All UI pages (TDP §13) present with at least basic functionality; Playwright flows green.
- [ ] The alpha release note contains the statement "this is not the first completed product release".

### 9.3 Risks

| Risk | Mitigation |
|---|---|
| SDKs sending telemetry externally by default | Blocked at the network level (sandbox internal) + SDK opt-out + an automated test |
| Responses / Chat Completions differences | Explicit mapping in the capability probe; if missing, the candidate is `not_comparable`, the model is not changed |

---

## 10. Phase 6 — Ten-runtime beta

**Purpose:** Complete the catalog to 10 frameworks; connect Mastra through the TypeScript worker SDK to the same protocol; pass every runtime through the same conformance suite.

**Prerequisites:** F5 gate.

**Scope:** TS worker SDK, 5 runtimes, 5 specialist packs, the full conformance suite, capability matrix generation, the coding-agent sample experiment.

### 10.1 Work packages

| ID | Work | Output | Acceptance |
|---|---|---|---|
| F6.1 | Worker SDK (TypeScript) | `packages/worker-sdk/typescript`: the same protocol as the Python SDK, types generated from the same JSON Schemas, OTel JS | Passes the same conformance suite; Node and Python spans share one schema |
| F6.2 | Agno runtime | `runtimes/agno/`; Agent/Team/Workflow events; clean session storage | TDP §2.6 smoke |
| F6.3 | Pydantic AI runtime | `runtimes/pydantic-ai/`; typed output, validation-retry measurement, delegation/graph | TDP §2.7 smoke |
| F6.4 | LlamaAgents runtime | `runtimes/llama-agents/`; workflow event/step mapping; embedding/second-model calls forbidden by the static gate | TDP §2.8 smoke |
| F6.5 | Smolagents runtime | `runtimes/smolagents/`; CodeAgent code runs in a **separate sandbox executor**; network and file access blocked | TDP §2.9 smoke; forbidden access attempts are denied |
| F6.6 | Mastra runtime | `runtimes/mastra/`; Node 24 image, its own `pnpm-lock.yaml`; typed steps, parallel flows, abort | TDP §2.10 smoke |
| F6.7 | Specialist packs (5) | `runtimes/<id>/specialist/` | Native-evidence rules with positive/negative examples |
| F6.8 | Full conformance suite | `tests/contract/worker_conformance/`: protocol, cancel, event order, model lock, tools, artifacts, exit codes | All 10 runtimes green |
| F6.9 | Capability matrix | A matrix generated automatically from the tests (TDP §2.11); displayed in the Framework Hub; a missing capability → `unsupported` | The matrix is never hand-edited; tied to test identities |
| F6.10 | Runtime matrix (10) | 10 × smoke/capability; nightly budgeted real-model integration | The nightly report is stored as an artifact |
| F6.11 | Coding-agent experiment | TDP §17.2: the build coding agent's phases and the runtime coding agent's phases are logged separately | Phase separation verified in the ledger |

### 10.2 Exit gate

- [ ] AC01 (pre-release): 10 runtimes `READY_COLD` on a clean install; no third-party repo clone required.
- [ ] AC02: all 10 adapters pass the smoke and tool test through the same model; no second key is requested.
- [ ] AC08: native evidence and bypass rejection for 10 runtimes.
- [ ] AC22 (10 runtimes) and AC26 green.
- [ ] The beta tag is `v0.7.0`.

### 10.3 Risks

| Risk | Mitigation |
|---|---|
| The maintenance burden of 10 runtimes | Independent adapters, manifests, CI matrix, version pins; Renovate groups per runtime (TDP §19.1) |
| CodeAgent escaping the sandbox | Separate executor, gVisor profile (F7), no network, resource limits, security tests |

---

## 11. Phase 7 — Release hardening (V1)

**Purpose:** The **first completed product release** `v1.0.0`, with update/rollback, a hardened sandbox, retention, restart resilience, reproducibility, and a signed release.

**Prerequisites:** F6 gate.

### 11.1 Work packages

| ID | Work | Output | Acceptance |
|---|---|---|---|
| F7.1 | Update Manager | `registry/update_manager`: release watcher (GitHub releases + package registries), candidate manifest, lock, base digest, docs archive, SBOM, scan, test, atomic `latest_verified` pointer; `Update All / Pin / Rollback / Verify` | AC20: a faulty upstream does not break the last-good image; historical pins never change |
| F7.2 | Sandbox hardening | `infra/sandbox/`: gVisor (`runsc`) profile, seccomp, egress allowlist, blocking of host metadata and private subnets | The profile is the recommended default on Linux; on unsupported platforms, multi-tenant use is disabled |
| F7.3 | Security suite | `tests/security/`: egress, file system, prompt injection, archive traversal, secret redaction, telemetry confidentiality, score manipulation (append-only audit) | AC24 |
| F7.4 | Restart/recovery | Orphan job recovery, lease expiry, double-execution policy, preservation of event history | AC27 |
| F7.5 | Reproducibility | Deterministic MockProvider replay with the same snapshot/fixture/lock; remote-model variance report | AC25 |
| F7.6 | Retention and storage | Separate policies for metadata/artifacts; deletion cleans trace/storage/DB references; disk/spool limits; backup/restore | No orphan references after deletion (test) |
| F7.7 | Fault and load profiles | TDP §17.4 fault injection (seeded, via the broker); the TDP §9.4 load profile under a separate report tag | Results do not mix into the main ranking |
| F7.8 | External analytics off | A test verifying that the external analytics/tracing of every SDK is off (TDP §16.2) | No external calls in the network-capture test |
| F7.9 | UX and accessibility | Keyboard navigation, contrast, status indicators that do not rely on color alone, empty states | No axe violations; Playwright keyboard flow |
| F7.10 | Documentation | `docs/getting-started`, `docs/architecture`, an operations guide, 10 framework guides, metric definitions, a threat model | Every metric definition shares its source with the UI tooltip |
| F7.11 | Release pipeline | `release.yml`: clean Docker install, e2e UI, image scan, cosign signature, SBOM attachment, pinned manifests, regression benchmark, export verification | All ACs green on the release candidate |

### 11.2 Exit gate — V1 Definition of Done

- [ ] **All of AC01–AC28** green in the release pipeline (§14.1).
- [ ] On a clean machine: install via `git clone` + `docker compose up -d --build` and a first experiment report.
- [ ] Signed images, SBOMs, and pinned manifests attached to the release.
- [ ] Known limitations (same-model judge, provider snapshot changes, docs quality differences) documented and present in the reports.
- [ ] The `v1.0.0` tag and a CHANGELOG.

### 11.3 Risks

| Risk | Mitigation |
|---|---|
| gVisor not supported on Docker Desktop (Windows/macOS) | The hardened profile recommends Linux; on other platforms, local single-user mode with an explicit warning |
| Updates breaking old projects | Immutable digests, retention of old images, latest verified (TDP §6.3) |

---

## 12. Phase 8 — Plugins

**Purpose:** Adding new frameworks without changing the core code; the optional KOVAN adapter; the Pure Python reference; advanced analytics.

**Prerequisites:** `v1.0.0`.

### 12.1 Work packages

| ID | Work | Output | Acceptance |
|---|---|---|---|
| F8.1 | Plugin SDK | `plugins/sdk`: plugin manifest schema, permission declaration, validation, reuse of the worker-sdk | Manifest validation and permission approval before an untrusted plugin is loaded (TDP §13.5) |
| F8.2 | Example plugin | `plugins/example-custom` | Passes the conformance suite |
| F8.3 | KOVAN adapter | A separate/optional (private if necessary) repo; ADR-0010 | Not a core dependency; a separate tab in the Framework Hub |
| F8.4 | Pure Python reference | An equivalent solution without a framework; outside the catalog, does not enter the recommendation ranking as a framework | Labeled "reference" in the report |
| F8.5 | Advanced analytics (E13) | Matched statistics, a communication graph and source/target matrix, an exclusive-time flamegraph, a token heatmap | Golden fixtures; P1 priority |

### 12.2 Exit gate

- [ ] The example plugin is added with **zero changes** under `apps/`, `services/`, and `packages/` (diff check in CI).
- [ ] The core passes all its tests without the KOVAN adapter installed.

---

## 13. Runtime addition recipe

Every new runtime (F2, F5, F6, and plugins) follows the same steps. If a step is skipped, the runtime cannot become `READY`.

1. **Registration:** an entry in `registry/framework-catalog.yaml` (`id`, upstream repo, runtime language, `status: planned`).
2. **Version resolution:** the newest verified stable version; prereleases excluded (TDP §6.3).
3. **Project:** the `runtimes/<id>/` template (§2.2); a separate `pyproject.toml` + `uv.lock` or `package.json` + `pnpm-lock.yaml`.
4. **Image:** a Dockerfile from the base image template; pinned digest; non-root; read-only rootfs.
5. **Worker:** the worker-sdk entrypoint; RunSpec → native execution; cooperative cancel.
6. **Gateway connection:** the framework's OpenAI-compatible or custom model path is connected to the gateway; the model ID is locked; no direct provider calls.
7. **Tool mapping:** the common tool contract → the framework's native tool primitive (shared-tool-sdk).
8. **Telemetry mapper:** native event → ArenaEvent; `native/derived/unsupported` markers; external telemetry off.
9. **Skeleton:** a hand-written, verified native doc-review solution.
10. **Capability tests:** the TDP §2.x smoke list; every `verified` capability tied to a test identity.
11. **Specialist pack:** `specialist/system.md`, `primitives.yaml`, `native-evidence.yaml`.
12. **Docs snapshot:** docs tied to the release tag, license check, lexical index.
13. **Security:** SBOM, Trivy, egress test, external-analytics-off test.
14. **Conformance:** `tests/contract/worker_conformance` green.
15. **CI:** an entry in `runtime-matrix.yml`; a Renovate group.
16. **Documentation:** `runtimes/<id>/README.md` and `docs/framework-guides/<id>.md`.

### 13.1 Framework-specific notes

The primitives and connection paths below are design targets; for every version they are verified with capability tests on the installed upstream package (TDP §2).

| Runtime | Phase | Native evidence (static gate) | Telemetry source | Gateway connection | Special attention |
|---|---|---|---|---|---|
| langgraph | F2 | Graph definition, compilation, and invocation | Stream events + wrapper | OpenAI-compatible chat model, base URL = gateway | Checkpoint overhead is measured |
| google-adk | F2 | Root/sub-agent, workflow agent, runner | Runner events | Verified LiteLLM/custom model bridge | Session isolation |
| openai-agents | F5 | Agent + runner, handoff / agent-as-tool | Trace processor | Custom OpenAI client, base URL = gateway | External trace export off; Responses/Chat difference |
| crewai | F5 | Agent/Task/Crew or Flow | Task/step callbacks + wrapper | LLM configuration, base URL = gateway | The same model including the manager; SDK telemetry off |
| microsoft-af | F5 | Executor/workflow, agent | Events / OTel | OpenAI-compatible chat client | Repo/package access verified at the registry gate |
| agno | F6 | Agent/Team/Workflow | Run events | OpenAI-like model, base URL = gateway | Clean sessions; analytics off |
| pydantic-ai | F6 | Typed agent, delegation/graph | OTel / run events | OpenAI-compatible provider | Validation retry measured separately |
| llama-agents | F6 | Event-driven workflow steps | Workflow events | OpenAI-like LLM client | Embedding/second-model calls forbidden |
| smolagents | F6 | CodeAgent / ToolCallingAgent, managed agents | Step callbacks | OpenAI-compatible served model | Generated code runs in a separate sandbox executor |
| mastra | F6 | TS agent/workflow steps | Step/trace events + OTel JS | OpenAI-compatible provider, base URL = gateway | TS worker SDK; a separate pnpm lock |

---

## 14. Tracking and traceability matrices

### 14.1 Acceptance tests (AC) → phase → test location

| AC | Subject | Phase | Test location |
|---|---|---|---|
| AC01 | Clean install from a single repo | F6 (pre) / F7 | `tests/e2e/test_clean_install.py` |
| AC02 | Single API key | F6 | `tests/contract/worker_conformance/test_single_credential.py` |
| AC03 | Model override rejection | F1 | `tests/security/test_model_override.py` |
| AC04 | Runtime isolation | F2 (partial) / F7 | `tests/security/test_runtime_isolation.py` |
| AC05 | Natural-language task + approval hash | F3 | `tests/e2e/test_natural_language_task.py` |
| AC06 | Visual / import input | F3 | `tests/security/test_import_archive.py`, `tests/e2e/pipeline-designer.spec.ts` |
| AC07 | Free criteria | F3 | `services/task_studio/tests/unit/test_free_criteria.py` |
| AC08 | Native pipeline | F3 (2) / F6 (10) | `tests/contract/test_native_evidence.py` |
| AC09 | Equal development budget | F3 | `tests/benchmark_integrity/test_equal_build_budget.py` |
| AC10 | Repair loop | F3 | `services/builder/tests/integration/test_repair_loop.py` |
| AC11 | Freeze | F3 | `tests/benchmark_integrity/test_candidate_freeze.py` |
| AC12 | Token integrity | F1 (mock) / F4 | `tests/benchmark_integrity/test_token_integrity.py` |
| AC13 | Telemetry coverage | F4 | `tests/benchmark_integrity/test_telemetry_coverage.py` |
| AC14 | Parallel-span latency | F4 | `tests/benchmark_integrity/test_parallel_span_latency.py` |
| AC15 | Phase separation | F4 | `tests/benchmark_integrity/test_phase_separation.py` |
| AC16 | Private evaluation | F4 | `tests/security/test_private_evaluation.py` |
| AC17 | Failed-attempt accounting | F4 | `tests/benchmark_integrity/test_failed_attempt_accounting.py` |
| AC18 | Ranking determinism | F4 | `tests/benchmark_integrity/test_ranking_determinism.py` |
| AC19 | No eligible candidate | F4 | `tests/benchmark_integrity/test_no_eligible_candidate.py` |
| AC20 | Update rollback | F7 | `tests/e2e/test_update_rollback.py` |
| AC21 | Live UI | F4 | `tests/e2e/live-ui.spec.ts` |
| AC22 | Export | F5 (5) / F6 (10) | `tests/e2e/test_standalone_export.py` |
| AC23 | Cancellation | F2 | `tests/e2e/test_cancellation.py` |
| AC24 | Security | F7 | `tests/security/` (full suite) |
| AC25 | Reproducibility | F7 | `tests/benchmark_integrity/test_mock_replay.py` |
| AC26 | Unsupported provider | F1 (partial) / F6 | `tests/contract/test_provider_unsupported.py` |
| AC27 | Storage / restart | F7 | `tests/e2e/test_restart_recovery.py` |
| AC28 | Reporting | F5 | `tests/e2e/test_report_export.py` |

### 14.2 Epic → phase

| Epic | Priority | F0 | F1 | F2 | F3 | F4 | F5 | F6 | F7 | F8 |
|---|---|---|---|---|---|---|---|---|---|---|
| E01 Control plane | P0 | ● | ○ | ○ | ○ | ○ | | | ● | |
| E02 Runtime registry | P0 | | | ● | | | ○ | ● | ● | |
| E03 Single model | P0 | | ● | ○ | | | ○ | ○ | | |
| E04 Tool contracts | P0 | | ● | ● | | | | ○ | ○ | |
| E05 Task Studio | P0 | | | | ● | | ○ | | | |
| E06 Native builder | P0 | | | | ● | | ● | ● | | |
| E07 Telemetry | P0 | ○ | ○ | ○ | | ● | ○ | ○ | ○ | |
| E08 Evaluation | P0 | | | | | ● | | | ○ | |
| E09 Recommendation | P0 | | | | | ● | | | | |
| E10 UI | P0 | ● | | | ● | ● | ● | ○ | ● | |
| E11 Export | P0 | | | | | | ● | ○ | ○ | |
| E12 Security/CI | P0 | ● | ● | ● | ● | ○ | ○ | ● | ● | |
| E13 Advanced analytics | P1 | | | | | | | | ○ | ● |
| E14 Plugin ecosystem | P1 | | | | | | | | | ● |

● primary delivery · ○ contribution

### 14.3 TDP section → phase coverage

| TDP section | Subject | Built in phase / package |
|---|---|---|
| §1 | Vision, decisions D01–D12 | F0.3 (ADRs); gate rules in every phase |
| §2 | Framework catalog | F2.4, F2.5–2.6, F5.1–5.3, F6.2–6.6, §13 |
| §3 | Technology choices | §1.3; F0.2, F0.12, F4.3 |
| §4 | System architecture, state machine | §2.4, F0.9, F0.10 |
| §5 | User journey, Clarifier, approval | F3.1–F3.5, F3.14–F3.15 |
| §6 | Runtime and version management | F2.2–F2.4, F2.8, F7.1 |
| §7 | Single key, single model, gateway, ledger | F1.1–F1.13 |
| §8 | Autonomous pipeline development | F3.6–F3.13, F5.4, F6.7 |
| §9 | Execution Arena and methodology | F2.9, F4.7, F4.8, F7.7 |
| §10 | Advanced telemetry | F2.1, F4.1–F4.6, F4.14, F4.17, F5.8, F8.5 |
| §11 | Quality and acceptance criteria | F4.9–F4.11, F4.18 |
| §12 | Recommendation engine and interactive scoring | F4.12, F4.13, F4.19 |
| §13 | Interface | F0.11, F3.14–F3.16, F4.16–F4.19, F5.7–F5.9, F7.9 |
| §14 | Data model, API, event protocol | F0.4, F0.7, F0.8, F4.15 |
| §15 | Repo structure and deployment, export, CLI | §2, F0.12, F3.17, F5.5, F5.6, F5.10 |
| §16 | Security and operations | F1.1, F1.6, F2.11, F3.5, F3.10, F7.2–F7.8 |
| §17 | Sample end-to-end experiments | F0.13, F5.12, F6.11, F7.7 |
| §18 | Phases, acceptance tests, CI | §3, §14.1, §15 |
| §19 | Risks, ADRs | F0.3, §16 |
| §20 | Resources | F2.8 (docs snapshot), §13 |

---

## 15. CI/CD evolution

| Workflow | First phase | Trigger | Jobs |
|---|---|---|---|
| `ci.yml` | F0 | PR, `main` | ruff, mypy, ESLint, tsc, unit, integration (testcontainers), contract, generated-code check, import-linter, web build, compose smoke |
| `security.yml` | F0 | PR, nightly | gitleaks, Trivy (fs + image), dependency review, pip-audit, pnpm audit, `tests/security` fast subset (PR) / full (nightly) |
| `runtime-matrix.yml` | F2 | Changed runtime (PR), nightly (all), manual | Lock resolution, image build, smoke, capability, conformance — MockProvider |
| `integration-live.yml` | F4 | Nightly, manual | Budgeted real-model integration; no secrets to fork PRs; a cost-report artifact |
| `e2e.yml` | F3 | `main`, release | Playwright flows with compose |
| `release.yml` | F7 | Tag `v*` | Clean install, full AC suite, image scan, cosign signature, SBOM, pinned manifest, regression benchmark, export verification, GitHub Release |

**Rules:** The required checks are the `ci.yml` and `security.yml` (fast) jobs. Model cost spent in CI is not reported as user benchmark cost (TDP §18.4). Every workflow declares `permissions:` under the principle of least privilege; third-party actions are pinned by commit SHA.

---

## 16. Risks and mitigation

TDP §19.1 lists the product risks. The following are risks specific to the build process.

| Risk | Impact | Mitigation |
|---|---|---|
| Scope creep ("one more feature" in every phase) | Critical-path delay | The phase gate rule; a new request → issue + phase label; P1 work goes to F8 |
| Upstream API changes | Adapter breakage | Version pins, capability tests, `latest_verified`, Renovate groups |
| Real LLM test costs | Budget overrun | Mock by default; a nightly budget limit; a cost report |
| Contract breakage | Python/TS incompatibility | A single-source schema, codegen, compatibility tests, `schema_version` |
| Docs snapshot licensing issues | A distribution blocker | License check; docs that cannot be distributed are available only via local download |
| Event volume | DB performance | Partitioning, moving payloads to the artifact store, profile selection |
| Platform differences (Windows/macOS) | Installation failures | WSL2 as the official path, `scripts/` equivalents, `.gitattributes`, the wizard preflight |
| Dependence on a single person | A maintenance risk | ADRs, package READMEs, a target of at least two owners in CODEOWNERS |

---

## 17. Getting started: first PR sequence

The proposed PR sequence that will close F0. Each row is a separate, small, reviewable PR.

| # | Commit title (Conventional Commits) | Work package |
|---|---|---|
| 1 | `chore: add repository hygiene files` | F0.1 |
| 2 | `build: set up uv workspace with ruff, mypy and pytest` | F0.2 |
| 3 | `build: set up pnpm workspace with typescript, eslint and prettier` | F0.2 |
| 4 | `build: add pre-commit hooks and Makefile targets` | F0.2 |
| 5 | `docs(adr): add ADR template and ADR 0001-0016` | F0.3 |
| 6 | `feat(kernel): add ids, clock, errors, hashing and logging` | F0.6 |
| 7 | `feat(contracts): add JSON schemas v1` | F0.4 |
| 8 | `build(contracts): add python and typescript code generation` | F0.5 |
| 9 | `feat(api): add app factory, health endpoints and error middleware` | F0.7 |
| 10 | `feat(db): add alembic and initial migrations` | F0.8 |
| 11 | `feat(controller): add spec and candidate state machines` | F0.9 |
| 12 | `feat(controller): add postgres job queue with leases` | F0.10 |
| 13 | `feat(web): add application shell, routing and theme` | F0.11 |
| 14 | `build(infra): add compose core profile` | F0.12 |
| 15 | `test(fixtures): add doc-review task and dataset` | F0.13 |
| 16 | `ci: add ci, security and renovate configuration` | F0.14 |
| 17 | `chore(release): v0.1.0` | F0 gate |

---

## 18. Glossary

| Term | Meaning |
|---|---|
| Candidate | The implementation produced for one framework in an experiment |
| Attempt | A single build attempt of a candidate |
| Capability token | A run-scoped, short-lived internal access token issued to the worker; not the user's API key |
| Exit gate | The checklist required to close a phase |
| Control plane | The Arena's framework-independent management layer |
| Execution plane | The layer where the framework workers run in isolation |
| Freeze | Pinning of a candidate's source, image, spec, and toolset hashes |
| Golden fixture | Test data that pins an expected computation result |
| Held-out | Test data used only in evaluation, closed to the builder |
| Native evidence | A static/dynamic finding showing that the candidate really orchestrates with its own framework's primitives |
| Ranking revision | A saved ranking produced from the current metrics with specific weights |
| Runtime | A framework's version-pinned, isolated execution environment (image + lock + worker) |
| Usage ledger | A unique record of every physical model request; the canonical source of token accounting |
| Worker | The process inside a runtime that receives the RunSpec and runs the native pipeline |

---

**Summary:** Agentic Arena is built in nine phases. F0–F1 lay the single-model and contract foundation; F2 proves isolation with two frameworks; F3 adds the builder, F4 measurement and recommendation; F5–F6 complete the catalog to ten frameworks; F7 makes V1 (`v1.0.0`) releasable; F8 enables growth without changing the core. Every phase closes with a measurable exit gate, and all 28 acceptance tests in TDP §18.3 are verified on the V1 release pipeline.
