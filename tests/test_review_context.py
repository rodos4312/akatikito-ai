"""Ο ελεγκτής του /review παίρνει ολόκληρη τη συνάρτηση γύρω από κάθε αλλαγή (δοκιμή 2026-12-01)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from akatikito.review_context import enclosing_context

JS_OLD = """var x = 1;
function other() {
  return 0;
}
function handleKey(e) {
  if (!e) return;
  togglePause();
}
function tail() {
  return 2;
}
"""


def test_js_change_brings_the_whole_enclosing_function_only(tmp_path):
    before, after = tmp_path / "old.js", tmp_path / "ui.js"
    before.write_text(JS_OLD, encoding="utf-8")
    after.write_text(JS_OLD.replace("  togglePause();", "  if (overlayOpen()) return;\n  togglePause();"), encoding="utf-8")
    out = enclosing_context("ui.js", before, after, 5000)
    assert "5: function handleKey(e) {" in out and "if (overlayOpen()) return;" in out and "9: }" in out
    assert "function other" not in out and "function tail" not in out


def test_python_change_brings_the_whole_function(tmp_path):
    old = "def a():\n    return 1\n\n\ndef b(x):\n    y = x\n    return y\n"
    before, after = tmp_path / "old.py", tmp_path / "m.py"
    before.write_text(old, encoding="utf-8")
    after.write_text(old.replace("    y = x\n", "    y = x * 2\n"), encoding="utf-8")
    out = enclosing_context("m.py", before, after, 5000)
    assert "5: def b(x):" in out and "7:     return y" in out and "def a" not in out


def test_context_respects_its_budget(tmp_path):
    before, after = tmp_path / "old.js", tmp_path / "ui.js"
    before.write_text(JS_OLD, encoding="utf-8")
    after.write_text(JS_OLD.replace("return 0;", "return 10;"), encoding="utf-8")
    assert len(enclosing_context("ui.js", before, after, 20)) < 120
