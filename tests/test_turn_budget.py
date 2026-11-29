"""Tests for MEU-style Wall-Clock Turn Budget & Progress-Gated Step Auto-Extension."""
from __future__ import annotations

from types import SimpleNamespace

from akatikito import agent_loop
from akatikito.agent_loop import _check_time_budget
from akatikito.config import Config
from akatikito.settings import Settings


def test_settings_and_config_turn_budget_defaults_and_roundtrip(tmp_path):
    cfg = Config()
    assert cfg.turn_budget_seconds == 600
    assert cfg.hard_step_ceiling == 400
    assert cfg.max_steps_ceiling == 200

    p = tmp_path / "settings.json"
    st = Settings(turn_budget_seconds=900, max_steps_ceiling=300)
    st.save(p)
    loaded = Settings.load(p)
    assert loaded.turn_budget_seconds == 900
    assert loaded.max_steps_ceiling == 300


def test_current_step_limit_progress_sig_and_command_timeout_clamping(monkeypatch):
    from akatikito import agent_dispatch
    from akatikito.agent_loop import _append_step_budget_hint, _current_step_limit, _progress_sig

    agent = SimpleNamespace(
        config=Config(max_steps=50),
        _effective_step_limit=150,
        _mutation_generation=7,
        _task_checks=2,
        _turn_deadline=1040.0,
    )
    assert _current_step_limit(agent) == 150
    assert "145/150" not in _append_step_budget_hint(agent, 130, "ok")
    assert "5/150" in _append_step_budget_hint(agent, 145, "ok")
    assert _progress_sig(agent) == (7, 2)

    # Same file edited again increments _mutation_generation -> counts as real progress!
    agent._mutation_generation = 8
    assert _progress_sig(agent) == (8, 2)

    # _clamp_command_timeout trims run_command timeout to remaining turn deadline
    monkeypatch.setattr(agent_dispatch.time, "monotonic", lambda: 1000.0)
    args = {"command": "pytest", "timeout": 120}
    agent_dispatch._clamp_command_timeout(agent, "run_command", args)
    assert args["timeout"] == 40
    # Non-command tools are untouched
    other = {"path": "a.py"}
    agent_dispatch._clamp_command_timeout(agent, "read_file", other)
    assert "timeout" not in other


def test_wall_clock_turn_budget_nudges_at_85_pct_and_stops_at_100_pct(monkeypatch):
    clock = {"now": 1000.0}
    monkeypatch.setattr(agent_loop.time, "monotonic", lambda: clock["now"])
    monkeypatch.setattr(agent_loop, "_grace_final_summary", lambda _a, _s: "Τελική σύνοψη χρόνου.")

    events: list[tuple[str, dict]] = []
    agent = SimpleNamespace(
        config=Config(turn_budget_seconds=100),
        events=SimpleNamespace(emit=lambda kind, **kw: events.append((kind, kw))),
        messages=[],
        repair=SimpleNamespace(pending=False),
        _progress_report=lambda msg: msg,
        _repair_report=lambda: "repair",
    )
    nudged: set[str] = set()

    # 50% elapsed -> no nudge, no stop
    clock["now"] = 1050.0
    assert _check_time_budget(agent, 1000.0, step=5, nudged=nudged) is None
    assert agent.messages == []

    # 86% elapsed -> single cache-friendly internal nudge injected
    clock["now"] = 1086.0
    assert _check_time_budget(agent, 1000.0, step=8, nudged=nudged) is None
    assert len(agent.messages) == 1 and "Χρονικό όριο" in agent.messages[0]["content"]
    assert agent.messages[0].get("_origin") == "internal"

    # 90% elapsed -> does NOT duplicate nudge
    clock["now"] = 1090.0
    assert _check_time_budget(agent, 1000.0, step=9, nudged=nudged) is None
    assert len(agent.messages) == 1

    # 101% elapsed (within +20s grace window) -> emits limit & returns grace final summary
    clock["now"] = 1101.0
    res = _check_time_budget(agent, 1000.0, step=10, nudged=nudged)
    assert res == "Τελική σύνοψη χρόνου."
    assert any(k == "limit" and kw.get("reason") == "time_budget" for k, kw in events)

    # Way over budget (> +20s) -> skips extra LLM grace call and returns progress_report immediately
    clock["now"] = 1150.0
    res_hard = _check_time_budget(agent, 1000.0, step=11, nudged=nudged)
    assert "χρονικό όριο των 100s" in res_hard
