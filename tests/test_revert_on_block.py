"""A BLOCK verdict restores the files this task touched.

BLOCK is reserved for changes that are objectively wrong (empty change, forbidden path, a file
that no longer parses). When it fires, the pre-task content comes back and files the task created
are removed — with the rejected version kept as a backup, so nothing is lost either way.
"""
from __future__ import annotations

from types import SimpleNamespace

from akatikito.revert import record_pre_task_backup, revert_blocked_writes, revert_on_block
from akatikito.workspace import Workspace


def _agent(tmp_path):
    ws = Workspace(tmp_path)
    return SimpleNamespace(ws=ws, _task_pre_backup={}, _task_new_writes=set())


def test_modified_file_goes_back_to_its_pre_task_content(tmp_path):
    (tmp_path / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    agent = _agent(tmp_path)

    agent.ws.backup(tmp_path / "calc.py")          # the task's first write backed it up
    record_pre_task_backup(agent, "calc.py")
    (tmp_path / "calc.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")

    restored, removed = revert_blocked_writes(agent)
    assert restored == ["calc.py"]
    assert removed == []
    assert "return a + b" in (tmp_path / "calc.py").read_text(encoding="utf-8")


def test_file_created_by_the_task_is_removed_and_kept_as_backup(tmp_path):
    agent = _agent(tmp_path)
    (tmp_path / "new_game.html").write_text("<html></html>", encoding="utf-8")
    agent._task_new_writes = {"new_game.html"}

    restored, removed = revert_blocked_writes(agent)
    assert removed == ["new_game.html"]
    assert not (tmp_path / "new_game.html").exists()
    backups = [p.name for p in (tmp_path / ".agent_backups").iterdir() if p.is_file()]
    assert any("new_game.html" in name for name in backups)


def test_nothing_recorded_means_nothing_touched(tmp_path):
    (tmp_path / "keep.py").write_text("x = 1\n", encoding="utf-8")
    agent = _agent(tmp_path)
    assert revert_blocked_writes(agent) == ([], [])
    assert (tmp_path / "keep.py").read_text(encoding="utf-8") == "x = 1\n"


def test_only_a_block_verdict_triggers_the_revert(tmp_path):
    (tmp_path / "calc.py").write_text("v = 1\n", encoding="utf-8")
    agent = _agent(tmp_path)
    agent.ws.backup(tmp_path / "calc.py")
    record_pre_task_backup(agent, "calc.py")
    (tmp_path / "calc.py").write_text("v = 2\n", encoding="utf-8")

    assert revert_on_block(agent, {"severity": "FIX"}) == ""
    assert (tmp_path / "calc.py").read_text(encoding="utf-8") == "v = 2\n"

    note = revert_on_block(agent, {"severity": "BLOCK"})
    assert "BLOCK" in note and "calc.py" in note
    assert (tmp_path / "calc.py").read_text(encoding="utf-8") == "v = 1\n"


def test_unreadable_backup_is_skipped_not_fatal(tmp_path):
    (tmp_path / "calc.py").write_text("v = 1\n", encoding="utf-8")
    agent = _agent(tmp_path)
    agent._task_pre_backup = {"calc.py": "does-not-exist"}
    assert revert_blocked_writes(agent) == ([], [])
    assert (tmp_path / "calc.py").exists()
