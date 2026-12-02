"""Alan-uzmanı inceleme ajanı (build aşamasının ikinci geçişi).

Her adayın ÜRETİLEN işçi kodu, o framework'ün beceri paketini taşıyan bir
alan-uzmanı ajan tarafından onaylı şartname gereksinimlerine göre denetlenir:
görev amacını gerçekten karşılıyor mu, kapsam yanıtları ve kabul kriterleri
hesaba katılmış mı, çıktı sözleşmesi korunuyor mu?

İnceleme yapısal bir yargıdır (kod stili değil, gereksinim karşılama):
``verdict`` (approved / needs_revision), bulgular (severity/alan/not) ve
gereksinim karşılama tablosu döner. Blocker bulgusu varsa build akışı TEK
düzeltme turu çalıştırır: ajan aynı gereksinimlerle bulguları gidererek yeniden
üretir ve sonuç yeniden inceletilir. Sağlayıcı yoksa inceleme dürüstçe
"unavailable" modda raporlanır — sessiz taklit yoktur.

Sağlayıcı, üretim ajanıyla aynı ``ARENA_DESIGN_*`` tek-model kilidini kullanır.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from arena_builder.skills import SkillPackError, load_skill_pack

from .task_design import _extract_first_json_object

logger = logging.getLogger("arena.api.expert_agent")

# İnceleme kompakt bir yapısal yargıdır: 2K token bolluğa yeter.
_REVIEW_MAX_TOKENS = 2000
_REVIEW_BUDGET_SECONDS = 90.0

_VALID_VERDICTS = ("approved", "needs_revision")
_VALID_SEVERITIES = ("blocker", "major", "minor")


def _extract_content(response: Any) -> str:
    """OpenAI-benzeri yanıttan içerik metnini güvenli biçimde indirger."""
    choices = response.get("choices") or [] if isinstance(response, dict) else []
    first = choices[0] if choices and isinstance(choices[0], dict) else {}
    message = first.get("message") if isinstance(first, dict) else None
    content = message.get("content") if isinstance(message, dict) else None
    return str(content).strip() if content is not None else ""


def _extract_json_object(text: str) -> dict[str, Any] | None:
    """Yanıttan ilk dengeli {...} bloğunu süpürerek çıkarır (task_design ile aynı sözleşme)."""
    extracted = _extract_first_json_object(text)
    if extracted is None:
        return None
    try:
        data = json.loads(extracted)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _clamp(text: Any, limit: int) -> str:
    cleaned = str(text or "").strip()
    return cleaned if len(cleaned) <= limit else cleaned[: limit - 1].rstrip() + "…"


def parse_review(content: str) -> dict[str, Any] | None:
    """Ham model çıktısından yapısal inceleme kaydı üretir; bozuksa None."""
    payload = _extract_json_object(content)
    if payload is None:
        return None
    verdict = str(payload.get("verdict", "")).strip().lower()
    if verdict not in _VALID_VERDICTS:
        return None
    findings: list[dict[str, Any]] = []
    for item in (payload.get("findings") or [])[:6]:
        if not isinstance(item, dict):
            continue
        severity = str(item.get("severity", "major")).strip().lower()
        findings.append(
            {
                "severity": severity if severity in _VALID_SEVERITIES else "major",
                "area": _clamp(item.get("area"), 120) or "genel",
                "note": _clamp(item.get("note"), 400),
            }
        )
    coverage: list[dict[str, Any]] = []
    for item in (payload.get("coverage") or [])[:5]:
        if not isinstance(item, dict):
            continue
        coverage.append(
            {
                "requirement": _clamp(item.get("requirement"), 240),
                "covered": bool(item.get("covered")),
                "note": _clamp(item.get("note"), 300),
            }
        )
    review = {
        "verdict": verdict,
        "summary": _clamp(payload.get("summary"), 600) or "Ajan özet döndürmedi.",
        "findings": [item for item in findings if item["note"]],
        "coverage": [item for item in coverage if item["requirement"]],
    }
    if verdict == "needs_revision" and not review["findings"]:
        # Gerekçe olmadan "revizyon gerekli" yargısı kabul edilmez: dürüst
        # bozulma, karar değil — çağıran taraf incelemeyi yok sayar.
        return None
    return review


def review_messages(
    framework_id: str,
    requirements: dict[str, Any],
    source_code: str,
) -> tuple[str, str]:
    """(system, user) mesaj çifti: gereksinimler + aday kaynağı."""
    try:
        pack = load_skill_pack(framework_id)
        identity = f"{pack.display_name} ({pack.paradigm})"
        pitfalls = "; ".join(pack.pitfalls) or "-"
    except SkillPackError:
        identity = framework_id
        pitfalls = "-"
    system = (
        "You are a domain-expert reviewer for agent pipeline implementations on the AFA platform. "
        "A worker implementation was just produced for a framework; decide whether it actually "
        "FULFILS the approved task requirements. Judge functional fit, not style: does the "
        "pipeline implement the objective's real steps with the task's vocabulary, respect the "
        "scope answers and acceptance criteria, and keep the worker-protocol output contract "
        "intact? Do NOT flag missing framework SDK imports (the harness runs workers on the "
        "platform protocol).\n"
        'Respond ONLY with one JSON object: {"verdict":"approved"|"needs_revision","summary":"...",'
        '"findings":[{"severity":"blocker"|"major"|"minor","area":"...","note":"..."}],'
        '"coverage":[{"requirement":"...","covered":true,"note":"..."}]}. '
        'Use "blocker" only when a requirement cannot be met as written (wrong output shape, '
        "ignored acceptance criteria, core steps missing); max 6 findings and 5 coverage rows, "
        "most important first. Empty findings with needs_revision is invalid. Turkish text "
        "everywhere."
    )
    user = (
        f"Framework: {identity}. Known pitfalls: {pitfalls}\n\n"
        f"Approved requirements (JSON):\n{json.dumps(requirements, ensure_ascii=False)[:6000]}\n\n"
        f"Candidate source to review:\n```python\n{source_code[:24000]}\n```\n"
        "Return the review JSON object only."
    )
    return system, user


def has_blocker(review: dict[str, Any]) -> bool:
    return any(item.get("severity") == "blocker" for item in review.get("findings", []))


def blocker_notes(review: dict[str, Any]) -> list[str]:
    return [
        item.get("note", "")
        for item in review.get("findings", [])
        if item.get("severity") == "blocker" and item.get("note")
    ]


async def review_and_repair(
    framework_id: str,
    requirements: dict[str, Any],
    produced_code: str | None,
    base_code: str,
    regenerate: Any,
    over_budget: Any,
) -> tuple[dict[str, Any] | None, str, str | None, int]:
    """İncele; blocker bulgusu varsa TEK düzeltme turu çalıştır (D8 ilkesi).

    ``regenerate(feedback)`` düzeltme turunun üretim çağrısıdır ve
    ``(code, reason)`` döndürür; ``over_budget()`` doğruysa düzeltme turu
    atlanır (aday başına aşama bütçesi). Dönüş::

        (review | None, reason, final_code, repair_rounds)

    review ``None`` ise inceleme yapılamamıştır (yapılandırma/çıktı hatası);
    ``final_code`` üretilen (veya düzeltilen) kaynak, ``None`` ise iskelet
    kalır. Yargılar çağıran tarafça HER ZAMAN olayla raporlanır — sessiz
    taklit yoktur.
    """
    review, reason = await review_candidate(
        framework_id, requirements, produced_code if produced_code is not None else base_code
    )
    if review is None:
        return None, reason, produced_code, 0
    repairable = (
        produced_code is not None
        and review.get("verdict") == "needs_revision"
        and has_blocker(review)
        and not over_budget()
    )
    if not repairable:
        return review, reason, produced_code, 0
    repaired, _repair_why = await regenerate(blocker_notes(review))
    if repaired is None:
        # Düzeltme üretimi geçersizdi: orijinal üretilen kod + ilk inceleme kalır.
        return review, reason, produced_code, 0
    re_review, _re_reason = await review_candidate(framework_id, requirements, repaired)
    return (re_review or review), reason, repaired, 1


async def review_candidate(
    framework_id: str,
    requirements: dict[str, Any],
    source_code: str,
) -> tuple[dict[str, Any] | None, str]:
    """Aday kaynağını uzman ajanla denetler.

    Dönüş ``(review, reason)``: inceleme ``None`` ise neden metni olayla
    raporlanır (yapılandırma yok, sağlayıcı hatası, bozuk çıktı…).
    """
    from arena_gateway.factory import build_provider

    provider = build_provider("ARENA_DESIGN")
    if provider is None:
        return None, "design provider not configured"
    system, user = review_messages(framework_id, requirements, source_code)
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    try:
        response = await asyncio.wait_for(
            provider.complete(messages, temperature=0, max_tokens=_REVIEW_MAX_TOKENS),
            timeout=_REVIEW_BUDGET_SECONDS,
        )
    except TimeoutError:
        return None, f"expert review exceeded {_REVIEW_BUDGET_SECONDS:.0f}s budget"
    except Exception as exc:  # sağlayıcı hatası ölçülebilir sonuçtur, API çökmesi değil
        logger.warning("expert review provider error for %s: %s", framework_id, exc)
        return None, f"provider error: {type(exc).__name__}"
    content = _extract_content(response)
    if not content:
        return None, "reviewer returned empty content"
    review = parse_review(_strip_fence(content))
    if review is None:
        return None, "reviewer output was not a valid review JSON"
    return review, "ok"


def _strip_fence(text: str) -> str:
    """Model ```json ... ``` çiti sararsa çıplak gövdeye indirger."""
    if text.startswith("```"):
        stripped = text.split("\n", 1)[1] if "\n" in text else ""
        return stripped.rsplit("```", 1)[0].strip()
    return text


__all__ = [
    "review_candidate",
    "review_and_repair",
    "review_messages",
    "parse_review",
    "has_blocker",
    "blocker_notes",
]
