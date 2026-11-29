"""Tests for MEU-style `/btw` Side Questions (zero mutation to main conversation)."""
from __future__ import annotations

from types import SimpleNamespace

from akatikito.side_question import answer_side_question, render_context_snapshot


def test_side_question_answers_without_mutating_main_transcript():
    seen: list[list[dict]] = []

    class StubModel:
        def chat(self, messages, tools=None, cache_key=None):
            seen.append(messages)
            assert tools is None
            return {"content": "Το courier είναι HTML5 game."}, {"prompt_tokens": 10, "completion_tokens": 8}

    transcript = [
        {"role": "user", "text": "φτιάξε το courier apk"},
        {"role": "assistant", "text": "Ξεκίνησα το build."},
    ]
    state = SimpleNamespace(
        agent=SimpleNamespace(model=StubModel(), config=SimpleNamespace(model="deepseek-chat")),
        transcript=list(transcript),
    )

    res = answer_side_question(state, "/btw τι είναι το courier;")
    assert res["ok"] is True
    assert "HTML5 game" in res["answer"]
    assert res["question"] == "τι είναι το courier;"
    # Main transcript is completely untouched!
    assert state.transcript == transcript
    assert "φτιάξε το courier apk" in seen[0][1]["content"]


def test_side_question_rejects_empty_and_truncates_snapshot():
    snap = render_context_snapshot([{"role": "user", "text": "a" * 5000}], char_budget=500)
    assert len(snap) <= 2000
    assert "error" in answer_side_question(SimpleNamespace(agent=None), "/btw ")
