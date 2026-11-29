"""The reviewer reads the change, not the repository.

Handing the reviewer a path and letting it open a 900-line file costs ~130k prompt tokens per
round and judges "what exists" instead of "what changed". This builds a bounded change packet
from the pre-edit backups the workspace already keeps, so the review is about the diff.
"""

from __future__ import annotations

import difflib
from pathlib import Path
from typing import Any

PACKET_BUDGET = 8000
PER_FILE_BUDGET = 2500
NEW_FILE_LINES = 30


def _backups_by_original(ws: Any, limit: int = 400) -> dict[str, Path]:
    """Newest pre-edit backup per project-relative path."""
    root = Path(getattr(ws, "root", "."))
    found: dict[str, Path] = {}
    for row in ws.list_backups(limit=limit):
        original = str(row.get("original") or "").strip()
        name = str(row.get("backup") or "").strip()
        if not original or not name or original in found:
            continue
        candidate = root / ".agent_backups" / name
        if candidate.is_file():
            found[original] = candidate
    return found


def _diff_block(rel: str, before: Path, after: Path, budget: int) -> str:
    try:
        old = before.read_text(encoding="utf-8", errors="replace").splitlines()
        new = after.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        return f"--- {rel}: δεν διαβάστηκε ({exc.__class__.__name__})"
    lines = list(difflib.unified_diff(old, new, fromfile=f"a/{rel}", tofile=f"b/{rel}", n=2, lineterm=""))
    if not lines:
        return f"--- {rel}: χωρίς διαφορά περιεχομένου"
    kept: list[str] = []
    used = 0
    for line in lines:
        if used + len(line) + 1 > budget:
            kept.append(f"... [κόπηκε: {len(lines) - len(kept)} γραμμές diff]")
            break
        kept.append(line)
        used += len(line) + 1
    return "\n".join(kept)


def _new_file_block(rel: str, path: Path, budget: int) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return f"--- ΝΕΟ ΑΡΧΕΙΟ {rel}: δεν διαβάστηκε ({exc.__class__.__name__})"
    lines = text.splitlines()
    head = "\n".join(f"+{line}" for line in lines[:NEW_FILE_LINES])
    more = f"\n... [νέο αρχείο, {len(lines)} γραμμές συνολικά]" if len(lines) > NEW_FILE_LINES else ""
    return (f"--- ΝΕΟ ΑΡΧΕΙΟ {rel} ({len(lines)} γραμμές, δείχνονται οι πρώτες {min(NEW_FILE_LINES, len(lines))})\n"
            f"{head[:budget]}{more}")


def build_change_packet(agent: Any, changed_files: list[str], budget: int = PACKET_BUDGET) -> str:
    """Bounded diff of everything this task wrote, for the reviewer."""
    ws = getattr(agent, "ws", None)
    root = Path(getattr(ws, "root", "."))
    changed = [str(p).strip() for p in (changed_files or []) if str(p).strip()]
    if not ws or not changed:
        return ""
    backups = _backups_by_original(ws)
    blocks: list[str] = []
    used = 0
    for rel in changed:
        target = root / rel
        per_file = max(400, min(PER_FILE_BUDGET, budget - used))
        if used >= budget:
            blocks.append("... [κόπηκαν τα υπόλοιπα αρχεία λόγω ορίου]")
            break
        before = backups.get(rel)
        if before is not None and target.is_file():
            block = _diff_block(rel, before, target, per_file)
        elif target.is_file():
            block = _new_file_block(rel, target, per_file)
        else:
            block = f"--- {rel}: δεν υπάρχει πια (διαγράφηκε);"
        blocks.append(block)
        used += len(block) + 2
    return "\n\n".join(blocks)
