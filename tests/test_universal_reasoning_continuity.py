"""Tests for universal LLM reasoning continuity & DeepSeek protocol optimizations."""
from __future__ import annotations

import copy
from types import SimpleNamespace
import pytest

from akatikito import memory, model_adapters as ma
from akatikito.agent import Akatikito
from akatikito.coding_task_engine import _pick_coder_route, _pick_reviewer_route
from akatikito.config import Config
from akatikito.model import OpenAIModel
from akatikito.reasoning_policy import (
    clear_rejected_fields,
    shape_wire_messages,
    supports_interleaved_reasoning,
)


@pytest.fixture(autouse=True)
def _clean_policy_state(tmp_path, monkeypatch):
    clear_rejected_fields()
    monkeypatch.setattr(memory, "DIR", tmp_path / "_mem")
    yield
    clear_rejected_fields()


def _fake_openai_model(cfg: Config, sent: list[dict], responses: list):
    idx = [0]

    def _create(**kw):
        sent.append(copy.deepcopy(kw))
        item = responses[min(idx[0], len(responses) - 1)]
        idx[0] += 1
        if isinstance(item, Exception):
            raise item
        return item

    model = OpenAIModel.__new__(OpenAIModel)
    model.config = cfg
    model._key_pool = [cfg.api_key or "sk-test"]
    model._active_api_key = cfg.api_key or "sk-test"
    model._client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=_create)))
    return model


def _ok_resp(content: str = "ok", reasoning_content: str | None = None):
    choice = SimpleNamespace(content=content, tool_calls=[], reasoning_content=reasoning_content, model_extra={})
    usage = SimpleNamespace(prompt_tokens=10, completion_tokens=4)
    return SimpleNamespace(choices=[SimpleNamespace(message=choice)], usage=usage)


def test_deepseek_flash_and_reasoner_thinking_and_must_echo_pad():
    sent: list[dict] = []
    cfg = Config(model="deepseek-flash", base_url="https://api.deepseek.com/v1", api_key="sk-ds", reasoning_effort="high")
    model = _fake_openai_model(cfg, sent, [_ok_resp("done", "step2 thought")])

    history = [
        {"role": "user", "content": "fix bug"},
        {
            "role": "assistant",
            "content": "",
            "reasoning_content": "",
            "reasoning_details": [{"type": "opaque", "data": "abc"}],
            "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "read_file", "arguments": "{}"}}],
        },
        {"role": "tool", "tool_call_id": "c1", "content": "file body"},
        {"role": "assistant", "content": "note", "tool_calls": []},
    ]
    model.chat(history, [])

    wire = sent[0]
    # Official DeepSeek thinking toggle without GLM's clear_thinking, plus reasoning_effort preserved
    assert wire["extra_body"] == {"thinking": {"type": "enabled"}}
    assert wire["reasoning_effort"] == "high"
    # Must-echo pads empty "" reasoning_content to " " and strips unsupported reasoning_details on api.deepseek.com
    assert wire["messages"][1]["reasoning_content"] == " "
    assert "reasoning_details" not in wire["messages"][1]
    # Empty tool_calls: [] is stripped on wire copy without mutating caller's history
    assert "tool_calls" not in wire["messages"][3]
    assert history[3]["tool_calls"] == []

    # OpenRouter deepseek-flash uses OpenRouter's unified reasoning block and keeps reasoning_details
    or_sent: list[dict] = []
    or_cfg = Config(model="deepseek/deepseek-flash", base_url="https://openrouter.ai/api/v1", api_key="sk-or")
    or_model = _fake_openai_model(or_cfg, or_sent, [_ok_resp("ok")])
    or_model.chat(history, [])
    assert or_sent[0]["extra_body"]["reasoning"] == {"enabled": True}
    assert or_sent[0]["messages"][1]["reasoning_details"] == [{"type": "opaque", "data": "abc"}]


def test_modern_llms_preserve_reasoning_while_strict_hosts_strip_it():
    preserved_configs = [
        Config(model="deepseek-chat", base_url="https://api.deepseek.com/v1"),
        Config(model="deepseek-reasoner", base_url="https://api.deepseek.com/v1"),
        Config(model="z-ai/glm-5.3-flash", base_url="https://openrouter.ai/api/v1"),
        Config(model="qwen/qwen3-coder", base_url="https://openrouter.ai/api/v1"),
        Config(model="qwq-32b", base_url="http://localhost:11434/v1"),
        Config(model="moonshotai/kimi-k2.5", base_url="https://api.kimi.com/v1"),
        Config(model="minimax/minimax-m2", base_url="https://openrouter.ai/api/v1"),
        Config(model="xiaomi/mimo-7b-rl", base_url="https://openrouter.ai/api/v1"),
        Config(model="x-ai/grok-4", base_url="https://openrouter.ai/api/v1"),
        Config(model="openai/o3", base_url="https://openrouter.ai/api/v1"),
        Config(model="google/gemini-3-pro", base_url="https://openrouter.ai/api/v1"),
        Config(model="anthropic/claude-sonnet-4", base_url="https://openrouter.ai/api/v1"),
    ]
    sample = [
        {
            "role": "assistant",
            "content": "",
            "reasoning_content": "plan step 1 -> step 2",
            "tool_calls": [{"id": "t1", "type": "function", "function": {"name": "bad tool!name", "arguments": "{}"}}],
        }
    ]
    for cfg in preserved_configs:
        assert supports_interleaved_reasoning(cfg) is True, cfg.model
        shaped = shape_wire_messages(cfg, sample)
        assert shaped[0]["reasoning_content"] == "plan step 1 -> step 2"
        assert shaped[0]["tool_calls"][0]["function"]["name"] == "bad_tool_name"

    strict_configs = [
        Config(model="deepseek-r1-distill-llama-70b", base_url="https://api.groq.com/openai/v1"),
        Config(model="mistral-large-latest", base_url="https://api.mistral.ai/v1"),
        Config(model="qwen-3-32b", base_url="https://api.cerebras.ai/v1"),
        Config(model="gpt-5", base_url="https://api.openai.com/v1"),
    ]
    for scfg in strict_configs:
        assert supports_interleaved_reasoning(scfg) is False, scfg.base_url
        shaped = shape_wire_messages(scfg, sample)
        assert "reasoning_content" not in shaped[0]


def test_native_anthropic_and_gemini_preserve_signed_thinking_across_tool_steps(tmp_path, monkeypatch):
    (tmp_path / "note.txt").write_text("hello", encoding="utf-8")
    ant_payloads: list[dict] = []

    def fake_ant_post(url, headers, payload, timeout):
        ant_payloads.append(payload)
        if len(ant_payloads) == 1:
            return {
                "content": [
                    {"type": "thinking", "thinking": "Need to read note.txt first.", "signature": "sig_step_1"},
                    {"type": "tool_use", "id": "tu_1", "name": "read_file", "input": {"path": "note.txt"}},
                ],
                "usage": {"input_tokens": 15, "output_tokens": 8},
            }
        return {
            "content": [{"type": "text", "text": "Read note successfully."}],
            "usage": {"input_tokens": 25, "output_tokens": 6},
        }

    monkeypatch.setattr(ma, "_post_adapter_json", fake_ant_post)
    ant_cfg = Config(
        model="claude-sonnet-4-20250514",
        base_url="https://api.anthropic.com/v1",
        api_key="sk-ant",
        reasoning_effort="low",
        auto_mode=False,
    )
    ant_agent = Akatikito(str(tmp_path), ant_cfg, OpenAIModel(ant_cfg))
    assert ant_agent.chat("Read note.txt") == "Read note successfully."
    second_msgs = ant_payloads[1]["messages"]
    assistant_blocks = next(m["content"] for m in second_msgs if m["role"] == "assistant")
    assert assistant_blocks[0] == {
        "type": "thinking",
        "thinking": "Need to read note.txt first.",
        "signature": "sig_step_1",
    }

    gem_payloads: list[dict] = []

    def fake_gem_post(url, headers, payload, timeout):
        gem_payloads.append(payload)
        if len(gem_payloads) == 1:
            return {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"thought": True, "text": "Gemini plan for note.txt", "thoughtSignature": "gsig_thought"},
                                {
                                    "functionCall": {"name": "read_file", "args": {"path": "note.txt"}},
                                    "thoughtSignature": "gsig_call_0",
                                },
                            ]
                        }
                    }
                ],
                "usageMetadata": {"promptTokenCount": 14, "candidatesTokenCount": 7},
            }
        return {
            "candidates": [{"content": {"parts": [{"text": "Gemini completed."}]}}],
            "usageMetadata": {"promptTokenCount": 22, "candidatesTokenCount": 5},
        }

    monkeypatch.setattr(ma, "_post_adapter_json", fake_gem_post)
    gem_cfg = Config(
        model="gemini-3-pro",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        api_key="gem-key",
        auto_mode=False,
    )
    gem_agent = Akatikito(str(tmp_path), gem_cfg, OpenAIModel(gem_cfg))
    assert gem_agent.chat("Read note.txt") == "Gemini completed."
    model_turn = next(c for c in gem_payloads[1]["contents"] if c["role"] == "model")
    assert model_turn["parts"][0] == {"thought": True, "text": "Gemini plan for note.txt", "thoughtSignature": "gsig_thought"}
    assert model_turn["parts"][1]["thoughtSignature"] == "gsig_call_0"


def test_runtime_self_healing_when_custom_gateway_rejects_thinking_field():
    class BadFieldError(Exception):
        def __init__(self, msg: str):
            super().__init__(msg)
            self.status_code = 400

    sent: list[dict] = []
    cfg = Config(model="deepseek-flash", base_url="https://custom-proxy.example/v1", api_key="sk-p", model_retry_attempts=3)
    model = _fake_openai_model(
        cfg,
        sent,
        [BadFieldError("HTTP 400: Unknown parameter 'thinking' is not supported"), _ok_resp("recovered!")],
    )
    reply, _ = model.chat([{"role": "user", "content": "hi"}], [])
    assert reply["content"] == "recovered!"
    assert "thinking" in (sent[0].get("extra_body") or {})
    assert "extra_body" not in sent[1]


def test_deepseek_dual_model_r1_v3_auto_pairing_in_coding_task():
    def _parent_for(model_name: str):
        cfg = Config(model=model_name, base_url="https://api.deepseek.com/v1", api_key="sk-ds")
        return SimpleNamespace(
            config=cfg,
            _default_model_name=cfg.model,
            _default_base_url=cfg.base_url,
            _default_api_key=cfg.api_key,
        )

    p_chat = _parent_for("deepseek-chat")
    c_route = _pick_coder_route(p_chat)
    r_route = _pick_reviewer_route(p_chat, c_route)
    assert c_route[0] == "deepseek-chat"
    assert r_route[0] == "deepseek-reasoner"

    p_r1 = _parent_for("deepseek-reasoner")
    c_route_r1 = _pick_coder_route(p_r1)
    r_route_r1 = _pick_reviewer_route(p_r1, c_route_r1)
    assert c_route_r1[0] == "deepseek-chat"
    assert r_route_r1[0] == "deepseek-reasoner"
