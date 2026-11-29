"""Tests for percentage-based auto_compact_threshold (roundtrip, migration, trigger & live save)."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from akatikito.app_api import AppState
from akatikito.compaction import _auto_compact_trigger
from akatikito.config import Config
from akatikito.settings import Settings

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_auto_compact_threshold_roundtrip_clamping_and_migration(tmp_path):
    path = tmp_path / "settings.json"

    assert Settings().auto_compact_threshold == 0.50
    assert Settings().context_active_max_bytes == 0

    Settings(auto_compact_threshold=0.35).save(path)
    loaded = Settings.load(path)
    assert loaded.auto_compact_threshold == 0.35

    # Clamping & invalid inputs
    path.write_text(json.dumps({"auto_compact_threshold": 0}), encoding="utf-8")
    assert Settings.load(path).auto_compact_threshold == 0.0

    path.write_text(json.dumps({"auto_compact_threshold": 0.1}), encoding="utf-8")
    assert Settings.load(path).auto_compact_threshold == 0.2

    path.write_text(json.dumps({"auto_compact_threshold": 1.5}), encoding="utf-8")
    assert Settings.load(path).auto_compact_threshold == 0.95

    path.write_text(json.dumps({"auto_compact_threshold": "abc"}), encoding="utf-8")
    assert Settings.load(path).auto_compact_threshold == 0.5

    # Migration: legacy settings.json with context_active_max_bytes > 0 and no auto_compact_threshold
    path.write_text(json.dumps({"context_active_max_bytes": 153600}), encoding="utf-8")
    migrated = Settings.load(path)
    assert migrated.context_active_max_bytes == 0
    assert migrated.auto_compact_threshold == 0.5


def test_app_state_connect_and_providers_use_auto_compact_threshold(tmp_path, monkeypatch):
    settings_path = tmp_path / "settings.json"
    proj_dir = tmp_path / "proj"
    proj_dir.mkdir()
    monkeypatch.setenv("AKATIKITO_SETTINGS_FILE", str(settings_path))

    state = AppState()
    state._save_settings = lambda updated: updated.save(settings_path) or setattr(state, "settings", updated)

    res = state.connect(
        provider="DeepSeek",
        base_url="",
        model="deepseek-chat",
        api_key="sk-test-1234",
        project=str(proj_dir),
        max_steps=50,
        verify="",
        auto_compact_threshold=0.4,
    )
    assert not res.get("error")
    assert state.agent is not None
    assert state.agent.config.auto_compact_threshold == 0.4
    assert state.settings.auto_compact_threshold == 0.4
    assert state.providers()["auto_compact_threshold"] == 0.4
    assert Settings.load(settings_path).auto_compact_threshold == 0.4

    ui_html = (REPO_ROOT / "akatikito" / "ui.html").read_text(encoding="utf-8")
    settings_js = (REPO_ROOT / "akatikito" / "ui" / "settings.js").read_text(encoding="utf-8")
    assert 'id="ctx_cap"' in ui_html
    assert 'id="max_steps"' not in ui_html
    assert "auto_compact_threshold" in settings_js


def test_post_settings_save_accepts_percent_updates_live_and_deprecates_bytes(tmp_path, monkeypatch):
    from akatikito.app_api_server import POST_ROUTES

    settings_path = tmp_path / "settings.json"
    proj_dir = tmp_path / "proj"
    proj_dir.mkdir()
    monkeypatch.setenv("AKATIKITO_SETTINGS_FILE", str(settings_path))

    state = AppState()
    state._save_settings = lambda updated=None: (updated or state.settings).save(settings_path)
    state.connect(
        provider="DeepSeek",
        base_url="",
        model="deepseek-chat",
        api_key="sk-test-1234",
        project=str(proj_dir),
        max_steps=50,
        verify="",
    )
    state.session_id = "sess-keep-123"
    state.transcript = [{"role": "user", "text": "hello"}]
    orig_agent = state.agent

    handler = POST_ROUTES["/api/settings/save"]
    res = handler(state, {"auto_compact_threshold": 50, "max_steps": 80, "verify_command": "pytest -q"})
    assert res["ok"] is True
    assert res["auto_compact_threshold"] == 0.5
    assert "max_steps" not in res
    assert state.agent is orig_agent
    assert state.agent.config.auto_compact_threshold == 0.5
    assert state.agent.config.max_steps == 50  # max_steps ignored by /api/settings/save
    assert state.agent.config.verify_command == "pytest -q"
    assert state.session_id == "sess-keep-123"
    assert len(state.transcript) == 1
    assert Settings.load(settings_path).auto_compact_threshold == 0.5

    # Deprecated context_active_max_bytes is forced to 0
    res_dep = handler(state, {"context_active_max_bytes": 153600})
    assert res_dep["context_active_max_bytes"] == 0
    assert state.agent.config.context_active_max_bytes == 0

    # Percent clamping & disable (0)
    assert handler(state, {"auto_compact_threshold": 150})["auto_compact_threshold"] == 0.95
    assert handler(state, {"auto_compact_threshold": 10})["auto_compact_threshold"] == 0.2
    assert handler(state, {"auto_compact_threshold": 0})["auto_compact_threshold"] == 0.0


def test_auto_compact_trigger_percentage_zero_and_fallback_window():
    def _fake_agent(threshold: float, native_ctx: int, real_prompt: int, explicit_bytes: int = 0, msg_bytes: int = 200):
        cfg = Config(auto_compact_threshold=threshold, context_active_max_bytes=explicit_bytes)
        ctx = SimpleNamespace(active_max_bytes=explicit_bytes, native_context_tokens=native_ctx)
        msgs = [{"role": "user", "content": "x" * msg_bytes}]
        return SimpleNamespace(config=cfg, context=ctx, model=None, messages=msgs, _last_prompt_tokens=real_prompt)

    # 55% of 100k window with threshold 0.5 -> True; 40% -> False (even with bulky Greek UTF-8 bytes!)
    assert _auto_compact_trigger(_fake_agent(0.5, 100_000, 55_000))[1] is True
    assert _auto_compact_trigger(_fake_agent(0.5, 100_000, 40_000, msg_bytes=160_000))[1] is False

    # threshold 0 -> never triggers
    assert _auto_compact_trigger(_fake_agent(0.0, 100_000, 99_000)) is None

    # native_ctx=0 -> uses conservative fallback 128_000 tokens (50% = 64_000)
    assert _auto_compact_trigger(_fake_agent(0.5, 0, 70_000))[1] is True
    assert _auto_compact_trigger(_fake_agent(0.5, 0, 50_000))[1] is False

    # explicit_budget > 0 triggers at the earlier of byte budget and token window
    assert _auto_compact_trigger(_fake_agent(0.5, 200_000, 10_000, explicit_bytes=10_000, msg_bytes=6_000))[1] is True
