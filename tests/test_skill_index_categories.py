"""Tests for full categorized skill_index without silent 2600-char drop."""
from __future__ import annotations

from pathlib import Path

from akatikito.agent import Akatikito
from akatikito.agent_prompts import SYSTEM_PROMPT, skill_index
from akatikito.config import Config
from akatikito.model import ScriptedModel


def _write_skill(folder: Path, name: str, category: str, desc: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.md").write_text(
        f"---\nname: {name}\ndescription: {desc}\ncategory: {category}\n---\n## Βήματα\n1. Κάνε {name}.\n",
        encoding="utf-8",
    )


def test_skill_index_groups_by_category_without_2600_drop(tmp_path: Path):
    proj_skills = tmp_path / ".akatikito" / "skills"
    for i in range(36):
        cat = ["office", "devops", "media", "data"][i % 4]
        _write_skill(proj_skills, f"custom-skill-{i:02d}", cat, "Αναλυτική περιγραφή workflow για επαγγελματική εκτέλεση εργασίας.")

    agent = Akatikito(str(tmp_path), Config(auto_mode=False, verify_command=" "), ScriptedModel([]))
    agent._set_mode("code", reason="test")

    rendered = skill_index(agent)
    assert len(rendered) > 3500
    assert "[office]" in rendered and "[devops]" in rendered and "[media]" in rendered and "[data]" in rendered
    assert "custom-skill-00" in rendered and "custom-skill-35" in rendered


def test_skill_index_ask_mode_empty_and_explicit_caps_respected(tmp_path: Path):
    proj_skills = tmp_path / ".akatikito" / "skills"
    for i in range(10):
        _write_skill(proj_skills, f"cap-skill-{i:02d}", "general", "Περιγραφή δεξιότητας για έλεγχο ορίων.")

    agent = Akatikito(str(tmp_path), Config(auto_mode=False, verify_command=" "), ScriptedModel([]))
    agent._set_mode("ask", reason="test")
    assert skill_index(agent) == ""

    agent._set_mode("code", reason="test")
    capped_limit = skill_index(agent, limit=3)
    assert capped_limit.count("- ") == 3

    capped_budget = skill_index(agent, budget=300)
    assert len(capped_budget) <= 320


def test_system_prompt_includes_compact_hermes_guidance():
    assert "Αρχική διαδρομή στον δίσκο" in SYSTEM_PROMPT
    assert "run_command" in SYSTEM_PROMPT
    assert len(SYSTEM_PROMPT) < 2800
