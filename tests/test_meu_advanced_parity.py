"""Tests for Advanced Coding defaults, Meu coding_context language snapshot, delegate_task, and coordinator memory."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from akatikito.code_engine_orchestrator import architect_prompt_block, resolve_worker_route
from akatikito.config import Config
from akatikito.coordinator_tool import _build_subtask_spec, _project_memory_context
from akatikito.settings import Settings
from akatikito.tool_search import resolve_tool_alias, tool_search
from akatikito.workspace import Workspace
from akatikito.workspace_snapshot import build_workspace_snapshot


def test_advanced_coding_is_default_without_blocking_inline_reviewer():
    s = Settings()
    c = Config()
    assert s.code_engine_mode == "advanced" and s.code_engine_workers == 3
    assert c.code_engine_mode == "advanced" and c.code_engine_workers == 3
    assert c.auto_model_review is False

    block = architect_prompt_block(c, "code", child_depth=0)
    assert "Advanced Mode" in block
    assert "Verify & Complete" in block
    assert "read_symbol" in block and "replace_symbol" in block
    assert "Διόρθωσε τα ευρήματα και κάλεσε ξανά complete_task" not in block


def test_meu_workload_routing_and_snapshot_languages(tmp_path: Path):
    parent = SimpleNamespace(
        config=Config(
            model="base-m",
            fast_model="deepseek-chat",
            smart_model="deepseek-reasoner",
            code_engine_mode="advanced",
        ),
        _default_model_name="base-m",
        _default_base_url="https://api.example/v1",
        _default_api_key="sk-test",
    )
    assert resolve_worker_route(parent, "code", workload="routine")[0] == "deepseek-chat"
    assert resolve_worker_route(parent, "code", workload="vision")[0] == "deepseek-chat"
    assert resolve_worker_route(parent, "code", workload="web")[0] == "deepseek-chat"
    assert resolve_worker_route(parent, "code", workload="complex")[0] == "deepseek-reasoner"
    assert resolve_worker_route(parent, "ask", workload="review")[0] == "deepseek-reasoner"

    # Manifest-less MQL5 / Python folder still gets frozen coding posture
    (tmp_path / "EA_Scalper.mq5").write_text("void OnTick() {}\n", encoding="utf-8")
    (tmp_path / "helper.py").write_text("x = 1\n", encoding="utf-8")
    snap = build_workspace_snapshot(tmp_path)
    assert "Code:" in snap and "MQL5" in snap and "Python" in snap


def test_delegate_task_alias_and_coordinator_memory_injection(tmp_path: Path):
    ws = Workspace(str(tmp_path))
    ws.append_memory("Always run pytest after Python changes.")
    mem_ctx = _project_memory_context(ws)
    assert "Always run pytest" in mem_ctx

    spec = _build_subtask_spec(
        "p1",
        {"id": "t1", "attempt": 1, "goal": "Fix calc", "write_paths": ["calc.py"], "workload": "standard"},
        memory_note=mem_ctx,
    )
    assert "Σημειώσεις project" in spec["context"] and "Always run pytest" in spec["context"]

    assert resolve_tool_alias("delegate_task", {"goal": "Read foo.py", "workload": "routine"}) == (
        "run_subtask",
        {"task": "Read foo.py", "mode": "ask", "workload": "routine"},
    )
    assert resolve_tool_alias("delegate_task", {
        "tasks": [{"goal": "Edit a.py", "write_paths": ["a.py"], "workload": "standard"}],
    }) == (
        "run_subtasks",
        {"tasks": [{"task": "Edit a.py", "files": ["a.py"], "workload": "standard"}]},
    )
    assert resolve_tool_alias("delegate_task", {"action": "status", "project_id": "p1"}) == (
        "coordinate_project",
        {"action": "status", "project_id": "p1"},
    )
    assert "Ενοποιημένο εργαλείο `delegate_task`" in tool_search(ws, describe="delegate_task")
