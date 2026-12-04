"""Tests for MEU-style unified tool aliases across dispatch and tool_search bridge."""
from __future__ import annotations

import json
from pathlib import Path

from akatikito.agent import Akatikito
from akatikito.agent_dispatch import execute_call
from akatikito.config import Config
from akatikito.model import ScriptedModel
from akatikito.tool_search import resolve_tool_alias
from akatikito.tools import dispatch


def test_resolve_tool_alias_mappings_and_passthrough():
    assert resolve_tool_alias("process_manage", {"action": "start", "command": "echo ok"}) == (
        "start_background_process",
        {"command": "echo ok"},
    )
    assert resolve_tool_alias("process_manage", {"action": "log", "process_id": "p1"}) == (
        "read_background_process",
        {"process_id": "p1"},
    )
    assert resolve_tool_alias("process_manage", {"action": "kill", "process_id": "p1"}) == (
        "stop_background_process",
        {"process_id": "p1"},
    )
    assert resolve_tool_alias("reminders", {"action": "add", "title": "call"}) == (
        "add_reminder",
        {"title": "call"},
    )
    assert resolve_tool_alias("reminders", {"action": "complete", "reminder_id": "r1"}) == (
        "done_reminder",
        {"reminder_id": "r1"},
    )
    assert resolve_tool_alias("reminders", {}) == ("list_reminders", {})
    assert resolve_tool_alias("memory", {"action": "remember", "note": "fact"}) == (
        "remember",
        {"note": "fact"},
    )
    assert resolve_tool_alias("memory", {"action": "propose", "text": "p"}) == (
        "propose_memory",
        {"text": "p"},
    )
    assert resolve_tool_alias("memory", {"action": "search", "query": "x"}) == (
        "list_memory",
        {"query": "x"},
    )
    assert resolve_tool_alias("skills_list", {}) == ("list_skills", {})
    assert resolve_tool_alias("skill_view", {"name": "debug"}) == ("use_skill", {"name": "debug"})
    assert resolve_tool_alias("skill_manage", {"action": "edit", "name": "s", "patch": "p"}) == (
        "patch_skill",
        {"name": "s", "patch": "p"},
    )
    assert resolve_tool_alias("skill_manage", {"action": "create", "name": "s"}) == (
        "propose_skill",
        {"name": "s"},
    )
    assert resolve_tool_alias("read_file", {"path": "a.py"}) == ("read_file", {"path": "a.py"})


def test_tool_search_bridge_and_direct_dispatch_execute_aliases(tmp_path: Path):
    model = ScriptedModel([])
    agent = Akatikito(str(tmp_path), Config(auto_mode=False, verify_command=" "), model)
    agent._set_mode("code", reason="test")
    allowed = set(agent.allowed_tools())
    agent.ws.turn_allowed_tools = allowed

    res_reminders, _ = execute_call(
        agent,
        {
            "name": "tool_search",
            "arguments": json.dumps({"call": "reminders", "arguments": {"action": "list"}}),
        },
        allowed,
        dispatch,
    )
    assert not res_reminders.startswith(("ΣΦΑΛΜΑ", "ΑΠΟΡΡΙΨΗ")), res_reminders

    res_skills, _ = execute_call(
        agent,
        {
            "name": "tool_search",
            "arguments": json.dumps({"call": "skills_list", "arguments": {}}),
        },
        allowed,
        dispatch,
    )
    assert not res_skills.startswith(("ΣΦΑΛΜΑ", "ΑΠΟΡΡΙΨΗ")), res_skills

    direct_res, _ = execute_call(
        agent,
        {"name": "skills_list", "arguments": "{}"},
        allowed,
        dispatch,
    )
    assert direct_res == res_skills
