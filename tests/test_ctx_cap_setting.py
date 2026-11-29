"""Tests for context_active_max_bytes setting (roundtrip, clamping, AppState/Config & UI wiring)."""
from __future__ import annotations

import json
from pathlib import Path

from akatikito.app_api import AppState
from akatikito.settings import Settings

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_context_active_max_bytes_roundtrip_and_clamping(tmp_path):
    path = tmp_path / "settings.json"

    # Default is 0 (auto)
    assert Settings().context_active_max_bytes == 0

    # Roundtrip
    Settings(context_active_max_bytes=150000).save(path)
    assert Settings.load(path).context_active_max_bytes == 150000

    # Clamping & invalid inputs
    path.write_text(json.dumps({"context_active_max_bytes": -5}), encoding="utf-8")
    assert Settings.load(path).context_active_max_bytes == 0

    path.write_text(json.dumps({"context_active_max_bytes": 999999}), encoding="utf-8")
    assert Settings.load(path).context_active_max_bytes == 500_000

    path.write_text(json.dumps({"context_active_max_bytes": "abc"}), encoding="utf-8")
    assert Settings.load(path).context_active_max_bytes == 0


def test_app_state_connect_persists_and_forwards_context_active_max_bytes(tmp_path, monkeypatch):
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
        context_active_max_bytes=153600,
    )
    assert not res.get("error")
    assert state.agent is not None
    assert state.agent.config.context_active_max_bytes == 153600
    assert state.settings.context_active_max_bytes == 153600
    assert state.providers()["context_active_max_bytes"] == 153600
    assert Settings.load(settings_path).context_active_max_bytes == 153600

    # UI input and settings.js wiring exist
    ui_html = (REPO_ROOT / "akatikito" / "ui.html").read_text(encoding="utf-8")
    settings_js = (REPO_ROOT / "akatikito" / "ui" / "settings.js").read_text(encoding="utf-8")
    assert 'id="ctx_cap"' in ui_html
    assert "context_active_max_bytes" in settings_js


def test_post_settings_save_updates_live_config_clamps_and_preserves_session(tmp_path, monkeypatch):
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
    res = handler(state, {"context_active_max_bytes": 153600, "max_steps": 80, "verify_command": "pytest -q"})
    assert res["ok"] is True
    assert res["context_active_max_bytes"] == 153600
    assert state.agent is orig_agent
    assert state.agent.config.context_active_max_bytes == 153600
    assert state.agent.config.max_steps == 80
    assert state.agent.config.verify_command == "pytest -q"
    assert state.session_id == "sess-keep-123"
    assert len(state.transcript) == 1
    assert Settings.load(settings_path).context_active_max_bytes == 153600

    # Clamping & invalid inputs
    res_hi = handler(state, {"context_active_max_bytes": 999999})
    assert res_hi["context_active_max_bytes"] == 500_000
    assert state.agent.config.context_active_max_bytes == 500_000

    res_bad = handler(state, {"context_active_max_bytes": "abc"})
    assert res_bad["context_active_max_bytes"] == 0
    assert state.agent.config.context_active_max_bytes == 0
