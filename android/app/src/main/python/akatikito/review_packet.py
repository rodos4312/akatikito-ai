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


def _looks_like_test(rel: str) -> bool:
    low = rel.replace("\\", "/").lower()
    name = low.rsplit("/", 1)[-1]
    return ("/tests/" in f"/{low}" or name.startswith("test_") or "_test." in name or ".test." in name
            or ".spec." in name or (name.startswith("_") and "test" in name))


def _before_of(agent: Any, root: Path, rel: str, newest: dict[str, Path]) -> Path | None:
    """Το αντίγραφο από την ΑΡΧΗ της δουλειάς (όχι το πιο πρόσφατο): αλλιώς ο ελεγκτής έβλεπε μόνο
    την τελευταία από τις αλλαγές ενός αρχείου (δοκιμή 2026-12-01)."""
    name = (getattr(agent, "_task_pre_backup", None) or {}).get(rel)
    if not name:  # /review μετά από άλλο μήνυμα ή επανεκκίνηση: η αρχή της ΤΕΛΕΥΤΑΙΑΣ δουλειάς
        name = ((getattr(getattr(agent, "task", None), "last_work", None) or {}).get("pre_backup") or {}).get(rel)
    first = root / ".agent_backups" / name if name else None
    return first if first is not None and first.is_file() else newest.get(rel)


def _stats(before: Path | None, target: Path) -> str:
    if not target.is_file():
        return "διαγράφηκε"
    try:
        new = target.read_text(encoding="utf-8", errors="replace").splitlines()
        old = before.read_text(encoding="utf-8", errors="replace").splitlines() if before is not None else []
    except OSError:
        return "?"
    diff = list(difflib.unified_diff(old, new, lineterm="", n=0))
    plus = sum(1 for ln in diff if ln.startswith("+") and not ln.startswith("+++"))
    minus = sum(1 for ln in diff if ln.startswith("-") and not ln.startswith("---"))
    return f"νέο, {plus} γραμμές" if before is None else f"+{plus}/−{minus}"


def build_change_packet(agent: Any, changed_files: list[str], budget: int = PACKET_BUDGET,
                        per_file: int = PER_FILE_BUDGET) -> str:
    """Bounded diff of everything this task wrote, for the reviewer.

    Ο κώδικας μπαίνει πριν από τα tests και κάθε αρχείο παίρνει δίκαιο μερίδιο· στην αρχή μια λίστα με
    ΟΛΑ τα αρχεία, ώστε ο ελεγκτής να ξέρει τι υπάρχει ακόμα κι αν κάτι κοπεί. (Πριν: αλφαβητική σειρά,
    τα _tests έτρωγαν το όριο και ο ελεγκτής δεν έβλεπε τον κώδικα.)"""
    ws = getattr(agent, "ws", None)
    root = Path(getattr(ws, "root", "."))
    changed = sorted({str(p).strip() for p in (changed_files or []) if str(p).strip()}, key=lambda p: (_looks_like_test(p), p))
    if not ws or not changed:
        return ""
    newest = _backups_by_original(ws)
    befores = {rel: _before_of(agent, root, rel, newest) for rel in changed}
    header = "Αλλαγμένα αρχεία (κώδικας πρώτα, tests μετά): " + ", ".join(
        f"{rel} ({_stats(befores[rel], root / rel)})" for rel in changed)
    share = min(per_file, max(120, (budget - len(header)) // len(changed)))
    blocks: list[str] = [header]
    for rel in changed:
        target, before = root / rel, befores[rel]
        if before is not None and target.is_file():
            blocks.append(_diff_block(rel, before, target, share))
        elif target.is_file():
            blocks.append(_new_file_block(rel, target, share))
        else:
            blocks.append(f"--- {rel}: δεν υπάρχει πια (διαγράφηκε);")
    packet = "\n\n".join(blocks)
    if len(packet) > budget:
        # Σκληρό ταβάνι: ό,τι κι αν έγινε στα επιμέρους, το σύνολο δεν ξεπερνά το όριο.
        note = f"\n... [κόπηκαν {len(packet) - budget} χαρακτήρες]"
        packet = packet[: max(0, budget - len(note))] + note
    return packet


def build_review_context(agent: Any, changed_files: list[str], budget: int) -> str:
    """Πλήρεις συναρτήσεις γύρω από τις αλλαγές (κώδικας πρώτα), για να κρίνει ο ελεγκτής χωρίς να ψάχνει."""
    from .review_context import enclosing_context

    ws = getattr(agent, "ws", None)
    root = Path(getattr(ws, "root", "."))
    changed = sorted({str(p).strip() for p in (changed_files or []) if str(p).strip()}, key=lambda p: (_looks_like_test(p), p))
    if not ws or not changed:
        return ""
    newest = _backups_by_original(ws)
    blocks: list[str] = []
    left = budget
    for rel in changed:
        target = root / rel
        if left < 400 or not target.is_file():
            continue
        block = enclosing_context(rel, _before_of(agent, root, rel, newest), target, left)
        if block:
            blocks.append(block)
            left -= len(block)
    return "\n\n".join(blocks)
