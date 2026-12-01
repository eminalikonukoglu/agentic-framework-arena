# Technical Development Plan — Agentic Framework Arena

> **One task. One model. Ten frameworks. Measurable results.**
>
> An open-source platform installable from a single GitHub repository that develops, runs and measures agentic pipelines tailored to the user's task, and recommends the most suitable framework with evidence-based justification.

**Document:** Product requirements + system architecture + technical implementation plan  
**Version:** 1.0 — Design specification  
**Date:** 24 November 2026  
**Status:** Pre-implementation plan; not a working product or a measured benchmark result.

---

## Table of Contents

1. [Vision, scope and immutable rules](#1-vision-scope-and-immutable-rules)
2. [Framework catalog](#2-framework-catalog)
3. [Open-source technology and repository selection](#3-open-source-technology-and-repository-selection)
4. [System architecture](#4-system-architecture)
5. [User journey and task definition](#5-user-journey-and-task-definition)
6. [Runtimes and version management](#6-runtimes-and-version-management)
7. [Single API key and single model](#7-single-api-key-and-single-model)
8. [Autonomous pipeline development](#8-autonomous-pipeline-development)
9. [Execution Arena and experiment methodology](#9-execution-arena-and-experiment-methodology)
10. [Advanced telemetry](#10-advanced-telemetry)
11. [Quality and acceptance criteria](#11-quality-and-acceptance-criteria)
12. [Recommendation engine and interactive scoring](#12-recommendation-engine-and-interactive-scoring)
13. [Interface design](#13-interface-design)
14. [Data model, API and event protocol](#14-data-model-api-and-event-protocol)
15. [Repository structure and distribution](#15-repository-structure-and-distribution)
16. [Security and operations](#16-security-and-operations)
17. [Example end-to-end experiments](#17-example-end-to-end-experiments)
18. [Development phases and acceptance tests](#18-development-phases-and-acceptance-tests)
19. [Risks, future scope and decision record](#19-risks-future-scope-and-decision-record)
20. [References](#20-references)

---

## 1. Vision, scope and immutable rules

### 1.1 Problem

When a developer wants to build an agentic product, which of LangGraph, Google ADK, CrewAI and the other infrastructures to use is usually decided based on documentation, GitHub popularity or other people's benchmark results. Yet a framework's suitability depends on the work to be done and the user's acceptance criteria. A framework that performs well in a generic benchmark may not be the best option for, say, long document analysis or a tool-heavy process.

Agentic Arena turns this decision into an experiment on the user's own problem. Once the single repository is installed, the user describes the task, the platform clarifies the requirements, produces an independent implementation for each framework that uses that framework's native features, runs it, evaluates the results and gives a justified recommendation.

### 1.2 Result delivered to the user

- For every selected framework: independent source code that is either tested or documented as to why it failed.
- Each implementation's graph/agent/topology view, tools, prompts, input/output contract and dependency lock.
- Separate breakdowns of development, validation, runtime and evaluation costs.
- Token, latency, quality, success, reliability, resource-usage and error analyses.
- A comparison screen that can be re-ranked instantly according to the user's priorities.
- The most suitable framework recommendation with reasons, limitations and alternatives; no definitive winner is declared when there is insufficient evidence.
- Export of the winning — or any other — pipeline as a standalone package that can run independently of the main platform.

### 1.3 Firm product decisions

| ID | Decision | Implementation rule |
|---|---|---|
| D01 | Single GitHub repository | The user does not install the 10 upstream repositories separately; the Arena prepares versioned runtime packages. |
| D02 | 10 frameworks | Nine Python environments and one TypeScript/Node environment; KOVAN is a separate optional plugin. |
| D03 | Native comparison only | Each framework develops the most suitable solution with its own native orchestration primitives. There is no user mode called Strict/Optimized. |
| D04 | Single API key, single model | In one experiment, planning, code development, all pipelines and LLM-based evaluation go to the same selected model. There is no hidden model fallback. |
| D05 | Three input modes | Natural language, visual requirement flow, import of an existing project/code. |
| D06 | Requirement approval | Ambiguities are resolved with interactive questions; the user may leave a field free. Development does not start without approval. |
| D07 | Expert developer agents | Code generation matched to the installed version's documentation and templates for each framework. |
| D08 | Isolated ready runtimes | Version-pinned images; warm-ready operation option, resource quotas. |
| D09 | Freshness and reproducibility | The newest **verified** stable release is the default; the version used in an experiment does not change afterwards. |
| D10 | Automatic verification | Code generation → security check → tests → bounded repair → benchmark. |
| D11 | Highly advanced telemetry | Common trace protocol, centralized token accounting, raw/normalized logs and a live interface. |
| D12 | Interactive recommendation | Quality, speed, token and reliability weights are adjustable; first acceptance criteria, then ranking. |

Re-running previous ideas, export, statistics and custom framework plugin support are also included in this plan as design defaults. During the initial engineering phase the core infrastructure can be validated with five runtimes; **the first completed product release must contain ten runtimes.**

### 1.4 What does native comparison prove?

The same problem, test data, acceptance criteria, allowed tools, model, resources and development budget stay fixed. The number of agents, task-appropriate design of prompt content, state sharing, conditional routing, parallelism, memory usage and the native retry strategy are free. Steps the user mandates are preserved in every implementation.

What this measures is **the performance of the application the Arena can produce with each framework under the same conditions**; it is neither the mathematically best of all possible implementations nor the standalone speed of the framework runtime. For example, if a pipeline uses fewer agents, part of its advantage may come from the design. This difference must be explained in the report. Without adding separate user modes, no-op, mock and gateway calibration tests can be run for system-internal diagnostics; these do not participate in the real task score on the leaderboard.

### 1.5 Out of scope (V1)

- Different models or provider fallback per framework; model arena and model routing.
- Asking the user for a separate subscription or a separate API key for each framework.
- Cross-framework hybrid pipelines and automatic migration (equivalent solutions can be produced for an imported project; there is no one-to-one migration guarantee).
- Unauthorized access for cloud accounts, external data sources, payment processing or production deployment.
- Performance scores based on GitHub stars; hidden benchmark results; automatic external data sharing.
- Including AutoGen, which is in archive/maintenance mode, in the default catalog alongside MAF.

## 2. Framework catalog

The catalog is fixed at 10 frameworks. Versions are not made permanent by being written manually into the document; the release registry returns the verified version and image digest at installation time. Package names are finalized by testing against the installed upstream release. The components below are architectural design targets; API compatibility must be verified with a smoke test for every release.

| ID | Framework / official repo | Runtime | Native paradigm | Example strong use |
|---|---|---|---|---|
| langgraph | [LangGraph](https://github.com/langchain-ai/langgraph) | Python | State/graph | Controlled loops, fan-out/fan-in |
| google-adk | [Google ADK](https://github.com/google/adk-python) | Python | Hierarchical agents/workflows | Expert agent delegation |
| microsoft-af | [Microsoft Agent Framework](https://github.com/microsoft/agent-framework) | Python | Agent/executor/workflow | Enterprise orchestration and checkpointing |
| openai-agents | [OpenAI Agents SDK](https://github.com/openai/openai-agents-python) | Python | Agent loop/handoff | Lightweight agent coordination |
| crewai | [CrewAI](https://github.com/crewAIInc/crewAI) | Python | Crew/role/task/flow | Collaboration and reporting |
| agno | [Agno](https://github.com/agno-agi/agno) | Python | Agent/Team/Workflow | Team coordination, sessions |
| pydantic-ai | [Pydantic AI](https://github.com/pydantic/pydantic-ai) | Python | Typed agent/dependency/graph | Schema-validated output, tool contracts |
| llama-agents | [LlamaAgents](https://github.com/run-llama/llama-agents) | Python | Event-driven async workflows | Event-based parallel document analysis |
| smolagents | [Smolagents](https://github.com/huggingface/smolagents) | Python | Code/Tool-calling agent | Problem solving via code and tools |
| mastra | [Mastra](https://github.com/mastra-ai/mastra) | TypeScript | Agent/workflow | Typed workflow in the Node ecosystem |

### 2.1 LangGraph

- **Repo:** https://github.com/langchain-ai/langgraph — **Docs:** https://docs.langchain.com/oss/python/langgraph/overview
- **How it works:** In an open execution graph like StateGraph, nodes read and update state, and edges determine the next step. Tools such as conditional routing, dynamic fan-out and join, reducers, checkpoints and interrupts permit different topologies.
- **Expert developer approach:** First design the state schema of the work; use parallel nodes/Send for independent work, a conditional validation loop and subgraphs where needed. Do not create nodes just to increase the agent count. Enable checkpointing when it is needed and measure its overhead.
- **Adapter:** graph run/stream events, node identity, state updates, checkpoint metrics, common model client and tool wrapper.
- **Smoke:** conditional branch, two parallel nodes, reducer, model call, streaming and checkpoint resume.

### 2.2 Google ADK

- **Repo:** https://github.com/google/adk-python — **Docs:** https://adk.dev/
- **How it works:** Agents are defined through root/sub-agent relationships, tools and workflow components; the runner provides event flow, session/state management and different orchestration options.
- **Expert approach:** an expert sub-agent where delegation is needed, sequential for fixed serial work, parallel for independent work, a bounded loop for validation; do not use unnecessary LLM routing.
- **Adapter:** runner events, session state deltas, agent transfers, model calls, tool events. A verified LiteLLM/custom model bridge for external model connectivity.
- **Smoke:** root→subagent, parallel execution, structured tool, common gateway, session isolation.

### 2.3 Microsoft Agent Framework (MAF)

- **Repo:** https://github.com/microsoft/agent-framework — **Docs:** https://learn.microsoft.com/en-us/agent-framework/ — [AutoGen migration guide](https://learn.microsoft.com/en-us/agent-framework/migration-guide/from-autogen/).
- **How it works:** Multi-step systems can be built with agents and executor/workflow components that operate on messages. It is the successor of the AutoGen and Semantic Kernel lineage; it is not identical to the AutoGen API. V1 Python runtime; .NET is not a separate comparison variant.
- **Expert approach:** typed messages, workflow executors, branching, native orchestration patterns where appropriate and durability mechanisms.
- **Adapter:** executor/agent events, workflow edges and messages, model client, checkpoint and OTel integration if present.
- **Smoke:** two executors, conditional routing, tool, selected provider/gateway, verification of interrupt/resume support if available.
- **Verification note:** While this document was being prepared, the repository page returned a 404 response when reopened. The official README link relayed by the user and the Microsoft documentation were taken as the basis; for automated registry admission, repository access, packages/releases and APIs must additionally be verified.

### 2.4 OpenAI Agents SDK

- **Repo:** https://github.com/openai/openai-agents-python — **Docs:** https://openai.github.io/openai-agents-python/
- **How it works:** Runner, model call/tool loop, agent handoff, agents-as-tools, guardrails and session components. Handing over control and calling another agent as if it were a tool are distinct design options.
- **Expert approach:** a minimal agent loop for simple tasks, handoff for expertise transitions, agents-as-tools for subtasks; test output guardrails if needed.
- **Adapter:** trace processor, run items, handoffs, tool calls and streaming. An appropriate custom model/client for an OpenAI-compatible provider; there is no silent fallback when Responses and Chat Completions are incompatible.
- **Smoke:** two agents over the selected model, tool, handoff and token verification. Non-default trace export is off; local telemetry is used.

### 2.5 CrewAI

- **Repo:** https://github.com/crewAIInc/crewAI — **Docs:** https://docs.crewai.com/
- **How it works:** Agent role and goal, task sharing via Task and Crew; control flow via Flow. Serial or hierarchical task management can be used.
- **Expert approach:** roles must have genuinely different responsibilities. Deterministic control via Flow where needed, autonomous collaboration via Crew; if a manager is used, its extra cost is included. The same model is mandatory across all agent/manager/helper calls.
- **Adapter:** task/step callbacks, agent messages, LLM and tool invocations, context sharing; centralized token logging.
- **Smoke:** a two-task crew, data hand-off, output schema, correct model identity and no unwanted external telemetry.

### 2.6 Agno

- **Repo:** https://github.com/agno-agi/agno — **Docs:** https://docs.agno.com/
- **How it works:** Agent, Team and Workflow layers for expert coordination, model and tool access, state/session and memory.
- **Expert approach:** a single agent when it suffices instead of an unnecessary team manager; Team or Workflow for complex tasks, permitted session storage and memory appropriate to the requirement.
- **Adapter:** native run events, team member events, session information, tool calls and model client.
- **Smoke:** team/workflow, tool, common model, clean session, stream events.

### 2.7 Pydantic AI

- **Repo:** https://github.com/pydantic/pydantic-ai — **Docs:** https://ai.pydantic.dev/
- **How it works:** Typed agent outputs, dependency injection and validated tool inputs; more complex flows can be built with agent delegation and graph infrastructure.
- **Expert approach:** map the common output schema onto the native type system; measure validation errors; use delegation or graphs when the work requires it. Type safety is not a substitute for semantic correctness.
- **Adapter:** agent run/stream, validation retries, dependency and tool events, OTel; route the model provider through the central client.
- **Smoke:** typed output, invalid tool parameter, corrective retry and a multi-agent task.

### 2.8 LlamaAgents / LlamaIndex Workflows

- **Repo:** https://github.com/run-llama/llama-agents — **Docs:** https://developers.llamaindex.ai/python/llamaagents/workflows/
- **How it works:** Asynchronous steps receive and emit events; event types define the flow. `llama-index-workflows` is the core execution package; LlamaIndex core agents are used as a complement if needed.
- **Expert approach:** event fan-out/fan-in, state context, asynchronous steps and, where needed, native agent workflow. If retrieval is required, comply with the common data/tool policy; do not call a different embedding model.
- **Adapter:** workflow events, step execution, context snapshots, event queue and LLM client.
- **Smoke:** event emission/consumption, parallel collector, stop event, single model and checkpoint if available.
- **Boundary:** The star count of the general LlamaIndex repository is not the standalone popularity of the Workflows engine.

### 2.9 Smolagents

- **Repo:** https://github.com/huggingface/smolagents — **Docs:** https://huggingface.co/docs/smolagents/
- **How it works:** CodeAgent lets the model compose tools as Python code; ToolCallingAgent can operate with structured calls. Delegation can be set up through managed agents.
- **Expert approach:** CodeAgent where solving through code is meaningful, an appropriate tool-calling agent otherwise; generated code is strictly executed in a separate sandbox.
- **Adapter:** step callbacks, tool calls, code execution spans, managed agent events and model wrapper.
- **Smoke:** allowed code execution, blocking of prohibited network/file access, tool calling, model rule.

### 2.10 Mastra

- **Repo:** https://github.com/mastra-ai/mastra — **Docs:** https://mastra.ai/docs/
- **How it works:** TypeScript agent and workflow primitives, typed step/branch/parallel, state and suspend/resume features; appropriate model/provider connection.
- **Expert approach:** TypeScript types, native step schemas, parallel and conditional flows; do not transpile it to Python and behave as if it were another framework.
- **Adapter:** Node worker, native trace and step events, common gateway HTTP client, artifact protocol. Node and Python spans are normalized with the same trace schema.
- **Smoke:** agent tool, typed step, parallel flow, abort and common model.

### 2.11 Common capability matrix

`Capability manifest` is produced from test results for each release. The table below shows the planned native approach; it is not a claim that every feature exists at the same quality in every release.

| Framework | Routing/coordination | Parallelism approach | State/memory | Telemetry source |
|---|---|---|---|---|
| LangGraph | Edge/conditional | Graph fan-out | State/checkpoint | Stream + wrapper |
| ADK | Root/sub-agent | Workflow agent | Session/state | Runner events |
| MAF | Executor/message | Workflow | Workflow state | Events/OTel |
| OpenAI SDK | Handoff/agent-as-tool | Task orchestration | Session/context | Trace processor |
| CrewAI | Crew/Flow | Task/flow | Crew/Flow state | Callback + wrapper |
| Agno | Team/Workflow | Team/workflow | Session/storage | Run events |
| Pydantic AI | Delegation/graph | Async graph/task | Typed deps/state | OTel/run events |
| LlamaAgents | Event routing | Async event steps | Context | Workflow events |
| Smolagents | Managed agents | Permitted async/tool plan | Agent memory | Step callback |
| Mastra | Workflow/agents | Native steps | Storage/state | Step/trace events |

Each adapter declares its event source as native or derived. If a capability is absent it is shown as `unsupported`; the platform does not pretend it exists by running another framework.

## 3. Open-source technology and repository selection

The goal is not to fork the ten frameworks but to install upstream packages as versioned dependencies. The Arena itself becomes an open-source, framework-agnostic control plane.

| Layer / repo | What does it do? | How the Arena uses it | Decision |
|---|---|---|---|
| [FastAPI](https://github.com/fastapi/fastapi) | HTTP API, validation, async | Control plane and SSE endpoints | Core |
| [Pydantic](https://github.com/pydantic/pydantic) | Data contracts | TaskSpec, event and API models | Core |
| [uv](https://github.com/astral-sh/uv) | Python dependency locking | Separate lockfile per runtime | Core |
| [pnpm](https://github.com/pnpm/pnpm) | Node package management | Mastra dependencies | Core |
| [Docker Compose](https://github.com/docker/compose) | Local service setup | Single-repo installation, profiles | Core |
| [LiteLLM](https://github.com/BerriAI/litellm) | Provider/model adaptation | Verified bridge for the single model gateway; Arena policy middleware additionally required | Core candidate |
| [OpenTelemetry Python](https://github.com/open-telemetry/opentelemetry-python) / [JS](https://github.com/open-telemetry/opentelemetry-js) | Trace, metric, context | Python/Node instrumentation | Core |
| [OTel Collector](https://github.com/open-telemetry/opentelemetry-collector-contrib) | Telemetry collection and routing | OTLP ingestion, filtering, batching, export | Core |
| [Grafana Tempo](https://github.com/grafana/tempo) | Trace storage | Waterfall and trace retrieval | Core/profile |
| [Prometheus](https://github.com/prometheus/prometheus) | Time-series metrics | Host/worker and gateway metrics | Core/profile |
| [PostgreSQL](https://github.com/postgres/postgres) | Relational data | Projects, runs, events, scores, queue state | Core |
| [React](https://github.com/facebook/react) | UI | Single-page workspace | Core |
| [React Flow](https://github.com/xyflow/xyflow) | Node-edge editor | Pipeline Designer, live graph | Core |
| [Apache ECharts](https://github.com/apache/echarts) | Data charts | Waterfall, Pareto, histogram and heatmap | Core |
| [shadcn/ui](https://github.com/shadcn-ui/ui) | UI components | Form, table, modal, slider | Core |
| [pytest](https://github.com/pytest-dev/pytest) / [Vitest](https://github.com/vitest-dev/vitest) | Test execution | Python/TS tests | Core |
| [Playwright](https://github.com/microsoft/playwright) | Browser tests | End-to-end UI acceptance tests | Core |
| [Renovate](https://github.com/renovatebot/renovate) | Dependency updates | Controlled update PRs, automatic tests | Core |
| [Trivy](https://github.com/aquasecurity/trivy) | Image and package scanning | Runtime release security gate | Core |
| [gVisor](https://github.com/google/gvisor) | Container isolation | Option for an untrusted code sandbox on Linux | Recommended hardened profile |
| [Inspect AI](https://github.com/UKGovernmentBEIS/inspect_ai) | Dataset/task/scorer | Evaluation pattern or adapter | Optional |
| [Promptfoo](https://github.com/promptfoo/promptfoo) | LLM test/eval | Regression suite adaptation | Optional |
| [Langfuse](https://github.com/langfuse/langfuse) | LLM observability | Optional local exporter | Optional |
| [Opik](https://github.com/comet-ml/opik) | LLM eval and trace | Alternative observability integration | Optional |
| [Phoenix](https://github.com/Arize-ai/phoenix) | Trace/evaluation | Research and visualization reference | Optional |
| [Agent Framework Analysis](https://github.com/amoul10/agent-framework-analysis) | Multi-framework testbed | Adapter and scenario design reference | Reference |
| [Agent Framework Benchmark](https://github.com/LukaszGrochal/agent-framework-benchmark) | Common tasks and local-first benchmark | Runner, common tools and result format reference | Reference |

**Minimal setup:** API, UI, PostgreSQL, model gateway, worker launcher and OTel Collector; in the first phase the artifact store is a local volume. A Tempo/Prometheus advanced-querying profile and optional S3-compatible storage are added. The advanced dashboard is the Arena's own interface; there is no need to install Langfuse, Opik and Phoenix all three at once.

Repository licenses and their transitive dependencies are reviewed with an SBOM before each release. If gateway/observability products in particular have open-core or differently licensed components, only the appropriately open-source parts are used. Code from reference repositories is not copied without verifying its license and quality.

## 4. System architecture

### 4.1 Separation of control plane and execution plane

```mermaid
flowchart TD
    U[Web UI / CLI] --> API[Control Plane API]
    API --> TS[Task Studio & Requirement Clarifier]
    TS --> SPEC[(Approved TaskSpec)]
    SPEC --> EC[Experiment Controller]
    EC --> KB[Versioned Framework Knowledge]
    EC --> DEV[Native Pipeline Builder]
    KB --> DEV
    DEV --> QA[Security / Test / Repair]
    QA --> RM[Runtime Manager]
    RM --> A[10 isolated framework runtimes]
    DEV --> GW[Single Model Gateway]
    TS --> GW
    A --> GW
    A --> TB[Shared Tool Broker]
    A --> OT[OTel Collector / Event Bus]
    DEV --> OT
    GW --> OT
    TB --> OT
    A --> ART[(Artifact Store)]
    ART --> EV[Independent Evaluation]
    EV --> GW
    EV --> OT
    OT --> DB[(Postgres / Trace / Metrics)]
    EV --> REC[Recommendation Engine]
    DB --> REC
    REC --> U
    ART --> EXP[Standalone Export]
```

The control plane depends on none of the compared frameworks. It manages orchestration with a simple Python state machine and a durable job queue. Thus, for example, the platform's own use of LangGraph does not influence the candidate's measurements. All LLM requests from generated pipelines pass through the gateway, and all external tools pass through the broker.

| Service | Responsibility | Boundary |
|---|---|---|
| API | REST, SSE, auth, input validation | Does not execute generated code. |
| Task Studio | Questions, requirement contract, approval | Does not silently make unknown fields mandatory. |
| Experiment Controller | State transitions, budget, queue, cancel, retry | Does not interfere with the candidate pipeline's business logic. |
| Framework Registry | Version, capability, docs, image | Does not change the approved experiment version. |
| Builder | Code, plan, tests, patches | Has no access to hidden test answers. |
| Runtime Launcher | Isolation, resource limits, worker lifecycle | Does not share the Docker socket with generated code. |
| Model Gateway | Single model, provider, tokens, rate limiting | Does not fall back to another model. |
| Tool Broker | Allowed tools, fixtures, audit | Grants no access to secret data or the control plane. |
| Telemetry | Span, event, metric, artifact reference | Does not double-count tokens. |
| Evaluator | Criterion results, evidence, judge | Has no access to the framework name or developer dialogue. |
| Recommendation | Eligibility, Pareto, weighted ranking | Does not treat missing data as success. |
| Exporter | Standalone project and report | Does not export keys/secrets or hidden tests. |

### 4.2 Work states

```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> Clarifying
    Clarifying --> AwaitingApproval
    AwaitingApproval --> Clarifying: revise
    AwaitingApproval --> Approved: user approves
    Approved --> Preflight
    Preflight --> Building
    Preflight --> Blocked: missing capability
    Building --> Validating
    Validating --> Building: bounded repair
    Validating --> Ready: pass
    Validating --> BuildFailed: budget exhausted
    Ready --> Queued
    Queued --> Running
    Running --> Evaluating
    Running --> RunFailed
    Evaluating --> Completed
    Evaluating --> EvaluationFailed
    Completed --> Exported
```

This state machine also exists at the candidate level; when one framework hits a build failure, the others can continue. The experiment result can be `completed`, `completed_partial`, `blocked`, `cancelled` or `failed`. Cancellation and recovery are performed idempotently according to each job's checkpoint. If an approved spec changes, a new revision and a new experiment are opened.

## 5. User journey and task definition

### 5.1 Three input modes

**Task Mode:** The user describes the goal, data, desired output or existing workflow in natural language. The system drafts it, asks questions if needed and produces an approvable TaskSpec.

**Pipeline Mode:** With React Flow the user draws the mandatory work steps, inputs/outputs, tools, dependencies and conditions. This is a **work requirement graph**, not a native runtime graph. The user asks that the dependencies they mandate be preserved; free steps may be redesigned in each framework. Every node can be marked `required`, `suggested` or `free`.

**Import Mode:** A ZIP or local repository snapshot is uploaded. The file tree, entry points, tests, schemas and tool requirements are read statically. Code is not automatically considered trusted; no import script is executed before scanning. The user confirms the business purpose and the behaviors to preserve. Existing framework code can serve only as a reference; independent native solutions are prepared for the other frameworks.

### 5.2 Clarifier — the pre-development question mechanism

Questions are not forced into a fixed 30-field form. The LLM first finds the mandatory ambiguities; the UI groups similar questions and presents them one section at a time. If the user's answers require a new question, one is created. The same question is never asked twice.

| Topic | Example question | Answer types |
|---|---|---|
| Purpose | What must be produced on successful completion? | Text / code / JSON / report / custom |
| Input | Which documents or data sources will be used? | Files, fixtures, allowed URLs, user-defined |
| Mandatory step | Must cross-validation be a separate stage? | Mandatory / suggested / free |
| Quality | Which accuracy/format criterion must be passed? | Threshold / rubric / user decision |
| Duration | Is there a maximum runtime limit? | 60 s / custom / free |
| Tokens | Is there a token limit per task? | Limit / optimize / free |
| Agent count | Is a specific number of agents required? | Fixed / range / framework decides |
| Tools | Are internet, file reading or code execution allowed? | Allowlist / off / sandbox |
| Tests | Is there an expected answer or test sample? | Provided / generate / manual evaluation |
| Priority | Which matters more: quality, speed or cost? | Slider or default |
| Repetitions | How many independent runs will be performed? | 1 / 5 / 30 / custom |
| Budget | Total development + experiment spend? | Numeric limit / approved safe default |

Each field's state is recorded as `required`, `preferred`, `free`, `not_applicable` or `unresolved`. Example: `duration.max_s: null, policy: free` means there is no acceptance threshold for work duration; the system-level mandatory runaway timeout still applies. A free criterion does not automatically drop out of being a ranking metric: if the user wishes, duration can be measured and weighted; if not, its weight is set to zero.

Mandatory technical information: model connection, data access permission, output definition, at least one validity check, security boundaries and a finite resource budget. If everything is free, the system proposes minimum schema/workability criteria and the user approves them. If no ground truth exists for real-world accuracy, a subjective quality rubric is used and the uncertainty is reported; no accuracy guarantee is given.

### 5.3 Approval screen

- Task summary, assumptions, mandatory steps and allowed flexibility.
- Selected frameworks (default on), model name, provider, test samples and repetition count.
- Hard and soft criterion table; free fields clearly visible.
- Development and runtime budget along with the projected upper bound of calls; if the cost price is unknown, the estimate is `unknown`.
- The user chooses `Approve & Build`, `Edit`, `Save Draft` or `Cancel`. Approval is tied to the spec hash. After approval, criteria, model and experiment data do not change.

### 5.4 Example TaskSpec (YAML)

```yaml
schema_version: 1
project_id: doc-review
revision: 1
input_mode: natural_language
task:
  objective: 'Analyze the documents, find contradictions and produce an evidence-backed report.'
  output_schema_ref: schemas/report.json
  language: tr
  required_steps: [read_documents, identify_conflicts, cite_evidence]
  free_design: [agent_count, topology, prompt_strategy, memory_strategy]
model:
  connection_ref: user-model-01
  model_id: selected-model
  temperature: 0.2
  max_output_tokens: 4096
  fallback: disabled
frameworks:
  - langgraph
  - google-adk
  - microsoft-af
  - openai-agents
  - crewai
  - agno
  - pydantic-ai
  - llama-agents
  - smolagents
  - mastra
comparison_mode: native
inputs:
  dataset_ref: datasets/docs-v1
  tools_allowlist: [read_document, find_evidence]
  internet: false
criteria:
  - id: valid_schema
    policy: required
    evaluator: json_schema
    threshold: 1.0
  - id: conflict_f1
    policy: required
    evaluator: labeled_f1
    threshold: 0.90
  - id: runtime
    policy: free
    max_seconds: null
  - id: token_usage
    policy: preferred
    direction: minimize
experiment:
  repetitions: 5
  execution_order: sequential_interleaved
  independent_sessions: true
  build_budget_per_framework: {max_attempts: 4, max_tokens: 60000, max_seconds: 1200}
  runtime_budget_per_run: {max_calls: 40, max_tokens: 100000, watchdog_seconds: 600}
  seed_policy: fixed_if_supported
ranking:
  weights: {quality: 40, speed: 25, token: 20, reliability: 15}
  min_quality: 85
```

The numbers are example configuration, not measured results or thresholds mandatory for every task. Model identity, provider and parameter capabilities are verified during preflight. `max_output_tokens` is safely mapped onto the range supported by the selected model.

## 6. Runtimes and version management

### 6.1 Isolated runtime model

For each framework, an OCI image, a separate dependency lock, a native example set, an offline docs snapshot and a small worker entrypoint are prepared. The reason the Python frameworks are not merged into a single venv is dependency conflicts and version independence. Mastra uses a Node image. The Docker path that requires no host Python/Node installation is the default.

| State | Meaning |
|---|---|
| NOT_INSTALLED | The image does not exist yet. |
| PULLING / BUILDING | Preparation is in progress. |
| READY_COLD | Image and docs ready, container not started. |
| READY_WARM | An idle runtime is ready; no task state. |
| BUSY | One job active. |
| DEGRADED | Capability or smoke test failed. |
| UPDATE_AVAILABLE | A new release has been verified and can be selected. |
| BLOCKED | There is a security, compatibility or provider blocker. |

Installation prepares all ten images; if the warm profile is enabled, the user keeps the selected runtimes on standby. The default cold-ready image keeps RAM consumption low. The warm/cold startup difference is recorded in the benchmark. Every run gets a fresh workspace, a clean session and its own artifact directory. State is cleaned according to the cache policy; results are not contaminated by hidden caches outside the framework.

### 6.2 Manifest

```yaml
id: langgraph
upstream: https://github.com/langchain-ai/langgraph
runtime: python
package: langgraph
release_version: '<resolved-stable-version>'
image_digest: 'sha256:<digest>'
lockfile_sha256: '<hash>'
docs_revision: '<release-tag-or-commit>'
worker_protocol: 1
capabilities:
  tool_calling: verified
  streaming: verified
  parallel_graph: verified
  checkpoint: verified
  gateway_compatibility: pending_provider_probe
security: {sbom_ref: '<artifact>', scan_status: passed}
status: ready_cold
```

These placeholders are replaced with real values by the build. `verified` can be used only with a test record. Each manifest stores its capability list and which test proved it.

### 6.3 Update Manager

1. The stable release is detected from upstream GitHub releases and package registries; prereleases are optional and off by default.
2. Renovate or a release watcher opens the new manifest candidate. A lockfile is produced; the base image and digest are pinned.
3. Docs examples compatible with the upstream release are archived; an SBOM and vulnerability scan are performed.
4. Install/import, model probe, tool, streaming, cancellation, resource and regression tests run. Real LLM tests are limited and explicitly billed; CI runs with mocks by default.
5. If approved, the `latest_verified` pointer is updated atomically. On failure, the last good version remains; the UI shows why the new version is blocked.
6. Experiments already started finish with the old digest. Images that serve as the reference for historical experiments are not deleted; the user manages the storage policy.

The user can perform `Update All`, `Pin Version`, `Rollback` and `Verify Runtime` operations. Old experiments can be reproduced in the user's own environment; that the remote model provider continues to serve the same model snapshot is a condition the Arena cannot guarantee.

### 6.4 Runtime protocol

The control plane sends each worker a versioned JSON job; native execution with framework-specific code happens inside the worker.

```typescript
interface RuntimeAdapter {
  manifest(): Promise<FrameworkManifest>;
  preflight(config: PreflightSpec): Promise<CapabilityReport>;
  validate(artifact: ProjectArtifact): Promise<ValidationReport>;
  execute(spec: RunSpec): AsyncIterable<ArenaEvent>;
  cancel(runId: string): Promise<void>;
  exportProject(runId: string): Promise<ArtifactRef>;
}
```

This API is not a common graph DSL. Python/Node workers serve the same job protocol over HTTP or stdio JSONL. The candidates' framework API, agent loop and scheduler live in their own code. The platform standardizes only lifecycle, model/tool access, trace and result contracts.

## 7. Single API key and single model

### 7.1 User experience

On the Settings → Model Connection screen the user selects one API key, a provider, a base URL if needed and a single model ID. The API key is kept encrypted in the secret store; the UI shows only masked trailing characters. `Test Connection` tests access, the model ID, tool calling, streaming, structured output, usage and, where applicable, seed/temperature support. If the provider offers a model list it is displayed; otherwise the model ID is entered manually.

In V1, all LLM calls go **to the same model identity and the same provider connection**: task clarification, architecture planning, expert coding agents, code review, test repair, the 10 running pipelines and the LLM judge. External coding CLIs that require a separate model/subscription are outside V1's scope. The platform uses its own coding harness with the same model connection. Deterministic parsers, test runners and lint tools do not count as models.

Local OpenAI-compatible servers can be supported; for local connections that require no authentication, an empty/local connection secret may be accepted, but the same single-model rule applies. Calls that go to a second model or a secret service — external embedding, reranking, moderation, vision, hosted search — are forbidden in V1. For retrieval, a common deterministic BM25/lexical search or a user-provided precomputed index can be used. If the selected model offers multimodal features under the same ID, they are available equally to all candidates.

### 7.2 Gateway security and routing architecture

```mermaid
flowchart LR
    B[Builder / Clarifier / Judge] --> G[Arena Gateway]
    F[10 Framework Workers] --> G
    G --> P[Policy: Model Lock, Budget, Usage, Trace]
    P --> C[Provider Adapter]
    C --> M[Single Selected Model]
    S[(Encrypted API key)] --> C
    P --> T[(Usage Ledger)]
```

The gateway authenticates internal connections with a short-lived run-scoped capability token. These tokens are not the user's API key; they are the Arena's internal security mechanism. The provider key is never given to any worker, generated code or coding prompt. The worker's outbound network is closed except for the gateway and the tool broker.

- `model_id`, `connection_id`, `experiment_id`, `phase`, `run_id` and `span_id` pass policy validation. Generated code's model override request is refused with 403.
- A LiteLLM or thin custom provider adapter layer translates the call to the appropriate protocol. Hiding the model name behind an alias to call another model is forbidden.
- Semantic differences between Chat Completions and Responses are stated in the capability report. If information is lost in transforming tool definitions, JSON schemas or reasoning parameters, it is recorded; if the requirement cannot be met, preflight is blocked.
- The provider may change its internal model snapshot. The response model name and fingerprint/revision are recorded when available; no strict reproducibility claim is made.
- The same model sampling profile is applied across all candidate runtimes. Unsupported parameters are not forced; deviations are recorded. Prompt content and call counts are free in the native design.
- Rate limiting is enforced with a common token bucket; provider 429s, backoff, timeouts, client cancellations and queue times are logged separately.
- Framework-native retries and gateway retries are counted in separate layers; infinite layered retries are prevented. Every physical provider attempt receives a single unique `request_id`.
- Budget reservation is atomic; concurrent calls cannot exceed the total limit by a wide margin. Consumption already sent to the provider during streaming may not be fully reclaimable; the cap and the remaining uncertainty are shown in the UI.

### 7.3 Usage ledger and cost

`UsageLedger` keeps every physical model request as a single record. The gateway is the canonical source; framework counters are kept for reconciliation. If provider usage exists it comes first; otherwise `estimated` with a suitable tokenizer; if neither is possible, `unknown`. Estimated values are not presented as exact measurements. Where cache and reasoning counters are subsets of the input/output total, they are not added again.

Each record: request id, provider request id, phase, experiment/run/candidate/span id, requested/resolved model, input/output/cache-read/cache-write/reasoning tokens, raw usage, source, price snapshot, estimated/confirmed cost, retry parent, outcome, latency, TTFT. Secrets and raw headers are not stored.

Phases: `clarification`, `architecture`, `development`, `review`, `repair`, `runtime`, `evaluation`, `platform_diagnostics`. Runtime ranking uses only `runtime` consumption. Total project spend shows every phase separately and in total. If the same pipeline will later be run N times, the development-cost amortization is optionally shown as `build_cost / N + mean_runtime_cost`.

## 8. Autonomous pipeline development

### 8.1 Builder components

| Role | Input | Output |
|---|---|---|
| Requirement Clarifier | User task and answers | TaskSpec to be approved |
| Chief Architect | Approved spec, capability matrix | Framework-agnostic requirement package, test contract |
| Framework Specialist (10 of them) | The same spec, its own docs and templates | Native design and code |
| Static Reviewer | Code, policy, output contract | Findings and patch request |
| Test Runner | Code and public fixture | Deterministic test report |
| Repair Agent | Errors, logs, docs | Bounded code patch |
| Independent Evaluator | Locked output, private tests and rubric | Score, evidence and uncertainty |

These are separate roles and contexts, not separate models. The ten specialists all work with the same selected model. The Chief Architect does not impose a common solution topology; it defines only inputs/outputs, mandatory work behaviors, tool permissions and criteria. Coding agents are not shown each other's code or benchmark results by default.

### 8.2 Framework Knowledge Base

For each installed release, release docs, the API reference, examples, the deprecated-API list, release notes, a provider connection example, a tested native skeleton and the capability manifest form one package. If RAG is needed, a deterministic lexical index is used; no second model is called. Specialist agents see the source path/tag of the docs fragment. Commands or prompt-injection-like text in the docs are never executed as instructions.

Specialist prompt components:

1. Framework name, exact installed version, allowed primitives and verified examples.
2. The user's locked TaskSpec, the common model and tool contract.
3. Required artifact files, entry point, output schema, test obligations.
4. Use the framework's strengths; do not add unnecessary agent/tool/model calls.
5. Security policy, budget, forbidden secret/network access and the ban on importing another candidate framework.
6. Current code, test report, remaining token/attempt budget and the errors to fix.

### 8.3 Build lifecycle

```mermaid
flowchart TD
    S[Approved TaskSpec] --> N[Native Architecture Proposal]
    N --> K[Generate Files / Patch]
    K --> L[Lint, Import, Security, Model Policy]
    L --> Q{Static gate passed?}
    Q -- No --> R[Repair with bounded budget]
    Q -- Yes --> T[Unit / Integration / Smoke]
    T --> P{Tests passed?}
    P -- No --> R
    R --> K
    P -- Yes --> V[Freeze candidate code + manifest]
    V --> E[Benchmark on held-out data]
```

Code generation is done with a tool-based harness: `list_files`, `read_file`, `write_file`, `apply_patch`, `search_docs`, `run_lint`, `run_test`, `inspect_trace`. Commands are restricted by an allowlist inside the sandbox. A generated `Dockerfile` or install script is never automatically built with elevated privileges; going outside the upstream dependency allowlist requires additional approval.

Every candidate starts with equal resources: the same model, the same public task fixtures, the same maximum model calls/tokens/duration/repair attempts. Unequal docs quality is noted as a limitation in the report. No hidden extra chances are given to a failing framework. If the budget changes, a new experiment revision is opened for all candidates under the same policy.

### 8.4 Native quality control

- Does the target framework really do the orchestration work? Merely importing and building the whole agent loop with raw Python/another framework is invalid.
- Simple deterministic helper functions, data parsing, math, async I/O and test code are normal; non-native orchestration bypass is detected.
- Are the hard requirements and tool policy satisfied? Was the topology the user left free designed independently?
- Is no candidate hard-coding fixture answers or reaching hidden evaluation data?
- Is there no LLM/embedding call outside the gateway, no hidden network, no circumvention of the token limit or writing of its own score?
- Does the source code run? Do the output schema, smoke test and public tests pass?

A code reviewer LLM's judgment is not trusted on its own. AST/import analysis, the dependency graph, egress policy, run traces and tests are used together. Each native design's short rationale and the framework APIs actually used are retained.

### 8.5 Development artifacts

Every build attempt has a file-snapshot hash, plan summary, model requests and outputs (if policy allows), patch diffs, test stdout/stderr, error classes, tokens, duration and artifact records. After a successful candidate freeze, `source_digest`, `image_digest`, `spec_hash` and `toolset_hash` are bound. Candidate code is not automatically rewritten at runtime; repair happens only during the build phase. Runtime native self-correction is a different thing and is included in the usage budget.

## 9. Execution Arena and experiment methodology

### 9.1 Preconditions

Model capability, runtime health, disk and RAM, tool fixtures, schemas, dataset splits, permissions, budget and the approved spec hash are checked. Unsupported candidates appear as `not_comparable` or `blocked`; the model is not changed. By default all ten frameworks are selected; the user may choose a subset and the recommendation applies only to the selected/comparable set.

### 9.2 Execution order

The default is sequential and interleaved: A, B, C ... followed by a second round with a different seed/randomized order. This prevents time-varying provider congestion from systematically shifting in favor of one framework. The same dataset example runs with the same input hash in all candidates. Running ten candidates simultaneously on one model API would create rate-limit and queue effects, so it is not the default for independent speed comparison. Parallel load testing can be selected, but the report carries a separate `load_profile` label; sequential and parallel results are not blended into one average.

- Every runtime starts with a fresh session and the same initial state.
- CPU/RAM quotas and network/tool access policy are fixed. Node/Python's natural runtime differences are measured.
- Cold start (`image pull`, process startup, import) is separated from warm execution; end-to-end user time may include both.
- Cache policy (disabled if possible / cold / natural warm) is fixed; if provider cache cannot be turned off, the observed cached-token amount is reported.
- Tool fixtures are frozen whenever possible. If live web or external data is mandatory, snapshot/capture-replay is preferred; real-time data differences are reported.
- Benchmark output goes to private evaluation. If the developer agent sees the result and changes the code, that is a new candidate and a new experiment.

### 9.3 Repetitions and statistics

Recommended: smoke 1; quick trial 5; standard 30; advanced research 100+ samples/repetitions. The user can reduce this to fit the budget. Thirty repetitions of one test input and thirty different inputs are not the same scope: dataset coverage and stochastic repeat are separate dimensions. For large tasks, smoke all candidates first, then a user-approved number of final measurements; the reasons failing candidates were dropped are retained.

Comparison measures: median/P50, mean, P95, P99 (when the sample count is sufficient), IQR, stdev, sample count, timeout/cancel counts, success rate, Wilson or an appropriate bootstrap confidence interval; where possible, differences over paired samples. With 5 samples, no reliable P99 claim is made and no definitive winner is declared over a small difference.

Per-task results are separated into `passed`, `failed`, `timeout`, `cancelled`, `infra_error`, `not_run` and `invalid`. Genuine framework failures count toward the success rate; a platform fault verified with independent evidence is reported separately and can be retried under a predetermined retry policy. The cost of failed runs is included. If only successful samples' latency distribution is shown, the label states it explicitly; the observed time of all runs is reported separately.

### 9.4 Measurement plan

| Test | What does it measure? | V1 position |
|---|---|---|
| Native task benchmark | Real application performance on the user's task | Main ranking |
| Gateway calibration | Extra latency of the common gateway, token accounting | System diagnostics |
| Runtime smoke/no-op | Process startup and basic framework operation | System diagnostics |
| Fault injection | Timeout, controlled tool failure, recovery | Optional native scenario |
| Load profile | Throughput/queue under fixed concurrency | Optional, separate report |
| Pure Python baseline | An equivalent reference solvable without a framework | Optional, outside the catalog |

None of these diagnostic tests is a separate strict/optimized comparison mode. The framework the product recommends to the user is selected only through the approved native task evaluation.

## 10. Advanced telemetry

### 10.1 Design goals

Every API request, agent, node, event, tool, code-generation attempt and artifact is linked together. When a framework is slow, the user sees **which step affected it, why and by how much**. Telemetry is also the infrastructure for replay, audit, comparison and debugging.

```mermaid
flowchart TD
    N[Native Events: Python / Node] --> A[Framework Adapter]
    G[Gateway Usage Ledger] --> C[Canonical Event Processor]
    B[Builder / Test / Evaluator] --> C
    A --> C
    H[Host / Container Sampler] --> C
    C --> Q[Durable event queue / spool]
    Q --> P[(PostgreSQL events and summaries)]
    Q --> O[OTel Collector]
    O --> T[(Tempo traces)]
    O --> M[(Prometheus metrics)]
    Q --> S[(Artifact store: logs / payloads)]
    P --> UI[SSE live UI / Query API]
    T --> UI
    M --> UI
```

OpenTelemetry GenAI semantic conventions are open to evolution, so the version in use is pinned in the manifest. `gen_ai.*` fields are mapped according to the standard; the Arena's own fields are kept under the `arena.*` namespace. High-cardinality fields such as run_id/agent_id are not converted into Prometheus labels; they are kept in the trace/event DB.

### 10.2 Trace hierarchy and event vocabulary

Example: Experiment → Candidate → Run → Agent/Workflow step → LLM/tool/state child spans. If a true asynchronous parent-child relationship is impossible, the causal relation is shown via `span links`. Framework-native node/event IDs are bound to the normalized agent/span ID.

| Event group | Example events |
|---|---|
| Task | `task.created`, `question.asked`, `answer.received`, `spec.approved` |
| Runtime | `runtime.pull`, `runtime.ready`, `worker.start`, `worker.stop`, `health.failed` |
| Build | `architecture.proposed`, `file.created`, `patch.applied`, `test.started`, `test.finished`, `repair.requested`, `candidate.frozen` |
| Run | `run.queued`, `run.started`, `run.finished`, `run.timeout`, `run.cancelled` |
| Agent | `agent.started`, `agent.completed`, `agent.waiting`, `agent.failed`, `handoff` |
| Workflow | `node.scheduled`, `node.started`, `node.finished`, `branch.selected`, `join.wait`, `loop.iteration` |
| LLM | `llm.request`, `llm.first_token`, `llm.usage`, `llm.response`, `llm.error`, `llm.retry` |
| Tool | `tool.started`, `tool.finished`, `tool.error`, `tool.denied` |
| State | `state.read`, `state.update`, `checkpoint.write`, `checkpoint.restore` |
| Artifact | `artifact.created`, `artifact.updated`, `artifact.finalized` |
| Eval | `criterion.started`, `criterion.result`, `judge.response`, `evaluation.completed` |
| Budget | `budget.reserved`, `budget.warning`, `budget.exhausted` |
| Integrity | `telemetry.gap`, `usage.reconciled`, `policy.violation`, `event.dropped` |

Example event envelope:

```json
{
  "schema_version": 1,
  "event_id": "evt-001",
  "experiment_id": "exp-01",
  "candidate_id": "langgraph-r1",
  "run_id": "run-001",
  "trace_id": "32hex-placeholder",
  "span_id": "16hex-placeholder",
  "parent_span_id": null,
  "sequence": 42,
  "timestamp_utc": "2026-11-24T08:00:00.000Z",
  "monotonic_ns": 12000000,
  "clock_id": "worker-1-process-42",
  "phase": "runtime",
  "framework_id": "langgraph",
  "event_type": "llm.usage",
  "source": "gateway",
  "observation": "measured",
  "payload": {
    "request_id": "req-123",
    "model_id": "selected-model",
    "input_tokens": 1200,
    "output_tokens": 300,
    "cached_input_tokens": 200,
    "usage_source": "provider"
  },
  "artifact_refs": []
}
```

`observation` = measured / provider_reported / derived / estimated / unsupported. When computing durations across clocks, monotonic values from different processes are not subtracted from each other; each process measures its own elapsed time, and the UTC timeline is shown with the possibility of clock skew. Queue, gateway and provider durations are separate spans.
### 10.3 Latency and execution metrics

| Metric | Measurement definition |
|---|---|
| End-to-end | Wall clock from run acceptance to completion of the final artifact/output |
| Execution latency | From worker job start to finishing the result |
| Queue latency | Schedule → worker start |
| Cold start | Container/process start + import/init; image pull separate |
| TTFT | From the model request crossing the gateway/provider boundary to the first observed token/delta |
| Time to first useful output | First meaningful output event to the user; defined in the task spec |
| LLM request duration | Total duration of one physical provider request |
| LLM active union | Union duration of the LLM spans on the run's time axis |
| Tool duration | Tool broker call duration; queue/exec separation |
| Agent duration | Native agent span elapsed; may overlap with child spans |
| Scheduling delay | Ready node → node start (if observable) |
| Handoff latency | Observable time between dispatch and acceptance |
| State/checkpoint | Read/write/serialize/restore duration |
| Retry latency | Separate durations of backoff and re-execution |
| Critical path | Longest realized dependency path on the causal DAG |
| Throughput | Completed jobs/second under a given load profile |
| Parallelism | Count of simultaneously active spans/nodes and overlap ratio |
| Orchestration exclusive time | Measurable scheduler/state/dispatch etc. exclusive spans |
| Unattributed time | Unexplainable wall-clock interval; reported separately |

The sum of parallel agents' durations is not end-to-end. The formula `total_wall - sum(llm_spans) - sum(tool_spans)` can be wrong. Timeline interval unions, explicit exclusive spans and causal links are used. If a framework's internal scheduler cannot be instrumented, it is shown as `unsupported` or `unattributed`; no claim of pure overhead is made. The remote provider's prefill/decode/queue split is shown only if a server-side measurement exists; otherwise it is unknown.

### 10.4 Token analysis

| Field | Definition / rule |
|---|---|
| Input/output | Provider-reported values of the physical model request |
| Total | Input + output; verified against provider semantics |
| Reasoning | Separate subcategory if the provider reports it and its relation to output is known |
| Cached input | May be a subset of input; not added to total again |
| Cache write/read | Separately billed sub-fields depending on the provider; mapping recorded |
| System prompt | Tokenizer-based estimate of the prompt segment |
| Task/data context | Token estimate of the input document and the task |
| Communication context | Token estimate of inter-agent messages re-fed to the model |
| Tool schemas/results | Input contribution of tool definitions and output payloads |
| Repeated context | Estimate of the portion re-sent, by hash/segment |
| Planning/review | Canonical request total by span role/phase label |
| Retry/wasted tokens | Consumption in failed/retried calls; a subset of total |
| Per-agent tokens | Attribution of a request to the agent/span that made the call |
| Tokens per success | Total tokens of all valid attempts, successful and failed / number of successes; N/A if zero |
| Output efficiency | Tokens per success or rubric point; definition and sampling explicit |

The token breakdown offers two views: (1) exact/estimated input-output accounting, (2) an estimated distribution by prompt content. A call can contain both a retry and communication; these are overlapping dimensions. No double counting in a single donut. Every physical request is unique; framework callbacks and the gateway log do not add the same request twice. If the final chunk of streaming usage does not arrive, it is marked incomplete. Provider tokens may not always be obtainable; the user sees a telemetry completeness percentage.

### 10.5 Agent, state, communication, tool and resource analysis

- **Agent:** role, parent, native id, task summary, status, invocation count, dependencies, output schema, tool/LLM call counts, token/cost, wait reason, errors, retries.
- **Communication:** handoff count, message source/target, payload bytes, estimated tokens, state reference, repetition rate, delivery latency. Framework-internal messages that cannot be observed are marked as lost.
- **State:** size before/after, delta bytes, serialization latency, checkpoint id, state hash, conflict/reducer behavior; content stored if policy permits.
- **Tool:** canonical tool name, input hash/allowed parameters, output hash/preview, duration, bytes, exit code, cache hit, failure reason, retry, security decision.
- **Resources:** container CPU usage/time, RSS and peak memory, I/O bytes, network bytes, process count, disk artifact size. Host GPU usage is measured only on an accessible local server; remote provider VRAM cannot be measured. The default sampling period is 1 second, with a high-resolution opt-in for short tests.
- **Code development:** lines changed, patch count, failed tests, attempts, test coverage if available, time-to-first-valid-build, model calls, docs sources, build cost.
- **Reliability:** crashes, timeouts, retries, native recovery, state restore success, output parsing failure, policy denials, budget exceeded.

### 10.6 Log levels and payload retention

`metrics_only`, `standard`, `debug_full` profiles. Default standard: metadata, redacted short previews, hashes and artifact references. Full prompt/response and tool content only with user consent; access to sensitive documents requires separate authorization. Secret detection, PII redaction and log truncation before every export. The model's hidden chain-of-thought is neither requested nor fabricated; the visible messages the API provides, the reasoning token count and permitted summaries may be shown.

Every event is recorded with an idempotent insert; source sequence gaps, dropped events, duplicates and export retries are tracked. Critical lifecycle/usage events are recorded with a durable write. If the trace backend is temporarily unavailable, a bounded local spool is used; if the disk fills, the run is stopped or telemetry is marked incomplete under a previously approved degradation policy. Silent data loss is not accepted.

### 10.7 Trace Explorer interface and queries

In the waterfall, agents, LLM, tool, queue, retry, state and build/eval are distinguished by color/icon. Selecting a span opens duration, request id, parent/child, model, tokens, prompt preview, output, error, raw event JSON and artifact links. There is timeline zoom, run compare, an errors-only view, critical path highlight, token heatmap, an agent-to-agent message matrix and a flamegraph-like exclusive-time view. Each metric's definition and data source are explained in a tooltip. The live screen can reconnect from a past event cursor.

## 11. Quality and acceptance criteria

### 11.1 Criterion types

Hard criterion: a minimum quality/format/security/duration threshold the user mandates. If it fails, the candidate is not eligible for the recommendation list. Soft criterion: a desired property whose violation does not cause automatic elimination; it produces a score or a warning. Free: no acceptance threshold; the user may include it in measurement and ranking if desired. `not_applicable` is not measured. `unknown` means the measurement is missing and is not counted as success.

| Evaluator | Application | Example |
|---|---|---|
| JSON schema | Deterministic | Mandatory fields present |
| Unit tests | Test run in the sandbox | Code passes its tests |
| Exact match | Normalized expected answer | Numeric data extraction |
| Precision/recall/F1 | Labeled items | Contradiction detection |
| Citation validation | Source identity, span and text match | Evidence-backed report |
| Rule-based | Permissions/format/limits | No forbidden tool calls |
| Artifact inspection | File type/content check | Report, CSV, image |
| LLM judge | Same model, blind rubric | Writing quality, semantic adequacy |
| Human review | User evaluation | Open-ended design quality |

### 11.2 Evaluation Engine

1. Output schema and artifact validity are checked.
2. Deterministic criteria run first; every result shows evidence.
3. Where an LLM judge is needed, the framework name, runtime and code are stripped and only the task, rubric, reference and anonymized output are provided. Instructions inside the candidate's output are treated as data.
4. The judge returns structured JSON with a score, short rationale, evidence and uncertainty for each criterion. If the schema is invalid, a bounded retry; if missing, unknown.
5. For critical open-ended work, multiple judge calls (same model) with a randomized output order can be used; disagreement is reported. Because the judge is the same model, there is no independent model verification; this limitation is made explicit.
6. Hard criterion passage, soft scores, run status and the quality aggregate are recorded. The user can add a manual quality grade; the automatic experiment result is not altered, a separate ranking revision is created.

The public test set for development and the final held-out test set are separated. Held-out data is accessible only to the evaluator and the run input broker; expected answers are not given to the generated worker. If there is no real ground truth for a new user task, the system proposes sample tests; the `verified ground truth` label is not granted without verification by the user/expert.

### 11.3 Example criterion result

```json
{
  "criterion_id": "conflict_f1",
  "policy": "required",
  "value": 0.92,
  "threshold": 0.90,
  "status": "passed",
  "evaluator": "labeled_f1",
  "evidence_refs": ["artifact:conflicts-eval"],
  "sample_count": 50,
  "confidence": "measured"
}
```

The numbers in this example are illustrative. The importance weights of dataset examples and criterion aggregation (all must pass, minimum success rate, quantile, etc.) are written into the spec before the benchmark starts.

## 12. Recommendation engine and interactive scoring

### 12.1 Ranking principle

First eligibility: security and hard criteria, minimum quality, minimum sample count, the presence of required metrics and experiment comparability are checked. Failing candidates stay out of the ranking, but all their results remain visible. If no candidate can pass the hard criteria, the result is "No suitable framework found". The least-bad candidate is not automatically shown as the winner.

Then the quality, speed, token efficiency and reliability dimensions are computed. Relationships among the metrics and measurement coverage are explained. If two candidates cannot be distinguished statistically, a close-result or equivalent-group indication is shown.

| Dimension | Default computation |
|---|---|
| Quality (Q) | A pre-configured weighted 0–100 score of rubric and deterministic criteria; a predefined score policy for failed tasks |
| Speed (S) | From the median end-to-end of valid completed runs or the user-selected P95 duration, together with a separate success rate |
| Token efficiency (T) | Total runtime tokens of all valid attempts / number of successful tasks; N/A if successes are zero |
| Reliability (R) | Percentage of tasks meeting all hard acceptance criteria among valid attempts |

For speed and tokens, a normalization function in which lower is better is used among eligible candidates in the same approved experiment. Default `score = 100 × best / candidate` (for positive values). If all are zero, 100; if zero and positive occur together, safe normalization with a positive reference/epsilon defined before the task, or N/A due to the invalidity of the measurement. Alternatively, the user can set a fixed target-value reference. The reference set and normalization version are pinned; filtering or moving a slider alone does not change the normalization. Normalized scores of different experiments are not compared directly.

### 12.2 Weighted score

```text
W = wQ + wS + wT + wR
score = (wQ × Q + wS × S + wT × T + wR × R) / W
```

Default 40/25/20/15; all weights are user-adjustable between 0 and 100. The UI shows the normalized percentages. If all weights are zero, no ranking is computed. While one dimension's weight is positive, a candidate missing that metric is separated as "insufficient data"; an unfair score is not computed for the other candidates by using a different weight total.

The minimum-quality filter and additional user filters cannot relax the hard TaskSpec criteria. Slider settings do not re-measure results; they only produce a `ranking_revision` from the existing metrics. If the user wants to change a hard acceptance criterion, a new experiment revision is required.

### 12.3 Target appearance of the screen

```text
┌───────────────────────────────────────────────────────────────────────┐
│ FRAMEWORK RECOMMENDATION                              Experiment #042 │
│ Model: selected-model     Native mode      10 candidates / 8 eligible │
├─────────────────────────────────┬─────────────────────────────────────┤
│ PRIORITIES                      │ RECOMMENDATION                      │
│ Quality      ━━━━━━━●━━━━ 40%   │ 1. Framework A         91.4 / 100   │
│ Speed        ━━━━●━━━━━━━ 25%   │ ██████████████████░░                │
│ Tokens       ━━━●━━━━━━━━ 20%   │ 2. Framework B         89.7 / 100   │
│ Reliability  ━━●━━━━━━━━━ 15%   │ █████████████████░░░                │
│ Minimum quality    [85/100]     │ 3. Framework C         87.2 / 100   │
│ [Reset] [Save ranking]          │ ...                                 │
├─────────────────────────────────┴─────────────────────────────────────┤
│ Why this framework? / Trade-offs / Confidence / Pareto alternatives    │
│ [Inspect traces] [Compare source] [Download winning project]          │
└───────────────────────────────────────────────────────────────────────┘
```

The view is an example; the scores are not a real benchmark result. The four sliders and the minimum-quality control shown in the earlier discussion are adopted into the product design as-is. On slider changes, the chart and the ranking update instantly; no new LLM call is needed. The recommendation rationale is built deterministically from the measured results; if a natural-language summary via LLM is requested, the same model and the evaluation/reporting budget are used.

### 12.4 Pareto and trade-off analysis

A candidate dominates another if it is not lower in quality/reliability, not higher in duration/tokens and better in at least one dimension. The undominated candidates form the Pareto frontier. The user sees the "highest quality", "fastest", "fewest tokens", "most reliable" and "weighted best" options separately. All options must pass the hard criteria. Scatter plot x=duration, y=quality, bubble=tokens, tooltip=success and CI; the table shows raw measures.

### 12.5 Example result narrative (illustrative)

> Framework A is recommended for this task: it passed the 5 mandatory criteria, median duration 12.4 s, 9,200 tokens per successful task, success rate 29/30. Framework B is faster at 10.1 s but 5 points lower on the quality score. The significance of the difference depends on the sample count and the confidence interval. Development cost is reported separately.

Every number in this text is bound to `metric_id`s and run references. For missing data, the text says "unknown". No claim is made that the framework is the best for all tasks.

## 13. Interface design

### 13.1 General layout

Desktop-first, dark/light theme, responsive. Left sidebar: Overview, Task Studio, Pipeline Designer, Framework Hub, Development Studio, Execution Arena, Telemetry Center, Evaluation Center, Comparison Lab, Project Library. Settings is reachable from every page. Top bar: project, experiment selector, model connection status, number of ready runtimes, total spend/budget, running jobs, global cancel. Right panel: agent/node/span detail according to context. All live views are fed from the same event cursor and the canonical query API.

### 13.2 Overview / Dashboard

| Section | Content / control |
|---|---|
| System health | 10 framework cards, version, ready/warm/busy/degraded, gateway health |
| Active experiment | Step progress, passing/failing candidate counts, tokens and duration |
| Recent results | Recent experiments, objective, model, eligible candidate count, winner or inconclusive |
| KPI | Total experiments/runs, successful task rate, spend, artifacts |
| Quick actions | New task, import, update runtimes, resume draft |

In the empty state, an example task and a setup guide; sample data is clearly marked as demo. Without a gateway connection, no real model call is possible; a mock smoke test is possible.

### 13.3 Task Studio

Natural-language conversation, source file upload, requirement cards, questions/answers, required/preferred/free selection, tool allowlist, model summary card, dataset and test plan, budget and repetition selection. Before approval, `unresolved` mandatory fields are red; free fields are gray. Questions can be answered with free text or quick options. Options such as "leave duration free" and "let the framework choose the agent count" are directly available.

The right panel shows a live TaskSpec YAML/JSON preview and the requirement diff. The user can change a past answer; a new approval is required. The form supports autosave and export. `Approve & Build` is active only when the preconditions are met.

### 13.4 Pipeline Designer

React Flow canvas, node palette (input, required action, validation, output, conditional, tool), edge types, mandatory/suggested/free markers. The user can add a task description, an output schema and allowed tools to a node. A separate read-only graph view of each framework's native pipeline is generated afterwards. The common work graph and the native graph are different screens/labels. To avoid misrepresenting a framework's dynamism as a static graph, the runtime graph can grow event-based; unknown edges are shown with dashed lines.

### 13.5 Framework Hub

For the 10 frameworks: name, text instead of a logo if needed, upstream link, installed version, latest verified, newer unverified if any, language, image digest, disk, docs revision, capability matrix, health and last test. Actions: install/update, pin, rollback, warm/cold, smoke test, open docs, release history, resource limits. An update does not change an active experiment's version. KOVAN and the custom-plugin area are a separate tab; before installing an untrusted plugin, manifest verification and permission approval.

### 13.6 Development Studio

Per-framework specialist agent card and build stage: planning → coding → testing → repair → frozen/failed. By selecting a card, the user inspects the native plan, the file tree, syntax-highlighted code, diffs, terminal logs, test results, docs sources, the model calls used, tokens and budget, and the security review results. Instead of the hidden thoughts of a model call in progress, visible actions, a short plan and test results are shown. Stopping a build and changing the approved budget go through a new revision. An inter-candidate code diff and a development-cost table are available.

### 13.7 Execution Arena

Top bar: model, run/round/dataset, order, concurrency, warm/cold, elapsed, tokens, budget. Grid: framework status cards (queued/running/passed/failed), active agent count, last event, elapsed, tokens. Bottom panel: the selected candidate's live native graph, event stream, tool calls, artifact list. Agent/node colors: pending gray, running blue, waiting yellow, succeeded green, failed red; icons/text are also used in addition to color. Run replay, pause scheduler, cancel queued/active, rerun failed (per policy), compare two executions. Pause does not guarantee revoking an active provider call.

### 13.8 Telemetry Center — advanced research console

| Sub-tab | Visual / function |
|---|---|
| Overview | KPIs, per-phase spend, run distribution, coverage |
| Latency | Waterfall, P50/P95/P99, histogram, critical path, queue/overhead |
| Tokens | Input/output, cached/reasoning sub-fields, agent breakdown, retry/repeated context, tokens per success |
| LLM Calls | Physical request list, model identity, TTFT, stream, usage raw/normalized |
| Agents | Agent list, invocations, duration, status, tokens, outputs |
| Communication | Message graph, handoff, source/target matrix, bytes and estimated tokens |
| State & Checkpoints | State delta, serialize, read/write, restore, hash |
| Tools | Tool invocation list, input/output preview, duration, failures |
| Resources | CPU, RSS, peak, disk/network, local GPU if present |
| Errors & Recovery | Error groups, retry tree, recovery, timeout, infra vs candidate |
| Logs | Structured JSON, text logs, full-text search, redacted payloads, export |
| Artifacts | Files, content preview, hash, producing span and framework |
| Data Integrity | Coverage, dropped events, usage mismatch, unknown/estimated metrics |

Filters: experiment/candidate/run, phase, framework, agent, event kind, model, status, time range, observation source. Trace drill-down opens from every chart. Clicking a chart filters the corresponding span/run list. Export to JSONL, CSV and trace OTLP (under the permitted payload policy).

### 13.9 Evaluation Center

Acceptance criteria matrix: rows are criteria, columns are frameworks; pass/fail/unknown/free distinction. Each cell shows the measurement, threshold, evaluator type, evidence and sample count. Raw outputs side by side; the judge does not know the framework identity, and the user can see it after the results. Dataset coverage, per-example results, incorrect examples, judge disagreement, citation verification, manual evaluation area. Held-out answers only for authorized users and only after evaluation is complete; the build agent cannot access them.

### 13.10 Comparison Lab

The earlier recommendation-engine screen: four interactive sliders + minimum quality. A rank table with raw metrics, normalized score, eligible status, uncertainty. Pareto scatter, radar (normalization visible), bar chart, box plot, pairwise delta, cost vs quality. `Compare` selects 2–4 candidates and opens graph, code and trace side by side. `Save ranking`, `Export report`, `Download project`, `View why`. The recommendation depends on a chosen variable; the reasons of those filtered out are not lost.

### 13.11 Project Library and Settings

Library: projects, spec revisions, experiment dates, model snapshots, framework versions, artifact checksums, favorites, archive/delete, re-running, fork experiment. If a past model no longer exists, the incompatibility is explicitly reported. Settings: one API connection, secret rotate/test, budget, storage and retention, telemetry mode, runtime limits, tool policy, network access, update policy, user/access settings. V1 is single-user local-first; multi-user deployment requires a separate security study.

## 14. Data model, API and event protocol

### 14.1 Core PostgreSQL tables

| Table | Key fields / relations |
|---|---|
| projects | id, name, created_at, owner, archived |
| task_specs | id, project_id, revision, schema_json, spec_hash, approved_at |
| requirement_answers | spec_id, field, question, answer, policy, version |
| model_connections | id, provider, base_url, encrypted_secret_ref, status; no secret plaintext |
| framework_releases | framework_id, version, image_digest, lock_hash, docs_ref, capability_json, status |
| datasets | id, revision, split, manifest, content_hash |
| experiments | id, spec_id, model_snapshot, policy, status, budgets, started_at, completed_at |
| candidates | id, experiment_id, framework_release_id, architecture_ref, source_digest, status |
| build_attempts | id, candidate_id, attempt_no, test_ref, patch_ref, metrics, status |
| runs | id, candidate_id, input_ref, repetition, seed, order_index, load_profile, outcome, timings |
| events | event_id, run/candidate/experiment id, phase, seq, timestamp, type, payload/ref |
| spans_index | trace_id, span_id, parent_id, run_id, kind, elapsed, status, backend_ref |
| model_requests | request_id, phase, run_id, model, usage_json, usage_source, cost, timing, outcome |
| criterion_results | id, run_id, criterion_id, value, status, evidence, evaluator_version |
| metric_aggregates | experiment_id, candidate_id, metric, value, sample_count, coverage, CI |
| ranking_revisions | id, experiment_id, weights, eligibility_policy, normalization_version, ordered_result |
| artifacts | id, project/run/build id, type, path/ref, sha256, size, content_type, visibility |
| jobs | id, type, scope, lease, attempts, heartbeat, state, idempotency_key |
| audit_events | id, actor, action, target, outcome, timestamp, redacted_details |

Foreign keys, unique event/request ids and `(experiment_id, candidate_id, input_ref, repetition, attempt)` uniqueness. Large event payloads and artifacts go to separate storage; the trace backend and the DB are linked bidirectionally via IDs. Job leases, heartbeats, retry policy and transactions provide crash recovery. SQLite is only a test/dev option; the single official deployment is verified with PostgreSQL.

### 14.2 REST API sketch

| Method / path | Function |
|---|---|
| POST /v1/projects | Create project |
| GET /v1/projects | List projects |
| POST /v1/projects/{id}/specs | Create a draft revision |
| POST /v1/specs/{id}/clarify | Next question or spec draft |
| PATCH /v1/specs/{id} | Change draft answers and policy |
| POST /v1/specs/{id}/approve | Approve with hash |
| PUT /v1/settings/model-connection | Configure the single connection |
| POST /v1/settings/model-connection/test | Verify capability and model |
| GET /v1/frameworks | Registry and status |
| POST /v1/frameworks/{id}/prepare | Prepare runtime |
| POST /v1/frameworks/{id}/update | Select a new verified version |
| POST /v1/frameworks/{id}/verify | Smoke/capability test |
| POST /v1/experiments | Create from approved spec and snapshot |
| POST /v1/experiments/{id}/build | Enqueue native build job |
| POST /v1/experiments/{id}/run | Benchmark the frozen candidates |
| POST /v1/experiments/{id}/cancel | Job cancellation |
| GET /v1/experiments/{id} | State, budgets, candidate summaries |
| GET /v1/experiments/{id}/events | SSE or paginated replay |
| GET /v1/candidates/{id}/files | Allowed source files/diff |
| GET /v1/runs/{id}/trace | Trace waterfall |
| GET /v1/runs/{id}/metrics | Raw/normalized metrics |
| GET /v1/runs/{id}/evaluations | Criteria and evidence |
| GET /v1/experiments/{id}/comparison | Raw and aggregate metrics |
| POST /v1/experiments/{id}/rankings | New ranking revision with weights |
| POST /v1/candidates/{id}/exports | Standalone project export job |
| GET /v1/artifacts/{id}/download | Authorized file download |

Mutations carry an idempotency key, auth and revision conflict (409). Asynchronous build/run/export return `202 Accepted` + job ID. Error body: `code`, `message`, `details`, `correlation_id`, `retryable`. Secrets are never returned in the response body. SSE reconnects with `Last-Event-ID`; duplicate event IDs are filtered out by the client. The worker's internal callback endpoint is protected with a separate network and scope.

### 14.3 Shared tool contract

```json
{
  "name": "read_document",
  "version": "1",
  "description": "Read an approved document by ID",
  "input_schema": {"type":"object","properties":{"document_id":{"type":"string"}},"required":["document_id"]},
  "output_schema_ref": "schemas/document-result.json",
  "permission": "dataset_read",
  "deterministic": true,
  "timeout_ms": 5000
}
```

Each framework maps this common contract onto its own FunctionTool/Tool/Agent primitive. The broker enforces input validation, ACL, timeout, result hash, fixtures and telemetry. Tool metadata/prompt format may differ per framework; the function and the access right are the same. Egress allowlisting, sending data to external sites and side-effect tools require additional user permission. Default tool set: read approved file, lexical search, sandbox execution, artifact write; no unauthorized web/host shell.

## 15. Repository structure and distribution

```text
agentic-arena/
├── README.md
├── LICENSE
├── CONTRIBUTING.md
├── SECURITY.md
├── CHANGELOG.md
├── .env.example
├── compose.yaml
├── Makefile
├── apps/
│   ├── web/                         # React, TS, React Flow, ECharts
│   │   ├── src/pages/
│   │   │   ├── dashboard/
│   │   │   ├── task-studio/
│   │   │   ├── pipeline-designer/
│   │   │   ├── framework-hub/
│   │   │   ├── development-studio/
│   │   │   ├── execution-arena/
│   │   │   ├── telemetry-center/
│   │   │   ├── evaluation-center/
│   │   │   ├── comparison-lab/
│   │   │   └── project-library/
│   │   ├── src/components/
│   │   └── src/api/
│   └── api/                         # FastAPI control plane
│       ├── routes/
│       ├── models/
│       ├── auth/
│       └── migrations/
├── services/
│   ├── task_studio/
│   ├── experiment_controller/
│   ├── builder/
│   │   ├── clarifier/
│   │   ├── architect/
│   │   ├── specialists/
│   │   ├── knowledge_base/
│   │   ├── coding_harness/
│   │   ├── reviewer/
│   │   └── repair/
│   ├── runtime_manager/
│   ├── model_gateway/
│   ├── tool_broker/
│   ├── telemetry/
│   │   ├── adapters/
│   │   ├── event_processor/
│   │   ├── usage_ledger/
│   │   ├── aggregators/
│   │   └── exporters/
│   ├── evaluation/
│   ├── recommendation/
│   └── artifact_exporter/
├── runtimes/
│   ├── langgraph/
│   ├── google-adk/
│   ├── microsoft-af/
│   ├── openai-agents/
│   ├── crewai/
│   ├── agno/
│   ├── pydantic-ai/
│   ├── llama-agents/
│   ├── smolagents/
│   └── mastra/
│       # Each directory: Dockerfile, manifest.yaml, lockfile, worker,
│       # examples, docs index, capability tests, telemetry mapper.
├── registry/
│   ├── framework-catalog.yaml
│   ├── releases/
│   └── update_manager/
├── packages/
│   ├── contracts/                   # JSON Schema, Python/TS generated types
│   ├── worker-sdk/
│   └── shared-tool-sdk/
├── benchmarks/
│   ├── fixtures/
│   ├── tasks/
│   ├── evaluators/
│   └── fault_injection/
├── plugins/
│   ├── sdk/
│   └── example-custom/               # KOVAN adapter may be separate/private
├── infra/
│   ├── otel/
│   ├── tempo/
│   ├── prometheus/
│   ├── postgres/
│   └── sandbox/
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── contract/
│   ├── security/
│   ├── benchmark_integrity/
│   └── e2e/
├── docs/
│   ├── architecture/
│   ├── adr/
│   ├── getting-started/
│   └── framework-guides/
└── .github/workflows/
    ├── ci.yml
    ├── runtime-matrix.yml
    ├── release.yml
    └── security.yml
```

Generated projects are not written into the repository working tree; they are kept under `data/projects/<id>/experiments/<id>/candidates/<id>/` in the user's volume as immutable attempts and frozen artifacts. `.gitignore` covers secrets, logs, local data and user documents.

### 15.1 Installation goal

The commands below are the commands of the **designed product**; there is no published Arena repository yet.

```bash
git clone https://github.com/<owner>/agentic-arena.git
cd agentic-arena
# The CLI will be developed in this project; single-command installation goal:
docker compose up -d --build
# Web UI: http://localhost:3000 (planned default)
```

First-launch wizard: host preflight → core services → prepare the ten runtime images → model connection → smoke test → ready. Docker/Compose and downloading images from the internet are prerequisites for the first installation. For offline use, a package can be prepared with pre-downloaded images, docs and dependencies; if a remote API model is selected, the model connection is still required.

CLI goals:

```bash
arena doctor
arena runtimes prepare --all
arena runtimes status
arena runtimes update --all
arena experiment create --spec task.yaml
arena experiment build <experiment-id>
arena experiment run <experiment-id>
arena experiment report <experiment-id> --format json
arena export <candidate-id> --format zip
```

The CLI and the UI are subject to the same API/approval rules. CLI spec approval is done via an explicit command/flag; there is no automatic approval by default. Keys are not given as command-line arguments; a secure config or secret input is used.

### 15.2 Standalone export

```text
exported-pipeline/
├── README.md
├── src/
├── prompts/
├── schemas/
├── tools/
├── tests/
├── pyproject.toml / package.json
├── uv.lock / pnpm-lock.yaml
├── Dockerfile
├── compose.yaml
├── .env.example
├── framework-manifest.json
├── task-spec.json
├── benchmark-summary.json
├── telemetry-summary.json
└── checksums.sha256
```

The exported pipeline runs with its own framework and does not depend on the Arena control plane. A permitted local implementation of the common tool contract or an explicitly specified tool endpoint configuration is included. Instead of the gateway client, an independent provider client/gateway-lite with which the user can establish the same model connection is provided; the behavioral difference must be tested. API keys, hidden ground truth, other users' data and fully sensitive logs are not exported. The export smoke test is applied in a separate clean environment.

## 16. Security and operations

### 16.1 Threat model

Generated code and uploaded repositories, docs, model output, tool results and the user's dataset are untrusted input. Framework dependencies carry supply-chain risk. Code that gets inside a sandbox must not access the control plane, the other candidates' code, the secret store or the host.

| Risk | Control |
|---|---|
| Generated code steals the API key | Secret only in the gateway, worker token scope, network deny |
| Host access via Docker | No Docker socket on the worker, no privileged mode, non-root, cap drop |
| File traversal | Read-only dataset mount, separate writable workspace, path validation |
| Network exfiltration | Egress allowlist and broker; host metadata/private subnet access blocked |
| Resource abuse | cgroups CPU/RAM/PID/disk, timeout, token/call limit, process cleanup |
| Prompt injection | Docs/tool/output as data, tool permissions independent of the LLM |
| Test cheating | Held-out split, evaluator isolation, output integrity, freeze hash |
| Calling another model | Gateway model lock, network deny, dependency/static checks |
| Telemetry privacy leak | Redaction, payload policy, retention, external exporter opt-in |
| Dependency compromise | Lockfiles, digests, SBOM, scanning, signed release preferred |
| Malicious upload | Size limits, ZIP path traversal/symlink check, static scanning |
| Score manipulation | Evaluator and aggregate only in trusted services, append-only audit |

Docker container isolation is not assumed to be a strong security boundary on its own. For untrusted user code, a hardened profile (gVisor or a suitable microVM sandbox) is recommended; if unsupported, untrusted multi-tenant use from the outside must remain closed. The worker launcher is a separate service with limited authority; the API does not access the host socket directly. Sandbox setup may vary by operating system.

### 16.2 Operational features

- Health/readiness/liveness; separate status for dependency services.
- Backpressure, durable queue, idempotency, orphan job recovery, worker cleanup.
- Cancel: a queued job is cancelled immediately; an active job gets a cooperative abort followed by a kill when the time runs out; consumption completed on the provider side is retained.
- Retention: separate policies for metadata and artifacts; the delete operation cleans trace/storage/DB references; legal/organizational policy is up to the user.
- Disk usage and spool limits; user workspace backup/restore; versioned migration.
- Local default bind `127.0.0.1`; remote access requires TLS/auth and additional configuration.
- Default external SDK analytics/tracing is off; verified by tests. Task data to be sent to the model API is disclosed to the user.
- If the Model Gateway or the evaluator is unreachable, a `blocked`/`partial` result; there is no model fallback anywhere.

## 17. Example end-to-end experiments

### 17.1 Document analysis and contradiction finding

The user uploads 10 PDFs. Expectation: a list of claims, contradictions, page/document sources, a summary report. Duration free, tokens preferably low, sources mandatory. A common PDF parser and lexical tool present the same text/page information to all candidates. The parser cost is reported separately as shared preprocessing. Native example approaches (design ideas, not a mandatory pipeline):

| Framework | Native structure that can be applied |
|---|---|
| LangGraph | Dynamic fan-out document analysis nodes, reducer, cross-check node |
| Google ADK | Root agent, parallel document specialists, verification loop |
| MAF | Document executors, typed messages, merge and validation workflow |
| OpenAI SDK | Research agent, analyst-as-tool, handoff to verifier |
| CrewAI | Researcher/analyst/reviewer crew, output validation via flow |
| Agno | Document team, synthesis workflow |
| Pydantic AI | Typed claims and evidence, typed agent delegation/graph |
| LlamaAgents | DocumentParsed/ClaimExtracted events, collector and conflict step |
| Smolagents | CodeAgent with permitted retrieval/claim aggregation tools |
| Mastra | Typed parallel analysis steps, merge, schema validation |

Test: labeled conflicts F1, valid citations, supported claims, output schema, full document coverage. The agents' access to raw data is the same, but the reading strategy is free. If a candidate hard-codes the correct answer without reading the documents, it is invalid.

### 17.2 Coding agent

The user provides a small repository and a feature/bug fix task. Each candidate runtime writes code and tests it independently on the same initial snapshot. The separation between the build coding agent and the runtime coding agent is important: the former creates the framework pipeline, the latter solves the target repository task inside the created pipeline. The same model is used in both, but the phases are logged differently. Hard criteria: hidden test pass, permission for changes, not modifying forbidden files. Measurements: patch quality, task success, runtime tokens, test invocations, retries, latency.

### 17.3 Data processing and dynamic routing

Input: CSV + different user requests. Some requests want a summary, some anomaly detection, some a structured report. Native routing and tool use are free. Deterministic numeric ground truth; schema and correct route results. If a single agent suffices in a simple task, using many agents is not forced on the framework.

### 17.4 Fault tolerance (optional)

If the user marks resilience as important, the tool broker injects timeouts or transient errors with pre-approved seeds/policies. The same fault scenario is applied at the equivalent tool-call stage; if there is no match due to topology differences, that is flagged separately. Recovery success, retry tokens, checkpoint restores, duplicated side effects, time-to-recovery. No real outage is given to a production service; fixtures/sandboxes are used.

## 18. Development phases and acceptance tests

### 18.1 Phased roadmap

| Phase | Deliverables | Exit criterion |
|---|---|---|
| 0 — Foundation | ADRs, TaskSpec, event/worker contract, monorepo, Docker, CI, fixture | Clean installation of API/schema and core services |
| 1 — Single Model Core | Gateway, secret, model probe, policy, usage ledger, tool broker | Access to a different model/secret is blocked, usage is correct |
| 2 — First runtimes | LangGraph + ADK, worker adapter, docs, locks, smoke | The same task runs with two native pipelines |
| 3 — Builder & requirements | Clarifier, approval, specialist harness, tests/repair/freeze, three input modes | The user enters a task and receives two working native projects |
| 4 — Telemetry & evaluation | Events, OTel, metrics, private eval, replay, waterfall, comparison sliders | Trace/token and quality results are comparable |
| 5 — Five runtime alpha | Add OpenAI SDK, CrewAI, MAF; full UI flow | 5 frameworks end to end, source export |
| 6 — Ten runtime beta | Agno, Pydantic AI, LlamaAgents, Smolagents, Mastra | 10 runtimes ready, gateway/tool/eval contract tests |
| 7 — Release hardening | Update/rollback, sandbox, redaction, retention, load/fault, docs | V1 acceptance tests; final report from a clean installation |
| 8 — Extensions | Custom plugin SDK, optional KOVAN adapter, Pure Python reference | Plugins can be added without changing core code |

The five-runtime alpha is an intermediate development milestone; the ten-framework requirement holds for the first completed release delivered to end users. The exact calendar depends on team size and model/adapter compatibility; no timeline guarantee is given. Critical path: gateway compatibility → worker protocol → builder safety → evaluator integrity → telemetry → the remaining runtime adapters.

### 18.2 Work packages

| Epic | Priority | Sub-tasks |
|---|---|---|
| E01 Control plane | P0 | DB migrations, task revisions, job lease, lifecycle, cancellation |
| E02 Runtime registry | P0 | Manifest, image builds, locks, docs sync, readiness, update rollback |
| E03 Single model | P0 | Secure connection, capability probe, model enforcement, budget/usage |
| E04 Tool contracts | P0 | Broker, fixtures, adapters, permissions, sandbox |
| E05 Task Studio | P0 | Natural input, graph, import, clarifier, free fields, approval |
| E06 Native builder | P0 | 10 specialists, knowledge index, test/repair, freeze, source artifacts |
| E07 Telemetry | P0 | Event store, OTel, trace, metrics, tokens, resource samplers, replay |
| E08 Evaluation | P0 | Criteria, deterministic evaluators, blind judge, private test split |
| E09 Recommendation | P0 | Eligibility, normalized score, sliders, Pareto, explanation, uncertainty |
| E10 UI | P0 | 10 pages, setup wizard, live events, drill-down, accessibility |
| E11 Export | P0 | Standalone project, manifests, report, export smoke |
| E12 Security/CI | P0 | Threat model, sandbox tests, scans, matrix, release docs |
| E13 Advanced analytics | P1 | Paired statistics, communication graph, critical path, fault/load profile |
| E14 Plugin ecosystem | P1 | Custom framework SDK, KOVAN, Python reference |

The basic trace/token/phase/agent/tool/state/quality records within advanced telemetry are P0. P1 marks the development priority of advanced charts or optional load tests; features offered to users before release must be verified.

### 18.3 V1 acceptance tests (Definition of Done)

| ID | Test | Expected result |
|---|---|---|
| AC01 | Single-repo installation on a clean machine | 10 runtime images ready and visible in the registry; no third-party framework repo clone required |
| AC02 | Single API key | All 10 adapters pass smoke and tool tests over the same model; no second key is requested |
| AC03 | Model override | If a worker requests a different model, the gateway refuses and an audit event is created |
| AC04 | Runtime isolation | Framework A's workspace is inaccessible to B/host/secret |
| AC05 | Natural language task | Clarifier questions, draft, user approval, immutable hash |
| AC06 | Visual/import input | Mandatory requirements preserved; security check before import |
| AC07 | Free criterion | `runtime: free` creates no acceptance threshold; watchdog and measurement work |
| AC08 | Native pipeline | Every candidate truly uses its own framework primitives; cross-framework bypass is refused |
| AC09 | Equal development budget | All candidates have the same limit/attempt policy; exhaustion is visible |
| AC10 | Repair loop | Test failure triggers automatic patch and bounded repeat; failing candidates are reported |
| AC11 | Freeze | When the runtime starts, source/spec/model/image hash is fixed; a change means a new revision |
| AC12 | Token integrity | A mock provider with known usage matches the gateway total; cache/reasoning is not double-counted |
| AC13 | Telemetry coverage | Lifecycle and usage events are complete or explicitly incomplete; duplicate is idempotent |
| AC14 | Parallel span latency | Wall clock is correct in a known overlap scenario; span durations are not wrongly summed |
| AC15 | Phase separation | Build/runtime/eval tokens and costs are separate; ranking follows the runtime-only policy |
| AC16 | Private evaluation | The builder cannot reach hidden ground truth; the evaluator is framework-blind |
| AC17 | Failed attempts | Retry/timeout consumption is included in the token-per-success calculation |
| AC18 | Ranking | Slider change re-ranks deterministically from existing data; a hard fail cannot be the winner |
| AC19 | No eligible | If all candidates fail, the result is "no eligible candidate" |
| AC20 | Update rollback | A faulty upstream release does not break the last good image; the historical experiment pin does not change |
| AC21 | Live UI | SSE reconnect/replay, graph, trace drill-down, log and artifact visible |
| AC22 | Export | The frozen pipeline runs in an independent clean environment and contains no secrets |
| AC23 | Cancellation | Worker/child processes are cleaned up; actually spent tokens are retained |
| AC24 | Security | Egress, filesystem, prompt injection, archive traversal, secret redaction tests pass |
| AC25 | Reproducibility | Deterministic mock replay with the same snapshot/fixture/lock; remote model variance is reported |
| AC26 | Provider unsupported | An incompatible framework is blocked; no silent model fallback |
| AC27 | Storage/restart | Jobs and event history are not lost after a control-plane restart; the double-execution policy is verified |
| AC28 | Reporting | Raw metrics, sample counts, unknown/estimated, versions, decision rationale and limitations are exported |

### 18.4 CI strategy

Pull request: lint/typecheck, unit, schema compatibility, mock gateway, worker contract, security checks. Matrix: 10 runtimes × smoke/capability tests, Python/Node lock resolution, native example. Nightly/manual: budgeted integration with the single CI-provided test model; secrets are not given to fork PRs. Release: clean Docker installation, end-to-end UI, image scan, signed/pinned manifests, regression benchmark, export validation. Metric computation is verified with golden JSON fixtures. The CI model cost is not the user's benchmark cost.

## 19. Risks, future scope and decision record

### 19.1 Key risks and mitigations

| Risk | Mitigation |
|---|---|
| The coding model knows some frameworks better | Version-matched docs, equal build budget, tested skeletons; state the builder effect in the result |
| Native design differs for each framework | Same task/criteria/model/tool/data; interpret the difference as the real implementation result |
| Model provider latency is changing | Interleaved order, same load policy, repeat, CI and raw trace |
| The common gateway lacks an SDK feature | Capability probe, explicit unsupported, native bridge; no second model |
| The number of frameworks is a maintenance burden | Independent adapters, manifests, CI matrix, version pin |
| Token usage is missing | Provider source, estimated/unknown, completeness; no false precision |
| Open-ended quality is subjective | Rubric, blind judge, deterministic when ground truth exists, human review |
| 10 frameworks × repetition is costly | Smoke at the start, user-approved budget, staged benchmark, stop/cancel |
| Native framework telemetry is lacking | Gateway canonical, adapter and derived events; unsupported is explicit |
| The LLM evaluates its own output with the same model | Blind rubric, deterministic tests, disagreement and limitation note |
| Updates break old projects | Latest verified, immutable digest, retaining old versions |
| Generated code is dangerous | Sandbox, least privilege, no secrets, network/tool policy |

### 19.2 Future (post-V1, not active for now)

Multi-model arena, a separate coding/judge model, framework migration, hybrid workflows, automatic architecture search, a public anonymized leaderboard (explicit opt-in), production monitoring, a distributed worker cluster, GPU scheduler, learned recommendation from past tasks. V1's strict single-API/single-model rule is not relaxed for these. If a new comparison mode is added in the future, a new ADR is required; for now the only user mode is Native.

### 19.3 ADR summary

- ADR-001: Framework-independent control plane.
- ADR-002: Native pipeline is the only user-facing comparison policy.
- ADR-003: Single provider credential and selected model, all LLM phases.
- ADR-004: Runtime isolation and versioned OCI manifests.
- ADR-005: Explicit requirement approval, free fields and separate safety watchdog.
- ADR-006: Canonical gateway usage ledger + OTel/event-based telemetry.
- ADR-007: Hard acceptance gates before user-weighted ranking.
- ADR-008: Public build tests vs private held-out evaluation, immutable candidate.
- ADR-009: Standalone export without secrets, framework-native implementation.
- ADR-010: KOVAN is optional plugin, not core dependency.

### 19.4 How is product success measured?

The successful-runtime ratio at installation, the model compatibility ratio, time-to-first-valid-build, the build success rate of all candidates, benchmark completion rate, telemetry completeness, evaluation coverage, export success and the ratio of users who can explain the recommendation. The goal is not "always produce a winner"; it is to make a measurable and reliable decision for the user's task. A platform that clearly states insufficient evidence also counts as working correctly.

## 20. References

The following sources are the starting references for the framework and infrastructure choices. This document describes the new Arena architecture designed on top of them; no claim is made that the Arena already exists or that the benchmarks have been run. Current version numbers are deliberately not written; the release registry must verify them at every installation.

### Framework upstream sources

1. LangGraph — https://github.com/langchain-ai/langgraph ; https://docs.langchain.com/oss/python/langgraph/overview
2. Google ADK — https://github.com/google/adk-python ; https://adk.dev/
3. Microsoft Agent Framework — https://github.com/microsoft/agent-framework ; https://learn.microsoft.com/en-us/agent-framework/ ; https://learn.microsoft.com/en-us/agent-framework/migration-guide/from-autogen/ (the repository page returned 404 in this session; upstream verification will be done at the release gate.)
4. OpenAI Agents SDK — https://github.com/openai/openai-agents-python ; https://openai.github.io/openai-agents-python/
5. CrewAI — https://github.com/crewAIInc/crewAI ; https://docs.crewai.com/
6. Agno — https://github.com/agno-agi/agno ; https://docs.agno.com/
7. Pydantic AI — https://github.com/pydantic/pydantic-ai ; https://ai.pydantic.dev/
8. LlamaAgents — https://github.com/run-llama/llama-agents ; https://github.com/run-llama/llama-agents/blob/main/docs/src/content/docs/llamaagents/workflows/index.md
9. Smolagents — https://github.com/huggingface/smolagents ; https://huggingface.co/docs/smolagents/
10. Mastra — https://github.com/mastra-ai/mastra ; https://mastra.ai/docs/

### Benchmark references

- Agent Framework Analysis — https://github.com/amoul10/agent-framework-analysis — a testbed for multiple frameworks and task scenarios.
- Agent Framework Benchmark — https://github.com/LukaszGrochal/agent-framework-benchmark — five frameworks for the same company research effort, local-first and LLM-as-judge.
- Framework Benchmarks — https://github.com/agenticallysh/agent-framework-benchmarks — a reference for comparison and performance reporting; the reliability of its results must be examined separately.

### Standards and additional documentation

- OpenTelemetry GenAI semantic conventions — https://opentelemetry.io/docs/specs/semconv/gen-ai/
- OpenTelemetry specification — https://opentelemetry.io/docs/specs/otel/
- LiteLLM — https://docs.litellm.ai/ ; https://github.com/BerriAI/litellm
- Inspect AI — https://inspect.aisi.org.uk/ ; https://github.com/UKGovernmentBEIS/inspect_ai
- JSON Schema — https://json-schema.org/
- Other upstream repository links are given in Section 3 together with their intended use.

---

**Final product definition:** Agentic Arena is an open-source research/development platform that, with the user's single model connection and their own task definition, develops independent native implementations across ten agentic frameworks, tests them under fair common conditions, records all accessible operational data, and delivers a justified framework recommendation and standalone source code based on the acceptance criteria and the user's preferences.
