"""Build-time agent refinement (F-feature: framework'e özel becerili ajan).

``build`` aşamasında her adayın pipeline'ı, o framework'ün beceri paketini
(``runtimes/<id>/skills.yaml``) taşıyan bir ajan tarafından görev amacına göre
zenginleştirilir. Üretim sıfır kalabalık vaadiyle değil, katı doğrulamayla
kabul edilir: derleme + giriş noktası korunumu + güvenlik watchdog'u + I/O
sözleşmesi. Doğrulama geçmezse referans iskelet aynen kalır ve nedeni olayla
raporlanır — sessiz fallback yoktur.

Sağlayıcı ``ARENA_DESIGN_*`` ortam değişkenlerinden kurulur (task-design ile
aynı tek-model kilidi); ``ARENA_AGENT_BUILD=0`` ile bilinçli kapatılabilir.
"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any

from arena_builder.skills import refinement_messages, validate_refined_source
from arena_gateway.factory import build_provider

logger = logging.getLogger("arena.api.pipeline_agent")

# Üretilen kaynak referans iskeletten uzun olabilir (ör. ek adımlar/rol ayrımı);
# ancak sınırsız değildir: token bütçesi + uzunluk tavanı birleşir.
_REFINE_MAX_TOKENS = 16000
_REFINE_BUDGET_SECONDS = 120.0


def refinement_enabled() -> bool:
    """Ajan zenginleştirmesi yapılandırılmış mı? (ARENA_AGENT_BUILD=0 → bilinçli kapatma)"""
    flag = os.getenv("ARENA_AGENT_BUILD", "").strip().lower()
    if flag in {"0", "false", "no", "off"}:
        return False
    try:
        return build_provider("ARENA_DESIGN") is not None
    except ValueError:
        # Geçersiz transport startup'ta zaten patlar; burada güvenli tarafta kal.
        return False


def _extract_content(response: Any) -> str:
    """OpenAI-benzeri yanıttan içerik metnini güvenli biçimde indirger."""
    choices = response.get("choices") or [] if isinstance(response, dict) else []
    first = choices[0] if choices and isinstance(choices[0], dict) else {}
    message = first.get("message") if isinstance(first, dict) else None
    content = message.get("content") if isinstance(message, dict) else None
    return str(content).strip() if content is not None else ""


def _strip_code_fence(text: str) -> str:
    """Model ```python ... ``` çiti sararsa çıplak kaynağa indirger."""
    if text.startswith("```"):
        stripped = text.split("\n", 1)[1] if "\n" in text else ""
        return stripped.rsplit("```", 1)[0].strip()
    return text


async def refine_candidate(
    framework_id: str,
    expected_entrypoint: str,
    objective: str,
    skeleton_source: str,
    task_context: dict[str, Any] | None = None,
    feedback: list[str] | None = None,
) -> tuple[str | None, str]:
    """Aday kaynağını becerili ajanla üret.

    Dönüş ``(code, reason)``: kod ``None`` ise neden metni olayla raporlanır ve
    referans iskelet aynen korunur. ``feedback`` doluysa uzman incelemesinin
    bulgularını gideren bir DÜZELTME turu çalışır (aynı katı doğrulama geçidi).
    """
    provider = build_provider("ARENA_DESIGN")
    if provider is None:
        return None, "design provider not configured"
    system, user = refinement_messages(framework_id, objective, skeleton_source, task_context, feedback)
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    try:
        response = await asyncio.wait_for(
            provider.complete(messages, temperature=0, max_tokens=_REFINE_MAX_TOKENS),
            timeout=_REFINE_BUDGET_SECONDS,
        )
    except TimeoutError:
        return None, f"agent refinement exceeded {_REFINE_BUDGET_SECONDS:.0f}s budget"
    except Exception as exc:  # sağlayıcı hatası ölçülebilir sonuçtur, API çökmesi değil
        logger.warning("agent refinement provider error for %s: %s", framework_id, exc)
        return None, f"provider error: {type(exc).__name__}"
    code = _strip_code_fence(_extract_content(response))
    if not code:
        return None, "agent returned empty content"
    ok, why = validate_refined_source(code, expected_entrypoint)
    if not ok:
        return None, f"refined source rejected: {why}"
    return code, "ok"
