"""Tests for unified MEU-style search_files helper and dispatch alias."""
from __future__ import annotations

import json
from pathlib import Path

from akatikito.agent import Akatikito
from akatikito.agent_dispatch import execute_call
from akatikito.config import Config
from akatikito.model import ScriptedModel
from akatikito.searching import search_files
from akatikito.tool_search import resolve_tool_alias
from akatikito.tools import dispatch
from akatikito.workspace import Workspace


def test_unified_search_files_modes(tmp_path: Path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "billing.py").write_text("def calc_vat(amount):\n    return amount * 0.24\n", encoding="utf-8")
    (src / "app.py").write_text("from src.billing import calc_vat\nprint(calc_vat(10))\n", encoding="utf-8")

    ws = Workspace(tmp_path)
    grep_res = search_files(ws, "calc_vat", mode="auto")
    assert "calc_vat" in grep_res and "billing.py" in grep_res

    glob_res = search_files(ws, "*bill*.py", mode="files")
    assert "billing.py" in glob_res

    file_res = search_files(ws, "calc_vat", path="src/billing.py")
    assert "src/billing.py" in file_res

    refs_res = search_files(ws, "calc_vat", mode="references")
    assert "app.py" in refs_res

    sym_res = search_files(ws, "", mode="outline", path="src/billing.py")
    assert "calc_vat" in sym_res


def test_search_files_alias_mapping_and_dispatch(tmp_path: Path):
    (tmp_path / "mod.py").write_text("def alpha():\n    return 42\n", encoding="utf-8")

    assert resolve_tool_alias("search_files", {"query": "alpha"}) == ("search_project", {"keyword": "alpha", "max_files": 12})
    assert resolve_tool_alias("search_files", {"query": "mod", "mode": "files"}) == (
        "find_relevant_files",
        {"query": "mod", "max_results": 12},
    )
    assert resolve_tool_alias("search_files", {"query": "alpha", "mode": "references"}) == (
        "find_references",
        {"symbol": "alpha", "max_results": 12},
    )
    assert resolve_tool_alias("search_files", {"path": "mod.py", "mode": "symbols"}) == (
        "read_symbol",
        {"path": "mod.py", "symbol": ""},
    )

    agent = Akatikito(str(tmp_path), Config(auto_mode=False, verify_command=" "), ScriptedModel([]))
    agent._set_mode("code", reason="test")
    allowed = set(agent.allowed_tools())
    agent.ws.turn_allowed_tools = allowed

    out, _ = execute_call(
        agent,
        {"name": "tool_search", "arguments": json.dumps({"call": "search_files", "arguments": {"query": "alpha"}})},
        allowed,
        dispatch,
    )
    assert "alpha" in out and "mod.py" in out
