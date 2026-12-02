"""Bind the shared benchmark steps with each SDK's native orchestration."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from importlib import import_module
from importlib.metadata import version
from typing import Any, TypedDict

Step = Callable[[dict[str, Any]], None]
PACKAGES = {"langgraph": "langgraph", "google-adk": "google-adk"}


class GraphState(TypedDict):
    values: dict[str, Any]


def run_langgraph(steps: dict[str, Step]) -> dict[str, Any]:
    from langgraph.graph import END, START, StateGraph

    def node(step: Step) -> Callable[[GraphState], GraphState]:
        def invoke(state: GraphState) -> GraphState:
            values = dict(state["values"])
            step(values)
            return {"values": values}

        return invoke

    graph = StateGraph(GraphState)
    previous = START
    for name, step in steps.items():
        graph.add_node(name, node(step))
        graph.add_edge(previous, name)
        previous = name
    graph.add_edge(previous, END)
    return graph.compile().invoke({"values": {}})["values"]


async def _run_google_adk(steps: dict[str, Step]) -> dict[str, Any]:
    from google.adk.agents import BaseAgent, SequentialAgent
    from google.adk.agents.invocation_context import InvocationContext
    from google.adk.events import Event, EventActions
    from google.adk.runners import InMemoryRunner
    from google.genai import types

    class PilotStep(BaseAgent):
        async def _run_async_impl(self, ctx: InvocationContext):
            values = dict(ctx.session.state.get("values", {}))
            await asyncio.to_thread(steps[self.name], values)
            yield Event(
                author=self.name,
                actions=EventActions(state_delta={"values": values}),
            )

    agent = SequentialAgent(
        name="afa_pilot",
        sub_agents=[PilotStep(name=name) for name in steps],
    )
    runner = InMemoryRunner(agent=agent, app_name="afa_pilot")
    async with runner:
        session = await runner.session_service.create_session(app_name="afa_pilot", user_id="pilot")
        message = types.Content(role="user", parts=[types.Part(text="Run public benchmark task")])
        async for _event in runner.run_async(
            user_id=session.user_id, session_id=session.id, new_message=message
        ):
            pass
        completed = await runner.session_service.get_session(
            app_name="afa_pilot", user_id=session.user_id, session_id=session.id
        )
        if completed is None or "values" not in completed.state:
            raise RuntimeError("ADK workflow produced no session state")  # noqa: TRY003
        return completed.state["values"]


def run_adapter(framework: str, steps: dict[str, Step]) -> dict[str, Any]:
    if framework == "langgraph":
        return run_langgraph(steps)
    if framework == "google-adk":
        return asyncio.run(_run_google_adk(steps))
    raise ValueError(framework)


def _installed_version(package: str) -> str | None:
    """Kurulu paket sürümü; kurulu değilse None (sürüm uydurma yok)."""
    try:
        return version(package)
    except Exception:  # noqa: BLE001 — kurulu değil: dürüst atlama
        return None


def sdk_versions(framework: str | None = None) -> dict[str, str]:
    """İstenen framework'ün (None = ikisinin) kurulmuş sürümünü raporlar.

    İzole imajda yalnız BİR SDK kurulu olabilir — eksik paket bilinçli olarak
    atlanır (örüntü: sürüm uydurma yok, kurulu olmayan raporlanmaz).
    """
    wanted = PACKAGES if framework is None else {framework: PACKAGES[framework]}
    result: dict[str, str] = {}
    for name, package in wanted.items():
        found = _installed_version(package)
        if found is not None:
            result[name] = found
    return result


def preload_sdks(framework: str | None = None) -> None:
    """SDK modüllerini ısıtır; framework verilirse YALNIZ onu yükler.

    Izole konteynerde tek SDK vardır — istenmeyen SDK'nın import'u
    ModuleNotFoundError ile koşumu düşürmesin diye framework filtresi gerekli.
    """
    modules_by_framework = {
        "langgraph": ("langgraph.graph",),
        "google-adk": ("google.adk.agents", "google.adk.runners"),
    }
    if framework is None:
        modules = [m for mods in modules_by_framework.values() for m in mods]
    else:
        modules = list(modules_by_framework[framework])
    for module in modules:
        import_module(module)
