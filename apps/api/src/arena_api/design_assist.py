"""Tasarım ve kabul kriteri aşamalarında oturan ajan (assist uç noktası).

Kullanıcının sorunu tanımladığı ve çözümün kurgulandığı alanda bir "senior
tasarımcı" ajan devreye girer: görev tanımını, taslak akışı ve (benchmark
modunda) taslak kabul kriteri sorularını zor bir teknik gözden geçirmeden
 geçirir; somut eksikleri bildirir ve geliştirilmiş tam taslak üretir.

Arayüzde "Agent İncelemesi" paneli bu yanıtı gösterir: kritik maddeler listelenir,
kullanıcı isterse tek tıkla önerilen taslağı uygular (uygulama isteğe bağlıdır —
ajan önerir, kullanıcı onaylar).

Sağlayıcı ``ARENA_DESIGN_*`` ile kurulur (task-design ile aynı tek-model kilidi);
yapılandırılmamışsa aynı 503 zarfı döner.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Literal

from arena_kernel.errors import ArenaError
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, ValidationError

from .task_design import (
    DesignDraft,
    DesignGraph,
    DesignQuestion,
    _complete_content,
    _design_detail,
    _detail_from_arena_error,
    _parse_design_payload,
)

logger = logging.getLogger("arena.api.design_assist")

router = APIRouter(prefix="/v1/task-design")

# İnceleme + revize taslak (10 soru + düğüm listesi) tek geçişte sığmalı.
_ASSIST_MAX_TOKENS = 8000
# İstemci 240 sn bekler; sunucu 220 sn'de kendini keser (yetim çağrı yolu kapalı).
_ASSIST_TOTAL_BUDGET_SECONDS = 220.0

_ASSIST_SYSTEM_SUFFIX = (
    "Your previous reply was not valid JSON. Return ONLY the raw JSON object now: "
    "no markdown fences, no prose, no explanations — a single JSON object."
)

_VALID_VERDICTS = ("good", "improve")


class AssistRequest(BaseModel):
    mode: Literal["scope", "benchmark"]
    objective: str = Field(min_length=3, max_length=8000)
    nodes: list[str] = Field(default_factory=list, max_length=16)
    graph: DesignGraph | None = None
    questions: list[DesignQuestion] = Field(default_factory=list, max_length=10)
    answers: list[list[str]] = Field(default_factory=list, max_length=10)
    instruction: str = Field(default="", max_length=4000)
    context: list[str] = Field(default_factory=list, max_length=24)


class AssistResponse(BaseModel):
    verdict: Literal["good", "improve"]
    summary: str = Field(min_length=3, max_length=1200)
    critique: list[str] = Field(default_factory=list, max_length=8)
    draft: DesignDraft | None = None


def _clamp(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _parse_assist_payload(content: str) -> AssistResponse | None:
    parsed = _parse_design_payload(content)
    if parsed is None:
        return None
    verdict = str(parsed.get("verdict", "improve")).strip().lower()
    if verdict not in _VALID_VERDICTS:
        verdict = "improve"
    summary = _clamp(str(parsed.get("summary", "")).strip(), 1200)
    if not summary:
        summary = (
            "Ajan değerlendirmesi döndürdü." if verdict == "good" else "Tasarım geliştirilebilir."
        )
    critique = [_clamp(str(item).strip(), 400) for item in (parsed.get("critique") or [])]
    critique = [item for item in critique if item][:8]
    draft: DesignDraft | None = None
    raw_draft = parsed.get("draft")
    if verdict == "improve" and isinstance(raw_draft, dict):
        try:
            candidate = DesignDraft.model_validate({**raw_draft, "source": "ai"})
        except ValidationError:
            candidate = None
        if candidate is not None:
            draft = candidate
            if verdict == "good":
                verdict = "improve"  # taslak varsa geliştirme önerisi vardır
    return AssistResponse(verdict=verdict, summary=summary, critique=critique, draft=draft)


def _assist_messages(req: AssistRequest) -> list[dict[str, str]]:
    slot_order = (
        "dataset source, scenario coverage, example count, reference or oracle, metric, "
        "numeric minimum threshold, mandatory failure gate, repetition count, additional "
        "measurements and failure reporting"
        if req.mode == "benchmark"
        else "goal, audience, inputs, edge cases, missing inputs, conflicting sources, "
        "deliverable, evidence, approval and trade-offs"
    )
    system_prompt = (
        "You are the resident senior workflow & acceptance-criteria reviewer of the AFA platform. "
        "The user describes their problem; the platform drafted workflow steps and multiple-choice "
        "questions (for benchmark mode these questions DEFINE the acceptance criteria). Review the "
        "draft like a demanding senior designer: "
        "1. verdict: \"good\" only when the design is concrete, complete and testable for THIS "
        "problem; otherwise \"improve\". "
        "2. summary: 1-2 Turkish sentences. "
        "3. critique: 2-6 short Turkish bullets; each bullet must name a concrete flaw "
        "(vague step, unmeasurable threshold, generic question that fits any task, missing "
        "edge case, missing grounding in the objective) and reference the actual step or "
        "question text. "
        "4. draft: present ONLY when verdict==\"improve\" — a complete improved design as "
        '{"nodes":["type:short Turkish label", "..."],'
        '"questions":[{"question":"...","options":["..."]]}. '
        "Nodes: 2-16 ordered, distinct steps (allowed types: input, output, prompt, llm, agent, "
        "handoff, tool, api, retrieve, memory, transform, condition, parallel, merge, loop, "
        "approval, validate, evaluate, wait, error, custom). Questions: exactly 10 distinct "
        "multiple-choice questions with 2-4 short, distinct, actionable options, covering this "
        "slot order: "
        f"{slot_order}. "
        "EVERY question must be grounded in THIS objective — quote concrete entities, document "
        "types, fields, systems or metrics from the objective/context; a question that fits any "
        "unrelated task verbatim is invalid. Keep numeric slots numeric (example count, threshold "
        "percent, repetition count stay answerable with numbers). Do not select answers "
        "automatically. Do not invent observed results. Respond in Turkish text with ONLY the raw "
        "JSON object: "
        '{"verdict":"...","summary":"...","critique":["..."],"draft":{"nodes":[...],"questions":[...]}}.'
    )
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": req.model_dump_json(by_alias=True, exclude_none=True)},
    ]


@router.post("/assist", response_model=AssistResponse)
async def assist_design(req: AssistRequest) -> AssistResponse:
    provider = _build_provider()
    if provider is None:
        raise HTTPException(
            status_code=503,
            detail=_design_detail(
                "DESIGN_NOT_CONFIGURED",
                "Ajan incelemesi için AI sağlayıcısı yapılandırılmamış. Gerekli ortam "
                "değişkenleri: ARENA_DESIGN_API_KEY ve ARENA_DESIGN_MODEL.",
                retryable=False,
            ),
        )
    messages = _assist_messages(req)
    try:
        return await asyncio.wait_for(
            _produce_assist(provider, messages), timeout=_ASSIST_TOTAL_BUDGET_SECONDS
        )
    except TimeoutError as exc:
        logger.warning(
            "Ajan incelemesi %ss bütçeyi aştı", _ASSIST_TOTAL_BUDGET_SECONDS, exc_info=True
        )
        raise HTTPException(
            status_code=502,
            detail=_design_detail(
                "DESIGN_PROVIDER_TIMEOUT",
                f"Ajan incelemesi {_ASSIST_TOTAL_BUDGET_SECONDS:.0f} sn bütçeyi aştı; deneyin.",
                retryable=True,
            ),
        ) from exc
    except ArenaError as exc:
        logger.warning("Ajan incelemesi üretimi başarısız: %s", exc.code, exc_info=True)
        raise HTTPException(status_code=502, detail=_detail_from_arena_error(exc)) from exc
    except (ValidationError, ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
        logger.warning("Ajan incelemesi yanıtı beklenen şemada değil", exc_info=True)
        raise HTTPException(
            status_code=502,
            detail=_design_detail(
                "DESIGN_INVALID_OUTPUT",
                "Ajan geçerli bir inceleme yanıtı üretemedi. Tekrar deneyin.",
                retryable=False,
            ),
        ) from exc


def _build_provider() -> Any:
    from arena_gateway.factory import build_provider

    return build_provider("ARENA_DESIGN")


async def _produce_assist(provider: Any, messages: list[dict[str, str]]) -> AssistResponse:
    """İlk deneme; JSON ayrıştırılamazsa TEK otomatik nudge retry."""
    parsed = _parse_assist_payload(await _complete_content(provider, messages))
    if parsed is None:
        nudged = [dict(message) for message in messages]
        nudged[0]["content"] = f"{nudged[0]['content']}\n{_ASSIST_SYSTEM_SUFFIX}"
        parsed = _parse_assist_payload(await _complete_content(provider, nudged))
    if parsed is None:
        raise ArenaError(
            code="DESIGN_INVALID_OUTPUT",
            message="Ajan yanıtı geçerli bir JSON nesnesine ayrıştırılamadı.",
            retryable=False,
        )
    return parsed
