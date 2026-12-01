"""Deterministic pre-model review rules gating Independent Reviewer verdicts.

Severity ladder (worst always wins):
  PASS (0) < ADVISORY (1, non-blocking) < FIX (2, changes_required) < BLOCK (3, block).
An LLM reviewer may add issues or worsen the verdict, never downgrade FIX/BLOCK to PASS/ADVISORY.
"""
from __future__ import annotations

import ast
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

SEVERITY_RANK = {"PASS": 0, "ADVISORY": 1, "FIX": 2, "BLOCK": 3}
_VERDICT_FOR_SEV = {"PASS": "approve", "ADVISORY": "advisory", "FIX": "changes_required", "BLOCK": "block"}
_CODE_EXTS = frozenset({".py", ".js", ".cjs", ".mjs", ".ts", ".tsx", ".dart"})
_JS_EXTS = frozenset({".js", ".cjs", ".mjs"})
_BLOCKED_PREFIXES = ("data/", ".github/", ".git/", ".venv/", "node_modules/")
_SECURITY_KEYWORDS = ("auth", "security", "secret", "token", "approval", "policy", "permission", "crypto", "oauth", "password")
_TEST_REQ_RE = re.compile(
    r"(?:προσθεσ|γραψ|φτιαξ|δημιουργ|add|write|create)\w*\s+(?:νε[οα]\s+|ενα\s+|a\s+|new\s+)?(?:unit\s+)?(?:τεστ|test|tests)\b",
    re.IGNORECASE,
)
_NO_TEST_TOUCH_RE = re.compile(r"(?:μην|χωρις\s+να)\s+αλλαξ\w*\s+τα\s+(?:tests|τεστ)", re.IGNORECASE)


def _norm(path: str) -> str:
    s = str(path or "").replace("\\", "/").strip()
    while s.startswith("./"):
        s = s[2:]
    return s.lstrip("/")


def _is_test_path(rel: str) -> bool:
    low = rel.casefold()
    name = low.rsplit("/", 1)[-1]
    stem = name.rsplit(".", 1)[0] if "." in name else name
    return (
        low.startswith(("tests/", "test/"))
        or "/tests/" in low
        or "/test/" in low
        or name.startswith("test_")
        or stem.endswith("_test")
        or stem.endswith("_spec")
        or ".test." in name
        or ".spec." in name
    )


def _is_blocked_path(rel: str) -> bool:
    low = rel.casefold()
    if any(low.startswith(p) or f"/{p}" in low for p in _BLOCKED_PREFIXES):
        return True
    name = low.rsplit("/", 1)[-1]
    return name == ".env" or name.startswith(".env.")


def _is_security_sensitive(rel: str) -> bool:
    low = rel.casefold()
    return any(kw in low for kw in _SECURITY_KEYWORDS)


def _goal_requests_new_test(goal: str) -> bool:
    from .intent import normal

    txt = normal(str(goal or "").strip())
    if not txt or _NO_TEST_TOUCH_RE.search(txt):
        return False
    return bool(_TEST_REQ_RE.search(txt))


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


def _collect_block_issues(root: Path, files: list[str]) -> list[str]:
    issues: list[str] = []
    blocked = [f for f in files if _is_blocked_path(f)]
    if blocked:
        issues.append(f"Απαγορευμένο/προστατευμένο μονοπάτι: {', '.join(blocked[:6])}")
    for rel in files:
        syn_err = _check_syntax_file(root, rel)
        if syn_err:
            issues.append(syn_err)
    return issues


def _collect_advisories(files: list[str], new_set: set[str], rewritten_set: set[str], goal_wants_test: bool) -> tuple[list[str], bool]:
    issues: list[str] = []
    needs_fix = False
    mod_tests = [f for f in files if f.casefold().startswith("tests/") and f not in new_set]
    if mod_tests:
        issues.append(f"Άλλαξε υπάρχον τεστ: εξήγησε γιατί ({', '.join(mod_tests[:6])}) (advisory, δεν μπλοκάρει).")
    sec_files = [f for f in files if _is_security_sensitive(f)]
    if sec_files:
        issues.append(f"Αλλαγή σε security-sensitive αρχείο ({', '.join(sec_files[:6])}) (advisory, δεν μπλοκάρει).")
    rewritten = [f for f in files if f in rewritten_set]
    if rewritten:
        issues.append(f"Ολικό rewrite υπάρχοντος αρχείου ({', '.join(rewritten[:6])}) (advisory, δεν μπλοκάρει).")
    code_non_test = [f for f in files if Path(f).suffix.casefold() in _CODE_EXTS and not _is_test_path(f)]
    has_any_test = any(_is_test_path(f) for f in files)
    has_new_test = any(_is_test_path(f) and f in new_set for f in files)
    if goal_wants_test and not has_new_test:
        needs_fix = True
        issues.append("Η απαίτηση ζητά νέο τεστ αλλά δεν προστέθηκε νέο αρχείο τεστ.")
    elif code_non_test and not has_any_test:
        issues.append("Άλλαξε συμπεριφορά κώδικα αλλά δεν άλλαξε κανένα τεστ (advisory, δεν μπλοκάρει).")
    return issues, needs_fix


def _symbol_mentioned_in_files(root: Path, files: list[str], symbol: str) -> bool:
    pat = re.compile(r"\b" + re.escape(symbol) + r"\b")
    for rel in files:
        target = root / rel
        if not target.is_file():
            continue
        try:
            if pat.search(target.read_text(encoding="utf-8-sig", errors="replace")):
                return True
        except OSError:
            continue
    return False


def _collect_plan_findings(
    root: Path,
    files: list[str],
    plan_files: list[str] | None,
    plan_symbols: list[str] | None,
    plan_confirmed: bool,
    new_set: set[str] | None = None,
) -> tuple[list[str], bool]:
    # Μόνο το πλάνο που δήλωσε το ίδιο το μοντέλο (plan_task) είναι δέσμευση. Η αυτόματη λίστα είναι υπόδειξη:
    # από τη ρίζα «μάντευε» αρχεία άλλων έργων και μπλόκαρε σωστή δουλειά (μετρήσεις 2026-12-01· όπως Meu/Claude Code).
    if not plan_confirmed:
        return [], False
    p_files = [_norm(f) for f in (plan_files or []) if _norm(f)]
    p_syms = [str(s or "").strip() for s in (plan_symbols or []) if str(s or "").strip()]
    if not p_files and not p_syms:
        return [], False
    issues: list[str] = []
    needs_fix = False
    file_set = set(files)
    plan_set = set(p_files)
    if p_files:
        extra = [f for f in files if f not in plan_set and not _is_test_path(f)]
        if extra:
            needs_fix = True
            issues.append(f"Άλλαξες {', '.join(extra[:6])} που δεν είναι στο πλάνο· ενημέρωσε το πλάνο ή επίστρεψε την αλλαγή.")
        untouched = [f for f in p_files if f not in file_set]
        if untouched:
            issues.append(f"Το πλάνο έλεγε {', '.join(untouched[:6])}, αλλά δεν άλλαξε (advisory, δεν μπλοκάρει).")
    missing_syms = [s for s in p_syms if not _symbol_mentioned_in_files(root, files, s)]
    if missing_syms:
        issues.append(f"Σύμβολο του πλάνου δεν αναφέρεται σε καμία αλλαγή ({', '.join(missing_syms[:6])}) (advisory, δεν μπλοκάρει).")
    return issues, needs_fix


def _collect_scope_advisories(files: list[str], scopes: list[str] | None) -> list[str]:
    from .task_scope import top_subfolder

    active = [str(s).strip() for s in (scopes or ()) if str(s).strip()]
    if not active:
        return []
    allowed = {s.casefold() for s in active}
    foreign = [f for f in files if (sub := top_subfolder(f)) is not None and sub.casefold() not in allowed]
    if not foreign:
        return []
    return [
        f"Άλλαξες αρχείο σε άλλη εφαρμογή ({', '.join(foreign[:6])}, "
        f"εκτός φακέλου {', '.join(active)}) (advisory, δεν μπλοκάρει)."
    ]


def evaluate_review_rules(
    root: Path,
    changed_files: list[str],
    *,
    new_files: list[str] | None = None,
    rewritten_files: list[str] | None = None,
    goal: str = "",
    plan_files: list[str] | None = None,
    plan_symbols: list[str] | None = None,
    plan_confirmed: bool = False,
    task_scopes: list[str] | None = None,
) -> dict[str, Any]:
    """Run deterministic review rules and return BLOCK / FIX / ADVISORY / PASS verdict."""
    files = [_norm(f) for f in (changed_files or []) if _norm(f)]
    new_set = {_norm(f) for f in (new_files or []) if _norm(f)}
    rewritten_set = {_norm(f) for f in (rewritten_files or []) if _norm(f)}

    if not files:
        return {
            "severity": "BLOCK",
            "approved": False,
            "verdict": "block",
            "issues": ["Κενή αλλαγή: δεν τροποποιήθηκε κανένα αρχείο."],
        }

    block_issues = _collect_block_issues(Path(root), files)
    adv_issues, needs_fix = _collect_advisories(files, new_set, rewritten_set, _goal_requests_new_test(goal))
    plan_issues, plan_fix = _collect_plan_findings(Path(root), files, plan_files, plan_symbols, plan_confirmed, new_set)
    scope_issues = _collect_scope_advisories(files, task_scopes)
    issues = block_issues + plan_issues + scope_issues + adv_issues
    severity = "PASS"
    if adv_issues or plan_issues or scope_issues:
        severity = _worst(severity, "ADVISORY")
    if needs_fix or plan_fix:
        severity = _worst(severity, "FIX")
    if block_issues:
        severity = _worst(severity, "BLOCK")

    return {
        "severity": severity,
        "approved": severity in ("PASS", "ADVISORY"),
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
    """The rules decide; the model only annotates.

    A model's CHANGES_REQUIRED used to raise the verdict to FIX and cost repair rounds. Measured
    case: a working game was rejected twice while every deterministic rule passed. Its findings are
    kept as notes, so nothing is silenced, but an opinion never blocks a turn.
    """
    r_sev = str(rules_verdict.get("severity") or ("PASS" if rules_verdict.get("approved") else "FIX"))
    model_issues = [
        f"Σημείωση reviewer (δεν μπλοκάρει): {str(x).strip()}"
        for x in ((model_verdict or {}).get("issues") or [])
        if str(x).strip()
    ]
    merged_issues = list(dict.fromkeys(
        [str(x).strip() for x in (rules_verdict.get("issues") or []) if str(x).strip()] + model_issues
    ))
    return {
        "severity": r_sev,
        "approved": r_sev in ("PASS", "ADVISORY"),
        "verdict": _VERDICT_FOR_SEV[r_sev],
        "issues": merged_issues,
        "model_severity": _model_severity(model_verdict or {}),
    }
