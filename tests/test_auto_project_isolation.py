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


def test_session_rename_endpoint_and_new_session_returns_to_projects_hub(tmp_path, monkeypatch):
    from akatikito.app_api_server import POST_ROUTES
    from akatikito.review_rules import evaluate_review_rules

    hub = tmp_path / "Hub"
    (hub / "courier").mkdir(parents=True)
    (hub / "souvlatzidiko").mkdir(parents=True)
    settings_path = tmp_path / "settings.json"
    monkeypatch.setenv("AKATIKITO_SETTINGS_FILE", str(settings_path))

    state = AppState()
    state._save_settings = lambda updated=None: (updated or state.settings).save(settings_path)
    state.connect(
        provider="DeepSeek", base_url="", model="deepseek-chat", api_key="sk-test-1234",
        project=str(hub), max_steps=50, verify="",
    )
    assert suggest_new_project_name("kalispera , fftiaksemou ena game air tycoon") == "air-tycoon"
    assert maybe_auto_isolate_new_project(state, "kalispera , fftiaksemou ena game air tycoon") is True
    assert state.agent.ws.root.name == "air-tycoon"

    # Rename current chat via /api/session/rename
    state._save_session()
    ren = POST_ROUTES["/api/session/rename"](state, {"id": state.session_id, "project": str(state.agent.ws.root), "title": "Air Tycoon v1"})
    assert ren["ok"] is True and ren["title"] == "Air Tycoon v1"

    # New chat (/api/session/new) returns to Projects Hub so all folders are visible again
    res_new = POST_ROUTES["/api/session/new"](state, {})
    assert not res_new.get("error")
    assert state.agent.ws.root == hub.resolve()

    # Singular test/ folder is recognized as a test path
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "test").mkdir()
    (tmp_path / "app" / "app.js").write_text("function f(){return 1;}\n", encoding="utf-8")
    (tmp_path / "app" / "test" / "sim.js").write_text("console.log('ok');\n", encoding="utf-8")
    rv = evaluate_review_rules(tmp_path, ["app/app.js", "app/test/sim.js"], new_files=["app/app.js", "app/test/sim.js"])
    assert rv["approved"] is True and rv["issues"] == []


def test_slug_strips_greeklish_connectors_and_tool_search_unlocks_greeklish():
    from types import SimpleNamespace
    from akatikito.tool_search import select_slim_tools, tool_search

    assert suggest_new_project_name(
        "kalispera , ftiaxnoume ena paixnidi opou tha einai eteria pitsas stratigikis"
    ) == "eteria-pitsas-stratigikis"
    assert suggest_new_project_name("ftiakse ena game eteria pitsa") == "eteria-pitsa"

    sticky: set[str] = set()
    allowed = {"read_file", "write_file", "edit_file", "run_command", "tool_search", "browser_fetch", "build_web_apk", "image_tools"}
    selected = select_slim_tools("code", "ftiaxnoume mia selida eteria pitsas gia kinito", allowed, sticky)
    assert "browser_fetch" in selected
    assert "build_web_apk" in selected

    ws = SimpleNamespace(turn_allowed_tools=allowed, _unlocked_tools=set())
    out = tool_search(ws, "browser_fetch, build_web_apk, image_tools")
    assert {"browser_fetch", "build_web_apk", "image_tools"}.issubset(ws._unlocked_tools)
    assert "Ξεκλειδώθηκαν" in out


def test_all_hub_project_sessions_visible_and_open_switches_workspace(tmp_path, monkeypatch):
    from pathlib import Path
    from akatikito.app_api import AppState
    from akatikito.app_api_server import POST_ROUTES

    hub = tmp_path / "projects_hub"
    hub.mkdir()
    (hub / "alpha").mkdir()
    (hub / "beta").mkdir()
    settings_path = tmp_path / "settings.json"
    monkeypatch.setenv("AKATIKITO_SETTINGS_FILE", str(settings_path))

    state = AppState()
    state._save_settings = lambda updated=None: (updated or state.settings).save(settings_path)
    state.settings.projects_root = str(hub)
    state.connect(
        provider="DeepSeek", base_url="", model="deepseek-chat", api_key="sk-test-1234",
        project=str(hub / "alpha"), max_steps=50, verify="",
    )
    state.agent.messages = [{"role": "user", "content": "alpha chat"}]
    state._save_session()
    alpha_sid = state.session_id

    state.switch_project(str(hub / "beta"))
    state.agent.messages = [{"role": "user", "content": "beta chat"}]
    state._save_session()

    # While inside beta, sessions() must still show BOTH alpha and beta sessions
    all_rows = state.sessions()
    projects_seen = {Path(r["project"]).name for r in all_rows}
    assert {"alpha", "beta"}.issubset(projects_seen)

    # Opening alpha's session from beta must switch active workspace back to alpha
    opened = state.open_session(alpha_sid, project=str(hub / "alpha"))
    assert not opened.get("error")
    assert state.agent.ws.root == (hub / "alpha").resolve()

    # Creating a new session with keep_project=True stays inside alpha
    kept = POST_ROUTES["/api/session/new"](state, {"keep_project": True})
    assert not kept.get("error")
    assert state.agent.ws.root == (hub / "alpha").resolve()


def test_new_project_with_code_folders_is_not_a_projects_container(tmp_path):
    # Δοκιμή 2026-12-01: νέο παιχνίδι με js/ + tools/ (χωρίς ακόμη index.html) απέρριπτε κάθε αρχείο στη ρίζα του.
    app = tmp_path / "eteria-courier-onoma"
    (app / "js").mkdir(parents=True)
    (app / "tools").mkdir(parents=True)
    assert is_projects_container(app) is False


def test_direct_child_of_the_projects_hub_is_a_project(tmp_path, monkeypatch):
    hub = tmp_path / "Hub"
    app = hub / "game"
    (app / "level-a").mkdir(parents=True)
    (app / "level-b").mkdir(parents=True)
    import akatikito.projects_hub as hub_mod
    monkeypatch.setattr(hub_mod, "resolve_projects_root", lambda settings=None: hub.resolve())
    assert is_projects_container(hub) is True
    assert is_projects_container(app) is False
