"""Μέτρηση αναβάθμισης 2026-12-01: ο ανεξάρτητος έλεγχος δεν έτρεχε ποτέ και το αυτόματο πλάνο από τη ρίζα
του Χώρου Έργων «μάντευε» αρχεία άλλων έργων και μπλόκαρε σωστή δουλειά."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from akatikito.code_engine_orchestrator import build_review_subtask_spec
from akatikito.review_rules import _collect_plan_findings as plan_compliance_issues
from akatikito.code_engine_orchestrator import review_is_worth_it
from akatikito.task_plan import format_task_plan_line

SUBTASK_LIMIT = 6000  # agent_subtasks: «δώσε σύντομη συγκεκριμένη υποεργασία» πάνω από αυτό


def test_review_goal_always_fits_the_subtask_limit():
    big = "\n".join(f"+line {i} " + "x" * 60 for i in range(150))  # ~10.000 χαρακτήρες diff
    goal = build_review_subtask_spec("πρόσθεσε καιρό", ["dada/core.js"], verify_summary="ok", packet=big)["goal"]
    assert len(goal) <= SUBTASK_LIMIT
    assert "κόπηκε" in goal and goal.rstrip().endswith("bullets.")


def test_small_review_packet_is_kept_whole():
    small = "+const RAIN = 0.2;\n+const SNOW = 0.4;"
    goal = build_review_subtask_spec("καιρός", ["dada/core.js"], packet=small)["goal"]
    assert small in goal and "κόπηκε" not in goal


def test_automatic_file_list_never_blocks():
    """Μόνο το πλάνο που δήλωσε το μοντέλο (plan_task) δεσμεύει· η αυτόματη λίστα είναι υπόδειξη."""
    for plan_files in (["courier/_courier_test.js"], ["dada/ui.js"]):
        issues, needs_fix = plan_compliance_issues(Path("."), ["dada/core.js"], plan_files, [], plan_confirmed=False)
        assert (issues, needs_fix) == ([], False)


def test_model_declared_plan_still_blocks_off_plan_changes():
    issues, needs_fix = plan_compliance_issues(Path("."), ["dada/core.js"], ["dada/ui.js"], [], plan_confirmed=True)
    assert needs_fix


def test_file_hint_is_worded_as_a_hint():
    line = format_task_plan_line({"files": ["dada/core.js"]})
    assert "υπόδειξη" in line and "Πλάνο εργασίας" not in line


@pytest.mark.parametrize("changed,diff_lines,expected", [
    (["a.js"], 20, False), (["a.js", "b.js", "c.js"], 100, False),
    (["a.js", "b.js", "c.js", "d.js"], 10, True), (["a.js"], 200, True),
])
def test_second_model_review_only_for_big_changes(changed, diff_lines, expected):
    packet = "\n".join(["--- a/a.js", "+++ b/a.js"] + ["+x = 1;"] * diff_lines)
    assert review_is_worth_it(changed, packet) is expected
