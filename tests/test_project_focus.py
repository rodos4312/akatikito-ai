"""Στη ρίζα με πολλά έργα η αναζήτηση μένει στο έργο της δουλειάς, και τα πράσινα tests λένε «ολοκλήρωσε»
(δοκιμή 2026-12-01: το search_project έψαξε 9 έργα και ο agent διάβασε το courier/ui.js άλλου παιχνιδιού)."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from akatikito import project_focus
from akatikito.project_focus import focus_search
from akatikito.repair import GREEN_DONE_HINT
from akatikito.tools import search_project
from akatikito.workspace import Workspace


def _hub():
    root = Path(tempfile.mkdtemp(prefix="akatikito-hub-"))
    for project in ("dada", "courier"):
        (root / project).mkdir()
        (root / project / "ui.js").write_text("window.addEventListener('keydown', handleKey);\n", encoding="utf-8")
    return root


def test_search_with_a_known_project_stays_in_it(monkeypatch):
    root = _hub()
    monkeypatch.setattr(project_focus, "is_projects_container", lambda _p: True)
    agent = SimpleNamespace(ws=Workspace(root), _task_reads={"dada/ui.js", "dada/_tenda_ui_test.js"})
    args = {"keyword": "keydown"}
    note = focus_search(agent, "search_project", args)
    assert args["path"] == "dada" and "dada/" in note
    out = search_project(agent.ws, "keydown", path=args["path"])
    assert "dada/ui.js" in out and "courier" not in out


def test_explicit_path_or_unknown_project_is_left_alone(monkeypatch):
    root = _hub()
    monkeypatch.setattr(project_focus, "is_projects_container", lambda _p: True)
    mixed = SimpleNamespace(ws=Workspace(root), _task_reads={"dada/ui.js", "courier/ui.js"})
    assert focus_search(mixed, "search_project", {"keyword": "keydown"}) == ""
    explicit = SimpleNamespace(ws=Workspace(root), _task_reads={"dada/ui.js"})
    args = {"keyword": "keydown", "path": "."}
    assert focus_search(explicit, "search_project", args) == "" and args["path"] == "."
    assert "courier/ui.js" in search_project(explicit.ws, "keydown", path=".")


def test_green_checks_after_changes_say_finish_now():
    from akatikito.agent import Akatikito
    from akatikito.config import Config
    from akatikito.model import ScriptedModel

    agent = Akatikito(tempfile.mkdtemp(), Config(api_key="t", auto_mode=False), ScriptedModel([]))
    agent._task_writes = {"ui.js"}
    assert GREEN_DONE_HINT in agent._check_feedback(True, "returncode=0\n5 pass", 1)
    agent._task_writes = set()
    assert GREEN_DONE_HINT not in agent._check_feedback(True, "returncode=0\n5 pass", 1)
