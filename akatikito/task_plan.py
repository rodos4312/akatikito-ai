"""Deterministic pre-write task plan (no LLM calls, no network calls).

Builds a stable plan ``{"files", "symbols", "verify", "confirmed"}`` from
existing repo tools (``rank_project_files`` + ``extract_symbols``) before
the first file write, or lets the agent confirm/refine it via ``plan_task``.
"""
from __future__ import annotations

import re
from typing import Any

from .code_engine import extract_symbols
from .relevance import rank_project_files

_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")
_WRITE_TOOLS = frozenset({"write_file", "edit_file", "replace_symbol"})

PLAN_TASK_SPEC = {
    "type": "function",
    "function": {
        "name": "plan_task",
        "description": (
            "Confirm or refine the task plan (target files and symbols) before editing code. "
            "No model call; keeps the plan as the source of truth for the post-change review."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "files": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Relative file paths planned to be modified or created.",
                },
                "symbols": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Function/class/symbol names targeted by this change.",
                },
            },
            "required": ["files"],
        },
    },
}


def _norm_path(path: str) -> str:
    s = str(path or "").replace("\\", "/").strip()
    while s.startswith("./"):
        s = s[2:]
    return s.lstrip("/")


def _dedup_clean(items: list[str] | tuple[str, ...] | None, *, is_path: bool = False) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in items or ():
        val = _norm_path(raw) if is_path else str(raw or "").strip()
        if not val:
            continue
        key = val.casefold()
        if key not in seen:
            seen.add(key)
            out.append(val)
    return out


def _extract_matching_symbols(ws: Any, files: list[str], goal: str) -> list[str]:
    goal_idents = {m.casefold() for m in _IDENT_RE.findall(str(goal or ""))}
    if not goal_idents:
        return []
    found: list[str] = []
    seen: set[str] = set()
    for rel in files:
        target = ws.root / rel
        if not target.is_file():
            continue
        try:
            text = target.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        for span in extract_symbols(target, text):
            name = str(span.name or "").strip()
            short = name.rsplit(".", 1)[-1]
            if name.casefold() in goal_idents or short.casefold() in goal_idents:
                key = short.casefold()
                if key not in seen:
                    seen.add(key)
                    found.append(short)
    return found


def build_task_plan(agent: Any, goal: str) -> dict[str, Any]:
    """Deterministically build a task plan from repo_map / relevance signals (0 LLM calls)."""
    ranked = rank_project_files(agent.ws, str(goal or ""), max_results=8)
    files = _dedup_clean([item.path for item in ranked], is_path=True)
    symbols = _extract_matching_symbols(agent.ws, files, str(goal or ""))
    verify = str(getattr(agent.config, "verify_command", "") or "").strip()
    return {
        "files": files,
        "symbols": symbols,
        "verify": verify,
        "confirmed": False,
    }


def confirm_task_plan(agent: Any, files: list[str] | None = None, symbols: list[str] | None = None) -> dict[str, Any]:
    """Confirm or update the active task plan via the plan_task tool."""
    base = getattr(agent, "_task_plan", None) or build_task_plan(agent, getattr(agent, "_current_task", ""))
    plan = {
        "files": _dedup_clean(files if files is not None else base.get("files"), is_path=True),
        "symbols": _dedup_clean(symbols if symbols is not None else base.get("symbols")),
        "verify": str(getattr(agent.config, "verify_command", "") or base.get("verify") or "").strip(),
        "confirmed": True,
    }
    agent._task_plan = plan
    agent.events.emit("task_plan", **plan)
    return plan


def format_task_plan_line(plan: dict[str, Any]) -> str:
    files = ", ".join(plan.get("files") or ()) or "(νέα αρχεία)"
    return f"Πλάνο εργασίας: {files} — αν διαφωνείς, κάλεσε plan_task."


def init_turn_task_plan(agent: Any, goal: str) -> dict[str, Any] | None:
    """Build the deterministic task plan at turn start in code/debug mode (0 model calls)."""
    if getattr(agent, "mode", "") not in ("code", "debug") or getattr(agent, "_child_depth", 0) > 0:
        return None
    plan = build_task_plan(agent, goal)
    agent._task_plan = plan
    agent.events.emit("task_plan", **plan)
    return plan


def ensure_task_plan_before_write(agent: Any, tool_name: str) -> dict[str, Any] | None:
    """Auto-build an unconfirmed plan before the first write if the agent skipped plan_task."""
    if tool_name not in _WRITE_TOOLS:
        return getattr(agent, "_task_plan", None)
    if getattr(agent, "mode", "") not in ("code", "debug"):
        return getattr(agent, "_task_plan", None)
    existing = getattr(agent, "_task_plan", None)
    if existing is not None:
        return existing
    plan = build_task_plan(agent, getattr(agent, "_current_task", ""))
    agent._task_plan = plan
    agent.events.emit("task_plan", **plan)
    return plan
