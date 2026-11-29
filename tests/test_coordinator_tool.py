"""Tests for `coordinate_project` tool end-to-end dispatch, runner wiring & tool_search unlock."""
from __future__ import annotations

import json

from akatikito.modes import allowed_tools
from akatikito.tool_search import select_slim_tools
from akatikito.tools import dispatch
from akatikito.workspace import Workspace


def test_coordinate_project_tool_end_to_end_create_run_verify(tmp_path):
    ws = Workspace(str(tmp_path))

    def fake_runner(specs: list[dict]) -> str:
        out = []
        for sp in specs:
            for f in sp.get("files") or []:
                (tmp_path / f).write_text("built=True\n", encoding="utf-8")
            out.append({"status": "complete", "syntax_ok": True, "files": sp.get("files") or [], "summary": "OK"})
        return json.dumps(out, ensure_ascii=False)

    ws._run_subtasks_fn = fake_runner

    # 1. Create plan
    created = json.loads(dispatch(ws, "coordinate_project", {
        "action": "create",
        "project_id": "app-build",
        "review_policy": "auto",
        "tasks": [
            {"id": "core", "goal": "Build core.py", "workload": "complex", "write_paths": ["core.py"], "acceptance": ["core.py works"]},
        ],
    }))
    assert created["ok"] is True
    assert "core__req_review" in created["tasks"]
    assert "core__qual_review" in created["tasks"]
    assert created["ready_ids"] == ["core"]

    # 2. Run ready batch -> executes via ws._run_subtasks_fn and records result
    ran = json.loads(dispatch(ws, "coordinate_project", {"action": "run", "project_id": "app-build", "max_workers": 2}))
    assert ran["ok"] is True
    assert len(ran["ran"]) == 1 and ran["ran"][0]["id"] == "core" and ran["ran"][0]["ok"] is True
    assert (tmp_path / "core.py").is_file()

    # 3. Verify 'core' -> unlocks 'core__req_review'
    verified = json.loads(dispatch(ws, "coordinate_project", {
        "action": "verify",
        "project_id": "app-build",
        "task_id": "core",
        "attempt": 1,
        "evidence": "pytest passed",
        "artifact_files": ["core.py"],
    }))
    assert verified["ok"] is True
    assert verified["ready_ids"] == ["core__req_review"]


def test_coordinate_project_is_allowed_in_code_and_auto_unlocked_by_tool_search():
    code_allowed = set(allowed_tools("code"))
    assert "coordinate_project" in code_allowed
    assert "coordinate_project" not in set(allowed_tools("ask"))

    sticky: set[str] = set()
    # Simple prompt -> stays deferred (0 extra tokens!)
    slim_simple = select_slim_tools("code", "άλλαξε το χρώμα στο κουμπί", code_allowed, sticky)
    assert "coordinate_project" not in slim_simple

    # Multi-helper / coordinator prompt -> auto-unlocked!
    slim_coord = select_slim_tools("code", "τρέξε βοηθούς παράλληλα με coordinator", code_allowed, sticky)
    assert "coordinate_project" in slim_coord
