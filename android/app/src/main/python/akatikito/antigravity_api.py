"""Local UI API endpoints powering the Antigravity 2.0 surfaces in Akatikito:
- `/api/ag/context-suggest`: live `@` mention autocomplete (`@git-diff`, `@terminal`, `@memory`, files, folders).
- `/api/ag/agents-state`: live Auxiliary Pane snapshot (`coding_tasks`, `bg_processes`, `rules`, `hooks`).
- `/api/ag/coding-task-decide`: 1-click SHA-256 verified `apply` or `discard` on isolated worktrees.
- `/api/ag/bg-action`: interactive Live Terminal (`start`, `stdin`, `stop`) backed by `BackgroundProcessRegistry`.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .bg_processes import (
    list_processes_snapshot,
    send_background_input,
    start_background_process,
    stop_background_process,
)
from .coding_task_engine import _execute_apply, _execute_discard, list_coding_tasks_snapshot
from .context_references import suggest_at_mentions
from .project_rules_hooks import list_project_rules_and_hooks
from .workspace import Workspace


def _active_root(state: Any) -> Path:
    if getattr(state, "agent", None) is not None:
        return Path(state.agent.ws.root).resolve()
    raw = str(getattr(getattr(state, "settings", None), "project", "") or "").strip()
    if raw and Path(raw).expanduser().is_dir():
        return Path(raw).expanduser().resolve()
    return Path.cwd().resolve()


def _active_ws(state: Any) -> Workspace:
    if getattr(state, "agent", None) is not None:
        return state.agent.ws
    ws = Workspace(_active_root(state))
    ws.command_guard = lambda _cmd, _risk: True
    return ws


def post_context_suggest(state: Any, data: dict) -> dict[str, Any]:
    root = _active_root(state)
    query = str(data.get("query") or "")
    limit = max(5, min(30, int(data.get("limit") or 18)))
    return {"ok": True, "items": suggest_at_mentions(root, query=query, limit=limit)}


def post_agents_state(state: Any, _data: dict) -> dict[str, Any]:
    root = _active_root(state)
    ws = _active_ws(state)
    rh = list_project_rules_and_hooks(root)
    return {
        "ok": True,
        "coding_tasks": list_coding_tasks_snapshot(root, limit=10),
        "bg_processes": list_processes_snapshot(ws, tail_chars=2400),
        "rules": rh["rules"],
        "hooks": rh["hooks"],
    }


def post_coding_task_decide(state: Any, data: dict) -> dict[str, Any]:
    root = _active_root(state)
    task_id = str(data.get("task_id") or "").strip()
    decision = str(data.get("decision") or "").strip().casefold()
    fp = str(data.get("fingerprint") or "").strip()
    if not task_id:
        return {"error": "Λείπει το task_id."}
    if decision == "apply":
        res = _execute_apply(getattr(state, "agent", None), root, task_id, fp)
    elif decision == "discard":
        res = _execute_discard(root, task_id)
    else:
        return {"error": "Μη έγκυρη απόφαση (επιτρέπονται: apply, discard)."}
    if not res.get("ok"):
        return {"error": str(res.get("error") or "Αποτυχία ενέργειας worktree.")}
    return res


def post_bg_action(state: Any, data: dict) -> dict[str, Any]:
    ws = _active_ws(state)
    act = str(data.get("action") or "").strip().casefold()
    proc_id = str(data.get("proc_id") or "").strip()
    if act == "start":
        cmd = str(data.get("command") or "").strip()
        lbl = str(data.get("label") or "").strip()
        # Owner explicitly initiated from local UI Terminal pane: bypass model-only guard if needed
        if getattr(ws, "command_guard", None) is None:
            out = start_background_process(ws, cmd, label=lbl)
        else:
            prev_guard = ws.command_guard
            try:
                ws.command_guard = lambda _c, _r: True
                out = start_background_process(ws, cmd, label=lbl)
            finally:
                ws.command_guard = prev_guard
    elif act == "stdin":
        out = send_background_input(ws, proc_id, str(data.get("text") or ""))
    elif act == "stop":
        out = stop_background_process(ws, proc_id)
    else:
        return {"error": f"Άγνωστη ενέργεια terminal: {act}"}
    if out.startswith(("ΣΦΑΛΜΑ", "ΑΠΟΡΡΙΨΗ")):
        return {"error": out}
    return {"ok": True, "message": out, "bg_processes": list_processes_snapshot(ws, tail_chars=2400)}


ANTIGRAVITY_POST_ROUTES = {
    "/api/ag/context-suggest": post_context_suggest,
    "/api/ag/agents-state": post_agents_state,
    "/api/ag/coding-task-decide": post_coding_task_decide,
    "/api/ag/bg-action": post_bg_action,
}
