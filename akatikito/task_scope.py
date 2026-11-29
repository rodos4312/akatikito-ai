"""Session-level task subfolder scope: narrows planning without ever blocking.

- Locks to the first top-level subfolder (``parts[0]``) on the first write.
- Persists across turns in the same session (independent of ``_task_writes``).
- Resets only on ``agent.reset()`` (new session / explicit reset).
- Silently expands to ``[dir1, dir2]`` when ``plan_task`` explicitly names files
  in another top-level subfolder.
"""
from __future__ import annotations

from typing import Any


def _norm(path: str) -> str:
    s = str(path or "").replace("\\", "/").strip()
    while s.startswith("./"):
        s = s[2:]
    return s.lstrip("/")


def top_subfolder(path: str) -> str | None:
    """Return the top-level subfolder name (parts[0]) for a relative path, or None if root-level."""
    rel = _norm(path)
    parts = [p for p in rel.split("/") if p]
    if len(parts) < 2:
        return None
    return parts[0]


def task_scopes(agent: Any) -> list[str]:
    """Return all active top-level task subfolders for this session."""
    raw = getattr(agent, "_task_scopes", None)
    if isinstance(raw, list) and raw:
        return list(raw)
    single = getattr(agent, "_task_scope", None)
    if isinstance(single, str) and single.strip():
        return [single.strip()]
    return []


def task_scope(agent: Any) -> str | None:
    """Return the primary locked top-level subfolder for this session, or None."""
    scopes = task_scopes(agent)
    return scopes[0] if scopes else None


def lock_scope_on_write(agent: Any, paths: list[str] | tuple[str, ...]) -> str | None:
    """Lock scope to the first top-level subfolder written (never relaxes on stray writes)."""
    current = task_scopes(agent)
    if current:
        return current[0]
    for p in paths or ():
        sub = top_subfolder(str(p))
        if sub:
            agent._task_scope = sub
            agent._task_scopes = [sub]
            return sub
    return None


def extend_scope_from_plan(agent: Any, plan_files: list[str] | tuple[str, ...] | None) -> list[str]:
    """Silently expand scope when plan_task explicitly names files in another top-level subfolder."""
    scopes = task_scopes(agent)
    seen = {s.casefold() for s in scopes}
    for p in plan_files or ():
        sub = top_subfolder(str(p))
        if sub and sub.casefold() not in seen:
            seen.add(sub.casefold())
            scopes.append(sub)
    if scopes:
        agent._task_scopes = scopes
        agent._task_scope = scopes[0]
    return scopes


def reset_task_scope(agent: Any) -> None:
    """Clear locked task scope when starting a new session."""
    agent._task_scope = None
    agent._task_scopes = []


def in_task_scope(path: str, scopes: list[str] | tuple[str, ...] | None) -> bool:
    """True if no scope is active or *path* belongs to one of *scopes*."""
    if not scopes:
        return True
    sub = top_subfolder(path)
    if sub is None:
        return False
    allowed = {s.casefold() for s in scopes}
    return sub.casefold() in allowed
