"""MEU-compatible V4A multi-file patch parser/applier and edit failure escalation.

Supports Codex / Cline / MEU V4A format inside ``edit_file(diff_text=...)`` or ``patch(...)``:
  *** Begin Patch
  *** Update File: path/to/file.py
  @@ optional_context_hint @@
   context line
  -removed line
  +added line
  *** Add File: path/to/new.py
  +new line 1
  *** Delete File: path/to/old.py
  *** Move File: old/path.py -> new/path.py
  *** End Patch

All operations are dry-run validated (including syntax checks and live-source protection)
before any file on disk is touched.
"""
from __future__ import annotations

import difflib
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from .editing import EditError, EditResult, apply_edits, check_syntax, commit_batch
from .file_policy import protect_live_source
from .workspace import Workspace

_BEGIN_RE = re.compile(r"^\*\*\*\s*Begin\s+Patch\s*$")
_END_RE = re.compile(r"^\*\*\*\s*End\s+Patch\s*$")
_UPDATE_RE = re.compile(r"^\*\*\*\s*Update\s+File:\s*(.+)$")
_ADD_RE = re.compile(r"^\*\*\*\s*Add\s+File:\s*(.+)$")
_DELETE_RE = re.compile(r"^\*\*\*\s*Delete\s+File:\s*(.+)$")
_MOVE_RE = re.compile(r"^\*\*\*\s*Move\s+File:\s*(.+?)\s*->\s*(.+)$")
_MOVE_TO_RE = re.compile(r"^\*\*\*\s*Move\s+to:\s*(.+)$")
_HINT_RE = re.compile(r"^@@\s*(.*?)\s*@@$")


@dataclass
class V4AHunk:
    hint: str = ""
    lines: list[tuple[str, str]] = field(default_factory=list)


@dataclass
class V4AOp:
    kind: str  # "update" | "add" | "delete" | "move"
    path: str
    new_path: str = ""
    hunks: list[V4AHunk] = field(default_factory=list)


def is_v4a_patch(text: str | None) -> bool:
    if not isinstance(text, str) or "***" not in text:
        return False
    for raw in text.splitlines()[:20]:
        ln = raw.strip()
        if (
            _BEGIN_RE.match(ln)
            or _UPDATE_RE.match(ln)
            or _ADD_RE.match(ln)
            or _DELETE_RE.match(ln)
            or _MOVE_RE.match(ln)
        ):
            return True
    return False


def extract_v4a_paths(text: str | None) -> list[str]:
    if not is_v4a_patch(text):
        return []
    ops, _ = parse_v4a_patch(str(text))
    paths: list[str] = []
    for op in ops:
        if op.path:
            paths.append(op.path)
        if op.new_path:
            paths.append(op.new_path)
    return list(dict.fromkeys(paths))


def _match_op_header(line: str) -> V4AOp | None:
    if m := _MOVE_RE.match(line):
        return V4AOp("move", m.group(1).strip(), new_path=m.group(2).strip())
    if m := _UPDATE_RE.match(line):
        return V4AOp("update", m.group(1).strip())
    if m := _ADD_RE.match(line):
        return V4AOp("add", m.group(1).strip(), hunks=[V4AHunk()])
    if m := _DELETE_RE.match(line):
        return V4AOp("delete", m.group(1).strip())
    return None


def _slice_patch_lines(text: str) -> list[str]:
    lines = [ln.removesuffix("\r") for ln in str(text or "").split("\n")]
    start_idx = -1
    end_idx = len(lines)
    for idx, ln in enumerate(lines):
        if _BEGIN_RE.match(ln):
            start_idx = idx
        elif _END_RE.match(ln):
            end_idx = idx
            break
    return lines[start_idx + 1 : end_idx]


def _append_hunk_line(cur_hunk: V4AHunk | None, line: str) -> V4AHunk | None:
    if not line and cur_hunk is None:
        return None
    hunk = cur_hunk or V4AHunk()
    if line[:1] in ("+", "-", " "):
        hunk.lines.append((line[0], line[1:]))
    elif not line.startswith("\\"):
        hunk.lines.append((" ", line))
    return hunk


def _validate_parsed_ops(ops: list[V4AOp]) -> str | None:
    if not ops:
        return "Κενό V4A patch."
    for op in ops:
        bad_src = not op.path or ".." in Path(op.path).parts
        bad_dst = bool(op.new_path and ".." in Path(op.new_path).parts)
        if bad_src or bad_dst:
            return f"Μη έγκυρη διαδρομή V4A patch: {op.path!r}."
        if op.kind == "update" and not op.hunks:
            return f"Το Update File '{op.path}' δεν περιέχει αλλαγές (hunks)."
    return None


def parse_v4a_patch(text: str) -> tuple[list[V4AOp], str | None]:
    ops: list[V4AOp] = []
    cur_op: V4AOp | None = None
    cur_hunk: V4AHunk | None = None

    def _flush() -> None:
        nonlocal cur_op, cur_hunk
        if cur_op is not None:
            if cur_hunk is not None and cur_hunk.lines and cur_hunk not in cur_op.hunks:
                cur_op.hunks.append(cur_hunk)
            ops.append(cur_op)
        cur_op, cur_hunk = None, None

    for line in _slice_patch_lines(text):
        if line.startswith("*** End of File"):
            continue
        if m_to := _MOVE_TO_RE.match(line):
            if cur_op is not None:
                cur_op.new_path = m_to.group(1).strip()
            continue
        header = _match_op_header(line)
        if header is not None:
            _flush()
            cur_op, cur_hunk = header, (header.hunks[0] if header.hunks else None)
            if header.kind == "delete":
                _flush()
            continue
        if cur_op is None:
            continue
        if line.startswith("@@"):
            if cur_hunk is not None and cur_hunk.lines and cur_hunk not in cur_op.hunks:
                cur_op.hunks.append(cur_hunk)
            hm = _HINT_RE.match(line)
            cur_hunk = V4AHunk(hint=hm.group(1).strip() if hm else "")
        else:
            cur_hunk = _append_hunk_line(cur_hunk, line)
    _flush()
    err = _validate_parsed_ops(ops)
    return ([], err) if err else (ops, None)


def _apply_hunks_to_text(original: str, hunks: list[V4AHunk], label: str) -> str:
    nl = "\r\n" if "\r\n" in original else "\n"
    norm = original.replace("\r\n", "\n")
    cur = norm
    for idx, hunk in enumerate(hunks, 1):
        old_lines = [txt for pfx, txt in hunk.lines if pfx != "+"]
        new_lines = [txt for pfx, txt in hunk.lines if pfx != "-"]
        search_block = "\n".join(old_lines)
        replace_block = "\n".join(new_lines)
        if not search_block:
            if hunk.hint and hunk.hint in cur:
                pos = cur.index(hunk.hint) + len(hunk.hint)
                eol = cur.find("\n", pos)
                ins = len(cur) if eol < 0 else eol + 1
                cur = cur[:ins] + replace_block + ("\n" if not cur[:ins].endswith("\n") else "") + cur[ins:]
            else:
                suffix = "" if not cur or cur.endswith("\n") else "\n"
                cur = cur + suffix + replace_block + "\n"
            continue
        try:
            cur = apply_edits(cur, [{"search": search_block, "replace": replace_block}])
        except EditError as exc:
            raise EditError(f"{label} (hunk {idx}): {exc}") from exc
    return cur.replace("\n", nl) if nl == "\r\n" else cur


def _compact_diff(rel: str, before: str, after: str) -> str:
    lines = list(difflib.unified_diff(before.splitlines(), after.splitlines(), fromfile=f"a/{rel}", tofile=f"b/{rel}", lineterm=""))
    return "\n".join(lines[:40])


def _simulate_op(
    ws: Workspace,
    op: V4AOp,
    overlay: dict[Path, tuple[bytes | None, str | None]],
) -> tuple[str, str]:
    target = ws.resolve(op.path)
    if not getattr(ws, "update_validator", None):
        protect_live_source(target)

    def _current(p: Path) -> tuple[bytes | None, str | None]:
        if p in overlay:
            return overlay[p]
        if not p.is_file():
            return None, None
        raw_b = p.read_bytes()
        return raw_b, raw_b.decode("utf-8")

    raw_before, text_before = _current(target)
    rel = ws.relative(target)
    if op.kind == "add":
        if text_before is not None:
            raise EditError(f"Το '{rel}' υπάρχει ήδη (χρησιμοποίησε Update File αντί για Add File).")
        added = "\n".join(txt for h in op.hunks for pfx, txt in h.lines if pfx != "-")
        if added and not added.endswith("\n"):
            added += "\n"
        check_syntax(target, added)
        overlay[target] = (raw_before, added)
        return f"{rel} (νέο)", _compact_diff(rel, "", added)
    if text_before is None:
        raise EditError(f"Δεν βρέθηκε το '{rel}'.")
    if op.kind == "delete":
        overlay[target] = (raw_before, None)
        return f"{rel} (διαγραφή)", ""
    updated = _apply_hunks_to_text(text_before, op.hunks, rel) if op.hunks else text_before
    dest = ws.resolve(op.new_path) if op.new_path else target
    if dest != target:
        if not getattr(ws, "update_validator", None):
            protect_live_source(dest)
        check_syntax(dest, updated)
        dest_raw, _ = _current(dest)
        overlay[target] = (raw_before, None)
        overlay[dest] = (dest_raw, updated)
        dest_rel = ws.relative(dest)
        return f"{rel} -> {dest_rel}", _compact_diff(dest_rel, text_before, updated)
    check_syntax(target, updated)
    overlay[target] = (raw_before, updated)
    return f"{rel} ({len(op.hunks)} hunks)", _compact_diff(rel, text_before, updated)


def _collect_disk_actions(
    ws: Workspace,
    overlay: dict[Path, tuple[bytes | None, str | None]],
    orig_disk: dict[Path, bytes | None],
) -> tuple[list[tuple[Path, bytes | None, bytes]], list[Path]]:
    writes: list[tuple[Path, bytes | None, bytes]] = []
    deletes: list[Path] = []
    guard = getattr(ws, "write_guard", None)
    for target, (_, final_text) in overlay.items():
        raw_orig = orig_disk.get(target)
        if final_text is None:
            if raw_orig is not None:
                deletes.append(target)
            continue
        final_bytes = final_text.encode("utf-8")
        if raw_orig == final_bytes:
            continue
        if guard:
            guard(target, (raw_orig or b"").decode("utf-8", errors="replace"), final_text)
        writes.append((target, raw_orig, final_bytes))
    return writes, deletes


def apply_v4a_patch(ws: Workspace, patch_text: str) -> str:
    ops, err = parse_v4a_patch(patch_text)
    if err:
        return f"ΣΦΑΛΜΑ: {err}"
    overlay: dict[Path, tuple[bytes | None, str | None]] = {}
    orig_disk: dict[Path, bytes | None] = {}
    summaries: list[str] = []
    diffs: list[str] = []
    try:
        for op in ops:
            for p_str in (op.path, op.new_path):
                if p_str:
                    rp = ws.resolve(p_str)
                    orig_disk.setdefault(rp, rp.read_bytes() if rp.is_file() else None)
            summary, d = _simulate_op(ws, op, overlay)
            summaries.append(summary)
            if d:
                diffs.append(d)
        writes, deletes = _collect_disk_actions(ws, overlay, orig_disk)
    except UnicodeDecodeError:
        return "ΣΦΑΛΜΑ: αρχείο εκτός UTF-8 στο V4A patch. Δεν εφαρμόστηκε τίποτα."
    except (EditError, ValueError) as exc:
        return f"ΣΦΑΛΜΑ: {exc} Δεν εφαρμόστηκε τίποτα."

    if not writes and not deletes:
        return "Καμία αλλαγή — το περιεχόμενο ήταν ήδη ίδιο."
    changed = list(commit_batch(ws, writes)) if writes else []
    for del_target in deletes:
        ws.backup(del_target)
        if del_target.exists():
            os.remove(del_target)
        changed.append(ws.relative(del_target))
    for p in changed:
        clear_edit_failure(ws, p)
    return EditResult(
        f"ΕΓΙΝΕ: εφαρμόστηκε V4A patch σε {len(changed)} αρχεία: {', '.join(summaries)}.",
        tuple(dict.fromkeys(changed)),
        diff="\n\n".join(diffs)[:4500],
    )


def note_edit_failure(ws: Workspace, path: str, error_text: str) -> str:
    tracker: dict[str, int] = ws.__dict__.setdefault("_patch_failures", {})
    key = str(path or "").replace("\\", "/")
    count = tracker.get(key, 0) + 1
    tracker[key] = count
    if count >= 2:
        return (
            f"{error_text} [Αποτυχία #{count} στο '{key}': ξαναδιάβασε ολόκληρο το αρχείο με "
            f"read_file(path='{key}') και χρησιμοποίησε write_file(path='{key}', overwrite=true) "
            "ή replace_symbol αντί για επαναλαμβανόμενα μικρά edits.]"
        )
    return error_text


def clear_edit_failure(ws: Workspace, path: str) -> None:
    tracker = getattr(ws, "_patch_failures", None)
    if isinstance(tracker, dict):
        tracker.pop(str(path or "").replace("\\", "/"), None)
