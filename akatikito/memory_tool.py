"""MEMORY-LIVE3 §2 unified memory(target, operations) atomic batch tool (add | patch | remove)."""
from __future__ import annotations

import copy
import hashlib
import re
import time
import uuid
from pathlib import Path

from . import memory as global_memory
from . import memory_guard
from .local_store import LOCK, atomic_bytes, checked
from .profile import Profile, text_key, topic_key

_VALID_ACTIONS = frozenset({"add", "patch", "remove"})
_TARGET_MAP = {
    "project": "project",
    "memory": "memory",
    "global": "memory",
    "γενική": "memory",
    "user": "user",
    "profile": "user",
    "χρήστης": "user",
}


def _normalize_target(target: str | None) -> str:
    key = str(target or "project").strip().casefold()
    mapped = _TARGET_MAP.get(key)
    if mapped is None:
        raise ValueError("Μη έγκυρο target μνήμης. Επιτρεπτά: project, memory, user.")
    return mapped


def _validate_one_operation(idx: int, op, unattended: bool) -> dict[str, str]:
    if not isinstance(op, dict):
        raise ValueError(f"Το operation[{idx}] πρέπει να είναι object.")
    action = str(op.get("action") or "").strip().casefold()
    if action not in _VALID_ACTIONS:
        raise ValueError(f"Μη έγκυρο action '{action}' (add, patch, remove).")
    if unattended and action != "add":
        raise PermissionError("Χωρίς χρήστη μπροστά επιτρέπεται μόνο action='add' στη μνήμη.")
    content = " ".join(str(op.get("content") or op.get("text") or op.get("note") or "").split()).strip()
    old_text = " ".join(str(op.get("old_text") or op.get("old") or "").split()).strip()
    topic = " ".join(str(op.get("topic") or "").split()).strip()
    if action in ("add", "patch") and not content:
        raise ValueError(f"Λείπει content για action='{action}' στο operation[{idx}].")
    if action in ("patch", "remove") and not old_text:
        raise ValueError(f"Λείπει old_text για action='{action}' στο operation[{idx}].")
    for candidate in (content, old_text, topic):
        if candidate:
            if len(candidate) > 4000:
                raise ValueError("Η σημείωση ξεπερνά τους 4000 χαρακτήρες.")
            reason = memory_guard.scan(candidate)
            if reason:
                raise ValueError(memory_guard.refusal(reason))
    return {"action": action, "content": content, "old_text": old_text, "topic": topic}


def _validate_operations(operations, unattended: bool) -> list[dict[str, str]]:
    if not isinstance(operations, list) or not operations:
        raise ValueError("Δώσε μη κενή λίστα operations=[{action, content?, old_text?}].")
    if len(operations) > 20:
        raise ValueError("Έως 20 operations ανά batch μνήμης.")
    return [_validate_one_operation(idx, op, unattended) for idx, op in enumerate(operations)]


def _split_raw_line(line_bytes: bytes) -> tuple[str, bytes, bytes]:
    """Return (decoded_body, bullet_prefix_bytes, eol_bytes) preserving exact EOL."""
    m_eol = re.search(rb"(\r\n|\r|\n)$", line_bytes)
    eol = m_eol.group(1) if m_eol else b""
    core = line_bytes[:-len(eol)] if eol else line_bytes
    text = core.decode("utf-8-sig")
    m_pref = re.match(r"^(\s*-\s+)", text)
    prefix = m_pref.group(1).encode("utf-8") if m_pref else b""
    body = text[len(m_pref.group(1)):] if m_pref else text
    return body, prefix, eol


def _find_unique_line_index(lines: list[bytes], old_text: str) -> int:
    target_key = global_memory.note_key(old_text)
    exact: list[int] = []
    partial: list[int] = []
    needle = old_text.casefold()
    for idx, raw_line in enumerate(lines):
        body, _, _ = _split_raw_line(raw_line)
        stripped = body.strip()
        if not stripped:
            continue
        if global_memory.note_key(stripped) == target_key:
            exact.append(idx)
        elif needle in stripped.casefold():
            partial.append(idx)
    matches = exact if exact else partial
    if not matches:
        raise ValueError(f"Δεν βρέθηκε σημείωση που να ταιριάζει με: {old_text}")
    if len(matches) > 1:
        raise ValueError(f"Βρέθηκαν {len(matches)} σημειώσεις για '{old_text}' — γίνε πιο συγκεκριμένος.")
    return matches[0]


def _apply_markdown_batch(path: Path, ops: list[dict[str, str]], label: str) -> str:
    with LOCK:
        target = checked(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        exists = target.is_file()
        raw = target.read_bytes() if exists else b""
        expected = hashlib.sha256(raw).hexdigest() if exists else None
        bom = b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""
        body_bytes = raw[len(bom):]
        eol_match = re.search(rb"\r\n|\r|\n", body_bytes)
        default_eol = eol_match.group() if eol_match else b"\n"
        lines: list[bytes] = body_bytes.splitlines(True)

        summary: list[str] = []
        for op in ops:
            act = op["action"]
            if act == "add":
                note = op["content"]
                nkey = global_memory.note_key(note)
                if any(global_memory.note_key(_split_raw_line(ln)[0]) == nkey for ln in lines):
                    summary.append(f"υπήρχε ήδη: {note}")
                    continue
                if lines and not lines[-1].endswith((b"\r", b"\n")):
                    lines[-1] = lines[-1] + default_eol
                lines.append(b"- " + note.encode("utf-8") + default_eol)
                summary.append(f"προστέθηκε: {note}")
            elif act == "patch":
                idx = _find_unique_line_index(lines, op["old_text"])
                _, prefix, eol = _split_raw_line(lines[idx])
                lines[idx] = (prefix or b"- ") + op["content"].encode("utf-8") + (eol or default_eol)
                summary.append(f"ενημερώθηκε: {op['content']}")
            elif act == "remove":
                idx = _find_unique_line_index(lines, op["old_text"])
                lines.pop(idx)
                summary.append(f"αφαιρέθηκε: {op['old_text']}")

        updated = bom + b"".join(lines)
        atomic_bytes(target, updated, expected=expected)
    return f"ΕΓΙΝΕ ({label}, {len(ops)} ops): " + " · ".join(summary)


def _find_unique_profile_index(entries: list[dict], old_text: str) -> int:
    tkey = topic_key(old_text)
    nkey = global_memory.note_key(old_text)
    needle = old_text.casefold()
    exact = [
        i for i, row in enumerate(entries)
        if topic_key(row.get("topic", "")) == tkey or global_memory.note_key(row.get("text", "")) == nkey
    ]
    partial = [
        i for i, row in enumerate(entries)
        if needle in row.get("text", "").casefold() or needle in row.get("topic", "").casefold()
    ]
    matches = exact if exact else partial
    if not matches:
        raise ValueError(f"Δεν βρέθηκε στοιχείο προφίλ για: {old_text}")
    if len(matches) > 1:
        raise ValueError(f"Βρέθηκαν {len(matches)} στοιχεία προφίλ για '{old_text}' — γίνε πιο συγκεκριμένος.")
    return matches[0]


def _apply_profile_batch(ops: list[dict[str, str]]) -> str:
    prof = Profile()
    with LOCK:
        working = copy.deepcopy(prof.load())
        summary: list[str] = []
        now = time.time()
        for op in ops:
            act = op["action"]
            if act == "add":
                note = op["content"]
                topic = (op["topic"] or note)[:120]
                if any(text_key(r["text"]) == text_key(note) for r in working["entries"]):
                    summary.append(f"υπήρχε ήδη: {note}")
                    continue
                if len(working["entries"]) + len(working["proposals"]) >= 500:
                    raise ValueError("Η ενεργή μνήμη έφτασε τα 500 στοιχεία.")
                entry = {
                    "id": uuid.uuid4().hex, "topic": topic, "text": note,
                    "kind": "fact", "status": "confirmed", "source": "agent (memory)", "created": now,
                }
                working["entries"].append(entry)
                working["revisions"].append({"action": "accept", "at": now, "before": [], "after": copy.deepcopy(entry)})
                summary.append(f"προστέθηκε: {note}")
            elif act == "patch":
                idx = _find_unique_profile_index(working["entries"], op["old_text"])
                before = copy.deepcopy(working["entries"][idx])
                after = copy.deepcopy(before)
                after["text"] = op["content"]
                if op["topic"]:
                    after["topic"] = op["topic"][:120]
                working["entries"][idx] = after
                working["revisions"].append({"action": "revision", "at": now, "before": [before], "after": copy.deepcopy(after)})
                summary.append(f"ενημερώθηκε: {after['text']}")
            elif act == "remove":
                idx = _find_unique_profile_index(working["entries"], op["old_text"])
                removed = working["entries"].pop(idx)
                working["revisions"].append({"action": "forget", "at": now, "before": [removed]})
                summary.append(f"αφαιρέθηκε: {op['old_text']}")
        prof._save(working)
    return f"ΕΓΙΝΕ (user profile, {len(ops)} ops): " + " · ".join(summary)


def run_memory_batch(ws, target: str = "project", operations=None) -> str:
    """Apply an atomic memory(target, operations) batch for project, memory, or user."""
    norm_target = _normalize_target(target)
    unattended = bool(getattr(ws, "unattended", False))
    ops = _validate_operations(operations, unattended=unattended)
    direct = bool(getattr(ws, "auto_apply_memory", False))

    if norm_target == "project":
        return _apply_markdown_batch(ws.memory_path(), ops, "project memory")

    if not direct:
        if any(op["action"] != "add" for op in ops):
            raise PermissionError("Με auto_apply_memory=false, patch/remove σε γενική μνήμη ή προφίλ γίνονται από την οθόνη Μνήμης.")
        prof = Profile()
        if norm_target == "memory":
            msgs = [prof.propose_global(op["content"]) for op in ops]
        else:
            msgs = [prof.propose((op["topic"] or op["content"])[:120], op["content"], "fact", "confirmed") for op in ops]
        return "\n".join(msgs)

    if norm_target == "memory":
        return _apply_markdown_batch(global_memory.DIR / global_memory.FILES["memory"], ops, "global memory")
    return _apply_profile_batch(ops)
