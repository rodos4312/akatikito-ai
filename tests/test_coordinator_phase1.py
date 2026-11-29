"""Tests for Coordinator Phase 1: Semantic Workload Routing, files_only, acceptance & pre-flight validator."""
from __future__ import annotations

from types import SimpleNamespace

from akatikito.agent import Akatikito
from akatikito.agent_subtasks import _build_child_agent
from akatikito.code_engine_orchestrator import resolve_worker_route
from akatikito.config import Config
from akatikito.model import ScriptedModel
from akatikito.subtasks import FILES_ONLY_TOOLS, validate_subtask_batch
from akatikito.workspace import Workspace


def test_semantic_workload_routes_routine_to_fast_and_complex_to_smart():
    cfg = Config(
        model="base-model",
        base_url="https://api.deepseek.com/v1",
        api_key="base-key",
        fast_model="deepseek-flash",
        fast_base_url="https://api.deepseek.com/v1",
        fast_api_key="fast-key",
        smart_model="deepseek-pro",
        smart_base_url="https://api.deepseek.com/v1",
        smart_api_key="smart-key",
        code_engine_mode="classic",
    )
    parent = SimpleNamespace(
        config=cfg,
        _default_model_name=cfg.model,
        _default_base_url=cfg.base_url,
        _default_api_key=cfg.api_key,
    )
    assert resolve_worker_route(parent, "code", workload="routine")[0] == "deepseek-flash"
    assert resolve_worker_route(parent, "code", workload="complex")[0] == "deepseek-pro"
    assert resolve_worker_route(parent, "code", workload="standard")[0] == "base-model"

    # Cross-provider key leak protection still holds for complex/smart tier!
    cfg_leak = Config(
        model="base-model",
        base_url="https://api.deepseek.com/v1",
        api_key="secret-base-key",
        smart_model="openai/gpt-5",
        smart_base_url="https://openrouter.ai/api/v1",
        smart_api_key="",
    )
    parent_leak = SimpleNamespace(
        config=cfg_leak,
        _default_model_name=cfg_leak.model,
        _default_base_url=cfg_leak.base_url,
        _default_api_key=cfg_leak.api_key,
    )
    m, url, key = resolve_worker_route(parent_leak, "code", workload="complex")
    assert m == "base-model" and url == cfg_leak.base_url and key == "secret-base-key"


def test_files_only_tool_access_and_acceptance_injection(tmp_path):
    parent = Akatikito(
        tmp_path,
        config=Config(model="base-model", smart_model="pro-model"),
        model=ScriptedModel([{"content": "ok"}]),
    )
    ceiling = parent.allowed_tools()
    child = _build_child_agent(
        parent,
        "code",
        max_steps=10,
        ceiling=ceiling,
        declared_files={"app.py"},
        workload="complex",
        tool_access="files_only",
        acceptance=["Πρέπει να περνάει pytest", "Χωρίς external deps"],
    )
    assert child.config.model == "pro-model"
    assert child.capability_ceiling <= FILES_ONLY_TOOLS
    assert "run_command" not in child.capability_ceiling
    assert "web_search" not in child.capability_ceiling
    assert "read_file" in child.capability_ceiling
    assert "edit_file" in child.capability_ceiling
    assert "Κριτήρια αποδοχής (acceptance):" in child.runtime_instructions
    assert "Πρέπει να περνάει pytest" in child.runtime_instructions


def test_preflight_validate_subtask_batch_catches_conflicts_and_invalid_specs(tmp_path):
    ws = Workspace(str(tmp_path))

    # Clean parallel batch -> 0 errors
    ok_errs = validate_subtask_batch(ws, [
        {"goal": "A", "workload": "routine", "tool_access": "files_only", "write_paths": ["a.py"]},
        {"goal": "B", "workload": "complex", "tool_access": "full", "write_paths": ["b.py"]},
    ])
    assert ok_errs == []

    # Conflicting write_paths (Windows case-insensitive) + parallel_safe=False + bad workload
    bad_errs = validate_subtask_batch(ws, [
        {"goal": "A", "workload": "mega", "write_paths": ["src/App.py"]},
        {"goal": "B", "parallel_safe": False, "tool_access": "root", "write_paths": ["src\\app.py"]},
    ])
    assert any("Σύγκρουση write_paths" in e for e in bad_errs)
    assert any("parallel_safe=false" in e for e in bad_errs)
    assert any("άγνωστο workload" in e for e in bad_errs)
    assert any("άγνωστο tool_access" in e for e in bad_errs)
