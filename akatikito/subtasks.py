"""Parallel subtask coordination primitives: FileClaims & declared-files write guard.

Known boundary: declared-file guards cover workspace write/edit tools and native
output-writing plugins (PDF/image/ZIP). Shell commands via ``run_command`` are
serialized with a shared lock across concurrent subtasks, but shell I/O is not
sandboxed to the declared ``files`` list.
"""
from __future__ import annotations

import threading
from pathlib import Path


CHILD_FORBIDDEN_TOOLS = frozenset({
    "run_subtask",
    "run_subtasks",
    "coordinate_project",
    "coding_task",
    "propose_memory",
    "propose_skill",
    "patch_skill",
    "propose_global_memory",
    "start_background_process",
    "read_background_process",
    "stop_background_process",
    "send_background_input",
})

FILES_ONLY_TOOLS = frozenset({
    "list_files",
    "read_file",
    "search_in_file",
    "search_project",
    "write_file",
    "edit_file",
    "read_symbol",
    "replace_symbol",
    "complete_task",
})

VALID_WORKLOADS = ("routine", "standard", "complex")
VALID_TOOL_ACCESS = ("full", "files_only")


def normalize_workload(raw) -> str:
    val = str(raw or "").strip().casefold()
    return val if val in VALID_WORKLOADS else ""


def normalize_tool_access(raw) -> str:
    val = str(raw or "full").strip().casefold()
    return val if val in VALID_TOOL_ACCESS else "full"


def format_acceptance_block(acceptance) -> str:
    """Format acceptance criteria (str or list[str]) for injection into a child's context."""
    if not acceptance:
        return ""
    if isinstance(acceptance, str):
        clean = acceptance.strip()
        return f"\nΚριτήρια αποδοχής (acceptance):\n- {clean[:1500]}" if clean else ""
    if isinstance(acceptance, list):
        items = [str(x).strip()[:400] for x in acceptance if str(x).strip()][:10]
        if items:
            return "\nΚριτήρια αποδοχής (acceptance):\n" + "\n".join(f"- {it}" for it in items)
    return ""


def validate_subtask_batch(ws, tasks: list[dict]) -> list[str]:
    """Pre-flight validator for parallel subtask batches (write-scope conflicts, parallel_safe, paths)."""
    errors: list[str] = []
    seen_writes: dict[str, int] = {}
    is_parallel = len(tasks) > 1
    for idx, spec in enumerate(tasks):
        if not isinstance(spec, dict):
            errors.append(f"Task #{idx + 1}: μη έγκυρο αντικείμενο.")
            continue
        if is_parallel and spec.get("parallel_safe") is False:
            errors.append(f"Task #{idx + 1}: έχει parallel_safe=false και δεν επιτρέπεται σε παράλληλο batch.")
        raw_wl = spec.get("workload")
        if raw_wl is not None and str(raw_wl).strip() and not normalize_workload(raw_wl):
            errors.append(f"Task #{idx + 1}: άγνωστο workload '{raw_wl}' (επιτρέπονται: routine, standard, complex).")
        raw_ta = spec.get("tool_access")
        if raw_ta is not None and str(raw_ta).strip() and str(raw_ta).strip().casefold() not in VALID_TOOL_ACCESS:
            errors.append(f"Task #{idx + 1}: άγνωστο tool_access '{raw_ta}' (επιτρέπονται: full, files_only).")
        raw_paths = spec.get("write_paths") if spec.get("write_paths") is not None else (spec.get("files") or [])
        for raw_p in raw_paths:
            if not str(raw_p or "").strip():
                continue
            try:
                norm = normalize_claim_path(ws, str(raw_p))
            except (PermissionError, ValueError, OSError) as exc:
                errors.append(f"Task #{idx + 1}: μη έγκυρη διαδρομή '{raw_p}' ({exc}).")
                continue
            if norm in seen_writes and seen_writes[norm] != idx:
                errors.append(f"Σύγκρουση write_paths στο '{norm}' μεταξύ Task #{seen_writes[norm] + 1} και Task #{idx + 1}.")
            seen_writes[norm] = idx
    return errors


def normalize_claim_path(ws, raw_path: str) -> str:
    """Normalize a declared workspace path to a canonical lowercase posix key."""
    resolved = ws.resolve(str(raw_path or "").strip())
    return ws.relative(resolved).replace("\\", "/").casefold()


class FileClaims:
    """Tracks exclusive file ownership across concurrent subtasks."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._owner: dict[str, str] = {}  # normalized_rel_path -> child_id

    def try_claim(self, child_id: str, paths: list[str] | set[str]) -> bool:
        norm_paths = [str(p).replace("\\", "/").casefold() for p in paths if str(p).strip()]
        with self._lock:
            if any(self._owner.get(p) not in (None, child_id) for p in norm_paths):
                return False
            for p in norm_paths:
                self._owner[p] = child_id
            return True

    def release(self, child_id: str) -> None:
        with self._lock:
            self._owner = {p: o for p, o in self._owner.items() if o != child_id}


def make_declared_write_guard(ws, declared_files: set[str], parent_guard=None):
    """Wrap a workspace write_guard so a child subtask can only write to its declared files."""
    allowed = {normalize_claim_path(ws, f) for f in declared_files if str(f).strip()}

    def guard(path: Path, old_text: str = "", new_text: str = ""):
        rel = ws.relative(path).replace("\\", "/")
        if rel.casefold() not in allowed:
            raise PermissionError(
                f"ΑΠΟΡΡΙΨΗ: δεν δήλωσες το '{rel}' στα files της υποεργασίας."
            )
        if parent_guard is not None:
            return parent_guard(path, old_text, new_text)
        return None

    return guard
