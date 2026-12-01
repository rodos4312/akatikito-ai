"""Η τελευταία δουλειά που άλλαξε αρχεία, για το /review.

Δοκιμή 2026-12-01: τα αρχεία της δουλειάς (_task_writes) μηδενίζονται σε κάθε μήνυμα, άρα ένα δεύτερο /review
ή ένα /review μετά από επανεκκίνηση δεν είχε diff· ο ελεγκτής έψαχνε μόνος του στα .agent_backups και έκαψε
~260k tokens. Εδώ κρατιούνται (στο task_state της συνεδρίας) τα αρχεία και το αντίγραφο από την αρχή της.
"""
from __future__ import annotations

from .revert import record_pre_task_backup


def note_writes(agent, paths) -> None:
    """Καταγραφή εγγραφών: στη δουλειά του turn και στην «τελευταία δουλειά» (νέα δουλειά = νέα λίστα)."""
    agent._task_writes.update(paths)
    work = agent.task.last_work
    task_key = getattr(agent, "_task_started_at", None)
    if work.get("task") != task_key:
        work.clear()
        work.update(task=task_key, writes=[], pre_backup={})
    work["writes"] = sorted(set(work.get("writes") or []) | {str(p) for p in paths})
    backups = work.setdefault("pre_backup", {})
    for rel in paths:
        if str(rel) not in backups:
            name = record_pre_task_backup(agent, str(rel))
            if name:
                backups[str(rel)] = name


def last_writes(agent) -> list[str]:
    """Τα αρχεία της τρέχουσας δουλειάς, αλλιώς της τελευταίας που έγινε."""
    current = sorted(getattr(agent, "_task_writes", None) or ())
    if current:
        return current
    work = getattr(getattr(agent, "task", None), "last_work", None) or {}
    return [str(p) for p in work.get("writes") or [] if str(p).strip()]
