"""Tests for auto-creating & switching into an isolated project subfolder for new app requests."""
from __future__ import annotations

from akatikito.app_api import AppState
from akatikito.projects_hub import (
    is_projects_container,
    maybe_auto_isolate_new_project,
    should_auto_isolate_new_project,
    suggest_new_project_name,
)


def test_auto_isolate_creates_and_switches_into_new_app_folder(tmp_path, monkeypatch):
    hub = tmp_path / "ProjectsHub"
    (hub / "existing-app-1").mkdir(parents=True)
    (hub / "existing-app-2").mkdir(parents=True)
    settings_path = tmp_path / "settings.json"
    monkeypatch.setenv("AKATIKITO_SETTINGS_FILE", str(settings_path))

    state = AppState()
    state._save_settings = lambda updated=None: (updated or state.settings).save(settings_path)
    res = state.connect(
        provider="DeepSeek", base_url="", model="deepseek-chat", api_key="sk-test-1234",
        project=str(hub), max_steps=50, verify="",
    )
    assert not res.get("error")
    assert state.agent.ws.root == hub.resolve()

    isolated = maybe_auto_isolate_new_project(state, "Φτιάξε μια εφαρμογή Air Tycoon")
    assert isolated is True
    assert state.agent.ws.root.parent == hub.resolve()
    assert state.agent.ws.root.name == "air-tycoon"
    assert (hub / "air-tycoon").is_dir()
    assert state.settings.projects_root == str(hub.resolve())


def test_stay_here_phrase_keeps_current_folder(tmp_path):
    hub = tmp_path / "Hub"
    (hub / "app1").mkdir(parents=True)
    (hub / "app2").mkdir(parents=True)
    assert is_projects_container(hub) is True
    assert should_auto_isolate_new_project(hub, "Φτιάξε μια εφαρμογή σε αυτόν τον φάκελο") is False
    assert should_auto_isolate_new_project(hub, "Create a new app in this folder") is False


def test_single_project_folder_never_auto_isolates(tmp_path):
    app = tmp_path / "my-app"
    (app / "src").mkdir(parents=True)
    (app / "tests").mkdir(parents=True)
    (app / "package.json").write_text("{}\n", encoding="utf-8")
    assert is_projects_container(app) is False
    assert should_auto_isolate_new_project(app, "Φτιάξε ένα νέο παιχνίδι Snake") is False


def test_duplicate_app_name_gets_numeric_suffix(tmp_path, monkeypatch):
    hub = tmp_path / "Hub"
    (hub / "air-tycoon").mkdir(parents=True)
    (hub / "other-app").mkdir(parents=True)
    settings_path = tmp_path / "settings.json"
    monkeypatch.setenv("AKATIKITO_SETTINGS_FILE", str(settings_path))

    state = AppState()
    state._save_settings = lambda updated=None: (updated or state.settings).save(settings_path)
    state.connect(
        provider="DeepSeek", base_url="", model="deepseek-chat", api_key="sk-test-1234",
        project=str(hub), max_steps=50, verify="",
    )
    assert suggest_new_project_name("Φτιάξε μια εφαρμογή Air Tycoon") == "air-tycoon"
    assert maybe_auto_isolate_new_project(state, "Φτιάξε μια εφαρμογή Air Tycoon") is True
    assert state.agent.ws.root.name == "air-tycoon-2"


def test_greeklish_new_app_request_auto_isolates_and_respects_stay_here(tmp_path):
    hub = tmp_path / "Hub"
    (hub / "courier").mkdir(parents=True)
    (hub / "souvlatzidiko").mkdir(parents=True)

    assert should_auto_isolate_new_project(hub, "kalispera , ftiaksemou ena paixnidi air tycoon") is True
    assert suggest_new_project_name("kalispera , ftiaksemou ena paixnidi air tycoon") == "air-tycoon"
    assert should_auto_isolate_new_project(hub, "ftiakse ena paixnidi se auton ton fakelo") is False
