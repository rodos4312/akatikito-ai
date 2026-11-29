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
        config=Config(hard_step_ceiling=100, max_steps=50, turn_budget_seconds=0),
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


def test_run_chat_turn_exceeds_legacy_50_steps_with_progress(monkeypatch):
    agent, _log = _agent(config=Config(hard_step_ceiling=400, max_steps=50, turn_budget_seconds=0))
    seen: list[int] = []
    _patch_loop(monkeypatch, seen, progress=True)
    monkeypatch.setattr(
        agent_loop,
        "_post_batch_decision",
        lambda a, s, d, cr, f: ("Ολοκληρώθηκε στα 60 βήματα." if s >= 60 else None, d),
    )

    result = run_chat_turn(agent, "φτιάξε μεγάλη εφαρμογή")

    assert result == "Ολοκληρώθηκε στα 60 βήματα."
    assert len(seen) == 60
    assert agent._effective_step_limit == 400
    assert seen[0] == 400 and seen[-1] == 400


def test_run_chat_turn_stops_at_hard_step_ceiling(monkeypatch):
    agent, _log = _agent(config=Config(hard_step_ceiling=75, max_steps=50, turn_budget_seconds=0))
    seen: list[int] = []
    _patch_loop(monkeypatch, seen, progress=True)

    result = run_chat_turn(agent, "τρέξε μέχρι το ταβάνι")

    assert result == "Έφτασα το όριο των 75 βημάτων."
    assert agent._effective_step_limit == 75
    assert seen == [75] * 75


def test_run_chat_turn_sets_and_clears_turn_deadline(monkeypatch):
    agent, _ = _agent(config=Config(hard_step_ceiling=1, turn_budget_seconds=600))
    _patch_loop(monkeypatch)
    run_chat_turn(agent, "γεια")
    assert agent._turn_deadline > time.monotonic()

    agent, _ = _agent(config=Config(hard_step_ceiling=1, turn_budget_seconds=0))
    _patch_loop(monkeypatch)
    run_chat_turn(agent, "γεια")
    assert agent._turn_deadline is None


def test_current_step_limit_falls_back_to_hard_step_ceiling():
    assert _current_step_limit(SimpleNamespace(config=Config(hard_step_ceiling=37))) == 37
    assert _current_step_limit(SimpleNamespace(config=Config(hard_step_ceiling=37), _effective_step_limit=0)) == 37
    assert _current_step_limit(SimpleNamespace(config=Config(hard_step_ceiling=37), _effective_step_limit=120)) == 120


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


def test_turn_completes_normally_on_complete_task(tmp_path):
    from akatikito.agent import Akatikito
    from akatikito.model import ScriptedModel, tool_call

    model = ScriptedModel([
        {"content": "", "tool_calls": [tool_call("write_file", path="done.txt", content="ok")]},
        {"content": "", "tool_calls": [tool_call("complete_task", outcome="completed", summary="Ολοκληρώθηκε επιτυχώς.", evidence="done.txt")]},
    ])
    agent = Akatikito(str(tmp_path), Config(auto_mode=False, verify_command=" ", turn_budget_seconds=0), model)
    agent._set_mode("code", reason="test")
    ans = agent.chat("Φτιάξε done.txt")
    assert "Ολοκληρώθηκε επιτυχώς." in ans
    assert not any(ev.kind == "limit" for ev in agent.events.log)


def test_turn_stops_on_no_progress_with_reason_and_report(monkeypatch):
    agent, log = _agent(config=Config(hard_step_ceiling=400, no_progress_steps=12, turn_budget_seconds=0))
    seen: list[int] = []
    _patch_loop(monkeypatch, seen, progress=False)
    monkeypatch.setattr(agent_loop, "_process_tool_result", lambda a, c, r, chk, s, d, f: (setattr(a, "_last_tool_deduplicated", True) or d))

    result = run_chat_turn(agent, "επανάλαβε το ίδιο call χωρίς πρόοδο")

    assert len(seen) <= 12
    assert "12 βήματα χωρίς πρόοδο" in result
    assert "τελευταία πρόοδος στο βήμα 0" in result
    assert any(k == "limit" and kw.get("reason") == "no_progress" for k, kw in log)


def test_turn_stops_on_time_budget_for_slow_step(monkeypatch):
    clock = {"now": 1000.0}
    monkeypatch.setattr(agent_loop.time, "monotonic", lambda: clock["now"])
    agent, log = _agent(config=Config(hard_step_ceiling=400, no_progress_steps=12, turn_budget_seconds=10))
    seen: list[int] = []
    _patch_loop(monkeypatch, seen, progress=True)

    def slow_execute(calls, tools, step):
        clock["now"] += 15.0  # exceeds 10s turn_budget_seconds
        yield {"name": "noop", "arguments": "{}"}, f"ok-{step}", False

    agent._execute_calls = slow_execute
    result = run_chat_turn(agent, "αργή εργασία")

    assert "χρονικό όριο των 10s" in result
    assert any(k == "limit" and kw.get("reason") == "time_budget" for k, kw in log)
