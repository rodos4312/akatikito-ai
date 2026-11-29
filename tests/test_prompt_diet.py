"""Tests for MEU-style Prompt Diet, high-signal coding discipline, and compact coding skills."""
from __future__ import annotations

from akatikito.agent import Akatikito
from akatikito.agent_prompts import SYSTEM_PROMPT, observe_request_state
from akatikito.config import Config
from akatikito.features import Skills
from akatikito.model import ScriptedModel


def test_system_prompt_is_lean_and_contains_meu_golden_rules():
    # Cut from 6,277 chars down to < 2,800 chars (ratchet against prompt bloat)
    assert len(SYSTEM_PROMPT) < 2800
    # Zero hardcoded deferred-tool bloat or self-update noise in base prompt
    assert "owner=chromium" not in SYSTEM_PROMPT
    assert "self_update.py" not in SYSTEM_PROMPT
    assert "create_word_document" not in SYSTEM_PROMPT
    # High-signal MEU coding discipline rules present
    assert "2 φορές" in SYSTEM_PROMPT
    assert "~3 αποτυχημένες" in SYSTEM_PROMPT
    assert "Παράλληλες κλήσεις" in SYSTEM_PROMPT
    assert "sibling call paths" in SYSTEM_PROMPT
    assert "φυσική συσκευή" in SYSTEM_PROMPT


def test_self_update_rule_and_tool_enforcement_are_conditional(tmp_path):
    # Normal coding project with DeepSeek -> tool enforcement ON, self-update rule OFF
    agent = Akatikito(
        tmp_path,
        config=Config(model="deepseek-chat"),
        model=ScriptedModel([{"content": "ok"}]),
    )
    prompt = agent.system_prompt()
    assert "Αυτοαναβάθμιση:" not in prompt
    assert "Εκτέλεση εργαλείων:" in prompt

    # Claude model -> tool enforcement OFF (matches MEU TOOL_USE_ENFORCEMENT_MODELS)
    claude_agent = Akatikito(
        tmp_path,
        config=Config(model="claude-sonnet-4"),
        model=ScriptedModel([{"content": "ok"}]),
    )
    assert "Εκτέλεση εργαλείων:" not in claude_agent.system_prompt()

    # Self-update candidate -> self-update rule ON
    agent.ws.update_validator = lambda _p: (True, "ok")
    assert "Αυτοαναβάθμιση:" in agent.system_prompt()


def test_observe_request_state_omits_raw_hints_json_and_compacts_non_coding_skills(tmp_path):
    agent = Akatikito(
        tmp_path,
        config=Config(model="deepseek-chat", repo_map=False),
        model=ScriptedModel([{"content": "ok"}]),
    )
    agent._current_task = "φτιάξε ένα παιχνίδι HTML5"
    observe_request_state(agent)
    state_msgs = [m.get("content", "") for m in agent.messages if "επαναλαμβανόμενες διαδικασίες" in str(m.get("content", ""))]
    assert not state_msgs

    # Skills.prompt(coding_mode=True) demotes non-coding builtins to 1 compact names-only line
    full_skills = Skills(tmp_path).prompt(task="φτιάξε ένα παιχνίδι HTML5", coding_mode=False)
    slim_skills = Skills(tmp_path).prompt(task="φτιάξε ένα παιχνίδι HTML5", coding_mode=True)
    assert len(slim_skills) < len(full_skills)
    assert "Άλλα skills (names-only" in slim_skills
    assert "/android-apk-builder" in slim_skills
    # New engineering & self-map skills stay full (not demoted) in coding_mode=True
    for name in ("/tdd-verify", "/ui-design-craft", "/dogfood-qa", "/akatikito-feature-map"):
        assert name in slim_skills


def test_builtin_engineering_skills_pass_security_guard():
    from pathlib import Path
    from akatikito.skills_guard import scan_skill_text

    skills_dir = Path(__file__).resolve().parents[1] / "skills"
    for stem in ("tdd-verify", "ui-design-craft", "dogfood-qa", "akatikito-feature-map"):
        text = (skills_dir / f"{stem}.md").read_text(encoding="utf-8")
        res = scan_skill_text(stem, text)
        assert res.verdict == "safe", f"{stem} flagged: {res.verdict}"


def test_akatikito_feature_map_referenced_paths_all_exist():
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    text = (root / "skills" / "akatikito-feature-map.md").read_text(encoding="utf-8")
    # Every backticked repo-relative file path in the feature map must exist (zero drift!)
    refs = re.findall(r"`((?:akatikito|scripts|docs|skills)/[A-Za-z0-9_./-]+\.(?:py|js|html|md))`", text)
    assert len(refs) >= 20
    missing = [rel for rel in refs if not (root / rel).is_file()]
    assert missing == [], f"Missing paths in akatikito-feature-map.md: {missing}"
