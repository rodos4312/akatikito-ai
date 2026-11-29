"""Τεστ καλωδίωσης για τα όρια παρτίδας (συμπληρώνουν το tests/test_turn_budget.py):

1. Το πραγματικό `run_chat_turn` επεκτείνει το όριο και οι helpers βλέπουν το νέο όριο.
2. Το `_clamp_command_timeout` κόβει το timeout της εντολής στο υπόλοιπο της παρτίδας.
3. Το `Settings` αποθηκεύει/φορτώνει και περιορίζει το `max_steps_ceiling`.
"""
from __future__ import annotations

import json
import time
from types import SimpleNamespace

from akatikito import agent_loop, tool_guardrails
from akatikito.agent_dispatch import _clamp_command_timeout
from akatikito.agent_loop import _current_step_limit, run_chat_turn
from akatikito.config import Config
from akatikito.settings import Settings


def _agent(**overrides):
    log: list[tuple[str, dict]] = []
    events = SimpleNamespace(emit=lambda kind, **kw: log.append((kind, kw)))

    def execute_calls(calls, tools, step):
        yield {"name": "noop", "arguments": "{}"}, "ok", False

    agent = SimpleNamespace(
        config=Config(max_steps=50, max_steps_ceiling=100, turn_budget_seconds=0),
        events=events, messages=[], mode="code", repair=SimpleNamespace(pending=False),
        _stop=False, _filesystem_failure=None, _turn_tools=set(), _turn_guardrails=None,
        _task_writes=set(), _task_checks=0, _mutation_generation=0, _task_reads=set(),
        _execute_calls=execute_calls,
        _progress_report=lambda msg: msg,
        _repair_report=lambda: "repair",
        _stopped_report=lambda: "stopped",
    )
    for key, value in overrides.items():
        setattr(agent, key, value)
    return agent, log


def _patch_loop(monkeypatch, seen: list[int] | None = None, progress: bool = True):
    def fake_prepare(a, step):
        if seen is not None:
            seen.append(_current_step_limit(a))
        return {"step": step}, [], None

    def fake_process(a, call, result, checking, step, dirty, feedback):
        # Μια πραγματική εγγραφή αυξάνει το _mutation_generation — αυτό είναι το σήμα προόδου.
        if progress:
            a._mutation_generation = int(getattr(a, "_mutation_generation", 0)) + 1
        return dirty

    monkeypatch.setattr(agent_loop, "_begin_turn", lambda a, t, i: (None, False))
    monkeypatch.setattr(tool_guardrails, "ToolLoopGuardrails", lambda: object())
    monkeypatch.setattr(agent_loop, "_prepare_step_request", fake_prepare)
    monkeypatch.setattr(agent_loop, "_call_model_with_recovery", lambda a, r, t, s, rec: ({"content": "x"}, {}))
    monkeypatch.setattr(
        agent_loop, "_record_model_reply",
        lambda a, reply, usage, step: ([{"name": "noop", "arguments": "{}"}], "thinking", False),
    )
    monkeypatch.setattr(agent_loop, "_process_tool_result", fake_process)
    monkeypatch.setattr(agent_loop, "_post_batch_decision", lambda a, s, d, cr, f: (None, d))
    monkeypatch.setattr(agent_loop, "_grace_final_summary", lambda a, s: None)


def test_run_chat_turn_extends_limit_and_helpers_see_it(monkeypatch):
    agent, log = _agent()
    seen: list[int] = []
    _patch_loop(monkeypatch, seen)

    result = run_chat_turn(agent, "φτιάξε κάτι")

    assert result == "Έφτασα το όριο των 100 βημάτων."
    assert agent._effective_step_limit == 100
    assert seen[0] == 50 and seen[-1] == 100, "οι helpers πρέπει να βλέπουν το επεκταμένο όριο"
    assert len(seen) == 100
    assert any(kind == "budget_extended" and kw.get("steps") == 100 for kind, kw in log)


def test_run_chat_turn_does_not_extend_without_progress(monkeypatch):
    agent, log = _agent()
    seen: list[int] = []
    _patch_loop(monkeypatch, seen, progress=False)

    result = run_chat_turn(agent, "κοιτάζει χωρίς να κάνει τίποτα")

    assert result == "Έφτασα το όριο των 50 βημάτων."
    assert agent._effective_step_limit == 50
    assert not any(kind == "budget_extended" for kind, kw in log)
    assert seen == [50] * 50


def test_run_chat_turn_sets_and_clears_turn_deadline(monkeypatch):
    agent, _ = _agent(config=Config(max_steps=1, turn_budget_seconds=600))
    _patch_loop(monkeypatch)
    run_chat_turn(agent, "γεια")
    assert agent._turn_deadline > time.monotonic()

    agent, _ = _agent(config=Config(max_steps=1, turn_budget_seconds=0))
    _patch_loop(monkeypatch)
    run_chat_turn(agent, "γεια")
    assert agent._turn_deadline is None


def test_current_step_limit_falls_back_to_config():
    assert _current_step_limit(SimpleNamespace(config=Config(max_steps=37))) == 37
    assert _current_step_limit(SimpleNamespace(config=Config(max_steps=37), _effective_step_limit=0)) == 37
    assert _current_step_limit(SimpleNamespace(config=Config(max_steps=37), _effective_step_limit=120)) == 120


def test_clamp_command_timeout_cuts_to_remaining_budget():
    agent = SimpleNamespace(_turn_deadline=time.monotonic() + 30)
    args = {"command": "pytest", "timeout": 120}
    _clamp_command_timeout(agent, "run_command", args)
    assert 5 <= args["timeout"] <= 30


def test_clamp_command_timeout_sets_value_when_missing():
    agent = SimpleNamespace(_turn_deadline=time.monotonic() + 30)
    args: dict = {}
    _clamp_command_timeout(agent, "run_command", args)
    assert 5 <= args["timeout"] <= 30


def test_clamp_command_timeout_leaves_other_tools_and_deadlines_alone():
    args = {"timeout": 120}
    _clamp_command_timeout(SimpleNamespace(_turn_deadline=time.monotonic() + 30), "run_tests", args)
    assert args["timeout"] == 120

    _clamp_command_timeout(SimpleNamespace(), "run_command", args)
    assert args["timeout"] == 120

    _clamp_command_timeout(SimpleNamespace(_turn_deadline=time.monotonic() - 5), "run_command", args)
    assert args["timeout"] == 120


def test_settings_persist_and_clamp_max_steps_ceiling(tmp_path):
    path = tmp_path / "settings.json"

    Settings(max_steps_ceiling=250).save(path)
    assert Settings.load(path).max_steps_ceiling == 250

    path.write_text(json.dumps({"max_steps_ceiling": 10}), encoding="utf-8")
    assert Settings.load(path).max_steps_ceiling == 50

    path.write_text(json.dumps({"max_steps_ceiling": 9999}), encoding="utf-8")
    assert Settings.load(path).max_steps_ceiling == 500
