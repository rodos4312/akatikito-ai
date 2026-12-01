"""/review σε φάκελο χωρίς git: ο ελεγκτής πρέπει να πάρει το diff της τελευταίας δουλειάς
(δοκιμή 2026-12-01: χωρίς diff ξαναδιάβασε όλα τα αρχεία, ~540k tokens)."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from akatikito.plan_gate import NUMBERED_NOTE, apply
from akatikito.slash_commands import expand_prompt_slash_command


def _agent(tmp_path):
    (tmp_path / ".agent_backups").mkdir()
    (tmp_path / "ui.js").write_text("function handleKey(e) { e.preventDefault(); }\n", encoding="utf-8")
    (tmp_path / ".agent_backups" / "ui.v1").write_text("// χωρίς πλήκτρα\n", encoding="utf-8")
    ws = SimpleNamespace(root=tmp_path, list_backups=lambda limit=400: [{"original": "ui.js", "backup": "ui.v1"}])
    return SimpleNamespace(ws=ws, _task_writes={"ui.js"}, _task_pre_backup={"ui.js": "ui.v1"})


def test_review_carries_the_last_task_diff(tmp_path):
    text, matched = expand_prompt_slash_command("/review", _agent(tmp_path))
    assert matched and "[DIFF ΤΕΛΕΥΤΑΙΑΣ ΔΟΥΛΕΙΑΣ" in text
    assert "+function handleKey" in text and "git_status_diff" not in text


def test_review_without_recent_changes_never_asks_for_a_missing_git_tool(tmp_path):
    text, matched = expand_prompt_slash_command("/review το πλήκτρο Space")
    assert matched and "git_status_diff" not in text and "DIFF ΤΕΛΕΥΤΑΙΑΣ" not in text
    assert "στοχευμένα" in text


def test_bare_review_with_nothing_recorded_answers_locally_for_zero_tokens(tmp_path):
    from akatikito.slash_commands import NOTHING_TO_REVIEW, handle_local_slash_command

    agent = SimpleNamespace(ws=SimpleNamespace(root=tmp_path, list_backups=lambda limit=400: []), _task_writes=set(),
                            task=SimpleNamespace(last_work={}))
    assert handle_local_slash_command(agent, "/review") == NOTHING_TO_REVIEW
    assert handle_local_slash_command(agent, "/review ui.js") is None
    assert handle_local_slash_command(_agent(tmp_path), "/review") is None  # υπάρχει δουλειά → κανονικός έλεγχος


def test_review_instructions_do_not_trigger_the_checklist_note():
    text, _ = expand_prompt_slash_command("/review")
    out, _ = apply(SimpleNamespace(_plan_just_approved=False), False, "", text, False)
    assert NUMBERED_NOTE not in out
