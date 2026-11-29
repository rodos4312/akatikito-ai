"""Tests for Isolated Git Worktree Runner (akatikito/worktree_runner.py)."""
from __future__ import annotations

import subprocess
from pathlib import Path

from akatikito.worktree_runner import create_worktree, is_git_repo


def _init_repo(path: Path) -> None:
    subprocess.run(["git", "init", "-b", "main"], cwd=path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@akatikito.local"], cwd=path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Akatikito Test"], cwd=path, check=True, capture_output=True)
    (path / "app.py").write_text("def greet():\n    return 'hello'\n", encoding="utf-8")
    subprocess.run(["git", "add", "app.py"], cwd=path, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=path, check=True, capture_output=True)


def test_worktree_isolates_edits_enforces_fingerprint_and_applies_cleanly(tmp_path):
    # Non-git directory is rejected gracefully
    assert is_git_repo(tmp_path) is False
    wt_none, err = create_worktree(tmp_path, "nope")
    assert wt_none is None and "Git" in err

    _init_repo(tmp_path)
    assert is_git_repo(tmp_path) is True

    wt, err = create_worktree(tmp_path, "feature-x")
    assert err == "" and wt is not None
    try:
        # Edit inside isolated worktree -> parent repo remains untouched!
        (wt.worktree_path / "app.py").write_text("def greet():\n    return 'hello world'\n", encoding="utf-8")
        (wt.worktree_path / "helper.py").write_text("VALUE = 42\n", encoding="utf-8")
        assert "hello world" not in (tmp_path / "app.py").read_text(encoding="utf-8")
        assert not (tmp_path / "helper.py").exists()

        summary = wt.diff_summary()
        assert set(summary["changed_files"]) == {"app.py", "helper.py"}
        fp = summary["fingerprint"]
        assert len(fp) == 64

        # Wrong fingerprint is blocked!
        bad = wt.apply_to_parent("0" * 64)
        assert bad["ok"] is False
        assert "Fingerprint" in bad["error"]
        assert not (tmp_path / "helper.py").exists()

        # Matching fingerprint applies cleanly to parent!
        res = wt.apply_to_parent(fp)
        assert res["ok"] is True
        assert "hello world" in (tmp_path / "app.py").read_text(encoding="utf-8")
        assert (tmp_path / "helper.py").read_text(encoding="utf-8") == "VALUE = 42\n"
    finally:
        assert wt.cleanup() is True
        assert not wt.worktree_path.exists()
