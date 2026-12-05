"""Tests for PLAN-POINT2-EDGES #12: external project checkpoints (_checkpoint_outside) and graceful checkpoint failure."""
from __future__ import annotations

from pathlib import Path

from akatikito.agent import Akatikito
from akatikito.checkpoints import Checkpoints, external_checkpoint_target
from akatikito.config import Config
from akatikito.model import ScriptedModel, tool_call


def test_external_edit_creates_shadow_checkpoint_and_supports_undo(tmp_path: Path):
    proj = tmp_path / "main_proj"
    proj.mkdir()
    ext_repo = tmp_path / "external_app"
    (ext_repo / ".git").mkdir(parents=True)
    ext_file = ext_repo / "notes.txt"
    ext_file.write_text("before-edit\n", encoding="utf-8")

    target_root = external_checkpoint_target(proj, ext_file)
    assert target_root == ext_repo.resolve()

    model = ScriptedModel([
        {"tool_calls": [tool_call("read_file", path=str(ext_file))]},
        {"tool_calls": [tool_call("edit_file", path=str(ext_file), edits=[{"search": "before-edit", "replace": "after-edit"}])]},
        {"tool_calls": [tool_call("complete_task", outcome="completed", summary="edited external file", evidence="notes.txt")]},
    ])
    cfg = Config(checkpoints=True, verify_command=" ", stream_responses=False)
    agent = Akatikito(str(proj), cfg, model)
    agent.ws.allow_external_paths = True
    agent.chat("edit external notes")

    assert ext_file.read_text(encoding="utf-8") == "after-edit\n"
    store_root = proj / ".agent" / "external_checkpoints"
    subfolders = [p for p in store_root.iterdir() if p.is_dir()]
    assert len(subfolders) == 1
    ext_cp = Checkpoints(ext_repo, folder=subfolders[0])
    recs = ext_cp._list_records_oldest_first()
    assert len(recs) == 1
    cid = recs[0][1]
    assert len(ext_cp.diff(cid)) == 1
    undone = ext_cp.undo(cid)
    assert undone == ["notes.txt"]
    assert ext_file.read_text(encoding="utf-8") == "before-edit\n"


def test_checkpoint_begin_failure_warns_without_aborting_turn(tmp_path: Path, monkeypatch):
    proj = tmp_path / "big_proj"
    proj.mkdir()
    (proj / "big.bin").write_bytes(b"123456")

    import akatikito.checkpoints as cp_mod
    monkeypatch.setattr(cp_mod, "MAX_FILE", 4)

    model = ScriptedModel([{"content": "done despite huge file"}])
    cfg = Config(checkpoints=True, verify_command=" ", stream_responses=False)
    agent = Akatikito(str(proj), cfg, model)
    reply = agent.chat("just answer")
    assert "done despite huge file" in reply
    assert any(ev.kind == "checkpoint_error" for ev in agent.events.log)


def test_external_checkpoint_target_resolves_relative_paths_against_ws_root(tmp_path: Path, monkeypatch):
    proj = tmp_path / "user_proj"
    (proj / "sub").mkdir(parents=True)
    app_cwd = tmp_path / "agent_cwd"
    (app_cwd / ".git").mkdir(parents=True)
    monkeypatch.chdir(app_cwd)

    assert external_checkpoint_target(proj, "sub/file.js") is None
