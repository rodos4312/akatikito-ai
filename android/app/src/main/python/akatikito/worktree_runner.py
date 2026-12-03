"""Isolated Git Worktree Runner for safe Coding Engine & Subtask execution.

Lets coding workers run inside a linked Git worktree under `.agent/worktrees/`
so the primary working tree stays untouched until changes are verified and
explicitly applied with a matching SHA-256 diff fingerprint (MEU-style safety).
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

_GIT_TIMEOUT = 30.0
_SAFE_SLUG_RE = re.compile(r"[^a-z0-9-]+")


def _run_git(cwd: Path, *args: str, timeout: float = _GIT_TIMEOUT) -> tuple[int, str, str]:
    git_bin = shutil.which("git")
    if not git_bin:
        return 127, "", "git binary not found"
    try:
        proc = subprocess.run(
            [git_bin, "-C", str(cwd), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return proc.returncode, proc.stdout, proc.stderr
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, "", str(exc)


def is_git_repo(root: Path) -> bool:
    """Return True if *root* is inside a valid Git working tree with at least one commit."""
    rc, out, _ = _run_git(Path(root), "rev-parse", "--verify", "HEAD", timeout=3.0)
    return rc == 0 and bool(out.strip())


def _slug(label: str) -> str:
    clean = _SAFE_SLUG_RE.sub("-", str(label or "task").strip().lower()).strip("-")
    return (clean or "task")[:28]


@dataclass
class WorktreeSession:
    """Handle to an isolated linked Git worktree."""

    repo_root: Path
    worktree_path: Path
    branch_name: str
    base_commit: str

    def changed_files(self) -> list[str]:
        rc, out, _ = _run_git(self.worktree_path, "status", "--porcelain")
        if rc != 0:
            return []
        files: list[str] = []
        for line in out.splitlines():
            if len(line) >= 4:
                rel = line[3:].strip()
                if " -> " in rel:
                    rel = rel.split(" -> ", 1)[1].strip()
                if rel:
                    files.append(rel)
        return sorted(set(files))

    def diff_patch(self) -> str:
        """Return unified diff of all tracked + untracked changes against base_commit."""
        _run_git(self.worktree_path, "add", "-N", ".")
        rc, out, _ = _run_git(self.worktree_path, "diff", self.base_commit)
        return out if rc == 0 else ""

    def diff_summary(self) -> dict[str, Any]:
        """Compute changed files list and SHA-256 fingerprint bound to exact diff bytes."""
        files = self.changed_files()
        patch = self.diff_patch()
        fp = hashlib.sha256(patch.encode("utf-8", errors="replace")).hexdigest()
        return {
            "worktree_path": str(self.worktree_path),
            "branch": self.branch_name,
            "base_commit": self.base_commit,
            "changed_files": files,
            "diff_bytes": len(patch.encode("utf-8", errors="replace")),
            "fingerprint": fp,
        }

    def apply_to_parent(self, expected_fingerprint: str) -> dict[str, Any]:
        """Apply verified diff into parent repo ONLY if fingerprint matches (prevents drift)."""
        summary = self.diff_summary()
        if not expected_fingerprint or summary["fingerprint"] != expected_fingerprint:
            return {
                "ok": False,
                "error": "Fingerprint mismatch — το worktree άλλαξε μετά το review. Ξανακάνε έλεγχο πριν το apply.",
                "actual_fingerprint": summary["fingerprint"],
            }
        patch = self.diff_patch()
        if not patch.strip():
            return {"ok": True, "applied_files": [], "summary": "Δεν υπάρχουν αλλαγές προς εφαρμογή."}
        git_bin = shutil.which("git")
        if not git_bin:
            return {"ok": False, "error": "Δεν βρέθηκε το git."}
        try:
            proc = subprocess.run(
                [git_bin, "-C", str(self.repo_root), "apply", "--whitespace=nowarn", "-"],
                input=patch,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=_GIT_TIMEOUT,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return {"ok": False, "error": str(exc)}
        if proc.returncode != 0:
            return {"ok": False, "error": (proc.stderr or proc.stdout or "git apply failed")[:400]}
        return {
            "ok": True,
            "applied_files": summary["changed_files"],
            "fingerprint": expected_fingerprint,
            "summary": f"Εφαρμόστηκαν {len(summary['changed_files'])} αρχεία από το απομονωμένο worktree.",
        }

    def cleanup(self) -> bool:
        """Remove the linked worktree directory and delete its temporary branch."""
        _run_git(self.repo_root, "worktree", "remove", "--force", str(self.worktree_path))
        if self.worktree_path.exists():
            shutil.rmtree(self.worktree_path, ignore_errors=True)
        _run_git(self.repo_root, "worktree", "prune")
        _run_git(self.repo_root, "branch", "-D", self.branch_name)
        return not self.worktree_path.exists()


def create_worktree(repo_root: Path, label: str = "task") -> tuple[WorktreeSession | None, str]:
    """Create an isolated linked Git worktree under `<repo>/.agent/worktrees/`."""
    root = Path(repo_root).resolve()
    if not is_git_repo(root):
        return None, "Ο φάκελος δεν είναι Git repository με commit (απαιτείται HEAD για worktree)."
    rc, base_sha, err = _run_git(root, "rev-parse", "HEAD", timeout=5.0)
    if rc != 0 or not base_sha.strip():
        return None, f"Αποτυχία ανάγνωσης HEAD: {err.strip()}"

    stamp = f"{int(time.time())}-{abs(hash((label, time.monotonic_ns()))) % 10000:04d}"
    slug = _slug(label)
    wt_dir = root / ".agent" / "worktrees" / f"{slug}-{stamp}"
    wt_dir.parent.mkdir(parents=True, exist_ok=True)
    branch = f"akatikito-wt/{slug}-{stamp}"

    rc2, _, err2 = _run_git(root, "worktree", "add", "-b", branch, str(wt_dir), base_sha.strip())
    if rc2 != 0:
        return None, f"Αποτυχία δημιουργίας worktree: {err2.strip()}"
    return WorktreeSession(
        repo_root=root,
        worktree_path=wt_dir,
        branch_name=branch,
        base_commit=base_sha.strip(),
    ), ""
