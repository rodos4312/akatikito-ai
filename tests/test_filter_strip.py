"""Test με φίλτρο εξόδου (| tail/grep/findstr) τρέχει χωρίς το φίλτρο αντί να απορριφθεί (δοκιμή 2026-12-01:
η απόρριψη κόστιζε μία κλήση μοντέλου ~30k tokens). Όπως ο Meu: διορθώνουμε, δεν τιμωρούμε."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from akatikito.agent import Akatikito
from akatikito.config import Config
from akatikito.modes import MODES
from akatikito.model import ScriptedModel, tool_call
from akatikito.repair import FILTER_NOTE, strip_output_filter


@pytest.mark.parametrize("command,expected", [
    ("node dada/_tenda_ui_test.js 2>&1 | tail -20", "node dada/_tenda_ui_test.js 2>&1"),
    ('node --test tests/ | findstr /C:"pass" /C:"fail"', "node --test tests/"),
    ("node a_test.js | tail -5 && node b_test.js | grep FAIL", "node a_test.js && node b_test.js"),
    ("node a_test.js", "node a_test.js"),
])
def test_strip_output_filter(command, expected):
    assert strip_output_filter(command) == expected


def test_filtered_test_runs_unfiltered_and_says_so():
    root = Path(tempfile.mkdtemp(prefix="akatikito-filter-"))
    (root / "x_test.js").write_text("console.log('1 pass, 0 fail');\n", encoding="utf-8")
    model = ScriptedModel([{"tool_calls": [tool_call("run_command", command="node x_test.js | tail -3")]},
                           {"content": "Έτοιμο."}])
    agent = Akatikito(str(root), Config(api_key="t", auto_mode=False, hard_step_ceiling=6), model)
    agent.set_mode("code")
    agent.chat("τρέξε τα tests")
    result = next(m["content"] for m in agent.messages if m.get("role") == "tool")
    assert result.startswith("returncode=0") and "1 pass, 0 fail" in result and FILTER_NOTE in result


def test_code_mode_says_green_checks_end_the_work():
    assert "Όταν οι έλεγχοι περάσουν, η δουλειά τελείωσε" in MODES["code"]["prompt"]
