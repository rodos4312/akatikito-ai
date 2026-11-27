"""Tests for Projects Hub (1-project-per-folder isolation, traversal/install guards, listing & prompt discipline)."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from akatikito.agent_prompts import fixed_prompt_parts
from akatikito.app_api_server import _post_projects_open_folder
from akatikito.projects_hub import (
    create_project,
    hide_recent_project,
    is_app_install_path,
    is_projects_hub_root,
    list_projects,
    normalize_project_name,
)
from akatikito.settings import Settings
from akatikito.workspace import Workspace


def test_normalize_project_name_allows_greek_latin_and_blocks_traversal_and_reserved():
    assert normalize_project_name("  invoice-app  ") == "invoice-app"
    assert normalize_project_name("Εφαρμογή Τιμολογίων 2026") == "Εφαρμογή Τιμολογίων 2026"
    for bad in ("", "   ", "../evil", "a/b", r"a\b", "CON", "nul", "COM1", "LPT9", "..."):
        with pytest.raises(ValueError):
            normalize_project_name(bad)


def test_create_project_isolates_folder_blocks_duplicates_and_app_install_root(tmp_path):
    hub = tmp_path / "Akatikito Projects"
    app_root = tmp_path / "AkatikitoApp"
    app_root.mkdir()

    p1 = create_project(hub, "snake-game", app_root=app_root)
    assert p1.is_dir() and p1.parent == hub.resolve()

    # Never overwrites existing project folder
    with pytest.raises(ValueError, match="Υπάρχει ήδη"):
        create_project(hub, "snake-game", app_root=app_root)

    # Blocks creating inside Akatikito install directory
    assert is_app_install_path(app_root, app_root) is True
    assert is_app_install_path(app_root / "sub", app_root) is True
    assert is_app_install_path(hub, app_root) is False
    with pytest.raises(ValueError, match="εγκατάστασης"):
        create_project(app_root, "bad-app", app_root=app_root)


def test_list_projects_counts_sessions_ignores_hidden_and_safe_hide_keeps_files(tmp_path):
    hub = tmp_path / "hub"
    hub.mkdir()
    app1 = create_project(hub, "app-one")
    create_project(hub, "app-two")
    (hub / ".agent").mkdir()
    (hub / "__pycache__").mkdir()
    sdir = app1 / ".agent" / "sessions"
    sdir.mkdir(parents=True)
    (sdir / "s1.json").write_text("{}", encoding="utf-8")
    (sdir / "s2.json").write_text("{}", encoding="utf-8")

    ext = tmp_path / "external-proj"
    ext.mkdir()
    marker = ext / "keep.txt"
    marker.write_text("do not delete", encoding="utf-8")

    st = Settings(projects_root=str(hub), recent_projects=[str(hub), str(ext), str(app1)])
    res = list_projects(st, active_project=str(hub))
    names = [r["name"] for r in res["projects"]]
    assert hub.name not in names, "Home projects_root itself must never appear as a project item"
    assert ".agent" not in names and "__pycache__" not in names
    assert {"app-one", "app-two", "external-proj"} == set(names)
    res2 = list_projects(st, active_project=str(app1))
    by_name = {r["name"]: r for r in res2["projects"]}
    assert by_name["app-one"]["active"] is True
    assert by_name["app-one"]["sessions_count"] == 2
    assert by_name["app-one"]["in_hub"] is True
    assert by_name["external-proj"]["in_hub"] is False

    # Hide external project from recent list: files on disk MUST remain untouched!
    assert hide_recent_project(st, str(ext)) is True
    assert marker.exists() and marker.read_text(encoding="utf-8") == "do not delete"
    after = list_projects(st, active_project=str(app1))
    assert "external-proj" not in {r["name"] for r in after["projects"]}


def test_settings_persists_projects_root(tmp_path):
    spath = tmp_path / "settings.json"
    hub = tmp_path / "my-hub"
    hub.mkdir()
    st = Settings(projects_root=str(hub))
    st.save(spath)
    loaded = Settings.load(spath)
    assert loaded.projects_root == str(hub)


def test_agent_prompt_injects_hub_subfolder_rule_only_when_in_hub(tmp_path):
    hub = tmp_path / "hub"
    hub.mkdir()
    child = create_project(hub, "billing-app")
    st = Settings(projects_root=str(hub))

    def _fake_agent(root):
        ws = Workspace(root)
        ws.advanced_settings = st
        return SimpleNamespace(
            mode="code",
            ws=ws,
            config=SimpleNamespace(ui_language="el"),
            runtime_instructions="",
            task=SimpleNamespace(prompt=lambda: ""),
        )

    assert is_projects_hub_root(hub, st) is True
    assert is_projects_hub_root(child, st) is False

    hub_prompt = "\n".join(fixed_prompt_parts(_fake_agent(hub), ""))
    child_prompt = "\n".join(fixed_prompt_parts(_fake_agent(child), ""))
    assert "Κανόνας Χώρου Έργων (Projects Hub)" in hub_prompt
    assert "Κανόνας Χώρου Έργων (Projects Hub)" not in child_prompt
    assert "ξεχωριστό υποφάκελο" in child_prompt  # general rule always present


def test_open_folder_endpoint_rejects_unlisted_arbitrary_paths(tmp_path):
    hub = tmp_path / "hub"
    hub.mkdir()
    secret_dir = tmp_path / "not-a-project"
    secret_dir.mkdir()
    state = SimpleNamespace(agent=None, settings=Settings(projects_root=str(hub)))
    res = _post_projects_open_folder(state, {"project": str(secret_dir)})
    assert "error" in res and "δεν βρέθηκε" in res["error"]


def test_hub_root_guard_blocks_new_loose_files_but_allows_subfolders_and_existing(tmp_path):
    import pytest
    from akatikito.editing import EditError, commit
    from akatikito.workspace import Workspace

    hub = tmp_path / "hub"
    hub.mkdir()
    existing = hub / "legacy.txt"
    existing.write_text("old", encoding="utf-8")

    st = Settings(projects_root=str(hub))
    ws = Workspace(hub)
    ws.advanced_settings = st

    # 1. Brand-new loose file in Hub root -> blocked
    with pytest.raises(EditError, match="Projects Hub"):
        commit(ws, hub / "loose_app.html", None, b"<h1>hi</h1>")
    assert not (hub / "loose_app.html").exists()

    # 2. Brand-new file inside a project subfolder -> allowed
    commit(ws, hub / "my-app" / "index.html", None, b"<h1>hi</h1>")
    assert (hub / "my-app" / "index.html").is_file()

    # 3. Updating an already-existing file in Hub root -> allowed
    commit(ws, existing, b"old", b"updated")
    assert existing.read_text(encoding="utf-8") == "updated"

    # 4. Inside a normal project folder (not Hub root) -> loose root files allowed
    child = create_project(hub, "normal-proj")
    ws_child = Workspace(child)
    ws_child.advanced_settings = st
    commit(ws_child, child / "main.py", None, b"print(1)\n")
    assert (child / "main.py").is_file()
