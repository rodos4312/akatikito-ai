"""A blocked task must not leave its damage behind.

The reviewer's BLOCK verdict is reserved for changes that are objectively wrong (an empty
change, a forbidden path, a file that no longer parses). When that happens the files this task
wrote go back to their pre-task content — the version the workspace already copied before the
first edit — and whatever was rejected is kept as a backup, so nothing is lost either way.

Only files this task itself wrote are touched, and a file whose bytes no longer match are still
restored only after their current content is backed up.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any


def record_pre_task_backup(agent: Any, rel: str) -> str:
    """Remember the pre-task content of *rel*: the newest backup at its first write."""
    known = getattr(agent, "_task_pre_backup", None)
    if known is None:
        return ""
    if rel in known:
        return known[rel]
    ws = getattr(agent, "ws", None)
    if ws is None:
        return ""
    for row in ws.list_backups(limit=200):
        if str(row.get("original") or "") == rel:
            name = str(row.get("backup") or "")
            if name:
                known[rel] = name
                return name
    return ""


def revert_on_block(agent: Any, verdict: dict[str, Any]) -> str:
    """Revert the task's writes when the verdict is a BLOCK; returns a note ('' when nothing moved)."""
    if str((verdict or {}).get("severity") or "") != "BLOCK":
        return ""
    restored, removed = revert_blocked_writes(agent)
    if not restored and not removed:
        return ""
    parts: list[str] = []
    if restored:
        parts.append("επαναφορά: " + ", ".join(restored[:5]))
    if removed:
        parts.append("αφαίρεση νέων αρχείων: " + ", ".join(removed[:5]))
    return "BLOCK — τα αρχεία της εργασίας επανήλθαν στην κατάσταση πριν την εργασία (" + "; ".join(parts) + ")"


def revert_blocked_writes(agent: Any) -> tuple[list[str], list[str]]:
    """Restore modified files and remove files the task created. Returns (restored, removed)."""
    root = Path(getattr(getattr(agent, "ws", None), "root", "."))
    backups = root / ".agent_backups"
    known = dict(getattr(agent, "_task_pre_backup", None) or {})
    created = set(getattr(agent, "_task_new_writes", set()) or set())
    restored: list[str] = []
    removed: list[str] = []

    for rel, backup_name in known.items():
        target = root / rel
        source = backups / backup_name
        if not source.is_file():
            continue
        try:
            if target.is_file() and source.read_bytes() == target.read_bytes():
                continue
            if target.is_file():
                agent.ws.backup(target)  # keep the rejected version before restoring
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            restored.append(rel)
        except OSError:
            continue

    for rel in sorted(created):
        if rel in known:
            continue
        target = root / rel
        if not target.is_file():
            continue
        try:
            agent.ws.backup(target)
            target.unlink()
            removed.append(rel)
        except OSError:
            continue
    return restored, removed
