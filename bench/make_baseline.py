"""Φτιάχνει (μία φορά) το «παγωμένο» αντίγραφο αναφοράς του benchmark από το παιχνίδι dada/ (TENDA COURIER).

Το αντίγραφο έχει ΕΝΑ σκόπιμο bug για τη δοκιμή Β: το Ctrl/Cmd/Alt + 0/P/Space κάνει παύση (και ακυρώνει το
Ctrl+0 = reset zoom του browser). Αφαιρούνται και τα tests που θα το έπιαναν, ώστε η σουίτα να είναι πράσινη.
Χρήση: python bench/make_baseline.py  (γράφει bench/baseline/, ελέγχει ότι τα tests περνούν)
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

SOURCE = Path(r"D:\AKATIKITO FAKELOS ERGON2\dada")
BASELINE = Path(__file__).resolve().parent / "baseline"
FILES = ("index.html", "style.css", "core.js", "ui.js", "_tenda_test.js", "_tenda_ui_test.js", "TENDA_COURIER_PLAN.md")


def _cut(text: str, start_marker: str, end_marker: str) -> str:
    a, b = text.index(start_marker), text.index(end_marker)
    return text[:a] + text[b:]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    if BASELINE.exists():
        shutil.rmtree(BASELINE)
    BASELINE.mkdir(parents=True)
    for name in FILES:
        shutil.copy2(SOURCE / name, BASELINE / name)
    ui = (BASELINE / "ui.js").read_text(encoding="utf-8")
    ui, n = re.subn(r"\n[ \t]*// Ctrl/Cmd/Alt \+ πλήκτρο[^\n]*\n[ \t]*//[^\n]*\n[ \t]*if \(e\.ctrlKey \|\| e\.metaKey \|\| e\.altKey\) return false;", "", ui)
    assert n == 1, "δεν βρέθηκε ο έλεγχος modifiers στο isPauseKey"
    (BASELINE / "ui.js").write_text(ui, encoding="utf-8")
    tests = (BASELINE / "_tenda_ui_test.js").read_text(encoding="utf-8")
    tests = _cut(tests, "/* ---------- 16h.", "/* ---------- 16i.")
    tests = _cut(tests, "  // 19f. modifiers", "  // 19g.")
    assert "ctrlKey" not in tests and "metaKey" not in tests, "έμειναν tests για modifiers"
    (BASELINE / "_tenda_ui_test.js").write_text(tests, encoding="utf-8")
    for test in ("_tenda_ui_test.js", "_tenda_test.js"):
        run = subprocess.run(["node", test], cwd=BASELINE, capture_output=True, text=True, encoding="utf-8")
        print(test, "→", (run.stdout.strip().splitlines() or ["?"])[-1])
        if run.returncode:
            return 1
    print("baseline έτοιμο:", BASELINE)
    return 0


if __name__ == "__main__":
    sys.exit(main())
