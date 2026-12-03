"""Bind the shared benchmark steps with each SDK's native orchestration."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from importlib import import_module
from importlib.metadata import version
from typing import Any, TypedDict

Step = Callable[[dict[str, Any]], None]

# Framework → ısıtılacak modüller (sdk_executor probe'u da BUNU okur; tek kaynak).
PRELOAD_MODULES = {
    "langgraph": ("langgraph.graph",),
    "google-adk": ("google.adk.agents", "google.adk.runners"),
    "crewai": ("crewai.flow",),
    "agno": ("agno.workflow",),
    # run-llama/llama-agents'in çekirdeği llama-index-workflows'tur; paketin
    # modül adı "workflows" (llama_index YOK — manifest [5-01] notuna bakın).
    "llama-agents": ("workflows",),
    "microsoft-af": ("agent_framework",),
    "openai-agents": ("agents",),
    "pydantic-ai": ("pydantic_ai",),
    "smolagents": ("smolagents",),
}


_LlamaWorkflowClassHolder: dict[str, Any] = {}


def _llama_workflow_class() -> Any:
    """workflows (llama-index-workflows) @step dekoratörü tip ipuçlarını
    ``typing.get_type_hints`` ile FONKSİYONUN MODÜL scope'unda çözer; fabrika
    içindeki yerel sınıf adları string annotation'dan çözülemez. Çözüm: üretilen
    olay sınıflarını modül global'lerine enjekte etmek. Tek ``advance`` adımı
    indeksle ilerler — adım sayısı çalışma anında belli olduğundan bu, gerçek
    workflow grafiğini (StartEvent → CarryEvent* → StopEvent) kurar."""
    if "cls" in _LlamaWorkflowClassHolder:
        return _LlamaWorkflowClassHolder["cls"]

    from workflows import Workflow, step
    from workflows.events import Event, StartEvent, StopEvent

    class CarryEvent(Event):
        index: int

    module_globals = globals()
    module_globals["_LlamaCarryEvent"] = CarryEvent
    module_globals["_LlamaStartEvent"] = StartEvent
    module_globals["_LlamaStopEvent"] = StopEvent

    class _ArenaLlamaWorkflow(Workflow):
        @step
        async def begin(self, ev: "_LlamaStartEvent") -> "_LlamaCarryEvent":  # noqa: F821 — get_type_hints modül global'lerinden çözer (üstteki enjeksiyon)
            items = list(self._steps.items())
            items[0][1](self._values)
            return CarryEvent(index=1)

        @step
        async def advance(
            self,
            ev: "_LlamaCarryEvent",  # noqa: F821 — get_type_hints enjeksiyonla çözer
        ) -> "_LlamaCarryEvent | _LlamaStopEvent":  # noqa: F821 — get_type_hints enjeksiyonla çözer
            items = list(self._steps.items())
            if ev.index >= len(items):
                return StopEvent(result=dict(self._values))
            items[ev.index][1](self._values)
            return CarryEvent(index=ev.index + 1)

    _LlamaWorkflowClassHolder["cls"] = _ArenaLlamaWorkflow
    return _ArenaLlamaWorkflow
PACKAGES = {
    "langgraph": "langgraph",
    "google-adk": "google-adk",
    "crewai": "crewai",
    "agno": "agno",
    "llama-agents": "llama-index-workflows",
    "microsoft-af": "agent-framework",
    "openai-agents": "openai-agents",
    "pydantic-ai": "pydantic-ai",
    "smolagents": "smolagents",
    # mastra TypeScript'tir — Python köprüsüne katılamaz (dürüst kapsam,
    # ADR-0004); sürüm uydurması için burada TUTULMAZ.
}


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
    if framework == "crewai":
        return run_crewai(steps)
    if framework == "agno":
        return asyncio.run(_run_agno(steps))
    if framework == "llama-agents":
        return asyncio.run(_run_llama_agents(steps))
    if framework == "microsoft-af":
        return asyncio.run(_run_microsoft_af(steps))
    if framework == "openai-agents":
        return run_openai_agents(steps)
    if framework == "pydantic-ai":
        return run_pydantic_ai(steps)
    if framework == "smolagents":
        return run_smolagents(steps)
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
    modules_by_framework = PRELOAD_MODULES
    if framework is None:
        modules = [m for mods in modules_by_framework.values() for m in mods]
    else:
        modules = list(modules_by_framework[framework])
    for module in modules:
        import_module(module)


# ------------------------------------------------------------------ crewai
def run_crewai(steps: dict[str, Step]) -> dict[str, Any]:
    """CrewAI **Flow** orkestrasyonu: @start/@listen zinciri, saf Python.

    Flow, CrewAI'nin LLM'siz çalışan yapısal orkestrasyon primitifidir; adımlar
    gerçek Flow düğümleri olarak yürütülür (kickoff → start → listen zinciri).
    """
    from crewai.flow import Flow, listen, start

    values: dict[str, Any] = {}
    names = list(steps)

    def _method_for(step: Step):
        def _run(self, state=None):  # noqa: ANN001 — crewai Flow method imzası
            step(values)
            return state or {}

        return _run

    attrs: dict[str, Any] = {}
    previous: str | None = None
    for index, name in enumerate(names):
        if index == 0:
            attrs[name] = start()(_method_for(steps[name]))
        else:
            attrs[name] = listen(previous)(_method_for(steps[name]))
        previous = name

    flow_cls = type("ArenaDocReviewFlow", (Flow,), attrs)
    flow_cls().kickoff()
    return values


# ------------------------------------------------------------------ agno
async def _run_agno(steps: dict[str, Step]) -> dict[str, Any]:
    """Agno **Workflow** orkestrasyonu: adımlar native workflow basamakları.

    Agno Workflow, callable basamakları kendi yürütme motoruyla (StepInput/
    StepOutput aracılığıyla) zincirler; değer aktarımı previous_step_content
    üzerinden taşınır ve nihai dict values'e geri yazılır.
    """
    from agno.run.workflow import WorkflowRunOutput
    from agno.workflow import Workflow

    names = list(steps)
    values: dict[str, Any] = {}

    def _function_for(step: Step):
        def _run(step_input):  # noqa: ANN001 — agno custom step imzası
            carried = getattr(step_input, "previous_step_content", None)
            if isinstance(carried, dict) and carried:
                values.update(carried)
            step(values)
            return dict(values)

        return _run

    workflow = Workflow(
        name="arena-doc-review",
        steps=[_function_for(steps[name]) for name in names],
    )
    result = await workflow.arun(input={"documents": []})
    if isinstance(result, WorkflowRunOutput):
        final = result.content
    else:
        final = result
    if isinstance(final, dict) and "output" in final:
        values.update(final)
    return values


# ------------------------------------------------------------------ llama-agents
async def _run_llama_agents(steps: dict[str, Step]) -> dict[str, Any]:
    """llama-index **Workflow** orkestrasyonu: olay-güdümlü @step zinciri.

    run-llama/llama-agents'in çekirdeği ``llama-index-workflows``tur
    (runtimes/llama-agents manifest'ine bakın); StartEvent → CarryEvent zinciri
    → StopEvent gerçek workflow motoruyla yürütülür.
    """
    values: dict[str, Any] = {}
    cls = _llama_workflow_class()
    workflow = cls(timeout=120)
    workflow._steps = steps  # noqa: SLF001 — sınıf fabrikayla parametrelendirilir
    workflow._values = values  # noqa: SLF001
    result = await workflow.run()
    return dict(result or values)


# ------------------------------------------------------------------ microsoft-af
async def _run_microsoft_af(steps: dict[str, Step]) -> dict[str, Any]:
    """Microsoft Agent Framework **Workflow** orkestrasyonu: @executor grafiği.

    agent-framework'ün workflow motoru (WorkflowBuilder grafı + ctx.send_message)
    adımları gerçek executor düğümleri olarak sıralar; başlangıç executor'ı ilk
    adım, zincir doğrusal kenarlarla ilerler.
    """
    from agent_framework import Executor, WorkflowBuilder, WorkflowContext, handler

    # @handler tip doğrulaması string annotation'ları get_type_hints ile MODÜL
    # scope'unda çözer — fabrikada üretilen sınıflar için GERÇEK sınıf adını
    # enjekte et (takma ad validator'ın sınıf-kimliği kontrolünden geçmez).
    globals()["WorkflowContext"] = WorkflowContext

    values: dict[str, Any] = {}
    names = list(steps)

    def _executor_for(name: str, step: Step) -> Executor:
        class _StepExecutor(Executor):
            @handler
            async def run(self, msg: Any, ctx: "WorkflowContext[Any, Any]") -> None:
                step(values)
                await ctx.send_message(dict(values))

        return _StepExecutor(id=name)

    executors = [_executor_for(name, steps[name]) for name in names]
    builder = WorkflowBuilder(start_executor=executors[0])
    for left, right in zip(executors, executors[1:], strict=False):
        builder.add_edge(left, right)
    workflow = builder.build()
    await workflow.run("start")
    return dict(values)


# ------------------------------------------------------------------ openai-agents
def run_openai_agents(steps: dict[str, Step]) -> dict[str, Any]:
    """OpenAI **Agents SDK** orkestrasyonu: Runner + function_tool döngüsü.

    Gerçek AgentRunner döngüsü (tool çağrıları, item geçmişi, sonuç
    doğrulaması) yürütülür; model tarafı sıralı tool çağrılarını üreten dürüst
    bir scripted Model uyarlamasıdır (SDK kullanım muhasebesi sıfırdır — gerçek
    token üretimi pipeline'ın protocol.complete çağrılarından gelir).
    """
    from agents import Agent, Model, ModelResponse, Runner, function_tool
    from agents.model_settings import ModelSettings
    from agents.usage import Usage
    from openai.types.responses import ResponseFunctionToolCall

    values: dict[str, Any] = {}
    names = names_of(steps)

    def _tool_for(name: str) -> Any:
        @function_tool(name_override=name)
        def _tool() -> str:
            steps[name](values)
            return json.dumps({"step": name, "ok": True})

        return _tool

    tools = [_tool_for(name) for name in names]
    order = iter(names)

    class _ScriptedModel(Model):
        async def get_response(
            self,
            system_instructions,
            input,
            model_settings,
            tools,
            output_schema,
            handoffs,
            tracing,
            **kwargs,  # noqa: ANN001, ANN003 — SDK Model protokol imzası
        ):
            try:
                next_name = next(order)
            except StopIteration:
                # Tüm adımlar gerçek Runner döngüsünde koştu; final mesaj boş.
                return ModelResponse(output=[], usage=Usage(), response_id=None)
            return ModelResponse(
                output=[
                    ResponseFunctionToolCall(
                        name=next_name,
                        arguments="{}",
                        call_id=f"call_{next_name}",
                        type="function_call",
                    )
                ],
                usage=Usage(),
                response_id=f"arena-mock-{next_name}",
            )

        async def stream_response(self, *args: Any, **kwargs: Any) -> Any:
            raise NotImplementedError("arena bridge runs the non-streaming Runner path only")

    agent = Agent(
        name="arena-doc-review",
        instructions="Run the doc review pipeline steps in order using the provided tools.",
        model=_ScriptedModel(),
        tools=tools,
        model_settings=ModelSettings(tool_choice="required"),
    )
    Runner.run_sync(agent, "Run the doc review pipeline.")
    return values


# ------------------------------------------------------------------ pydantic-ai
def run_pydantic_ai(steps: dict[str, Step]) -> dict[str, Any]:
    """pydantic-ai **Agent** orkestrasyonu: toolset + FunctionModel döngüsü.

    Gerçek agent döngüsü (tool doğrulama, message history, run result) yürütülür;
    FunctionModel sıralı tool çağrılarını üretir — kullanım dürüst mock'tur.
    """
    from pydantic_ai import Agent
    from pydantic_ai.messages import (
        ModelMessage,
        ModelResponse,
        TextPart,
        ToolCallPart,
    )
    from pydantic_ai.models.function import AgentInfo, FunctionModel

    values: dict[str, Any] = {}
    names = list(steps)
    calls: list[str] = []

    def _scripted(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        index = len(calls)
        if index < len(names):
            return ModelResponse(parts=[ToolCallPart(tool_name=names[index], args={})])
        return ModelResponse(parts=[TextPart(content="pipeline complete")])

    agent: Agent[None, str] = Agent(
        FunctionModel(_scripted),
        instructions="Run the doc review pipeline steps in order using the tools.",
    )

    for name in names:
        step = steps[name]

        def _factory(step: Step, name: str):
            @agent.tool_plain(name=name)
            def _step_tool() -> str:
                step(values)
                calls.append(name)
                return json.dumps({"step": name, "ok": True})

            return _step_tool

        _factory(step, name)

    agent.run_sync("Run the doc review pipeline.")
    return values


# ------------------------------------------------------------------ smolagents
def run_smolagents(steps: dict[str, Step]) -> dict[str, Any]:
    """smolagents **ToolCallingAgent** orkestrasyonu: gerçek araç-döngüsü.

    Agent döngüsü (araç doğrulama, plan/gözlem geçmişi, final_answer) yürütülür;
    model tarafı ChatMessage tool_calls üreten dürüst bir scripted modeldir.
    smolagents Tool alt sınıfları sınıf-nitelik doğrulaması yapar — adım başına
    dinamik sınıf (type()) ile üretilir.
    """
    from smolagents import Tool, ToolCallingAgent
    from smolagents.models import ChatMessage, ChatMessageToolCall, ChatMessageToolCallFunction

    values: dict[str, Any] = {}
    names = list(steps)
    calls: list[str] = []

    def _tool_for(name: str, step: Step) -> Tool:
        # forward imzasına ``self: Tool`` ANNOTATION'ı KOYMA: smolagents
        # validate_arguments, get_type_hints ile annotation'ları function'ın
        # modül scope'unda çözer ve fabrikada üretilen adın Tool'u orada yoktur.
        def forward(self) -> str:
            step(values)
            calls.append(self.name)
            return f"step {self.name} done"

        attrs = {
            "name": name,
            "description": f"Arena pipeline step: {name}.",
            "inputs": {},
            "output_type": "string",
            "forward": forward,
        }
        return type(f"ArenaStep_{name}", (Tool,), attrs)()

    tools = [_tool_for(name, steps[name]) for name in names]
    state = {"index": 0}

    def _call(name: str, args: dict[str, Any]) -> ChatMessageToolCall:
        return ChatMessageToolCall(
            function=ChatMessageToolCallFunction(name=name, arguments=args),
            id=f"call_{name}",
            type="function_call",
        )

    class _ScriptedModel:
        def generate(self, messages, stop_sequences=None, **kwargs):  # noqa: ANN001, ANN003
            index = state["index"]
            state["index"] = index + 1
            if index < len(names):
                call = _call(names[index], {})
                return ChatMessage(role="assistant", content="", tool_calls=[call])
            return ChatMessage(
                role="assistant",
                content="",
                tool_calls=[_call("final_answer", {"answer": "pipeline complete"})],
            )

    agent = ToolCallingAgent(
        tools=tools,
        model=_ScriptedModel(),  # type: ignore[arg-type] — duck-typed scripted model
        max_steps=len(names) + 2,
    )
    agent.run("Run the doc review pipeline steps in order.")
    return values


def names_of(steps: dict[str, Step]) -> list[str]:
    return list(steps)
