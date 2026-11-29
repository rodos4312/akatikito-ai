"""Tests for agent anti-loop ergonomics: read_file dedup, edit_file metrics, steps_left budget & run_command expect."""
from __future__ import annotations

import sys
from types import SimpleNamespace

from akatikito.agent_loop import _process_tool_result
from akatikito.tools import edit_file, run_command
from akatikito.workspace import Workspace


def test_read_file_repeat_dedup_via_turn_guardrails(tmp_path):
    from akatikito.tool_guardrails import ToolLoopGuardrails

    g = ToolLoopGuardrails()
    body = "\n".join(f"{i:>5} | def sample_function_{i}(): return {i}" for i in range(1, 80))
    first = g.observe("read_file", {"path": "demo.py", "start": 1, "end": 79}, body)
    assert "sample_function_1" in first.content
    second = g.observe("read_file", {"path": "demo.py", "start": 1, "end": 79}, body)
    assert second.deduplicated is True
    assert "παραλείφθηκαν" in second.content


def test_edit_file_changed_lines_and_noop_warning(tmp_path):
    ws = Workspace(tmp_path)
    p = tmp_path / "hello.py"
    p.write_text("x = 1\ny = 2\n", encoding="utf-8")

    noop = edit_file(ws, path="hello.py", edits=[{"search": "x = 1", "replace": "x = 1"}])
    assert "NO-OP" in noop and "changed_lines=0" in noop

    ok = edit_file(ws, path="hello.py", edits=[{"search": "x = 1", "replace": "x = 42"}])
    assert "changed_lines=2" in ok


def test_run_command_expect_pass_and_fail(tmp_path):
    ws = Workspace(tmp_path)
    cmd = f'"{sys.executable}" -c "print(\'BUILD OK\')"'

    res_pass = run_command(ws, cmd, expect="BUILD OK")
    assert res_pass.startswith("EXPECT=PASS")

    res_fail = run_command(ws, cmd, expect="MISSING_TOKEN")
    assert res_fail.startswith("EXPECT=FAIL")


def test_steps_left_budget_hint_on_last_10_steps(tmp_path):
    ws = Workspace(tmp_path)
    agent = SimpleNamespace(
        ws=ws,
        config=SimpleNamespace(hard_step_ceiling=50),
        events=SimpleNamespace(emit=lambda *a, **k: None),
        messages=[],
        activity=SimpleNamespace(record=lambda *a, **k: False),
        context=SimpleNamespace(note_progress=lambda: None),
        _task_writes=set(),
        _task_reads=set(),
        _task_checks=0,
        _mutation_generation=0,
        _turn_guardrails=None,
    )
    call = {"id": "c1", "name": "list_files", "arguments": "{}"}

    _process_tool_result(agent, call, "a.py", False, step=10, dirty=False, feedback=[])
    assert "[budget:" not in agent.messages[-1]["content"]

    _process_tool_result(agent, call, "a.py", False, step=43, dirty=False, feedback=[])
    assert "[budget: απομένουν 7/50 βήματα" in agent.messages[-1]["content"]
