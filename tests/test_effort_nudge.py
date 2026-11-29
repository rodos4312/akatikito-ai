"""A turn must stop polishing itself.

A 400-step ceiling only warns at 260 steps, while the real cost is effort: the same file
rewritten over and over, extra test files, or checks that already passed. Each trigger fires
once and speaks through the cache-friendly internal nudge.
"""
from __future__ import annotations

from types import SimpleNamespace

from akatikito.pacing import NEW_TEST_LIMIT, REWRITE_LIMIT, maybe_effort_nudge


def _agent(mode: str = "code"):
    return SimpleNamespace(
        mode=mode,
        messages=[],
        _rewrite_counts={},
        _new_tests=set(),
        _green_checks=0,
        _effort_nudged=set(),
    )


def _nudges(agent) -> list[str]:
    return [m["content"] for m in agent.messages if m.get("_origin") == "internal"]


def test_repeated_full_rewrites_trigger_one_nudge():
    agent = _agent()
    agent._rewrite_counts = {"index.html": REWRITE_LIMIT}
    maybe_effort_nudge(agent)
    maybe_effort_nudge(agent)
    notes = _nudges(agent)
    assert len(notes) == 1
    assert "REWRITE" in notes[0]
    assert "index.html" in notes[0]


def test_too_many_test_files_trigger_a_nudge():
    agent = _agent()
    agent._new_tests = {f"tests/test_{i}.py" for i in range(NEW_TEST_LIMIT + 1)}
    maybe_effort_nudge(agent)
    notes = _nudges(agent)
    assert len(notes) == 1
    assert "ΤΕΣΤ" in notes[0]


def test_a_green_check_twice_asks_to_close():
    agent = _agent()
    agent._green_checks = 2
    maybe_effort_nudge(agent)
    notes = _nudges(agent)
    assert len(notes) == 1
    assert "ΠΕΡΑΣΕ ΗΔΗ" in notes[0]


def test_below_the_limits_nothing_is_said():
    agent = _agent()
    agent._rewrite_counts = {"index.html": REWRITE_LIMIT - 1}
    agent._new_tests = {"tests/test_one.py"}
    agent._green_checks = 1
    maybe_effort_nudge(agent)
    assert _nudges(agent) == []


def test_ask_mode_is_left_alone():
    agent = _agent(mode="ask")
    agent._rewrite_counts = {"index.html": 10}
    agent._green_checks = 10
    maybe_effort_nudge(agent)
    assert _nudges(agent) == []
