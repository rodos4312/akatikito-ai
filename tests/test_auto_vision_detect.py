"""Tests for automatic multimodal / vision capability detection across providers & UI switches."""
from __future__ import annotations

import hashlib
from types import SimpleNamespace

from akatikito import vision_tools as vt
from akatikito.app_api import AppState
from akatikito.config import Config
from akatikito.settings import Settings
from akatikito.vision_detect import (
    extract_item_vision,
    lookup_known_vision,
    resolve_supports_vision,
    update_vision_override,
)
from akatikito.workspace import Workspace


def test_known_multimodal_and_text_only_model_families():
    vision_yes = [
        "z-ai/glm-5.3-flash",
        "z-ai/glm-5.3-flashx",
        "glm-4.5v",
        "deepseek-flash",
        "deepseek/deepseek-v4",
        "google/gemini-2.5-flash",
        "google/gemini-3-pro",
        "google/gemma-3-27b-it",
        "anthropic/claude-sonnet-4",
        "claude-3-7-sonnet-20250219",
        "openai/gpt-4o-mini",
        "openai/gpt-4.1",
        "openai/gpt-5",
        "openai/o3",
        "openai/o4-mini",
        "qwen/qwen3-vl-32b-instruct",
        "qwen/qwen2.5-omni-7b",
        "moonshotai/kimi-k2.5",
        "mistralai/pixtral-large-2411",
        "x-ai/grok-4",
        "meta-llama/llama-4-maverick",
    ]
    for mid in vision_yes:
        assert lookup_known_vision(mid) is True, mid
        assert resolve_supports_vision("https://openrouter.ai/api/v1", mid, [], cache={}) is True, mid

    vision_no = [
        "deepseek-chat",
        "deepseek-reasoner",
        "deepseek/deepseek-r1",
        "openai/o1-mini",
        "openai/o3-mini",
        "google/gemma-3-1b-it",
        "glm-4.5-air",
        "qwen/qwen3-coder",
    ]
    for mid in vision_no:
        assert lookup_known_vision(mid) is False, mid
        assert resolve_supports_vision("https://openrouter.ai/api/v1", mid, [], cache={}) is False, mid


def test_openrouter_and_nanogpt_catalogue_modality_extraction():
    assert extract_item_vision({"id": "acme/new-vl", "architecture": {"input_modalities": ["text", "image"]}}) is True
    assert extract_item_vision({"id": "acme/txt", "architecture": {"input_modalities": ["text"]}}) is False
    assert extract_item_vision({"id": "acme/mod-v", "architecture": {"modality": "text+image->text"}}) is True
    assert extract_item_vision({"id": "acme/mod-t", "architecture": {"modality": "text->text"}}) is False
    assert extract_item_vision({"id": "nano/vis", "capabilities": {"vision": True}}) is True
    assert extract_item_vision({"id": "plain/minimal"}) is None

    base = "https://openrouter.ai/api/v1"
    key = hashlib.sha1(base.encode("utf-8")).hexdigest()[:12]
    fake_cache = {
        key: {
            "models": [
                {"id": "future-org/brand-new-omni", "supports_vision": True},
                {"id": "future-org/pure-coder", "supports_vision": False},
            ]
        }
    }
    assert resolve_supports_vision(base, "future-org/brand-new-omni", [], cache=fake_cache) is True
    assert resolve_supports_vision(base, "future-org/pure-coder", [], cache=fake_cache) is False


def test_app_state_auto_enables_vision_on_glm_53_flash_and_honors_user_override(tmp_path):
    state = AppState()
    try:
        state.settings = Settings.load(tmp_path / "settings.json")
        fake_cfg = SimpleNamespace(
            base_url="https://openrouter.ai/api/v1",
            model="deepseek-chat",
            verify_command="",
            auto_mode=False,
            supports_vision=False,
            checkpoints=True,
            ui_language="el",
            fast_provider="", fast_model="", fast_base_url="", fast_api_key="",
            smart_provider="", smart_model="", smart_base_url="", smart_api_key="",
            fallback_provider="", fallback_model="", fallback_base_url="", fallback_api_key="",
        )
        state.agent = SimpleNamespace(
            config=fake_cfg,
            ws=Workspace(tmp_path),
            model=SimpleNamespace(model="deepseek-chat"),
            mode="code",
            _manual_mode=True,
            _default_model_name="deepseek-chat",
            tokens={},
            context=SimpleNamespace(metrics={}),
            turn_usage={},
            subtasks=[],
            task=SimpleNamespace(todos=[]),
            cache_id="c1",
            stop=lambda: None,
            change_model=lambda m: setattr(fake_cfg, "model", m),
        )

        # Switching to z-ai/glm-5.3-flash via Step 2 Apply & Connect (/api/preferences) auto-enables vision!
        res = state.set_preferences({"model": "z-ai/glm-5.3-flash"})
        assert not res.get("error")
        assert fake_cfg.supports_vision is True

        # User can still explicitly uncheck vision for that model and it persists across model switches
        state.set_preferences({"supports_vision": False})
        assert fake_cfg.supports_vision is False
        state.change_model("deepseek-flash")
        assert fake_cfg.supports_vision is True
        state.change_model("z-ai/glm-5.3-flash")
        assert fake_cfg.supports_vision is False

        # Re-checking vision restores True cleanly
        state.set_preferences({"supports_vision": True})
        assert fake_cfg.supports_vision is True
        overrides = update_vision_override([], "https://openrouter.ai/api/v1", "custom/local-vl", True)
        assert resolve_supports_vision("https://openrouter.ai/api/v1", "custom/local-vl", overrides, cache={}) is True
    finally:
        state.close()


def test_vision_analyze_tool_auto_detects_glm_53_flash_auxiliary_without_manual_checkbox(tmp_path, monkeypatch):
    img = tmp_path / "ui.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)

    settings = Settings()
    settings.set_key("OpenRouter", "sk-or-auto")
    ws = Workspace(tmp_path)
    ws.advanced_settings = settings

    cfg = Config(
        model="deepseek-chat",
        base_url="https://api.deepseek.com/v1",
        api_key="sk-ds",
        fast_model="z-ai/glm-5.3-flash",
        fast_base_url="https://openrouter.ai/api/v1",
    )
    cfg.supports_vision = False
    agent = SimpleNamespace(ws=ws, config=cfg)

    seen: list[tuple[str, str, str]] = []
    monkeypatch.setattr(vt, "_call_vision_model", lambda u, m, k, mime, b64, q: seen.append((u, m, k)) or "Clean UI")
    out = vt.vision_analyze_tool(agent, "ui.png", "Inspect UI")
    assert "z-ai/glm-5.3-flash" in out
    assert seen == [("https://openrouter.ai/api/v1", "z-ai/glm-5.3-flash", "sk-or-auto")]
