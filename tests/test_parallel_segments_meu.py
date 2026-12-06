"""Tests for MEU-grade Parallel Waves (V4A patch + write + asset), Bridge Batch (`calls=[...]`), and PTC Step Refund."""
from __future__ import annotations

from pathlib import Path
import threading

import akatikito.agent as engine
from akatikito.agent import Akatikito
from akatikito.config import Config
from akatikito.model import ScriptedModel, tool_call


def test_v4a_multifile_patch_and_write_run_concurrently_until_overlap(tmp_path: Path, monkeypatch):
    (tmp_path / "a.py").write_text("X = 1\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("Y = 2\n", encoding="utf-8")

    v4a = (
        "*** Begin Patch\n"
        "*** Update File: a.py\n"
        "@@\n"
        "-X = 1\n"
        "+X = 10\n"
        "*** Update File: b.py\n"
        "@@\n"
        "-Y = 2\n"
        "+Y = 20\n"
        "*** End Patch"
    )
    calls = [
        tool_call("patch", mode="patch", patch=v4a),
        tool_call("write_file", path="c.py", content="Z = 30\n"),
        tool_call("generate_image", prompt="shield icon", output_path="assets/shield.svg", style="svg"),
        # Overlaps b.py touched by the V4A patch above -> must wait for wave 1 to finish!
        tool_call("edit_file", path="b.py", edits=[{"search": "Y = 20", "replace": "Y = 200"}]),
    ]
    agent = Akatikito(
        str(tmp_path),
        Config(auto_mode=False, parallel_tool_workers=4, verify_command=" "),
        ScriptedModel([{"tool_calls": calls}, {"content": "all-parallel-done"}]),
    )
    agent.set_mode("code")

    wave1_barrier = threading.Barrier(3)
    wave1_threads: set[int] = set()
    original_dispatch = engine.dispatch

    def synced_dispatch(ws, name, args):
        is_wave1 = (
            (name == "edit_file" and "diff_text" in args)
            or (name == "write_file" and args.get("path") == "c.py")
            or name == "generate_image"
        )
        if is_wave1:
            wave1_threads.add(threading.get_ident())
            wave1_barrier.wait(timeout=4)
        return original_dispatch(ws, name, args)

    monkeypatch.setattr(engine, "dispatch", synced_dispatch)
    assert agent.chat("Ενημέρωσε παράλληλα a, b, c, shield και μετά το b.") == "all-parallel-done"
    assert len(wave1_threads) == 3 and threading.get_ident() not in wave1_threads
    assert "X = 10" in (tmp_path / "a.py").read_text(encoding="utf-8")
    assert "Y = 200" in (tmp_path / "b.py").read_text(encoding="utf-8")
    assert "Z = 30" in (tmp_path / "c.py").read_text(encoding="utf-8")
    assert (tmp_path / "assets" / "shield.svg").is_file()


def test_tool_search_multi_call_bridge_expands_and_runs_in_parallel_in_one_round(tmp_path: Path, monkeypatch):
    batch_call = tool_call(
        "tool_search",
        calls=[
            {"call": "generate_image", "arguments": {"prompt": "hero", "output_path": "img/hero.svg", "style": "svg"}},
            {"call": "generate_image", "arguments": {"prompt": "boss", "output_path": "img/boss.svg", "style": "svg"}},
            {"call": "generate_image", "arguments": {"prompt": "coin", "output_path": "img/coin.svg", "style": "svg"}},
        ],
    )
    agent = Akatikito(
        str(tmp_path),
        Config(auto_mode=False, parallel_tool_workers=4, verify_command=" "),
        ScriptedModel([{"tool_calls": [batch_call]}, {"content": "batch-ok"}]),
    )
    agent.set_mode("code")

    barrier = threading.Barrier(3)
    worker_ids: set[int] = set()
    orig = engine.dispatch

    def synced(ws, name, args):
        if name == "generate_image":
            worker_ids.add(threading.get_ident())
            barrier.wait(timeout=4)
        return orig(ws, name, args)

    monkeypatch.setattr(engine, "dispatch", synced)
    assert agent.chat("Φτιάξε 3 assets σε 1 γύρο.") == "batch-ok"
    assert len(worker_ids) == 3
    for slug in ("hero.svg", "boss.svg", "coin.svg"):
        assert (tmp_path / "img" / slug).is_file()
    tool_msgs = [m for m in agent.messages if m.get("role") == "tool"]
    assert len(tool_msgs) == 3


def test_execute_code_rounds_refund_step_budget(tmp_path: Path):
    # hard_step_ceiling=2 would exhaust before step 4 without execute_code step refunds!
    steps = [
        {"tool_calls": [tool_call("execute_code", code="x = 10\nprint('s1', x)")]},
        {"tool_calls": [tool_call("execute_code", code="x += 32\nprint('s2', x)")]},
        {"tool_calls": [tool_call("write_file", path="out.txt", content="42\n")]},
        {"content": "refund-verified"},
    ]
    cfg = Config(auto_mode=False, verify_command=" ", hard_step_ceiling=2)
    agent = Akatikito(str(tmp_path), cfg, ScriptedModel(steps))
    agent.set_mode("code")
    reply = agent.chat("Τρέξε 2 βήματα execute_code και γράψε το out.txt.")
    assert reply == "refund-verified"
    assert (tmp_path / "out.txt").read_text(encoding="utf-8") == "42\n"
    assert getattr(agent, "_ptc_refunds", 0) == 2
