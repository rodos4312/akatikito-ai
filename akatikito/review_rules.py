"""Deterministic pre-model review rules gating Independent Reviewer verdicts.

Rules always run regardless of test pass claims. The worst severity wins:
PASS (0) < FIX (1, changes_required) < BLOCK (2, block).
An LLM reviewer may add issues or worsen the verdict, never downgrade FIX/BLOCK to PASS.
"""
from __future__ import annotations

import ast
import shutil
import subprocess
from pathlib import Path
from typing import Any

SEVERITY_RANK = {"PASS": 0, "FIX": 1, "BLOCK": 2}
_VERDICT_FOR_SEV = {"PASS": "approve", "FIX": "changes_required", "BLOCK": "block"}
_CODE_EXTS = frozenset({".py", ".js", ".cjs", ".mjs", ".ts", ".tsx", ".dart"})
_JS_EXTS = frozenset({".js", ".cjs", ".mjs"})
_ALWAYS_PROTECTED = ("data/", ".github/")


def _norm(path: str) -> str:
    s = str(path or "").replace("\\", "/").strip()
    while s.startswith("./"):
        s = s[2:]
    return s.lstrip("/")


def _is_test_path(rel: str) -> bool:
    low = rel.casefold()
    name = low.rsplit("/", 1)[-1]
    return low.startswith("tests/") or "/tests/" in low or name.startswith("test_") or ".test." in name or ".spec." in name


def _check_syntax_file(root: Path, rel: str) -> str | None:
    target = root / rel
    if not target.is_file():
        return None
    ext = target.suffix.casefold()
    if ext == ".py":
        try:
            ast.parse(target.read_text(encoding="utf-8-sig"), filename=rel)
        except SyntaxError as exc:
            return f"Συντακτικό λάθος Python στο {rel}:{exc.lineno or 1}: {exc.msg}"
        return None
    if ext in _JS_EXTS:
        node = shutil.which("node")
        if not node:
            return None
        proc = subprocess.run(
            [node, "--check", str(target)],
            shell=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "syntax error").strip().splitlines()[0][:180]
            return f"Συντακτικό λάθος JS στο {rel}: {err}"
    return None


def _worst(cur: str, cand: str) -> str:
    return cand if SEVERITY_RANK.get(cand, 0) > SEVERITY_RANK.get(cur, 0) else cur


def _find_protected_hits(files: list[str], declared: set[str]) -> list[str]:
    hits: list[str] = []
    for rel in files:
        low = rel.casefold()
        if any(low.startswith(p) for p in _ALWAYS_PROTECTED) or (low.startswith("tests/") and rel not in declared):
            hits.append(rel)
    return hits


def evaluate_review_rules(
    root: Path,
    changed_files: list[str],
    *,
    declared_files: list[str] | None = None,
) -> dict[str, Any]:
    """Run deterministic review rules on changed files and return structured verdict."""
    files = [_norm(f) for f in (changed_files or []) if _norm(f)]
    declared = {_norm(f) for f in (declared_files or []) if _norm(f)}
    issues: list[str] = []
    severity = "PASS"

    if not files:
        issues.append("Κενή αλλαγή: δεν τροποποιήθηκε κανένα αρχείο.")
        return {"severity": "FIX", "approved": False, "verdict": "changes_required", "issues": issues}

    if declared:
        extra = [f for f in files if f not in declared]
        if extra:
            severity = _worst(severity, "FIX")
            issues.append(f"Αρχεία εκτός δηλωμένου στόχου (scope creep): {', '.join(extra[:6])}")

    protected_hit = _find_protected_hits(files, declared)
    if protected_hit:
        severity = _worst(severity, "FIX")
        issues.append(f"Άγγιγμα προστατευμένων μονοπατιών (tests/data/.github): {', '.join(protected_hit[:6])}")

    code_non_test = [f for f in files if Path(f).suffix.casefold() in _CODE_EXTS and not _is_test_path(f)]
    if code_non_test and not any(_is_test_path(f) for f in files):
        severity = _worst(severity, "FIX")
        issues.append("Άλλαξε συμπεριφορά κώδικα αλλά δεν άλλαξε κανένα τεστ.")

    for rel in files:
        syn_err = _check_syntax_file(Path(root), rel)
        if syn_err:
            severity = _worst(severity, "BLOCK")
            issues.append(syn_err)

    return {
        "severity": severity,
        "approved": severity == "PASS",
        "verdict": _VERDICT_FOR_SEV[severity],
        "issues": issues,
    }


def _model_severity(verdict: dict[str, Any]) -> str:
    if verdict.get("approved") is True:
        return "PASS"
    raw = str(verdict.get("verdict") or "").strip().casefold()
    if raw == "block":
        return "BLOCK"
    return "FIX"


def merge_review_verdicts(rules_verdict: dict[str, Any], model_verdict: dict[str, Any]) -> dict[str, Any]:
    """Merge deterministic rules verdict with model verdict; worst severity always wins."""
    r_sev = str(rules_verdict.get("severity") or ("PASS" if rules_verdict.get("approved") else "FIX"))
    m_sev = _model_severity(model_verdict or {})
    final_sev = _worst(r_sev, m_sev)
    merged_issues = list(dict.fromkeys(
        [str(x).strip() for x in (rules_verdict.get("issues") or []) if str(x).strip()]
        + [str(x).strip() for x in ((model_verdict or {}).get("issues") or []) if str(x).strip()]
    ))
    return {
        "severity": final_sev,
        "approved": final_sev == "PASS",
        "verdict": _VERDICT_FOR_SEV[final_sev],
        "issues": merged_issues,
    }
