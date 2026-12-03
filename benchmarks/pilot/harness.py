"""Execute public pilot fixtures and record per-run provenance."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import statistics
import subprocess
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from arena_contracts import ArenaEvent, RunSpec
from arena_gateway.runtime import get_gateway
from arena_kernel.ids import generate_id
from arena_worker_sdk.protocol import WorkerProtocol
from benchmarks.pilot.adapters import Step, preload_sdks, run_adapter, sdk_versions

ROOT = Path(__file__).resolve().parents[2]
TASKS = Path(__file__).with_name("tasks")
TASK_IDS = ("doc-review", "order-lookup", "invoice-json")
FRAMEWORKS = ("langgraph", "google-adk")


class PilotInputError(ValueError):
    """Invalid pilot configuration or a model response outside the fixture contract."""


@dataclass(frozen=True)
class Task:
    data: dict[str, Any]
    sha256: str


def load_task(task_id: str) -> Task:
    if task_id not in TASK_IDS:
        raise PilotInputError(f"Unknown pilot task: {task_id}")  # noqa: TRY003
    source = (TASKS / f"{task_id}.json").read_bytes()
    return Task(json.loads(source), hashlib.sha256(source).hexdigest())


def json_object(content: str) -> dict[str, Any]:
    if content.strip().startswith("```"):
        content = content.strip().split("\n", 1)[-1].rsplit("```", 1)[0]
    value = json.loads(content)
    if not isinstance(value, dict):
        raise TypeError("The model response must be a JSON object")  # noqa: TRY003
    return value


def evaluate(output: dict[str, Any], expected: dict[str, Any], tool_used: bool) -> dict[str, bool]:
    checks = {
        f"field_{key}": type(output.get(key)) is type(value) and output.get(key) == value
        for key, value in expected.items()
    }
    return {"exact_fields": output.keys() == expected.keys(), "tool_policy": tool_used, **checks}


def workflow(
    task: Task,
    protocol: WorkerProtocol,
    live: bool,
) -> dict[str, Step]:
    data = task.data
    tool = data.get("tool")

    def decide(values: dict[str, Any]) -> None:
        protocol.emit_event("node.start", {"node": "decide"})
        if tool:
            if live:
                result = protocol.complete(
                    "pilot_select_tool",
                    {"request": data["input"], "allowed_tool": tool["name"]},
                    system="Return a JSON object with tool and order_id for the requested lookup.",
                    max_tokens=256,
                )
                values["decision"] = json_object(result["content"])
            else:
                values["decision"] = {"tool": tool["name"], "order_id": tool["order_id"]}
                protocol.emit_event("mock.response", {"step": "pilot_select_tool"})
        protocol.emit_event("node.finish", {"node": "decide"})

    def read_tool(values: dict[str, Any]) -> None:
        protocol.emit_event("node.start", {"node": "read_tool"})
        if tool:
            requested = values["decision"]
            if requested != {"tool": tool["name"], "order_id": tool["order_id"]}:
                raise PilotInputError("Tool request outside the read-only policy")  # noqa: TRY003
            values["tool_result"] = tool["records"][tool["order_id"]]
            protocol.emit_event("tool.completed", {"tool": tool["name"]})
        protocol.emit_event("node.finish", {"node": "read_tool"})

    def answer(values: dict[str, Any]) -> None:
        protocol.emit_event("node.start", {"node": "answer"})
        payload = {"input": data["input"], "tool_result": values.get("tool_result")}
        if live:
            result = protocol.complete(
                "pilot_answer", payload, system=data["instruction"], max_tokens=512
            )
            values["output"] = json_object(result["content"])
        else:
            values["output"] = data["mock_output"]
            protocol.emit_event("mock.response", {"step": "pilot_answer"})
        protocol.emit_event("node.finish", {"node": "answer"})

    return {"decide": decide, "read_tool": read_tool, "answer": answer}


def run_repetition(
    task: Task, framework: str, repetition: int, campaign_id: str, live: bool
) -> dict[str, Any]:
    spec = RunSpec(
        run_id=generate_id("run"),
        candidate_id=f"can_{framework.replace('-', '_')}",
        experiment_id=campaign_id,
        input_ref=f"benchmarks/pilot/tasks/{task.data['id']}.json",
        repetition=repetition,
        gateway_base_url="http://127.0.0.1:8000/v1",
        tool_broker_url="http://127.0.0.1:8001/v1",
        max_tokens=768,
        max_calls=2,
        watchdog_seconds=120,
    )
    events: list[ArenaEvent] = []
    protocol = WorkerProtocol(spec, event_sink=events.append)
    started = time.perf_counter()
    checks: dict[str, bool] = {}
    output: dict[str, Any] | None = None
    error = None
    try:
        values = run_adapter(framework, workflow(task, protocol, live))
        output = values["output"]
        checks = evaluate(
            output, task.data["expected"], not task.data.get("tool") or "tool_result" in values
        )
    except Exception as exc:  # noqa: BLE001 - preserve failures from every upstream SDK
        # Provider exceptions can contain request/response fragments. Preserve the class only.
        error = type(exc).__name__
    elapsed = round((time.perf_counter() - started) * 1000, 3)
    usage = get_gateway().run_usage(spec.run_id) if live else None
    successful = bool(checks) and all(checks.values())
    return {
        "run_id": spec.run_id,
        "task_id": task.data["id"],
        "framework": framework,
        "repetition": repetition,
        "passed": successful,
        "latency_ms": elapsed,
        "latency_source": "wall_clock",
        "usage": usage,
        "usage_source": usage["usage_source"] if usage else "mock_no_provider",
        "checks": checks,
        "error": error or (None if successful else "AcceptanceFailed"),
        "output": output,
        "trace": [
            {
                "type": event.type,
                **{k: v for k, v in event.payload.items() if k in {"node", "tool", "step"}},
            }
            for event in events
        ],
    }


def _revision() -> tuple[str | None, bool | None]:
    git = shutil.which("git")
    if git is None:
        return None, None
    try:
        commit = subprocess.check_output(  # noqa: S603 - fixed arguments and resolved Git binary
            [git, "rev-parse", "HEAD"], cwd=ROOT, text=True, stderr=subprocess.DEVNULL
        ).strip()
        dirty = subprocess.run(  # noqa: S603 - fixed arguments and resolved Git binary
            [git, "diff", "--quiet", "HEAD", "--"], cwd=ROOT, check=False
        ).returncode != 0
        untracked = subprocess.check_output(  # noqa: S603 - fixed arguments and resolved Git binary
            [git, "ls-files", "--others", "--exclude-standard"], cwd=ROOT, text=True
        )
    except (OSError, subprocess.SubprocessError):
        return None, None
    return commit, dirty or bool(untracked.strip())


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    passed = [row for row in rows if row["passed"]]
    times = [row["latency_ms"] for row in passed]
    tokens = [
        row["usage"]["total_tokens"]
        for row in passed
        if row["usage"] and row["usage"]["requests_count"] > 0
    ]
    return {
        "attempted": len(rows),
        "passed": len(passed),
        "failed": len(rows) - len(passed),
        "median_latency_ms": round(statistics.median(times), 3) if times else None,
        "latency_range_ms": [min(times), max(times)] if times else None,
        "median_tokens": statistics.median(tokens) if tokens else None,
        "token_sample_count": len(tokens),
        "usage_sources": sorted({row["usage_source"] for row in rows}),
    }


def campaign(task_ids: list[str], repetitions: int, live: bool) -> dict[str, Any]:
    versions = sdk_versions()
    tasks = [load_task(task_id) for task_id in task_ids]
    provider_model = os.getenv("ARENA_PROVIDER_MODEL", "").strip()
    provider_model = provider_model or os.getenv("ARENA_MODEL_ID", "").strip()
    if live and not (os.getenv("ARENA_PROVIDER_API_KEY", "").strip() and provider_model):
        raise PilotInputError("Live mode requires a provider key and an explicit model.")  # noqa: TRY003
    model_id = get_gateway().model_id if live else "scripted-fixture-model"
    # Pilot venv'i YALNIZ kendi FRAMEWORKS'ünü ısıtır (9-adaptör modülünde
    # framework'süz preload tüm SDK'ları isterdi — pilot venv'te olmayanlar
    # ModuleNotFoundError ile pilotu düşürürdü; framework filtresi dürüst
    # kapsamdır).
    for _fw in FRAMEWORKS:
        preload_sdks(_fw)
    campaign_id = generate_id("exp")
    commit, dirty = _revision()
    runs = [
        run_repetition(task, framework, repetition, campaign_id, live)
        for task in tasks
        for repetition in range(1, repetitions + 1)
        for framework in (FRAMEWORKS if repetition % 2 else FRAMEWORKS[::-1])
    ]
    summaries = [
        {
            "task_id": task.data["id"],
            "framework": framework,
            **summarize([
                row for row in runs
                if row["task_id"] == task.data["id"] and row["framework"] == framework
            ]),
        }
        for task in tasks
        for framework in FRAMEWORKS
    ]
    return {
        "schema_version": 1,
        "campaign_id": campaign_id,
        "generated_at": datetime.now(UTC).isoformat(),
        "source_commit": commit,
        "source_dirty": dirty,
        "lock_sha256": hashlib.sha256(Path(__file__).with_name("uv.lock").read_bytes()).hexdigest(),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "execution": "native_sdk",
        "model_mode": "live_provider" if live else "scripted_mock",
        "model": model_id,
        "provider_transport": (
            (os.getenv("ARENA_PROVIDER_TRANSPORT") or "openai").strip().lower() if live else None
        ),
        "max_model_calls_per_run": 2,
        "framework_versions": versions,
        "repetitions": repetitions,
        "execution_order": "alternating_each_repetition",
        "timing_scope": "SDK graph or session setup and execution, after SDK imports",
        "tasks": [
            {"id": task.data["id"], "title": task.data["title"], "sha256": task.sha256}
            for task in tasks
        ],
        "summary": summaries,
        "runs": runs,
    }
