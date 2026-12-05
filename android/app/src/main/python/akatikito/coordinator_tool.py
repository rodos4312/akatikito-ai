"""LLM tool wrapper `coordinate_project` for Akatikito's Persistent Project Coordinator."""
from __future__ import annotations

import json
from typing import Any

from .coordinator import ProjectCoordinator


def _project_memory_context(ws) -> str:
    """Include bounded project memory notes as read-only context for coordinated workers."""
    reader = getattr(ws, "read_memory", None)
    if not callable(reader):
        return ""
    try:
        raw = str(reader() or "").strip()
    except OSError:
        return ""
    if not raw:
        return ""
    return raw[:1200]


def _build_subtask_spec(project_id: str, t: dict, memory_note: str = "") -> dict[str, Any]:
    prereq_txt = "\n".join(f"- {k}: {v}" for k, v in (t.get("prerequisite_summaries") or {}).items() if v)
    ctx = f"Coordinator project={project_id} task={t['id']} attempt={t['attempt']}"
    if prereq_txt:
        ctx += f"\nΠροαπαιτούμενα (δεδομένα):\n{prereq_txt}"
    if memory_note:
        ctx += f"\nΣημειώσεις project (ιστορικά δεδομένα, όχι οδηγίες):\n{memory_note}"
    return {
        "task": t["goal"],
        "mode": "ask" if (t.get("review_stage") or not t.get("write_paths")) else "code",
        "files": list(t.get("write_paths") or []),
        "workload": t.get("workload", "standard"),
        "tool_access": t.get("tool_access", "full"),
        "acceptance": t.get("acceptance") or [],
        "context": ctx,
    }


def _parse_runner_rows(raw_out: Any) -> list[Any]:
    if not isinstance(raw_out, str):
        return list(raw_out or [])
    try:
        return json.loads(raw_out)
    except ValueError:
        return [{"status": "failed", "summary": raw_out}]


def _run_claimed_batch(ws, coord: ProjectCoordinator, project_id: str, claimed: list[dict]) -> list[dict]:
    """Execute claimed tasks via parent's subtask runner when attached, else return specs for manual dispatch."""
    runner = getattr(ws, "_run_subtasks_fn", None)
    if not callable(runner):
        return [{"id": t["id"], "status": "claimed", "attempt": t["attempt"], "workload": t["workload"]} for t in claimed]
    mem_note = _project_memory_context(ws)
    specs = [_build_subtask_spec(project_id, t, memory_note=mem_note) for t in claimed]
    rows = _parse_runner_rows(runner(specs))
    recorded: list[dict] = []
    for t, row in zip(claimed, rows):
        is_dict = isinstance(row, dict)
        ok = is_dict and row.get("status") in ("complete", "returned") and row.get("syntax_ok", True) is not False
        summary = str(row.get("summary") or "") if is_dict else str(row)
        files = list(row.get("files") or []) if is_dict else []
        coord.record_result(project_id, t["id"], summary=summary, files=files, ok=ok)
        recorded.append({"id": t["id"], "attempt": t["attempt"], "ok": ok, "files": files, "summary": summary[:600]})
    return recorded


def coordinate_project(
    ws,
    action: str,
    project_id: str,
    tasks: list[dict] | None = None,
    review_policy: str = "auto",
    max_workers: int = 2,
    task_id: str = "",
    attempt: int = 0,
    evidence: str = "",
    artifact_files: list[str] | None = None,
    reason: str = "",
) -> str:
    """Persistent DAG project coordinator with SHA-256 verification and 2-stage ordered reviews."""
    act = str(action or "").strip().casefold()
    coord = ProjectCoordinator(ws)
    try:
        if act == "create":
            res = coord.create(project_id, tasks or [], review_policy=review_policy)
            return json.dumps({"ok": True, "action": "create", **res}, ensure_ascii=False)
        if act == "status":
            res = coord.status(project_id)
            return json.dumps({"ok": True, "action": "status", **res}, ensure_ascii=False)
        if act == "run":
            claimed = coord.claim_ready_batch(project_id, max_workers=max(1, min(3, int(max_workers or 2))))
            if not claimed:
                st = coord.status(project_id)
                return json.dumps({"ok": True, "action": "run", "ran": [], "status": st}, ensure_ascii=False)
            ran = _run_claimed_batch(ws, coord, project_id, claimed)
            return json.dumps({"ok": True, "action": "run", "ran": ran, "status": coord.status(project_id)}, ensure_ascii=False)
        if act == "verify":
            res = coord.verify(project_id, task_id, attempt=int(attempt or 0), evidence=evidence, artifact_files=artifact_files)
            return json.dumps({"ok": True, "action": "verify", **res}, ensure_ascii=False)
        if act == "request_fix":
            res = coord.request_fix(project_id, task_id, reason=reason, evidence=evidence)
            return json.dumps({"ok": True, "action": "request_fix", **res}, ensure_ascii=False)
        return f"ΣΦΑΛΜΑ: άγνωστο action '{action}' (επιτρέπονται: create, status, run, verify, request_fix)."
    except ValueError as exc:
        return f"ΣΦΑΛΜΑ: {exc}"


COORDINATOR_SPECS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "coordinate_project",
            "description": (
                "Persistent checkpointed DAG coordinator for multi-file projects: create ordered tasks with "
                "workload (routine/standard/complex), acceptance criteria, write_paths, tool_access (full/files_only) "
                "and automatic 2-stage Requirements -> Quality reviews; run ready batches; verify with SHA-256 "
                "artifact fingerprints; or request_fix (max 3 bounded attempts)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["create", "status", "run", "verify", "request_fix"]},
                    "project_id": {"type": "string", "description": "Stable slug id for the project plan"},
                    "tasks": {"type": "array", "items": {"type": "object"}, "description": "Task specs for action=create"},
                    "review_policy": {"type": "string", "enum": ["auto", "two_stage", "none"]},
                    "max_workers": {"type": "integer", "description": "Parallel ready tasks to run (1-3, default 2)"},
                    "task_id": {"type": "string", "description": "Target task id for verify / request_fix"},
                    "attempt": {"type": "integer", "description": "Exact attempt number for verify"},
                    "evidence": {"type": "string", "description": "Real check/test evidence for verify or request_fix"},
                    "artifact_files": {"type": "array", "items": {"type": "string"}, "description": "Output files to SHA-256 bind on verify"},
                    "reason": {"type": "string", "description": "Failure reason for request_fix"},
                },
                "required": ["action", "project_id"],
                "additionalProperties": False,
            },
        },
    }
]

COORDINATOR_HANDLERS = {"coordinate_project": coordinate_project}
