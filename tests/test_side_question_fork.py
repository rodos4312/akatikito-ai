"""Tests for cache-warm `/btw` conversation fork with tool rejection and one-shot fallback."""
from __future__ import annotations

import copy
from types import SimpleNamespace

from akatikito.side_question import answer_side_question


def test_btw_fork_reuses_system_prompt_and_tools_without_mutating_history():
    recorded = []

    class ForkModel:
        def chat(self, messages, tools=None, cache_key=None):
            recorded.append((copy.deepcopy(messages), tools, cache_key))
            return {"content": "Χρησιμοποιούμε DeepSeek API."}, {"prompt_tokens": 20, "completion_tokens": 5}

    frozen_tools = [{"type": "function", "function": {"name": "read_file"}}]
    orig_messages = [
        {"role": "system", "content": "FROZEN_SYSTEM_PROMPT", "_origin": "internal"},
        {"role": "user", "content": "Φτιάξε ένα web app."},
    ]
    snapshot_before = copy.deepcopy(orig_messages)
    state = SimpleNamespace(
        agent=SimpleNamespace(
            model=ForkModel(),
            config=SimpleNamespace(model="deepseek-chat"),
            messages=orig_messages,
            _last_advertised_tools=frozen_tools,
            _cache_key="sess-cache-1",
        ),
        transcript=[],
    )

    res = answer_side_question(state, "/btw ποιο API χρησιμοποιούμε;")
    assert res["ok"] is True
    assert res["via"] == "fork"
    assert "DeepSeek API" in res["answer"]

    sent_msgs, sent_tools, sent_cache = recorded[0]
    assert sent_msgs[0] == {"role": "system", "content": "FROZEN_SYSTEM_PROMPT"}
    assert sent_tools == frozen_tools
    assert sent_cache == "sess-cache-1"
    # Main conversation history must remain 100% untouched.
    assert orig_messages == snapshot_before


def test_btw_fork_rejects_tool_calls_and_answers_on_retry():
    calls_seen = []

    class ToolTryingModel:
        def __init__(self):
            self.step = 0

        def chat(self, messages, tools=None, cache_key=None):
            self.step += 1
            calls_seen.append(copy.deepcopy(messages))
            if self.step == 1:
                return {
                    "content": "",
                    "tool_calls": [{"id": "tc1", "name": "read_file", "arguments": "{}"}],
                }, {}
            return {"content": "Απάντηση χωρίς εργαλεία."}, {}

    orig_messages = [
        {"role": "system", "content": "SYS"},
        {"role": "user", "content": "Γειά σου"},
    ]
    state = SimpleNamespace(
        agent=SimpleNamespace(
            model=ToolTryingModel(),
            config=SimpleNamespace(model="deepseek-chat"),
            messages=orig_messages,
        ),
        transcript=[],
    )

    res = answer_side_question(state, "/btw τι κάναμε;")
    assert res["ok"] is True
    assert res["via"] == "fork"
    assert res["answer"] == "Απάντηση χωρίς εργαλεία."
    assert len(calls_seen) == 2
    assert any(m.get("role") == "tool" and "ΑΠΟΡΡΙΨΗ" in m.get("content", "") for m in calls_seen[1])
    assert len(orig_messages) == 2


def test_btw_falls_back_to_one_shot_when_fork_exhausts_steps():
    class StubbornModel:
        def chat(self, messages, tools=None, cache_key=None):
            if tools == [{"type": "function", "function": {"name": "read_file"}}]:
                return {
                    "content": "",
                    "tool_calls": [{"id": "tc1", "name": "read_file", "arguments": "{}"}],
                }, {}
            return {"content": "Fallback answer."}, {}

    state = SimpleNamespace(
        agent=SimpleNamespace(
            model=StubbornModel(),
            config=SimpleNamespace(model="deepseek-chat"),
            messages=[{"role": "system", "content": "SYS"}],
            _last_advertised_tools=[{"type": "function", "function": {"name": "read_file"}}],
        ),
        transcript=[{"role": "user", "text": "context item"}],
    )

    res = answer_side_question(state, "/btw εξήγησε")
    assert res["ok"] is True
    assert "via" not in res
    assert res["answer"] == "Fallback answer."
