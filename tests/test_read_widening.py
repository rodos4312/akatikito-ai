"""Το 3ο κομμάτι του ίδιου αρχείου σε μία δουλειά δίνει όλο το υπόλοιπο σε μία κλήση (δοκιμή 2026-12-01:
αρχείο tests 909 γραμμών διαβάστηκε σε 9 κομμάτια, καθένα με όλο το ιστορικό ξανά)."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from akatikito.agent import Akatikito
from akatikito.config import Config
from akatikito.model import ScriptedModel, tool_call
from akatikito.read_widening import WIDEN_NOTE


def _reads(slices):
    root = Path(tempfile.mkdtemp(prefix="akatikito-widen-"))
    (root / "big_test.js").write_text("".join(f"line {n}\n" for n in range(1, 301)), encoding="utf-8")
    script = [{"tool_calls": [tool_call("read_file", path="big_test.js", start=a, end=b)]} for a, b in slices]
    agent = Akatikito(str(root), Config(api_key="t", auto_mode=False, hard_step_ceiling=8),
                      ScriptedModel(script + [{"content": "Τα είδα."}]))
    agent.set_mode("code")
    agent.chat("διάβασε το big_test.js")
    return [m["content"] for m in agent.messages if m.get("role") == "tool"]


def test_a_continuous_scan_gets_the_rest_of_the_file_in_one_call():
    reads = _reads([(1, 40), (41, 80), (78, 120), (121, 160)])
    assert WIDEN_NOTE not in reads[0] and WIDEN_NOTE not in reads[1]
    assert WIDEN_NOTE in reads[2] and "line 78" in reads[2] and "line 300" in reads[2]  # όλο το υπόλοιπο
    assert WIDEN_NOTE not in reads[3]  # μία φορά ανά αρχείο


def test_targeted_jumps_are_never_widened():
    # Δοκιμή 2026-12-01: 58 γραμμές σε άλλο σημείο έγιναν 54k ήδη διαβασμένου κώδικα.
    reads = _reads([(1, 40), (200, 260), (118, 175)])
    assert all(WIDEN_NOTE not in r for r in reads) and "line 261" not in reads[1] and "line 176" not in reads[2]


def test_full_read_of_a_50k_file_is_not_cut_in_the_middle():
    from akatikito.tools import read_file
    from akatikito.workspace import Workspace

    root = Path(tempfile.mkdtemp(prefix="akatikito-wide-"))
    (root / "t.js").write_text("".join(f"// test line number {n:04d} with some padding text\n" for n in range(1, 910)),
                               encoding="utf-8")
    out = read_file(Workspace(root), "t.js", full=True)
    assert "line number 0455" in out and "line number 0909" in out and "recall_context" not in out
