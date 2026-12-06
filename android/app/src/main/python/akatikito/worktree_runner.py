"""Isolated Git Worktree Runner for safe Coding Engine & Subtask execution.

Lets coding workers run inside a linked Git worktree under `.agent/worktrees/`
so the primary working tree stays untouched until changes are verified and
explicitly applied with a matching SHA-256 diff fingerprint (MEU-style safety).
"""
from __future__ import annotations

from dataclasses import dataclass, field
import difflib
import hashlib
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

_GIT_TIMEOUT = 30.0
_SAFE_SLUG_RE = re.compile(r"[^a-z0-9-]+")
_SANDBOX_SKIP_DIRS = frozenset({
    ".git", ".venv", "venv", "node_modules", "__pycache__",
    ".agent", ".agent_backups", ".pytest_cache", ".mypy_cache",
    ".ruff_cache", "build", "dist",
})
_MAX_SANDBOX_FILE_BYTES = 10 * 1024 * 1024  # 10 MiB
_MAX_TEXT_DIFF_BYTES = 512 * 1024  # 512 KiB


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


def _is_internal_agent_rel(rel: str) -> bool:
    norm = str(rel or "").replace("\\", "/").strip("/")
    head = norm.split("/", 1)[0]
    return head in (".agent", ".agent_backups")


@dataclass
class WorktreeSession:
    """Handle to an isolated linked Git worktree."""

    repo_root: Path
    worktree_path: Path
    branch_name: str
    base_commit: str
    kind: str = "git_worktree"

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "git_worktree",
            "repo_root": str(self.repo_root),
            "worktree_path": str(self.worktree_path),
            "branch_name": self.branch_name,
            "base_commit": self.base_commit,
        }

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
                rel = rel.strip('"')
                if rel and not _is_internal_agent_rel(rel):
                    files.append(rel)
        return sorted(set(files))

    def diff_patch(self) -> str:
        """Return unified diff of all tracked + untracked changes against base_commit."""
        _run_git(self.worktree_path, "add", "-N", "--", ".", ":(exclude).agent", ":(exclude).agent_backups")
        rc, out, _ = _run_git(
            self.worktree_path, "diff", self.base_commit, "--", ".", ":(exclude).agent", ":(exclude).agent_backups"
        )
        return out if rc == 0 else ""

    def diff_summary(self) -> dict[str, Any]:
        """Compute changed files list and SHA-256 fingerprint bound to exact diff bytes."""
        files = self.changed_files()
        patch = self.diff_patch()
        fp = hashlib.sha256(patch.encode("utf-8", errors="replace")).hexdigest()
        return {
            "kind": "git_worktree",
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


def _is_clean_git_tree(root: Path) -> bool:
    rc, out, _ = _run_git(root, "status", "--porcelain", timeout=5.0)
    if rc != 0:
        return False
    for line in out.splitlines():
        if len(line) >= 4:
            rel = line[3:].strip().strip('"')
            if rel and not _is_internal_agent_rel(rel):
                return False
    return True


def _scan_sandbox_hashes(root: Path) -> dict[str, str]:
    """Return {posix_rel_path: sha256_hex} for regular files <= 10 MiB under *root*."""
    hashes: dict[str, str] = {}
    if not root.is_dir():
        return hashes
    for cur, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in _SANDBOX_SKIP_DIRS)
        cur_p = Path(cur)
        for fn in sorted(files):
            p = cur_p / fn
            if p.is_symlink():
                continue
            try:
                st = p.stat()
                if st.st_size > _MAX_SANDBOX_FILE_BYTES:
                    continue
                data = p.read_bytes()
            except OSError:
                continue
            rel = p.relative_to(root).as_posix()
            hashes[rel] = hashlib.sha256(data).hexdigest()
    return hashes


def _read_diff_lines(path: Path) -> list[str] | None:
    if not path.is_file() or path.is_symlink():
        return []
    try:
        if path.stat().st_size > _MAX_TEXT_DIFF_BYTES:
            return None
        raw = path.read_bytes()
    except OSError:
        return None
    if b"\x00" in raw[:4096]:
        return None
    return raw.decode("utf-8", errors="replace").splitlines(keepends=True)


def _safe_child_path(base: Path, rel: str) -> Path | None:
    norm = str(rel or "").replace("\\", "/").lstrip("/")
    if not norm or norm.startswith("../") or "/../" in f"/{norm}/":
        return None
    cand = (base / norm).resolve()
    base_res = base.resolve()
    if cand == base_res or not cand.is_relative_to(base_res):
        return None
    return cand


def _atomic_copy_file(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f".{dst.name}.{os.getpid()}.tmp")
    try:
        shutil.copy2(src, tmp)
        os.replace(tmp, dst)
    finally:
        tmp.unlink(missing_ok=True)


@dataclass
class FolderSandboxSession:
    """Isolated staging copy under `.agent/worktrees/` for non-Git or dirty folders."""

    repo_root: Path
    worktree_path: Path
    baseline_hashes: dict[str, str] = field(default_factory=dict)
    skipped_large: set[str] = field(default_factory=set)
    kind: str = "folder_sandbox"

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "folder_sandbox",
            "repo_root": str(self.repo_root),
            "worktree_path": str(self.worktree_path),
            "baseline_hashes": dict(self.baseline_hashes),
            "skipped_large": sorted(self.skipped_large),
        }

    def _classify_changes(self) -> tuple[list[str], list[str], list[str]]:
        current = _scan_sandbox_hashes(self.worktree_path)
        added = sorted(rel for rel in current if rel not in self.baseline_hashes)
        modified = sorted(
            rel for rel, sha in current.items()
            if rel in self.baseline_hashes and self.baseline_hashes[rel] != sha
        )
        deleted = sorted(
            rel for rel in self.baseline_hashes
            if rel not in current and rel not in self.skipped_large
        )
        return added, modified, deleted

    def changed_files(self) -> list[str]:
        added, modified, deleted = self._classify_changes()
        return sorted(set(added) | set(modified) | set(deleted))

    def diff_patch(self) -> str:
        added, modified, deleted = self._classify_changes()
        chunks: list[str] = []
        for rel in sorted(set(added) | set(modified) | set(deleted)):
            old_p = _safe_child_path(self.repo_root, rel)
            new_p = _safe_child_path(self.worktree_path, rel)
            old_lines = [] if (rel in added or old_p is None) else _read_diff_lines(old_p)
            new_lines = [] if (rel in deleted or new_p is None) else _read_diff_lines(new_p)
            if old_lines is None or new_lines is None:
                old_sha = self.baseline_hashes.get(rel, "none")[:12]
                new_sha = hashlib.sha256(new_p.read_bytes()).hexdigest()[:12] if (new_p and new_p.is_file()) else "deleted"
                chunks.append(f"diff --binary a/{rel} b/{rel}\n--- a/{rel} ({old_sha})\n+++ b/{rel} ({new_sha})\n")
                continue
            from_lbl = "/dev/null" if rel in added else f"a/{rel}"
            to_lbl = "/dev/null" if rel in deleted else f"b/{rel}"
            chunks.extend(difflib.unified_diff(old_lines, new_lines, fromfile=from_lbl, tofile=to_lbl))
        return "".join(chunks)

    def diff_summary(self) -> dict[str, Any]:
        files = self.changed_files()
        patch = self.diff_patch()
        fp = hashlib.sha256(patch.encode("utf-8", errors="replace")).hexdigest()
        return {
            "kind": "folder_sandbox",
            "worktree_path": str(self.worktree_path),
            "branch": "",
            "base_commit": "",
            "changed_files": files,
            "diff_bytes": len(patch.encode("utf-8", errors="replace")),
            "fingerprint": fp,
        }

    def apply_to_parent(self, expected_fingerprint: str) -> dict[str, Any]:
        summary = self.diff_summary()
        if not expected_fingerprint or summary["fingerprint"] != expected_fingerprint:
            return {
                "ok": False,
                "error": "Fingerprint mismatch — το sandbox άλλαξε μετά το review. Ξανακάνε έλεγχο πριν το apply.",
                "actual_fingerprint": summary["fingerprint"],
            }
        added, modified, deleted = self._classify_changes()
        if not (added or modified or deleted):
            return {"ok": True, "applied_files": [], "summary": "Δεν υπάρχουν αλλαγές προς εφαρμογή."}
        applied: list[str] = []
        for rel in sorted(set(added) | set(modified)):
            src = _safe_child_path(self.worktree_path, rel)
            dst = _safe_child_path(self.repo_root, rel)
            if src is None or dst is None or src.is_symlink() or (dst.exists() and dst.is_symlink()):
                return {"ok": False, "error": f"Μη ασφαλής διαδρομή κατά το apply: {rel}"}
            _atomic_copy_file(src, dst)
            applied.append(rel)
        for rel in deleted:
            dst = _safe_child_path(self.repo_root, rel)
            if dst is not None and dst.is_file() and not dst.is_symlink():
                dst.unlink(missing_ok=True)
                applied.append(rel)
        return {
            "ok": True,
            "applied_files": sorted(applied),
            "fingerprint": expected_fingerprint,
            "summary": f"Εφαρμόστηκαν {len(applied)} αρχεία από το απομονωμένο sandbox.",
        }

    def cleanup(self) -> bool:
        if self.worktree_path.exists():
            shutil.rmtree(self.worktree_path, ignore_errors=True)
        return not self.worktree_path.exists()


def create_folder_sandbox(repo_root: Path, label: str = "task") -> tuple[FolderSandboxSession | None, str]:
    """Create an isolated file-staging copy under `<root>/.agent/worktrees/` (works without Git)."""
    root = Path(repo_root).resolve()
    if not root.is_dir():
        return None, f"Ο φάκελος έργου δεν υπάρχει: {root}"
    stamp = f"{int(time.time())}-{abs(hash((label, time.monotonic_ns()))) % 10000:04d}"
    slug = _slug(label)
    wt_dir = root / ".agent" / "worktrees" / f"{slug}-{stamp}"
    wt_dir.mkdir(parents=True, exist_ok=True)
    baseline: dict[str, str] = {}
    skipped: set[str] = set()
    try:
        for cur, dirs, files in os.walk(root):
            dirs[:] = sorted(d for d in dirs if d not in _SANDBOX_SKIP_DIRS)
            cur_p = Path(cur)
            for fn in sorted(files):
                src = cur_p / fn
                if src.is_symlink():
                    continue
                rel = src.relative_to(root).as_posix()
                st = src.stat()
                if st.st_size > _MAX_SANDBOX_FILE_BYTES:
                    skipped.add(rel)
                    continue
                data = src.read_bytes()
                baseline[rel] = hashlib.sha256(data).hexdigest()
                dst = wt_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
    except OSError as exc:
        shutil.rmtree(wt_dir, ignore_errors=True)
        return None, f"Αποτυχία δημιουργίας staging sandbox: {exc}"
    return FolderSandboxSession(
        repo_root=root,
        worktree_path=wt_dir,
        baseline_hashes=baseline,
        skipped_large=skipped,
    ), ""


def create_isolated_sandbox(
    repo_root: Path, label: str = "task"
) -> tuple[WorktreeSession | FolderSandboxSession | None, str]:
    """Prefer linked Git worktree on clean Git repos; automatically fall back to FolderSandboxSession."""
    root = Path(repo_root).resolve()
    if is_git_repo(root) and _is_clean_git_tree(root):
        wt, err = create_worktree(root, label)
        if wt is not None:
            return wt, ""
    return create_folder_sandbox(root, label)


def restore_sandbox(data: dict[str, Any]) -> WorktreeSession | FolderSandboxSession | None:
    """Rehydrate a persisted WorktreeSession or FolderSandboxSession from JSON metadata."""
    if not isinstance(data, dict):
        return None
    wt_path = Path(str(data.get("worktree_path") or ""))
    repo_root = Path(str(data.get("repo_root") or ""))
    if not wt_path.is_dir() or not repo_root.is_dir():
        return None
    if data.get("kind") == "git_worktree":
        return WorktreeSession(
            repo_root=repo_root,
            worktree_path=wt_path,
            branch_name=str(data.get("branch_name") or ""),
            base_commit=str(data.get("base_commit") or ""),
        )
    if data.get("kind") == "folder_sandbox":
        return FolderSandboxSession(
            repo_root=repo_root,
            worktree_path=wt_path,
            baseline_hashes=dict(data.get("baseline_hashes") or {}),
            skipped_large=set(data.get("skipped_large") or ()),
        )
    return None
