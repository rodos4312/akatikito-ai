"""Akatikito Subsystem Health, Efficiency & Upgrade Audit CLI.

Read-only, offline diagnostic tool that measures live metrics across Akatikito's
core subsystems (prompt footprint, tool deferral savings, workspace snapshot,
skills security, Doctor v2.6, Code Engine reviewer, file-size pressure near the
800-line ceiling, and subsystem test coverage) and surfaces upgrade actions.

Usage:
    python scripts/subsystem_audit.py
    python scripts/subsystem_audit.py --json
"""
from __future__ import annotations

import argparse
from contextlib import suppress
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_SIZE_CEILING = 800
_SIZE_PRESSURE_WARN = 760
_KEY_SUBSYSTEM_TESTS = (
    ("tool_search", "test_tool_search.py"),
    ("clarify", "test_clarify.py"),
    ("side_question", "test_side_question.py"),
    ("live_preview", "test_live_preview.py"),
    ("workspace_snapshot", "test_workspace_snapshot.py"),
    ("prompt_diet", "test_prompt_diet.py"),
    ("doctor", "test_doctor.py"),
    ("apk_builder", "test_apk_builder.py"),
    ("code_engine", "test_code_engine_orchestrator.py"),
    ("session_runner", "test_session_runner.py"),
)


def _audit_prompt_footprint(root: Path) -> dict[str, Any]:
    from akatikito.agent_prompts import SYSTEM_PROMPT
    from akatikito.features import Skills
    from akatikito.modes import MODES

    sys_chars = len(SYSTEM_PROMPT)
    code_chars = len(MODES["code"]["prompt"])
    skills_full = len(Skills(root).prompt(task="build html5 app", coding_mode=False))
    skills_slim = len(Skills(root).prompt(task="build html5 app", coding_mode=True))
    ok = sys_chars <= 3000 and skills_slim <= skills_full
    return {
        "id": "prompt_footprint",
        "title": "Prompt Footprint & Diet",
        "status": "ok" if ok else "warn",
        "metrics": {
            "system_prompt_chars": sys_chars,
            "code_mode_chars": code_chars,
            "skills_full_chars": skills_full,
            "skills_coding_chars": skills_slim,
            "skills_saved_pct": round((1 - skills_slim / max(1, skills_full)) * 100, 1),
        },
        "recommendation": "" if ok else f"SYSTEM_PROMPT έφτασε {sys_chars} chars (στόχος <= 3000).",
    }


def _audit_tool_deferral() -> dict[str, Any]:
    from akatikito.modes import allowed_tools
    from akatikito.tool_search import CORE_CODE_TOOLS
    from akatikito.tools import TOOL_SPECS

    code_allowed = set(allowed_tools("code"))
    full_specs = [s for s in TOOL_SPECS if (s.get("function") or {}).get("name") in code_allowed]
    slim_specs = [s for s in full_specs if (s.get("function") or {}).get("name") in CORE_CODE_TOOLS]
    full_chars = len(json.dumps(full_specs, ensure_ascii=False))
    slim_chars = len(json.dumps(slim_specs, ensure_ascii=False))
    saved_pct = round((1 - slim_chars / max(1, full_chars)) * 100, 1)
    ok = "tool_search" in CORE_CODE_TOOLS and saved_pct >= 50.0
    return {
        "id": "tool_deferral",
        "title": "Slim Core & tool_search Deferral",
        "status": "ok" if ok else "warn",
        "metrics": {
            "code_total_tools": len(full_specs),
            "code_core_tools": len(slim_specs),
            "full_schema_est_tokens": full_chars // 4,
            "core_schema_est_tokens": slim_chars // 4,
            "token_reduction_pct": saved_pct,
        },
        "recommendation": "" if ok else "Το Slim Core tool deferral έπεσε κάτω από 50% εξοικονόμηση.",
    }


def _audit_workspace_snapshot(root: Path) -> dict[str, Any]:
    from akatikito.workspace_snapshot import build_workspace_snapshot, detect_project_facts

    facts = detect_project_facts(root)
    snap = build_workspace_snapshot(root)
    ok = bool(snap and facts["verify_commands"])
    return {
        "id": "workspace_snapshot",
        "title": "Frozen Workspace Snapshot & Auto-Verify",
        "status": "ok" if ok else "warn",
        "metrics": {
            "snapshot_chars": len(snap),
            "manifests": facts["manifests"],
            "verify_commands": facts["verify_commands"],
        },
        "recommendation": "" if ok else "Δεν ανιχνεύτηκαν αυτόματα verify commands για το repo.",
    }


def _audit_skills(root: Path) -> dict[str, Any]:
    from akatikito.skills_guard import scan_skill_text

    skills_dir = root / "skills"
    flagged: list[str] = []
    count = 0
    if skills_dir.is_dir():
        for md in sorted(skills_dir.glob("*.md")):
            count += 1
            res = scan_skill_text(md.stem, md.read_text(encoding="utf-8-sig"))
            if res.verdict != "safe":
                flagged.append(f"{md.stem}:{res.verdict}")
    return {
        "id": "skills_security",
        "title": "Built-in Skills & Security Guard",
        "status": "ok" if not flagged else "error",
        "metrics": {"builtin_skills": count, "flagged": flagged},
        "recommendation": "" if not flagged else f"Έλεγξε τα flagged skills: {', '.join(flagged)}.",
    }


def _audit_code_engine() -> dict[str, Any]:
    from akatikito.code_engine_orchestrator import (
        architect_prompt_block,
        build_review_subtask_spec,
        parse_review_verdict,
    )
    from akatikito.config import Config

    prompt = architect_prompt_block(Config(code_engine_mode="advanced"), "code", child_depth=0)
    spec = build_review_subtask_spec("audit", ["a.py"], "ok")
    verdict = parse_review_verdict("APPROVE")
    ok = "Independent Review" in prompt and spec.get("mode") == "ask" and verdict.get("approved") is True
    return {
        "id": "code_engine",
        "title": "Code Engine & Independent Reviewer",
        "status": "ok" if ok else "error",
        "metrics": {"architect_prompt_chars": len(prompt), "reviewer_ready": ok},
        "recommendation": "" if ok else "Το Independent Reviewer contract στο Code Engine δεν είναι ενεργό.",
    }


def _audit_size_pressure(root: Path) -> dict[str, Any]:
    hotspots: list[dict[str, Any]] = []
    targets = list((root / "akatikito").glob("*.py")) + list((root / "akatikito" / "ui").glob("*.js"))
    ui_html = root / "akatikito" / "ui.html"
    if ui_html.is_file():
        targets.append(ui_html)
    for path in sorted(targets):
        if path.name == "i18n.py":
            continue
        try:
            lines = len(path.read_text(encoding="utf-8-sig", errors="replace").splitlines())
        except OSError:
            continue
        if lines >= _SIZE_PRESSURE_WARN:
            hotspots.append({"file": path.relative_to(root).as_posix(), "lines": lines, "headroom": _SIZE_CEILING - lines})
    hotspots.sort(key=lambda r: -r["lines"])
    status = "warn" if any(h["headroom"] <= 10 for h in hotspots) else "ok"
    rec = (
        "Αρχεία πολύ κοντά στο όριο 800 γραμμών (προτείνεται split πριν από νέες αλλαγές): "
        + ", ".join(f"{h['file']} ({h['lines']})" for h in hotspots[:5])
        if hotspots
        else ""
    )
    return {
        "id": "size_pressure",
        "title": "File-Size Pressure (>= 760/800 lines)",
        "status": status,
        "metrics": {"hotspot_count": len(hotspots), "hotspots": hotspots[:10]},
        "recommendation": rec,
    }


def _audit_test_coverage_map(root: Path) -> dict[str, Any]:
    tests_dir = root / "tests"
    py_tests = len(list(tests_dir.glob("test_*.py"))) if tests_dir.is_dir() else 0
    ui_tests = len(list(tests_dir.glob("test_*_ui.cjs"))) if tests_dir.is_dir() else 0
    missing = [name for name, fname in _KEY_SUBSYSTEM_TESTS if not (tests_dir / fname).is_file()]
    return {
        "id": "test_inventory",
        "title": "Subsystem Test Inventory",
        "status": "ok" if not missing else "warn",
        "metrics": {
            "pytest_files": py_tests,
            "node_ui_suites": ui_tests,
            "key_subsystems_covered": len(_KEY_SUBSYSTEM_TESTS) - len(missing),
            "key_subsystems_total": len(_KEY_SUBSYSTEM_TESTS),
            "missing_key_tests": missing,
        },
        "recommendation": "" if not missing else f"Πρόσθεσε unit tests για: {', '.join(missing)}.",
    }


def run_audit(root: Path | None = None) -> dict[str, Any]:
    """Run all read-only subsystem audits and compute overall score (0-100)."""
    repo = (root or ROOT).resolve()
    checks = [
        _audit_prompt_footprint(repo),
        _audit_tool_deferral(),
        _audit_workspace_snapshot(repo),
        _audit_skills(repo),
        _audit_code_engine(),
        _audit_size_pressure(repo),
        _audit_test_coverage_map(repo),
    ]
    weights = {"ok": 1.0, "warn": 0.7, "error": 0.0}
    score = round(sum(weights.get(c["status"], 0.5) for c in checks) / max(1, len(checks)) * 100)
    recs = [c["recommendation"] for c in checks if c.get("recommendation")]
    return {
        "repo": str(repo),
        "score": score,
        "counts": {
            "ok": sum(1 for c in checks if c["status"] == "ok"),
            "warn": sum(1 for c in checks if c["status"] == "warn"),
            "error": sum(1 for c in checks if c["status"] == "error"),
        },
        "checks": checks,
        "recommendations": recs,
    }


def _main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        with suppress(OSError):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Akatikito Subsystem Health & Upgrade Audit")
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON")
    args = parser.parse_args(argv)
    report = run_audit()
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["counts"]["error"] == 0 else 1
    icons = {"ok": "✅", "warn": "⚠️", "error": "❌"}
    print(f"\n🔍 Akatikito Subsystem Audit — Score: {report['score']}/100 "
          f"({report['counts']['ok']} OK, {report['counts']['warn']} Warn, {report['counts']['error']} Error)\n")
    for chk in report["checks"]:
        print(f"  {icons.get(chk['status'], '•')} {chk['title']} [{chk['id']}]")
        for k, v in chk["metrics"].items():
            if k == "hotspots":
                summary = ", ".join(f"{h['file']}({h['lines']})" for h in v[:5])
                print(f"      {k}: {summary or 'none'}")
            else:
                print(f"      {k}: {v}")
        if chk["recommendation"]:
            print(f"      → {chk['recommendation']}")
    return 0 if report["counts"]["error"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(_main())
