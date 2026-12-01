"""/review σε καθαρή υποεργασία και ελεύθερη επισκευή μετά από αποτυχία (δοκιμή 2026-12-01)."""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from akatikito.agent import Akatikito
from akatikito.agent_dispatch import _check_repair_command_policy
from akatikito.config import Config
from akatikito.model import ScriptedModel
from akatikito.review_command import PREFIX, REVIEW_COMMAND_STEPS


def _agent(model=None):
    root = Path(tempfile.mkdtemp(prefix="akatikito-review-iso-"))
    return Akatikito(str(root), Config(api_key="t", auto_mode=False, hard_step_ceiling=8), model or ScriptedModel([]))


def test_review_runs_in_a_fresh_subtask_and_its_report_is_the_answer():
    agent = _agent()
    seen = {}

    def fake_subtask(task, mode, max_steps=None, **kwargs):
        seen.update(task=task, mode=mode, max_steps=max_steps, kwargs=kwargs)
        return json.dumps({"status": "done", "summary": "## Review\n- 1 bug"}, ensure_ascii=False)

    agent._run_subtask = fake_subtask
    assert agent.chat("/review ui.js") == "## Review\n- 1 bug"
    assert seen["task"].startswith(PREFIX) and seen["mode"] == "ask" and seen["max_steps"] == REVIEW_COMMAND_STEPS
    assert agent.model.calls == 0  # η κύρια συνεδρία δεν πληρώνει το ιστορικό της σε κάθε βήμα του ελέγχου
    assert agent.messages[-1] == {"role": "assistant", "content": "## Review\n- 1 bug"}


def test_review_falls_back_to_the_session_when_the_subtask_is_refused():
    agent = _agent(ScriptedModel([{"content": "## Review μέσα στη συνεδρία"}]))
    agent._run_subtask = lambda *a, **k: "ΑΠΟΡΡΙΨΗ: όριο υποεργασιών ανά μήνυμα."
    assert agent.chat("/review ui.js") == "## Review μέσα στη συνεδρία"


def test_after_a_failure_the_agent_may_run_any_command_and_edit_without_a_diagnosis():
    agent = _agent()
    agent.repair.pending = True
    agent.repair.failure = {"command": "node _ui_test.js", "test": "x", "error": "AssertionError"}
    for cmd in ("del _ui_test_old_tmp.js && node _ui_test.js", "node -e \"console.log(1)\"", "dir"):
        assert _check_repair_command_policy(agent, "run_command", cmd, checking=False) is None
    agent.repair.changed.add("ui.js")
    assert _check_repair_command_policy(agent, "run_command", "node _ui_test.js", checking=True) is None
    target = agent.ws.root / "ui.js"
    target.write_text("x = 1\n", encoding="utf-8")
    agent.repair.guard(target, "x = 1\n", "x = 2\n")  # χωρίς record_diagnosis: δεν σηκώνει σφάλμα


def test_rerunning_the_same_failed_check_with_no_change_is_still_refused():
    agent = _agent()
    agent.repair.pending = True
    agent.repair.failure = {"command": "node _ui_test.js", "test": "x", "error": "AssertionError"}
    result = _check_repair_command_policy(agent, "run_command", "node _ui_test.js", checking=True)
    assert result and result.startswith("ΑΠΟΡΡΙΨΗ")


def test_subtask_over_its_token_budget_gets_one_final_report_call_without_tools():
    from akatikito.agent_subtasks import FINAL_REPORT_NOTE, _make_child_before_model

    parent, child = _agent(), _agent()
    parent.config.subtask_token_limit = 1000
    child._turn_tools = {"read_file"}
    child.tokens["prompt_tokens"] = 5000
    before = _make_child_before_model(parent, child)
    assert before() == ""  # μία ακόμη κλήση για την αναφορά, όχι «Όριο tokens» χωρίς ευρήματα
    assert child._turn_tools == set() and FINAL_REPORT_NOTE in child.runtime_instructions
    assert before() == "Όριο tokens υποεργασίας."
