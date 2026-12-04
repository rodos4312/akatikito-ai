"""Tests for the 3-in-1 cache-safe `tool_search` bridge (`query` / `describe` / `call`)."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from akatikito import modes
from akatikito.agent_dispatch import execute_call
from akatikito.tool_search import CORE_CODE_TOOLS, select_slim_tools, tool_search
from akatikito.workspace import Workspace


def test_bridge_preserves_slim_core_and_schema_properties():
    allowed = set(modes.allowed_tools("code"))
    sticky: set[str] = set()
    slim = select_slim_tools("code", "φτιάξε ένα script", allowed, sticky)
    assert "tool_search" in CORE_CODE_TOOLS
    assert "tool_search" in slim
    assert len(slim) <= 28


def test_tool_search_describe_returns_schema_and_blocks_disallowed():
    ws = SimpleNamespace(turn_allowed_tools={"read_file", "zip_manager"})
    out = tool_search(ws, describe="zip_manager")
    assert "Εργαλείο `zip_manager`" in out
    assert "Παράμετροι (JSON schema)" in out

    denied = tool_search(ws, describe="write_file")
    assert denied.startswith("ΑΠΟΡΡΙΨΗ")

    unknown = tool_search(ws, describe="nonexistent_tool_xyz")
    assert unknown.startswith("ΣΦΑΛΜΑ")


def _fake_agent(root: Path, mode: str = "code"):
    ws = Workspace(root)
    return SimpleNamespace(
        ws=ws,
        mode=mode,
        config=SimpleNamespace(verify_command=""),
        _stop=False,
        _owner_denied=False,
        _shared_command_lock=None,
        _last_green_test=None,
        _mutation_generation=0,
        _filesystem_failure="",
        _learning_proposals=set(),
        mcp=None,
        repair=SimpleNamespace(pending=False, note_read=lambda _p: None, note_change=lambda _p: None),
        activity=SimpleNamespace(before=lambda _n, _a: None, block=lambda msg: f"ΑΠΟΡΡΙΨΗ: {msg}"),
        events=SimpleNamespace(emit=lambda *_a, **_kw: None),
        _tool_guard_error=lambda name, turn_tools, allow_mode_change=True: (
            None if name in turn_tools else f"ΑΠΟΡΡΙΨΗ: δεν επιτρέπεται το {name}"
        ),
    )


def test_tool_search_bridge_call_routes_through_execute_call_and_enforces_guards(tmp_path: Path):
    agent = _fake_agent(tmp_path, mode="code")
    dispatched = []

    def fake_dispatch(_ws, name, args):
        dispatched.append((name, args))
        return f"ΟΚ:{name}:{args.get('action', '')}"

    res, _ = execute_call(
        agent,
        {
            "name": "tool_search",
            "arguments": json.dumps({"call": "zip_manager", "arguments": {"action": "list", "archive_path": "a.zip"}}),
        },
        {"tool_search", "zip_manager"},
        fake_dispatch,
    )
    assert res == "ΟΚ:zip_manager:list"
    assert dispatched == [("zip_manager", {"action": "list", "archive_path": "a.zip"})]

    # Disallowed write tool inside ask mode must be rejected even via tool_search(call=...)!
    ask_agent = _fake_agent(tmp_path, mode="ask")
    blocked, _ = execute_call(
        ask_agent,
        {
            "name": "tool_search",
            "arguments": json.dumps({"call": "write_file", "arguments": {"path": "x.txt", "content": "1"}}),
        },
        set(modes.allowed_tools("ask")),
        fake_dispatch,
    )
    assert blocked.startswith("ΑΠΟΡΡΙΨΗ")

    # Recursive bridge call is rejected.
    rec, _ = execute_call(
        agent,
        {"name": "tool_search", "arguments": json.dumps({"call": "tool_search", "arguments": {"query": "zip"}})},
        {"tool_search"},
        fake_dispatch,
    )
    assert rec.startswith("ΑΠΟΡΡΙΨΗ")
