"""Persistent Checkpointed Project Coordinator with Two-Stage Ordered Reviews.

Provides MEU-Coordinator-grade orchestration natively inside Akatikito:
- Atomic DAG checkpoints under `.agent/coordinator/<project_id>.json`,
- Crash recovery (`running` tasks from dead PIDs become `interrupted`, never replayed blindly),
- SHA-256 artifact fingerprints bound to `verify` (file edits auto-invalidate downstream),
- Auto-generated Two-Stage Ordered Independent Reviews (Requirements -> Quality),
- Bounded repairs (`request_fix`, max 3 attempts, complex tier) preserving unrelated verified work.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path
from typing import Any

from .local_store import LOCK, atomic_bytes
from .subtasks import VALID_TOOL_ACCESS, VALID_WORKLOADS, normalize_claim_path

MAX_ATTEMPTS = 3
_SAFE_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$")


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if pid == os.getpid():
        return True
    try:
        from .doctor import _pid_alive as doc_pid_alive
        return bool(doc_pid_alive(pid))
    except (ImportError, OSError):
        return False


def _detect_cycle(tasks_by_id: dict[str, dict]) -> str | None:
    color: dict[str, int] = {}  # 0=unvisited, 1=visiting, 2=done

    def dfs(tid: str) -> bool:
        color[tid] = 1
        for dep in tasks_by_id[tid].get("depends_on", []):
            st = color.get(dep, 0)
            if st == 1 or (st == 0 and dfs(dep)):
                return True
        color[tid] = 2
        return False

    for tid in tasks_by_id:
        if color.get(tid, 0) == 0 and dfs(tid):
            return tid
    return None


def _downstream_counts(tasks: dict[str, dict]) -> dict[str, int]:
    rev: dict[str, list[str]] = {tid: [] for tid in tasks}
    for tid, t in tasks.items():
        for dep in t.get("depends_on", []):
            if dep in rev:
                rev[dep].append(tid)
    counts: dict[str, int] = {}
    for tid in tasks:
        seen, stack = set(), list(rev[tid])
        while stack:
            cur = stack.pop()
            if cur not in seen:
                seen.add(cur)
                stack.extend(rev.get(cur, []))
        counts[tid] = len(seen)
    return counts


def _normalize_acceptance(acc: Any) -> list[str]:
    if not acc:
        return []
    if isinstance(acc, str):
        return [acc.strip()] if acc.strip() else []
    return [str(x).strip() for x in acc if str(x).strip()]


def _normalize_task_spec(ws, raw: dict, review_policy: str) -> dict[str, Any]:
    tid = str(raw.get("id") or "").strip()
    if not _SAFE_ID_RE.match(tid):
        raise ValueError(f"Μη έγκυρο task id: {tid!r}.")
    goal = str(raw.get("goal") or raw.get("task") or "").strip()
    if not goal:
        raise ValueError(f"Το task '{tid}' χρειάζεται goal.")
    wl = str(raw.get("workload") or "standard").strip().casefold()
    if wl not in VALID_WORKLOADS:
        raise ValueError(f"Άγνωστο workload '{wl}' στο task '{tid}'.")
    ta = str(raw.get("tool_access") or "full").strip().casefold()
    if ta not in VALID_TOOL_ACCESS:
        raise ValueError(f"Άγνωστο tool_access '{ta}' στο task '{tid}'.")
    raw_paths = raw.get("write_paths") if raw.get("write_paths") is not None else (raw.get("files") or [])
    norm_paths = sorted({normalize_claim_path(ws, str(p)) for p in raw_paths if str(p).strip()})
    deps = [str(d).strip() for d in (raw.get("depends_on") or []) if str(d).strip()]
    policy = str(raw.get("review_policy") or review_policy or "auto").strip().casefold()
    return {
        "id": tid,
        "goal": goal,
        "workload": wl,
        "tool_access": ta,
        "write_paths": norm_paths,
        "depends_on": deps,
        "acceptance": _normalize_acceptance(raw.get("acceptance")),
        "review_policy": policy,
        "review_stage": "",
        "review_of": "",
        "status": "pending",
        "attempt": 0,
        "owner_pid": 0,
        "summary": "",
        "files": [],
        "artifacts": {},
        "verify_evidence": "",
        "updated_at": time.time(),
    }


def _attach_staged_reviews(tasks: dict[str, dict]) -> None:
    """Auto-generate ordered Requirements -> Quality read-only reviewers for eligible tasks."""
    rewire: dict[str, str] = {}
    additions: dict[str, dict] = {}
    for tid, t in list(tasks.items()):
        pol = t["review_policy"]
        needs_review = (pol == "two_stage") or (pol == "auto" and t["workload"] in ("standard", "complex") and bool(t["write_paths"]))
        if not needs_review:
            continue
        req_id = f"{tid}__req_review"
        qual_id = f"{tid}__qual_review"
        now = time.time()
        additions[req_id] = {
            "id": req_id,
            "goal": (
                f"Requirements Review για '{tid}': έλεγξε αν το παραδοτέο καλύπτει ΟΛΑ τα acceptance criteria "
                f"({'; '.join(t['acceptance']) or 'βασικός στόχος'}). Μην επεξεργαστείς τίποτα. "
                "Κλείσε με APPROVE ή CHANGES_REQUIRED."
            ),
            "workload": "complex",
            "tool_access": "files_only",
            "write_paths": [],
            "depends_on": [tid],
            "acceptance": ["Επαλήθευση κάλυψης απαιτήσεων (APPROVE / CHANGES_REQUIRED)."],
            "review_policy": "none",
            "review_stage": "requirements",
            "review_of": tid,
            "status": "pending",
            "attempt": 0,
            "owner_pid": 0,
            "summary": "",
            "files": [],
            "artifacts": {},
            "verify_evidence": "",
            "updated_at": now,
        }
        additions[qual_id] = {
            "id": qual_id,
            "goal": (
                f"Quality Review για '{tid}': έλεγξε bugs, edge cases, ασφάλεια, συντηρησιμότητα και tests "
                f"στα αρχεία ({', '.join(t['write_paths'])}). Μην επεξεργαστείς τίποτα. "
                "Κλείσε με APPROVE ή CHANGES_REQUIRED."
            ),
            "workload": "complex",
            "tool_access": "files_only",
            "write_paths": [],
            "depends_on": [req_id],
            "acceptance": ["Επαλήθευση ποιότητας, edge cases και tests (APPROVE / CHANGES_REQUIRED)."],
            "review_policy": "none",
            "review_stage": "quality",
            "review_of": tid,
            "status": "pending",
            "attempt": 0,
            "owner_pid": 0,
            "summary": "",
            "files": [],
            "artifacts": {},
            "verify_evidence": "",
            "updated_at": now,
        }
        rewire[tid] = qual_id
    for tid, t in tasks.items():
        t["depends_on"] = [rewire.get(d, d) if d != tid else d for d in t["depends_on"]]
    tasks.update(additions)


class ProjectCoordinator:
    """Atomic, file-backed DAG coordinator stored under `<workspace>/.agent/coordinator/`."""

    def __init__(self, ws) -> None:
        self.ws = ws
        self.dir = Path(ws.root).resolve() / ".agent" / "coordinator"

    def _plan_path(self, project_id: str) -> Path:
        pid = str(project_id or "").strip()
        if not _SAFE_ID_RE.match(pid):
            raise ValueError(f"Μη έγκυρο project_id: {pid!r}.")
        return self.dir / f"{pid}.json"

    def _save(self, project_id: str, data: dict[str, Any]) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        data["updated_at"] = time.time()
        atomic_bytes(self._plan_path(project_id), json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"))

    def _load(self, project_id: str) -> dict[str, Any]:
        path = self._plan_path(project_id)
        if not path.is_file():
            raise ValueError(f"Δεν βρέθηκε coordinator plan '{project_id}'.")
        return json.loads(path.read_text(encoding="utf-8"))

    def create(self, project_id: str, tasks: list[dict], *, review_policy: str = "auto") -> dict[str, Any]:
        if not isinstance(tasks, list) or not tasks:
            raise ValueError("Δώσε τουλάχιστον 1 task για δημιουργία coordinator plan.")
        built: dict[str, dict] = {}
        for raw in tasks:
            norm = _normalize_task_spec(self.ws, raw, review_policy)
            if norm["id"] in built:
                raise ValueError(f"Διπλότυπο task id: '{norm['id']}'.")
            built[norm["id"]] = norm
        for tid, t in built.items():
            for dep in t["depends_on"]:
                if dep not in built:
                    raise ValueError(f"Το task '{tid}' εξαρτάται από άγνωστο task '{dep}'.")
        cyc = _detect_cycle(built)
        if cyc:
            raise ValueError(f"Εντοπίστηκε κύκλος εξαρτήσεων στο task '{cyc}'.")
        _attach_staged_reviews(built)
        plan = {
            "project_id": project_id,
            "workspace": str(self.ws.root),
            "review_policy": review_policy,
            "created_at": time.time(),
            "updated_at": time.time(),
            "tasks": built,
        }
        with LOCK:
            self._save(project_id, plan)
        return self.status(project_id)

    def _reconcile_in_place(self, plan: dict[str, Any], *, pid_check=_pid_alive) -> tuple[list[str], list[str]]:
        """Detect dead-process running tasks -> interrupted, and tampered artifacts -> invalidated."""
        tasks = plan["tasks"]
        interrupted: list[str] = []
        invalidated: list[str] = []
        for tid, t in tasks.items():
            if t["status"] == "running" and not pid_check(int(t.get("owner_pid") or 0)):
                t["status"] = "interrupted"
                t["owner_pid"] = 0
                interrupted.append(tid)
            if t["status"] == "verified" and t.get("artifacts"):
                for rel, expected_sha in t["artifacts"].items():
                    target = self.ws.resolve(rel)
                    if not target.is_file() or _file_sha256(target) != expected_sha:
                        t["status"] = "needs_review"
                        invalidated.append(tid)
                        break
        if invalidated:
            self._cascade_invalidate(tasks, set(invalidated))
        return interrupted, invalidated

    @staticmethod
    def _cascade_invalidate(tasks: dict[str, dict], roots: set[str]) -> None:
        dirty = set(roots)
        changed = True
        while changed:
            changed = False
            for tid, t in tasks.items():
                if tid not in dirty and any(d in dirty for d in t.get("depends_on", [])):
                    if t["status"] in ("verified", "needs_review"):
                        t["status"] = "pending"
                        dirty.add(tid)
                        changed = True

    def status(self, project_id: str, *, pid_check=_pid_alive) -> dict[str, Any]:
        with LOCK:
            plan = self._load(project_id)
            interrupted, invalidated = self._reconcile_in_place(plan, pid_check=pid_check)
            if interrupted or invalidated:
                self._save(project_id, plan)
        tasks = plan["tasks"]
        blockers = _downstream_counts(tasks)
        ready = [
            tid for tid, t in tasks.items()
            if t["status"] == "pending"
            and t["attempt"] < MAX_ATTEMPTS
            and all(tasks[d]["status"] == "verified" for d in t.get("depends_on", []))
        ]
        ready.sort(key=lambda tid: (-blockers.get(tid, 0), tid))
        counts = {st: sum(1 for t in tasks.values() if t["status"] == st) for st in ("pending", "running", "needs_review", "verified", "interrupted", "failed")}
        return {
            "project_id": project_id,
            "workspace": plan["workspace"],
            "counts": counts,
            "ready_ids": ready,
            "interrupted": interrupted,
            "invalidated": invalidated,
            "done": counts["verified"] == len(tasks) and len(tasks) > 0,
            "tasks": tasks,
        }

    def claim_ready_batch(self, project_id: str, *, max_workers: int = 2) -> list[dict[str, Any]]:
        """Atomically claim up to max_workers independent ready tasks with non-overlapping write_paths."""
        with LOCK:
            plan = self._load(project_id)
            self._reconcile_in_place(plan)
            tasks = plan["tasks"]
            blockers = _downstream_counts(tasks)
            ready = [
                tid for tid, t in tasks.items()
                if t["status"] == "pending"
                and t["attempt"] < MAX_ATTEMPTS
                and all(tasks[d]["status"] == "verified" for d in t.get("depends_on", []))
            ]
            ready.sort(key=lambda tid: (-blockers.get(tid, 0), tid))
            claimed: list[dict[str, Any]] = []
            claimed_paths: set[str] = set()
            for tid in ready:
                if len(claimed) >= max(1, int(max_workers)):
                    break
                t = tasks[tid]
                wpaths = set(t.get("write_paths") or ())
                if wpaths & claimed_paths:
                    continue
                claimed_paths.update(wpaths)
                t["status"] = "running"
                t["attempt"] = int(t.get("attempt", 0)) + 1
                t["owner_pid"] = os.getpid()
                t["updated_at"] = time.time()
                prereqs = {d: tasks[d].get("summary", "")[:600] for d in t.get("depends_on", [])}
                claimed.append({**t, "prerequisite_summaries": prereqs})
            if claimed:
                self._save(project_id, plan)
            return claimed

    def record_result(self, project_id: str, task_id: str, *, summary: str, files: list[str] | None = None, ok: bool = True) -> dict[str, Any]:
        with LOCK:
            plan = self._load(project_id)
            t = plan["tasks"].get(task_id)
            if t is None:
                raise ValueError(f"Άγνωστο task '{task_id}'.")
            t["owner_pid"] = 0
            t["summary"] = str(summary or "")[:4000]
            t["files"] = sorted(set(files or []))
            t["status"] = "needs_review" if ok else ("failed" if t["attempt"] >= MAX_ATTEMPTS else "interrupted")
            t["updated_at"] = time.time()
            self._save(project_id, plan)
        return self.status(project_id)

    def verify(self, project_id: str, task_id: str, *, attempt: int, evidence: str, artifact_files: list[str] | None = None) -> dict[str, Any]:
        with LOCK:
            plan = self._load(project_id)
            t = plan["tasks"].get(task_id)
            if t is None:
                raise ValueError(f"Άγνωστο task '{task_id}'.")
            if int(attempt) != int(t.get("attempt", 0)):
                raise ValueError(f"Attempt mismatch για '{task_id}' (αναμενόταν {t.get('attempt')}, δόθηκε {attempt}).")
            if not str(evidence or "").strip():
                raise ValueError("Απαιτείται πραγματικό evidence για verify.")
            fingerprints: dict[str, str] = {}
            declared = set(t.get("write_paths") or ())
            for rel in (artifact_files or []):
                norm = normalize_claim_path(self.ws, rel)
                if declared and norm not in declared:
                    raise ValueError(f"Το artifact '{norm}' είναι εκτός δηλωμένου write_paths του '{task_id}'.")
                target = self.ws.resolve(rel)
                if not target.is_file():
                    raise ValueError(f"Το artifact '{rel}' δεν υπάρχει στον δίσκο.")
                fingerprints[norm] = _file_sha256(target)
            if declared and not fingerprints:
                raise ValueError(f"Το writing task '{task_id}' απαιτεί τουλάχιστον 1 πραγματικό artifact file.")
            t["artifacts"] = fingerprints
            t["verify_evidence"] = str(evidence).strip()[:1000]
            t["status"] = "verified"
            t["updated_at"] = time.time()
            self._save(project_id, plan)
        return self.status(project_id)

    def request_fix(self, project_id: str, task_id: str, *, reason: str, evidence: str = "") -> dict[str, Any]:
        """Reopen a single deliverable for bounded complex repair (max 3 attempts) without disturbing unrelated verified tasks."""
        with LOCK:
            plan = self._load(project_id)
            tasks = plan["tasks"]
            t = tasks.get(task_id)
            if t is None:
                raise ValueError(f"Άγνωστο task '{task_id}'.")
            if int(t.get("attempt", 0)) >= MAX_ATTEMPTS:
                raise ValueError(f"Το task '{task_id}' εξάντλησε το όριο των {MAX_ATTEMPTS} προσπαθειών.")
            t["status"] = "pending"
            t["workload"] = "complex"
            t["owner_pid"] = 0
            note = f"[Repair requested: {str(reason or '').strip()[:400]}" + (f" | {evidence[:300]}" if evidence else "") + "]"
            t["goal"] = t["goal"] + "\n" + note
            t["updated_at"] = time.time()
            for rev_id in (f"{task_id}__req_review", f"{task_id}__qual_review"):
                if rev_id in tasks:
                    tasks[rev_id]["status"] = "pending"
                    tasks[rev_id]["artifacts"] = {}
            self._cascade_invalidate(tasks, {task_id})
            self._save(project_id, plan)
        return self.status(project_id)
