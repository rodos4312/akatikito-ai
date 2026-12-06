"""Tests for Unified Isolated Coding Task Engine (`coding_task`):
1. Non-Git folder staging sandbox (`FolderSandboxSession`) + Impact Graph + SHA-256 apply/tamper rejection.
2. Clean Git repository linked worktree (`WorktreeSession`) + `status` & `discard`.
3. Bounded `Coder <-> Independent Reviewer` automatic repair loop inside isolated sandbox.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

import akatikito.agent as engine
from akatikito import memory
from akatikito.agent import Akatikito
from akatikito.coding_task_engine import build_impact_and_plan, run_coding_task
from akatikito.config import Config
from akatikito.model import ScriptedModel, tool_call


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "DIR", tmp_path / "_mem")
    monkeypatch.setattr(engine.OpenAIModel, "chat", lambda *a, **kw: pytest.fail("Network call forbidden"))
    monkeypatch.setattr(engine.OpenAIModel, "chat_stream", lambda *a, **kw: pytest.fail("Network call forbidden"))


def _init_git_repo(path: Path) -> None:
    subprocess.run(["git", "init", "-b", "main"], cwd=path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@akatikito.local"], cwd=path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Akatikito Test"], cwd=path, check=True, capture_output=True)
    (path / "math_ops.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=path, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=path, check=True, capture_output=True)


def test_non_git_folder_sandbox_impact_graph_and_sha256_apply(tmp_path):
    proj = tmp_path / "plain_project"
    proj.mkdir()
    (proj / "core.py").write_text("def compute():\n    return 1\n", encoding="utf-8")
    (proj / "app.py").write_text("from core import compute\n\ndef main():\n    return compute()\n", encoding="utf-8")

    # Verify Impact Graph detects core.py <- app.py reverse dependant
    plan, impact_txt = build_impact_and_plan(proj, "Update compute in core.py", ["core.py"])
    assert "core.py" in plan["target_files"]
    assert "app.py" in plan["reverse_dependants"].get("core.py", "")
    assert "dependants:" in impact_txt

    scripted = ScriptedModel([
        # Coder pass 0 inside isolated folder sandbox (parallel edit + new file write)
        {
            "tool_calls": [
                tool_call("edit_file", path="core.py", edits=[{"search": "return 1", "replace": "return 42"}]),
                tool_call("write_file", path="extra.py", content="FLAG = True\n"),
            ]
        },
        {"content": "Updated core.py and added extra.py."},
        # Independent Reviewer pass 0
        {"content": "APPROVE\n- Clean implementation and imports preserved."},
    ])
    parent = Akatikito(str(proj), Config(auto_mode=True, verify_command=""), scripted)
    parent.set_mode("code")

    out = json.loads(run_coding_task(parent, action="start", description="Update compute to 42", files=["core.py"]))
    assert out["ok"] is True
    assert out["sandbox_kind"] == "folder_sandbox"
    assert out["stage"] == "awaiting_apply"
    assert out["stop_reason"] == "review_passed"
    assert set(out["changed_files"]) == {"core.py", "extra.py"}
    # Parent directory MUST still be 100% untouched before apply!
    assert "return 1" in (proj / "core.py").read_text(encoding="utf-8")
    assert not (proj / "extra.py").exists()

    # Wrong SHA-256 fingerprint is strictly refused
    bad = run_coding_task(parent, action="apply", task_id=out["task_id"], fingerprint="f" * 64)
    assert bad.startswith("ΣΦΑΛΜΑ:")
    assert "return 1" in (proj / "core.py").read_text(encoding="utf-8")

    # Exact SHA-256 fingerprint applies atomically and cleans up worktree
    applied = json.loads(run_coding_task(parent, action="apply", task_id=out["task_id"], fingerprint=out["fingerprint"]))
    assert applied["ok"] is True
    assert applied["stage"] == "applied"
    assert "return 42" in (proj / "core.py").read_text(encoding="utf-8")
    assert (proj / "extra.py").read_text(encoding="utf-8") == "FLAG = True\n"
    assert not Path(out["worktree_path"]).exists()


def test_git_worktree_coder_reviewer_repair_loop_and_discard(tmp_path):
    repo = tmp_path / "git_proj"
    repo.mkdir()
    _init_git_repo(repo)

    scripted = ScriptedModel([
        # Coder attempt 0: introduces bug
        {"tool_calls": [tool_call("edit_file", path="math_ops.py", edits=[{"search": "return a + b", "replace": "return a - b"}])]},
        {"content": "Initial draft."},
        # Reviewer attempt 0: rejects and requests fix
        {"content": "CHANGES_REQUIRED:\n- add() subtracts instead of adding; restore a + b and add mul()."},
        # Coder attempt 1 (repair): fixes bug + adds mul()
        {
            "tool_calls": [
                tool_call(
                    "edit_file",
                    path="math_ops.py",
                    edits=[{"search": "return a - b", "replace": "return a + b\n\ndef mul(a, b):\n    return a * b"}],
                )
            ]
        },
        {"content": "Fixed add() and added mul()."},
        # Reviewer attempt 1: approves!
        {"content": "APPROVE\n- Both add() and mul() verified."},
    ])
    parent = Akatikito(str(repo), Config(auto_mode=True, verify_command=""), scripted)
    parent.set_mode("code")

    started = json.loads(run_coding_task(parent, action="start", description="Add mul() safely", max_repairs=2))
    assert started["ok"] is True
    assert started["sandbox_kind"] == "git_worktree"
    assert started["stage"] == "awaiting_apply"
    assert len(started["attempts"]) == 2
    assert started["attempts"][0]["review_approved"] is False
    assert started["attempts"][1]["review_approved"] is True
    # Parent Git checkout untouched
    assert "mul(" not in (repo / "math_ops.py").read_text(encoding="utf-8")

    # Status lists the pending task
    st = json.loads(run_coding_task(parent, action="status"))
    assert any(t["task_id"] == started["task_id"] for t in st["tasks"])

    # Discard cleans up linked Git worktree without touching parent repo
    disc = json.loads(run_coding_task(parent, action="discard", task_id=started["task_id"]))
    assert disc["ok"] is True and disc["stage"] == "discarded"
    assert not Path(started["worktree_path"]).exists()
    assert "mul(" not in (repo / "math_ops.py").read_text(encoding="utf-8")
