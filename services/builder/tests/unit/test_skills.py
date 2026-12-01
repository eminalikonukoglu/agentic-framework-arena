"""Skill pack (framework'e özel beceri) modülü birim testleri."""

from __future__ import annotations

import pytest

from arena_builder.skills import (
    SkillPackError,
    available_skill_frameworks,
    load_skill_pack,
    refinement_messages,
    validate_refined_source,
)


def test_all_ten_frameworks_have_skill_packs() -> None:
    frameworks = available_skill_frameworks()
    assert len(frameworks) == 10
    for framework_id in frameworks:
        pack = load_skill_pack(framework_id)
        assert pack.display_name
        assert pack.paradigm
        assert pack.topology


def test_skill_pack_missing_raises() -> None:
    with pytest.raises(SkillPackError):
        load_skill_pack("hayal-products")


def test_system_prompt_embeds_framework_knowledge() -> None:
    pack = load_skill_pack("crewai")
    prompt = pack.system_prompt()
    assert "CrewAI" in prompt
    assert "crew" in prompt.lower()
    # I/O sözleşmesi ajan promptunda açıkça zapt edilir
    assert "run_" in prompt
    assert "protocol.complete" in prompt


def test_refinement_messages_shape() -> None:
    skeleton = (
        '"""Skeleton."""\n'
        "def run_crewai_pipeline(spec, protocol):\n"
        "    return {'status': 'completed'}\n"
    )
    system, user = refinement_messages("crewai", "Sözleşme denetimi", skeleton)
    assert "CrewAI" in system
    assert "run_crewai_pipeline" in user
    assert "Sözleşme denetimi" in user


def test_validate_accepts_pristine_skeleton() -> None:
    import re
    from pathlib import Path

    root = next(p for p in Path(__file__).resolve().parents if (p / "runtimes").is_dir())
    skeleton = (root / "runtimes" / "langgraph" / "skeleton" / "main.py").read_text(encoding="utf-8")
    entry = re.search(r"^def (run_\w+_pipeline)\(", skeleton, re.MULTILINE).group(1)
    ok, why = validate_refined_source(skeleton, entry)
    assert ok, why


def test_validate_rejects_forbidden_constructs_and_renames() -> None:
    source = "def run_crewai_pipeline(spec, protocol):\n    return {'status': 'completed'}\n"

    malicious = source.replace(
        "return",
        "import subprocess\n    subprocess.run('ls')\n    return",
    )
    ok, why = validate_refined_source(malicious, "run_crewai_pipeline")
    assert not ok

    renamed = source.replace("run_crewai_pipeline", "run_other_pipeline")
    ok, why = validate_refined_source(renamed, "run_crewai_pipeline")
    assert not ok
    assert "entrypoint changed" in why

    ok, why = validate_refined_source("", "run_crewai_pipeline")
    assert not ok
