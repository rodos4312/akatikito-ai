"""Δοκιμή 2026-12-01 (3 μικρές αλλαγές στο dada): ο ελεγκτής κοβόταν ενώ δούλευε, δεν γινόταν λίστα εργασιών
και η σωστή διάγνωση απορριπτόταν για ξαναδιάβασμα αρχείων που δεν είχαν αλλάξει."""
from __future__ import annotations

import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from akatikito.agent_subtasks import _make_child_before_model
from akatikito.plan_gate import NUMBERED_NOTE, apply, has_numbered_items
from akatikito.repair import RepairState
from akatikito.tool_guardrails import ToolLoopGuardrails
from akatikito.workspace import Workspace


def _watchdog():
    parent = SimpleNamespace(_stop=False, _sub_lock=threading.Lock(), _subtask_tokens_total=0,
                             config=SimpleNamespace(subtask_total_token_limit=10**9, subtask_token_limit=10**9),
                             before_model=lambda: "")
    child = SimpleNamespace(tokens={}, runtime_instructions="", _task_reads=set(), _task_writes=set(),
                            _task_checks=0, _evidence_count=0, stop=lambda: None)
    return child, _make_child_before_model(parent, child)


def test_reviewer_finding_new_evidence_is_not_stopped_as_idle():
    child, before = _watchdog()
    for _ in range(6):
        child._evidence_count += 1  # π.χ. search_in_file ή άλλες γραμμές του ίδιου αρχείου
        assert before() == ""


def test_truly_idle_subtask_is_still_stopped():
    _child, before = _watchdog()
    results = [before() for _ in range(5)]
    assert "Η υποεργασία δεν προχωρούσε· σταμάτησε." in results


@pytest.mark.parametrize("text,expected", [
    ('kane 3 alages sto game: 1) to koumpi 2) ta xrimata 3) metritis', True),
    ("1. πρώτο\n2. δεύτερο", True),
    ("άλλαξε την έκδοση σε 2.0 και φτιάξε 3 αρχεία", False),
    ("1) μόνο ένα", False),
])
def test_numbered_items(text, expected):
    assert has_numbered_items(text) is expected


def test_numbered_request_gets_a_checklist_note_once():
    agent = SimpleNamespace(_plan_just_approved=False)
    text, _ = apply(agent, False, "", "kane: 1) a 2) b", True)
    assert NUMBERED_NOTE in text
    plain, _ = apply(agent, False, "", "φτιάξε το κουμπί", True)
    assert NUMBERED_NOTE not in plain


def test_three_writes_without_a_checklist_get_one_reminder():
    g = ToolLoopGuardrails()
    outs = [g.observe("edit_file", {"path": f"a{i}.js"}, f"ΕΓΙΝΕ: αλλαγή {i}").content for i in range(4)]
    assert "ΥΠΕΝΘΥΜΙΣΗ ΡΟΗΣ" not in outs[1] and "ΥΠΕΝΘΥΜΙΣΗ ΡΟΗΣ" in outs[2]
    assert "ΥΠΕΝΘΥΜΙΣΗ ΡΟΗΣ" not in outs[3]


def test_no_reminder_when_the_agent_keeps_a_checklist():
    g = ToolLoopGuardrails()
    g.observe("update_todos", {"todos": []}, "ΕΓΙΝΕ: []")
    outs = [g.observe("edit_file", {"path": f"a{i}.js"}, f"ΕΓΙΝΕ: αλλαγή {i}").content for i in range(4)]
    assert not any("ΥΠΕΝΘΥΜΙΣΗ ΡΟΗΣ" in o for o in outs)


def test_unchanged_files_stay_known_after_a_failed_check(tmp_path):
    (tmp_path / "core.js").write_text("const a = 1;\n", encoding="utf-8")
    (tmp_path / "game.test.js").write_text("// test\n", encoding="utf-8")
    repair = RepairState(Workspace(tmp_path))
    repair.note_read("core.js")
    repair.note_change("game.test.js")  # ο agent το έγραψε ο ίδιος
    repair.failed("FAIL dayDelivered :: 0")
    assert {"core.js", "game.test.js"} <= repair.read_paths
    assert repair.diagnose("το test έβαζε eta = 0", "core.js:1", ["core.js", "game.test.js"],
                           kind="test_fixture").startswith("ΔΙΑΓΝΩΣΗ")


def test_a_file_changed_since_reading_must_be_read_again(tmp_path):
    target = tmp_path / "core.js"
    target.write_text("const a = 1;\n", encoding="utf-8")
    repair = RepairState(Workspace(tmp_path))
    repair.note_read("core.js")
    target.write_text("const a = 2; // άλλαξε από αλλού\n", encoding="utf-8")
    repair.failed("FAIL x")
    assert "core.js" not in repair.read_paths
