"""MEU vs Akatikito Differential Upgrade Radar (strictly read-only).

Inspects a local read-only MEU reference repository alongside Akatikito to surface:
  1. Capability parity matrix across 12 app-building subsystems (MATCH / AKATIKITO_AHEAD / MEU_OPPORTUNITY),
  2. MEU software-development skills & eval suites inventory vs Akatikito skills/tests,
  3. Recent MEU commits so newly added MEU ideas are spotted immediately.

Usage:
    python scripts/meu_benchmark_radar.py
    python scripts/meu_benchmark_radar.py --meu /path/to/MEU-Chat-Simplicity --json
"""
from __future__ import annotations

import argparse
from contextlib import suppress
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

# (id, label, akatikito_rel_paths, meu_rel_paths)
_CAPABILITY_MATRIX: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("tool_search", "Slim Core + on-demand tool_search", ("akatikito/tool_search.py",), ("tools/tool_search.py",)),
    ("clarify", "Interactive Clarify Card (A/B/C/D + Other)", ("akatikito/clarify.py", "akatikito/ui/clarify_card.js"), ("tools/clarify_tool.py",)),
    ("btw_side_question", "/btw Detached Side Questions", ("akatikito/side_question.py",), ("agent/btw.py", "meu_cli/btw.py")),
    ("workspace_snapshot", "Frozen Workspace Snapshot + Auto-Verify", ("akatikito/workspace_snapshot.py",), ("agent/coding_context.py",)),
    ("live_preview", "Jailed /preview/ + Desktop/Mobile Live Preview", ("akatikito/preview_server.py", "akatikito/ui/live_preview.js"), ("web",)),
    ("web_cache", "Single-flight Web Search/Fetch TTL Cache", ("akatikito/web_cache.py",), ("tools/web_result_cache.py",)),
    ("coding_skills", "Built-in Engineering Skills (TDD/UI/Dogfood)", ("skills/tdd-verify.md", "skills/ui-design-craft.md", "skills/dogfood-qa.md"), ("skills/software-development/dogfood/SKILL.md",)),
    ("independent_reviewer", "Independent Code Reviewer Pass", ("akatikito/code_engine_orchestrator.py",), ("meu_coding/reviewer.py",)),
    ("background_review", "Non-blocking Post-Turn Skill/Memory Fork", ("akatikito/background_review.py",), ("agent/background_review.py",)),
    ("worktree_isolation", "Git Worktree Isolation for Coding Tasks", ("akatikito/worktree_runner.py",), ("tools/subagent_worktree.py",)),
    ("native_apk_builder", "5s Zero-Gradle Signed Android APK Builder", ("akatikito/apk_builder.py",), ("tools/apk_builder.py",)),
    ("doctor_1click", "26-Check Doctor + Safe 1-Click Repairs", ("akatikito/doctor.py", "akatikito/doctor_checks_v26.py"), ("hermes_cli/doctor.py",)),
)


def resolve_meu_root(explicit: str | None = None, aka_root: Path | None = None) -> Path | None:
    """Locate a read-only MEU repo from CLI arg, MEU_REPO_PATH env var, or sibling folder."""
    base = (aka_root or ROOT).resolve()
    candidates = [explicit or "", os.environ.get("MEU_REPO_PATH", ""), str(base.parent / "MEU-Chat-Simplicity")]
    for raw in candidates:
        cleaned = str(raw or "").strip()
        if not cleaned:
            continue
        cand = Path(cleaned).expanduser()
        if cand.is_dir() and (cand / "agent").is_dir():
            return cand.resolve()
    return None


def _any_exists(root: Path, rels: tuple[str, ...]) -> bool:
    return any((root / rel).exists() for rel in rels)


def _recent_git_commits(repo: Path, limit: int = 12) -> list[str]:
    git_bin = shutil.which("git")
    if not git_bin or not (repo / ".git").exists():
        return []
    try:
        proc = subprocess.run(
            [git_bin, "-C", str(repo), "log", f"-n{int(limit)}", "--oneline"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=2.5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode == 0:
            return [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    except (OSError, subprocess.SubprocessError):
        return []
    return []


def _list_subdirs(folder: Path, cap: int = 40) -> list[str]:
    if not folder.is_dir():
        return []
    return sorted(p.name for p in folder.iterdir() if p.is_dir() and not p.name.startswith("."))[:cap]


def run_radar(meu_root: Path | None, aka_root: Path | None = None) -> dict[str, Any]:
    """Compare Akatikito vs MEU read-only and return structured parity & upgrade opportunities."""
    aka = (aka_root or ROOT).resolve()
    if meu_root is None or not meu_root.is_dir():
        return {
            "ok": False,
            "error": "Δεν βρέθηκε τοπικό repo MEU (πέρασε --meu <path> ή όρισε MEU_REPO_PATH).",
            "aka_root": str(aka),
            "meu_root": "",
            "matrix": [],
            "opportunities": [],
        }

    matrix: list[dict[str, Any]] = []
    opportunities: list[str] = []
    for cap_id, label, aka_paths, meu_paths in _CAPABILITY_MATRIX:
        has_aka = _any_exists(aka, aka_paths)
        has_meu = _any_exists(meu_root, meu_paths)
        if has_aka and has_meu:
            status = "MATCH"
        elif has_aka and not has_meu:
            status = "AKATIKITO_AHEAD"
        elif has_meu and not has_aka:
            status = "MEU_OPPORTUNITY"
            opportunities.append(f"{label} ({cap_id}) — δες {', '.join(meu_paths)} στο MEU")
        else:
            status = "NEITHER"
        matrix.append({"id": cap_id, "label": label, "akatikito": has_aka, "meu": has_meu, "status": status})

    meu_dev_skills = _list_subdirs(meu_root / "skills" / "software-development")
    meu_evals = _list_subdirs(meu_root / "evals")
    aka_skills = sorted(p.stem for p in (aka / "skills").glob("*.md")) if (aka / "skills").is_dir() else []
    recent_commits = _recent_git_commits(meu_root, limit=10)
    return {
        "ok": True,
        "aka_root": str(aka),
        "meu_root": str(meu_root),
        "matrix": matrix,
        "opportunities": opportunities,
        "meu_dev_skills": meu_dev_skills,
        "meu_evals_count": len(meu_evals),
        "meu_evals_sample": meu_evals[:15],
        "aka_skills": aka_skills,
        "meu_recent_commits": recent_commits,
    }


def _print_report(rep: dict[str, Any]) -> None:
    icons = {"MATCH": "✅", "AKATIKITO_AHEAD": "🏆", "MEU_OPPORTUNITY": "🎯", "NEITHER": "—"}
    print(f"\n📡 MEU vs Akatikito Benchmark Radar\n   Akatikito: {rep['aka_root']}\n   MEU:       {rep['meu_root']}\n")
    for row in rep["matrix"]:
        print(f"  {icons.get(row['status'], '•')} [{row['status']:<15}] {row['label']}")
    print(f"\n📚 Skills: Akatikito={len(rep['aka_skills'])} builtin · MEU dev-skills={len(rep['meu_dev_skills'])} ({', '.join(rep['meu_dev_skills'])})")
    print(f"🧪 MEU Evals suites: {rep['meu_evals_count']}")
    if rep["opportunities"]:
        print("\n🎯 Επόμενες Ευκαιρίες Αναβάθμισης από MEU:")
        for opp in rep["opportunities"]:
            print(f"  - {opp}")
    if rep["meu_recent_commits"]:
        print("\n🕒 Πρόσφατα Commits στο MEU (για νέες ιδέες):")
        for c in rep["meu_recent_commits"][:8]:
            print(f"  - {c}")


def _main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        with suppress(OSError):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="MEU vs Akatikito Differential Upgrade Radar (read-only)")
    parser.add_argument("--meu", default="", help="Path to local read-only MEU repository")
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON")
    args = parser.parse_args(argv)
    meu_root = resolve_meu_root(args.meu)
    rep = run_radar(meu_root)
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 0 if rep["ok"] else 1
    if not rep["ok"]:
        print(f"⚠️ {rep['error']}")
        return 1
    _print_report(rep)
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
