"""Framework skill packs (F-feature: framework'e özel becerili ajan).

Her runtime için ``runtimes/<id>/skills.yaml`` dosyası, o framework'ün kalıbına
(mimari deyimi, ajan rol adları, prompt rehberi, tuzaklar) dair derlenmiş bilgi
taşır. ``build`` aşamasında bir adayın pipeline'ı, BU beceri paketine sahip bir
ajan tarafından görev metnine göre zenginleştirilir; doğrulama geçmezse referans
iskelete dürüstçe geri düşülür (hiçbir zaman sessiz taklit yapılmaz).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from arena_builder.watchdog.inspector import SecurityWatchdog

_ENTRYPOINT_RE = re.compile(r"^def (run_\w+_pipeline)\(", re.MULTILINE)
_MAX_REFINED_SOURCE_CHARS = 80_000
_ALLOWED_SUFFIXES = (".yaml", ".yml")


class SkillPackError(ValueError):
    """Skill pack dosyası eksik/bozuk olduğunda fırlar."""


@dataclass(frozen=True)
class SkillPack:
    """Bir framework'ün ajan beceri paketi."""

    framework: str
    display_name: str
    paradigm: str
    topology: str
    strengths: list[str] = field(default_factory=list)
    agent_names: list[str] = field(default_factory=list)
    prompt_guidance: str = ""
    pitfalls: list[str] = field(default_factory=list)

    def system_prompt(self) -> str:
        """Beceri paketinden türetilmiş ajan sistem mesajı (İngilizce, profesyonel)."""
        strengths = "; ".join(self.strengths) or "-"
        pitfalls = "; ".join(self.pitfalls) or "-"
        agents = ", ".join(self.agent_names) or "meaningful role names"
        return (
            f"You are a senior {self.display_name} engineer building a production-grade agent pipeline "
            f"for the AFA benchmark harness. Framework paradigm: {self.paradigm}. "
            f"Idiomatic topology: {self.topology}. Framework strengths to exploit: {strengths}. "
            f"Name your agents/steps idiomatically for this framework (e.g. {agents}) — these names "
            f"feed the telemetry agent graph. Known pitfalls to avoid: {pitfalls}.\n\n"
            "Framework-specific guidance:\n"
            f"{self.prompt_guidance.strip()}\n\n"
            "Hard constraints you MUST obey:\n"
            "1. Keep the same entrypoint name and the exact signature `def run_*_pipeline(spec, protocol) -> dict`.\n"
            "2. Keep the module importable: only stdlib + arena_contracts + arena_worker_sdk imports.\n"
            "3. Every LLM step goes through `protocol.complete(step_name, payload, system=..., agent=...)`;\n"
            "   never exceed 40 protocol calls; never import HTTP or subprocess modules.\n"
            "4. Preserve the output contract: return a JSON-serializable dict whose status is \"completed\"\n"
            "   on success and that contains the conflict list/count keys (`conflicts` list or\n"
            "   `conflict_count` int) exactly like the reference skeleton.\n"
            "5. Adapt the pipeline to the user's task objective where it improves fidelity — step names,\n"
            "   agent roles, system prompts and orchestration order may change; the I/O contract may not.\n"
            "6. This is a real production step, not a sketch: the output IS the pipeline that will run in\n"
            "   the benchmark and be reviewed by a domain-expert agent against the user's approved\n"
            "   requirements (objective, scope answers, acceptance criteria). Ground the pipeline in the\n"
            "   supplied task context — implement the task's actual steps and vocabulary.\n"
            "7. Output ONLY the complete Python file content. No markdown fences, no explanations."
        )


def _find_repo_root() -> Path:
    """Skill pack'lerin yaşadığı repo kökü: yukarı doğru 'runtimes' dizisini ara."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "runtimes").is_dir():
            return parent
    raise SkillPackError("Repo root not found: 'runtimes' directory is missing from all parents.")


def skills_dir() -> Path:
    return _find_repo_root() / "runtimes"


def available_skill_frameworks() -> list[str]:
    root = skills_dir()
    return sorted(
        p.parent.name
        for p in root.glob("*/skills.yaml")
        if p.suffix in _ALLOWED_SUFFIXES
    )


def load_skill_pack(framework_id: str) -> SkillPack:
    """``runtimes/<id>/skills.yaml`` dosyasını okuyup doğrular."""
    path = skills_dir() / framework_id / "skills.yaml"
    if not path.is_file():
        raise SkillPackError(f"Skill pack missing for framework '{framework_id}': {path.name} not found")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise SkillPackError(f"Skill pack for '{framework_id}' is not valid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise SkillPackError(f"Skill pack for '{framework_id}' must be a YAML mapping.")
    missing = [key for key in ("display_name", "paradigm", "topology") if not data.get(key)]
    if missing:
        raise SkillPackError(f"Skill pack for '{framework_id}' is missing keys: {', '.join(missing)}")
    return SkillPack(
        framework=str(data.get("framework") or framework_id),
        display_name=str(data["display_name"]),
        paradigm=str(data["paradigm"]),
        topology=str(data["topology"]),
        strengths=[str(s) for s in (data.get("strengths") or [])],
        agent_names=[str(a) for a in (data.get("agent_names") or [])],
        prompt_guidance=str(data.get("prompt_guidance") or ""),
        pitfalls=[str(p) for p in (data.get("pitfalls") or [])],
    )


def refinement_messages(
    framework_id: str,
    objective: str,
    skeleton_source: str,
    task_context: dict[str, Any] | None = None,
    feedback: list[str] | None = None,
) -> tuple[str, str]:
    """(system, user) mesaj çifti: beceri paketi + görev + referans iskelet.

    ``task_context`` onaylı şartnameden türetilen üretim bağlamıdır (kapsam
    yanıtları, kabul kriteri, görev akışı…). ``feedback`` doluysa bu bir
    düzeltme turudur: alan-uzmanı incelemesinin bulguları istemeye eklenir ve
    ajan bu bulguları gidermek zorundadır.
    """
    pack = load_skill_pack(framework_id)
    entrypoint = _ENTRYPOINT_RE.search(skeleton_source)
    entry_name = entrypoint.group(1) if entrypoint else "run_pipeline"
    context_block = ""
    if task_context:
        import json

        context_block = "\nApproved task requirements — the pipeline MUST serve these (JSON):\n" + json.dumps(
            task_context, ensure_ascii=False
        )[:4000]
    user = (
        f"Task objective from the approved spec:\n{objective.strip()[:4000]}\n"
        f"{context_block}\n\n"
        f"Reference skeleton for {pack.display_name} (entrypoint: {entry_name}). Produce the real, "
        "framework-idiomatic implementation for this task — the refined source replaces the skeleton "
        "in the benchmark run:\n"
        "```python\n"
        f"{skeleton_source}\n"
        "```\n"
    )
    if feedback:
        bullets = "\n".join(f"- {item.strip()[:400]}" for item in feedback[:6] if item and item.strip())
        if bullets:
            user += (
                "\nDomain-expert review findings that MUST be fixed in this revision:\n"
                f"{bullets}\n"
            )
    user += "Return the refined complete Python file only."
    return pack.system_prompt(), user


def validate_refined_source(code: str, expected_entrypoint: str) -> tuple[bool, str]:
    """Ajan üretimi kaynağı derle + güvenlik + sözleşme denetiminden geçir.

    Dönüş: (geçerli_mi, neden). Geçersizse çağıran taraf referans iskelete döner.
    """
    if not code or not code.strip():
        return False, "empty source"
    if len(code) > _MAX_REFINED_SOURCE_CHARS:
        return False, f"source too large ({len(code)} chars)"
    if _ENTRYPOINT_RE.search(code) is None:
        return False, "entrypoint run_*_pipeline not found"
    actual = _ENTRYPOINT_RE.search(code).group(1)  # type: ignore[union-attr]
    if actual != expected_entrypoint:
        return False, f"entrypoint changed: expected {expected_entrypoint}, got {actual}"
    try:
        compile(code, f"<refined:{expected_entrypoint}>", "exec")
    except SyntaxError as exc:
        return False, f"syntax error: {exc.msg} (line {exc.lineno})"
    try:
        SecurityWatchdog().inspect_source_code(code)
    except Exception as exc:  # ArenaError ve alt tipler: güvenlik ihlali = ret
        return False, f"security watchdog rejected source: {exc}"
    if "protocol" not in code:
        return False, "refined source does not use the worker protocol"
    if re.search(r"\barena_contracts\b", code) is None and "RunSpec" not in code:
        return False, "refined source dropped the RunSpec import"
    return True, "ok"
