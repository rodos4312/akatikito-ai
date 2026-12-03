"""Ολόκληρες οι συναρτήσεις γύρω από κάθε αλλαγή, για τον ελεγκτή του /review.

Όπως στο Roo Code / Claude Code: η υποεργασία παίρνει στο μήνυμά της όλο το πλαίσιο που χρειάζεται. Με μόνο
±2 γραμμές diff, ο ελεγκτής άνοιγε μόνος του 6–8 σημεία και κάθε άνοιγμα ξανάστελνε όλο το πλαίσιο
(~200k tokens για αλλαγή 30 γραμμών, δοκιμή 2026-12-01). Εδώ μπαίνει μία φορά η πλήρης συνάρτηση.
"""
from __future__ import annotations

import ast
import difflib
import re
from pathlib import Path

MAX_FUNCTION_LINES = 120  # μεγαλύτερη συνάρτηση → παράθυρο γύρω από την αλλαγή
WINDOW = 25
_JS_HEADER = re.compile(
    r"^\s*(?:export\s+)?(?:async\s+)?function\b"
    r"|[\w$.\]]+\s*[:=]\s*(?:async\s+)?(?:function\b|\([^)]*\)\s*=>|[\w$]+\s*=>)"
    r"|^\s*(?:async\s+)?(?!(?:if|for|while|switch|catch|return|else)\b)[\w$]+\s*\([^)]*\)\s*\{"
)
_JS_SUFFIXES = (".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx")


def changed_lines(old: list[str], new: list[str]) -> list[int]:
    """Αριθμοί γραμμών (1-based) της νέας έκδοσης που προστέθηκαν/άλλαξαν· για διαγραφές, η γραμμή μετά."""
    out: list[int] = []
    for tag, _i1, _i2, j1, j2 in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        out.extend(range(j1 + 1, j2 + 1) if j2 > j1 else [min(j1 + 1, max(1, len(new)))])
    return out


def _py_ranges(text: str) -> list[tuple[int, int]]:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    return [(n.lineno, n.end_lineno or n.lineno) for n in ast.walk(tree)
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]


def _js_end(lines: list[str], start: int) -> int:
    depth, opened = 0, False
    for idx in range(start - 1, min(len(lines), start - 1 + 400)):
        code = re.sub(r"(['\"`])(?:\\.|(?!\1).)*\1|//.*$", "", lines[idx])
        depth += code.count("{") - code.count("}")
        opened = opened or "{" in code
        if opened and depth <= 0:
            return idx + 1
    return start


def _js_ranges(lines: list[str]) -> list[tuple[int, int]]:
    return [(i + 1, _js_end(lines, i + 1)) for i, line in enumerate(lines) if _JS_HEADER.search(line)]


def _enclosing(line: int, ranges: list[tuple[int, int]], total: int) -> tuple[int, int]:
    inside = [(a, b) for a, b in ranges if a <= line <= b and b > a]
    if inside:
        a, b = min(inside, key=lambda r: r[1] - r[0])
        if b - a < MAX_FUNCTION_LINES:
            return a, b
    return max(1, line - WINDOW), min(total, line + WINDOW)


def _merge(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    merged: list[tuple[int, int]] = []
    for a, b in sorted(spans):
        if merged and a <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


def enclosing_context(rel: str, before: Path | None, after: Path, budget: int) -> str:
    """Οι πλήρεις συναρτήσεις (με αριθμούς γραμμών της νέας έκδοσης) που περιέχουν τις αλλαγές του αρχείου."""
    try:
        text = after.read_text(encoding="utf-8", errors="replace")
        old = before.read_text(encoding="utf-8", errors="replace").splitlines() if before is not None else []
    except OSError:
        return ""
    new = text.splitlines()
    touched = changed_lines(old, new)
    if not touched or not new:
        return ""
    ranges = _py_ranges(text) if after.suffix == ".py" else _js_ranges(new) if after.suffix in _JS_SUFFIXES else []
    spans = _merge([_enclosing(n, ranges, len(new)) for n in touched])
    body = "\n…\n".join("\n".join(f"{n}: {new[n - 1]}" for n in range(a, b + 1)) for a, b in spans)
    if len(body) > budget:
        body = body[:budget] + "\n… [κόπηκε]"
    return f"=== {rel} — πλήρεις συναρτήσεις γύρω από τις αλλαγές ===\n{body}"
