"""Απάντηση που τελειώνει με πρόθεση χωρίς εργαλείο δεν κλείνει το turn (δοκιμή 2026-12-01: το /review
«τελείωσε» με «Let me run tests.» και ο χρήστης έμεινε χωρίς αναφορά)."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from akatikito.agent import Akatikito
from akatikito.config import Config
from akatikito.model import ScriptedModel, tool_call
from akatikito.unfinished_reply import NUDGE, ends_on_intention


def _read(path):
    return tool_call("read_file", path=path)


@pytest.mark.parametrize("text,expected", [
    ("Found 2 issues.\n\nLet me run tests.", True),
    ("I'll now check the overlay handling.", True),
    ("Όλα καλά. Θα τρέξω τώρα τα tests", True),
    ("Τώρα το UI (ui.js), το HTML και το CSS:", True),
    ("Έγιναν και οι 2 αλλαγές. Ελέγχοι: 130 pass / 0 fail.", False),
    ("## Αναφορά\n- Bug 1: Space σε κουμπί\n- Bug 2: σύνοψη", False),
    ("", False),
])
def test_ends_on_intention(text, expected):
    assert ends_on_intention(text) is expected


def test_unfinished_answer_gets_one_nudge_then_the_real_answer_ends_the_turn():
    root = Path(tempfile.mkdtemp(prefix="akatikito-unfinished-"))
    (root / "a.py").write_text("x = 1\n", encoding="utf-8")
    model = ScriptedModel([{"tool_calls": [_read("a.py")]}, {"content": "Σκέψεις…\n\nLet me run tests."},
                           {"content": "## Αναφορά\n- 2 bugs."}])
    agent = Akatikito(str(root), Config(api_key="t", auto_mode=False, hard_step_ceiling=8), model)
    agent.set_mode("ask")
    assert agent.chat("κάνε έλεγχο") == "## Αναφορά\n- 2 bugs."
    assert sum(1 for m in agent.messages if m.get("content") == NUDGE) == 1


def test_only_one_nudge_per_turn():
    root = Path(tempfile.mkdtemp(prefix="akatikito-unfinished-"))
    (root / "a.py").write_text("x = 1\n", encoding="utf-8")
    model = ScriptedModel([{"tool_calls": [_read("a.py")]}, {"content": "Let me check."}, {"content": "Let me check again."}])
    agent = Akatikito(str(root), Config(api_key="t", auto_mode=False, hard_step_ceiling=8), model)
    agent.set_mode("ask")
    assert agent.chat("γεια") == "Let me check again."


def test_conversational_promise_without_work_is_a_final_answer():
    root = Path(tempfile.mkdtemp(prefix="akatikito-unfinished-"))
    model = ScriptedModel([{"content": "Θα απαντώ πιο σύντομα."}])
    agent = Akatikito(str(root), Config(api_key="t", auto_mode=False, hard_step_ceiling=8), model)
    agent.set_mode("ask")
    assert agent.chat("να είσαι πιο σύντομος") == "Θα απαντώ πιο σύντομα."
    assert model.calls == 1
