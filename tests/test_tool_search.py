"""Tests for MEU-style Slim Core tool selection, `tool_search`, and `reasoning_effort`."""
from __future__ import annotations

from types import SimpleNamespace

from akatikito import modes
from akatikito.config import Config
from akatikito.model import OpenAIModel
from akatikito.tool_search import build_tool_search_spec, select_slim_tools, tool_search


def test_slim_code_mode_cuts_tools_and_keeps_clarify_and_tool_search():
    allowed = set(modes.allowed_tools("code"))
    sticky: set[str] = set()
    slim = select_slim_tools("code", "φτιάξε ένα μικρό snake game", allowed, sticky)
    assert len(allowed) >= 60
    assert len(slim) <= 28
    assert "clarify_user" in slim
    assert "tool_search" in slim
    assert "edit_file" in slim
    assert "create_word_document" not in slim

    # Dynamic tool_search spec lists deferred tools so the LLM knows what can be unlocked
    spec = build_tool_search_spec(allowed, slim)
    assert "create_word_document" in spec["function"]["description"]


def test_topic_unlock_and_explicit_tool_search():
    allowed = set(modes.allowed_tools("code"))
    sticky: set[str] = set()

    # Auto-topic unlock for APK
    slim_apk = select_slim_tools("code", "κάνε το παιχνίδι android apk", allowed, sticky)
    assert "build_web_apk" in slim_apk

    # Explicit tool_search unlocks deferred tools into sticky set
    ws = SimpleNamespace(turn_allowed_tools=allowed, _unlocked_tools=sticky)
    out = tool_search(ws, "pdf")
    assert "Ξεκλειδώθηκαν" in out
    assert "create_pdf_document" in sticky or "pdf_toolkit" in sticky


def test_reasoning_effort_passed_in_model_kwargs():
    m_auto = OpenAIModel(Config(model="deepseek-chat", api_key="k", reasoning_effort=""))
    assert "reasoning_effort" not in m_auto._kwargs([{"role": "user", "content": "hi"}], None, None)

    m_low = OpenAIModel(Config(model="deepseek-chat", api_key="k", reasoning_effort="low"))
    assert m_low._kwargs([{"role": "user", "content": "hi"}], None, None)["reasoning_effort"] == "low"
