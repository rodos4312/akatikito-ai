"""Unified Isolated Coding Task Engine (`coding_task`):
Impact Graph -> Architect Plan -> Isolated Sandbox (Git Worktree / Folder) -> Coder <-> Reviewer -> SHA-256 Apply/Discard.

Connects Akatikito's RepoMap/dependencies, WorktreeRunner (with non-Git folder fallback),
syntax/test gates, and Independent Reviewer into one clean-room pipeline.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from .audit_log import AuditLog
from .code_engine_orchestrator import (
    parse_review_verdict,
    resolve_worker_route,
    review_answer_text,
    verify_worker_writes_syntax,
)
from .dependencies import dependants as compute_dependants, edges as compute_edges
from .repair import RepairState
from .repo_map import RepoMap
from .review_rules import evaluate_review_rules
from .subtasks import CHILD_FORBIDDEN_TOOLS
from .workspace import Workspace
from .worktree_runner import create_isolated_sandbox, restore_sandbox

DEFAULT_MAX_REPAIRS = 2
MAX_REPAIRS_CAP = 3
IMPACT_BUDGET_CHARS = 4200
DIFF_REVIEW_BUDGET = 4200
REVIEWER_MAX_STEPS = 4
CODER_MAX_STEPS = 30
_WORD_RE = re.compile(r"[A-Za-zΑ-Ωα-ω0-9_./-]{3,}")
_BG_POOL_LOCK = threading.Lock()
_BG_POOL: ThreadPoolExecutor | None = None


def _get_bg_pool() -> ThreadPoolExecutor:
    global _BG_POOL
    with _BG_POOL_LOCK:
        if _BG_POOL is None:
            _BG_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="akatikito-bg-ct")
        return _BG_POOL


def _tasks_dir(root: Path) -> Path:
    d = Path(root).resolve() / ".agent" / "coding_tasks"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _task_file(root: Path, task_id: str) -> Path:
    safe_id = re.sub(r"[^a-zA-Z0-9_-]", "", str(task_id or ""))[:48]
    if not safe_id:
        raise ValueError("Μη έγκυρο coding task_id.")
    return _tasks_dir(root) / f"{safe_id}.json"


def _save_record(root: Path, record: dict[str, Any]) -> None:
    path = _task_file(root, record["task_id"])
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _load_record(root: Path, task_id: str) -> dict[str, Any] | None:
    try:
        path = _task_file(root, task_id)
    except ValueError:
        return None
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _public_view(record: dict[str, Any], notice: str = "") -> dict[str, Any]:
    keys = (
        "task_id", "stage", "sandbox_kind", "worktree_path", "description",
        "plan", "attempts", "changed_files", "diff_bytes", "fingerprint",
        "syntax_ok", "test_ok", "review", "stop_reason", "applied_files", "error",
    )
    out = {k: record[k] for k in keys if k in record}
    if notice:
        out["notice"] = notice
    return out


def _score_entry(rel: str, symbols: list[str], query_tokens: set[str], explicit: set[str]) -> int:
    if rel in explicit:
        return 1000
    low_rel = rel.casefold()
    sym_blob = " ".join(symbols).casefold()
    score = 0
    for tok in query_tokens:
        if tok in low_rel:
            score += 6
        elif tok in sym_blob:
            score += 3
    return score


def _select_focus_files(
    entries: list[tuple[str, list[str], list[str]]],
    tokens: set[str],
    explicit_norm: set[str],
) -> tuple[list[str], dict[str, list[str]]]:
    scored = sorted(
        ((_score_entry(rel, syms, tokens, explicit_norm), rel, syms) for rel, syms, _ in entries),
        key=lambda item: (-item[0], item[1]),
    )
    focus = [rel for sc, rel, _ in scored if sc > 0][:12] or [rel for _, rel, _ in scored[:8]]
    for exp in sorted(explicit_norm):
        if exp not in focus:
            focus.insert(0, exp)
    return focus[:14], {rel: syms for _, rel, syms in scored}


def _format_impact_lines(
    entries_count: int,
    risk: str,
    focus: list[str],
    sym_lookup: dict[str, list[str]],
    fwd_map: dict[str, list[str]],
    rev_map: dict[str, str],
) -> str:
    lines = [f"Indexed files: {entries_count} · Risk: {risk}"]
    for rel in focus:
        syms = ", ".join((sym_lookup.get(rel) or [])[:8]) or "—"
        deps = ", ".join((fwd_map.get(rel) or [])[:5]) or "—"
        rdep = rev_map.get(rel, "—")
        lines.append(f"- {rel} | symbols: {syms} | imports: {deps} | dependants: {rdep}")
    return "\n".join(lines)[:IMPACT_BUDGET_CHARS]


def build_impact_and_plan(
    root: Path, description: str, explicit_files: list[str] | None = None
) -> tuple[dict[str, Any], str]:
    """Scan RepoMap & import graph once; return (architect_plan, shared_impact_context)."""
    explicit_norm = {
        str(f).replace("\\", "/").lstrip("./")
        for f in (explicit_files or ())
        if str(f).strip()
    }
    tokens = {m.group(0).casefold() for m in _WORD_RE.finditer(description or "")}
    rmap = RepoMap(root)
    rmap.render()
    entries = [
        (rel, list(row.get("symbols") or []), list(row.get("refs") or []))
        for rel, row in sorted(rmap.cache.items())
    ]
    rev_map = compute_dependants(entries, shown=5)
    fwd_map: dict[str, list[str]] = {}
    for src, dst in sorted(compute_edges(entries)):
        fwd_map.setdefault(src, []).append(dst)

    focus, sym_lookup = _select_focus_files(entries, tokens, explicit_norm)
    rev_hits = {rel: rev_map[rel] for rel in focus if rel in rev_map}
    risk = "high" if (len(focus) >= 6 or len(rev_hits) >= 4) else ("medium" if (len(focus) >= 3 or rev_hits) else "low")
    plan = {
        "target_files": focus,
        "reverse_dependants": rev_hits,
        "indexed_files": len(entries),
        "risk": risk,
    }
    return plan, _format_impact_lines(len(entries), risk, focus, sym_lookup, fwd_map, rev_map)


def _pick_coder_route(parent: Any) -> tuple[str, str, str]:
    route = resolve_worker_route(parent, "code", workload="complex")
    cfg = parent.config
    if (
        "api.deepseek.com" in (route[1] or "").casefold()
        and route[0].strip().casefold() == "deepseek-reasoner"
        and not str(getattr(cfg, "smart_model", "") or "").strip()
        and not str(getattr(cfg, "fast_model", "") or "").strip()
    ):
        # DeepSeek dual-model pattern: fast V3 Coder + R1 Independent Reviewer on same endpoint.
        return ("deepseek-chat", route[1], route[2])
    return route


def _pick_reviewer_route(parent: Any, coder_route: tuple[str, str, str]) -> tuple[str, str, str]:
    rev_route = resolve_worker_route(parent, "ask", workload="review")
    if rev_route[0] != coder_route[0]:
        return rev_route
    alt_fast = resolve_worker_route(parent, "ask", workload="routine")
    if alt_fast[0] and alt_fast[0] != coder_route[0]:
        return alt_fast
    if "api.deepseek.com" in (coder_route[1] or "").casefold() and coder_route[0].strip().casefold() == "deepseek-chat":
        return ("deepseek-reasoner", coder_route[1], coder_route[2])
    return rev_route


def _spawn_sandbox_agent(
    parent: Any,
    sandbox_root: Path,
    *,
    mode: str,
    route: tuple[str, str, str],
    max_steps: int,
    extra_instructions: str,
):
    from . import agent as agent_mod

    m_name, m_url, m_key = route
    child_cfg = replace(
        parent.config,
        model=m_name,
        base_url=m_url,
        api_key=m_key,
        max_steps=max_steps,
        auto_mode=True,
        checkpoints=False,
        auto_model_review=False,
        fast_model="",
        smart_model="",
        fast_base_url="",
        fast_api_key="",
        smart_base_url="",
        smart_api_key="",
    )
    model_cls = agent_mod.OpenAIModel
    child_model = model_cls(child_cfg) if type(parent.model) is model_cls else parent.model
    child = agent_mod.Akatikito(str(sandbox_root), child_cfg, child_model)
    child._child_depth = 1
    parent_ceiling = set(getattr(parent, "capability_ceiling", None) or ())
    forbidden = CHILD_FORBIDDEN_TOOLS | {"coding_task"}
    child.capability_ceiling = (parent_ceiling - forbidden) if parent_ceiling else None
    child.mode = mode
    child._manual_mode = True
    child._shared_command_lock = getattr(parent, "_command_lock", None)
    child.repair = RepairState(child.ws)
    child.ws.write_guard = child.repair.guard
    for attr in ("command_guard", "external_guard", "command_env"):
        if hasattr(parent.ws, attr):
            setattr(child.ws, attr, getattr(parent.ws, attr))
    child.runtime_instructions = f"{getattr(parent, 'runtime_instructions', '')}\n{extra_instructions}".strip()
    return child


def _account_child_tokens(parent: Any, child: Any) -> None:
    usage = getattr(child, "usage", None) or {}
    used = int(usage.get("input", 0) or 0) + int(usage.get("output", 0) or 0)
    if used > 0 and hasattr(parent, "_subtask_tokens_used"):
        parent._subtask_tokens_used = int(getattr(parent, "_subtask_tokens_used", 0) or 0) + used


def _run_sandbox_tests(sandbox_root: Path, test_cmd: str, parent: Any) -> tuple[bool, str]:
    cmd = str(test_cmd or "").strip()
    if not cmd:
        return True, ""
    ws = Workspace(str(sandbox_root))
    for attr in ("command_guard", "command_env"):
        if hasattr(parent.ws, attr):
            setattr(ws, attr, getattr(parent.ws, attr))
    out = ws.run_command(cmd, timeout=90)
    ok = str(out).startswith("returncode=0")
    return ok, str(out)[:1500]


def _run_isolated_reviewer(
    parent: Any,
    sandbox_root: Path,
    description: str,
    changed_files: list[str],
    diff_text: str,
    verify_note: str,
    coder_route: tuple[str, str, str],
) -> dict[str, Any]:
    rules_verdict = evaluate_review_rules(sandbox_root, changed_files, goal=description)
    rev_route = _pick_reviewer_route(parent, coder_route)
    clipped_diff = diff_text[:DIFF_REVIEW_BUDGET]
    if len(diff_text) > DIFF_REVIEW_BUDGET:
        clipped_diff += "\n... [diff truncated; use read_file if needed]"
    prompt = (
        f"Independent Code Review για τον στόχο:\n{description[:500]}\n\n"
        f"Αλλαγμένα αρχεία ({len(changed_files)}): {', '.join(changed_files[:12])}\n"
        f"Έλεγχοι: {verify_note or 'syntax OK'}\n\n"
        f"Unified Diff:\n{clipped_diff}\n\n"
        "Έλεγξε με καθαρό μάτι για bugs, regressions, σπασμένα imports/dependants και ασφάλεια. "
        "Μην τροποποιήσεις τίποτα. Απάντησε ΑΥΣΤΗΡΑ με πρώτη γραμμή 'APPROVE' ή 'CHANGES_REQUIRED:' και bullets."
    )
    reviewer = _spawn_sandbox_agent(
        parent,
        sandbox_root,
        mode="ask",
        route=rev_route,
        max_steps=REVIEWER_MAX_STEPS,
        extra_instructions="Είσαι Ανεξάρτητος Κριτής Κώδικα (Read-Only). Κρίνε αυστηρά και αντικειμενικά.",
    )
    raw = reviewer.chat(prompt)
    _account_child_tokens(parent, reviewer)
    llm_verdict = parse_review_verdict(review_answer_text(raw))
    rules_ok = bool(rules_verdict.get("approved"))
    llm_ok = bool(llm_verdict.get("approved"))
    approved = rules_ok and llm_ok
    actionable: list[str] = []
    if not rules_ok:
        actionable.extend(str(x).strip() for x in (rules_verdict.get("issues") or []) if str(x).strip())
    if not llm_ok:
        actionable.extend(str(x).strip() for x in (llm_verdict.get("issues") or []) if str(x).strip())
    return {
        "approved": approved,
        "verdict": "approve" if approved else "changes_required",
        "issues": list(dict.fromkeys(actionable)),
        "advisories": list(rules_verdict.get("issues") or []) if rules_ok else [],
        "reviewer_model": rev_route[0],
    }


def _build_coder_prompt(
    description: str,
    impact_text: str,
    explicit_files: list[str],
    attempt: int,
    repair_issues: list[str],
) -> str:
    files_line = f"\nΕστίαση αρχείων: {', '.join(explicit_files[:12])}" if explicit_files else ""
    if attempt == 0:
        return (
            f"Στόχος υλοποίησης:\n{description}{files_line}\n\n"
            f"Χάρτης Εξαρτήσεων & Impact Graph (μην ξανασκανάρεις άσκοπα όλο το project):\n{impact_text}\n\n"
            "Υλοποίησε ολοκληρωμένα και καθαρά τις αλλαγές μέσα σε αυτό το απομονωμένο worktree, "
            "χρησιμοποιώντας παράλληλες αναγνώσεις/εγγραφές όπου ταιριάζει, και επέστρεψε σύντομη σύνοψη."
        )
    bullets = "\n".join(f"- {it}" for it in repair_issues[:8])
    return (
        f"Επιδιόρθωση #{attempt} για τον στόχο:\n{description}\n\n"
        f"Ευρήματα ελέγχου / Independent Reviewer που ΠΡΕΠΕΙ να διορθωθούν:\n{bullets}\n\n"
        "Διόρθωσε στοχευμένα τα παραπάνω ζητήματα χωρίς να χαλάσεις τις υπόλοιπες αλλαγές."
    )


def _run_repair_attempts(
    agent: Any,
    sandbox: Any,
    desc: str,
    impact_text: str,
    files: list[str] | None,
    coder_route: tuple[str, str, str],
    eff_test_cmd: str,
    repairs_cap: int,
) -> tuple[list[dict[str, Any]], bool, bool, dict[str, Any], str]:
    attempts_log: list[dict[str, Any]] = []
    repair_issues: list[str] = []
    prev_fp = ""
    stop_reason = "repairs_exhausted"
    syntax_ok = False
    test_ok = True
    review: dict[str, Any] = {"approved": False, "issues": []}

    for attempt in range(repairs_cap + 1):
        coder = _spawn_sandbox_agent(
            agent,
            sandbox.worktree_path,
            mode="code",
            route=coder_route,
            max_steps=CODER_MAX_STEPS,
            extra_instructions="Δουλεύεις σε απομονωμένο worktree. Μην κάνεις git commit/push.",
        )
        coder_reply = coder.chat(_build_coder_prompt(desc, impact_text, list(files or ()), attempt, repair_issues))
        _account_child_tokens(agent, coder)

        summary = sandbox.diff_summary()
        changed = summary["changed_files"]
        fp = summary["fingerprint"]
        if not changed:
            attempts_log.append({"attempt": attempt, "changed_files": [], "status": "no_changes", "reply": str(coder_reply)[:400]})
            return attempts_log, False, True, review, "no_changes_produced"
        if attempt > 0 and fp == prev_fp:
            attempts_log.append({"attempt": attempt, "changed_files": changed, "fingerprint": fp[:12], "status": "no_progress"})
            return attempts_log, syntax_ok, test_ok, review, "no_progress_repeated_diff"
        prev_fp = fp

        syntax_ok, syntax_errs = verify_worker_writes_syntax(Workspace(str(sandbox.worktree_path)), changed)
        if not syntax_ok:
            repair_issues = [f"Σφάλμα σύνταξης: {e}" for e in syntax_errs]
            attempts_log.append({"attempt": attempt, "changed_files": changed, "syntax_ok": False, "issues": repair_issues})
            continue

        test_ok, test_out = _run_sandbox_tests(sandbox.worktree_path, eff_test_cmd, agent)
        if not test_ok:
            repair_issues = [f"Αποτυχία test command (`{eff_test_cmd}`):\n{test_out[:600]}"]
            attempts_log.append({"attempt": attempt, "changed_files": changed, "syntax_ok": True, "test_ok": False, "issues": repair_issues})
            continue

        review = _run_isolated_reviewer(
            agent, sandbox.worktree_path, desc, changed, sandbox.diff_patch(), test_out[:300], coder_route
        )
        attempts_log.append({
            "attempt": attempt,
            "changed_files": changed,
            "fingerprint": fp[:12],
            "syntax_ok": True,
            "test_ok": True,
            "review_approved": bool(review.get("approved")),
            "issues": list(review.get("issues") or [])[:6],
        })
        if review.get("approved"):
            return attempts_log, True, True, review, "review_passed"
        repair_issues = list(review.get("issues") or [])
        if not repair_issues:
            return attempts_log, True, True, review, "review_no_actionable_issues"
    return attempts_log, syntax_ok, test_ok, review, stop_reason


def _execute_start(
    agent: Any,
    description: str,
    files: list[str] | None,
    test_command: str,
    max_repairs: int,
    *,
    preset_task_id: str = "",
) -> dict[str, Any]:
    desc = str(description or "").strip()
    if not desc:
        return {"ok": False, "error": "Δώσε περιγραφή εργασίας (`description`) για το coding_task."}
    root = Path(agent.ws.root).resolve()
    task_id = preset_task_id or f"ct-{int(time.time())}-{uuid.uuid4().hex[:6]}"
    plan, impact_text = build_impact_and_plan(root, desc, files)
    sandbox, err = create_isolated_sandbox(root, label=task_id)
    if sandbox is None:
        return {"ok": False, "error": err or "Αποτυχία δημιουργίας απομονωμένου sandbox."}

    coder_route = _pick_coder_route(agent)
    eff_test_cmd = str(test_command or getattr(agent.config, "verify_command", "") or "").strip()
    repairs_cap = max(0, min(MAX_REPAIRS_CAP, int(max_repairs)))
    attempts_log, final_syntax_ok, final_test_ok, final_review, stop_reason = _run_repair_attempts(
        agent, sandbox, desc, impact_text, files, coder_route, eff_test_cmd, repairs_cap
    )

    final_summary = sandbox.diff_summary()
    ready = bool(final_summary["changed_files"]) and final_syntax_ok and final_test_ok
    stage = "awaiting_apply" if ready else "needs_attention"
    record = {
        "task_id": task_id,
        "stage": stage,
        "sandbox_kind": sandbox.kind,
        "worktree_path": str(sandbox.worktree_path),
        "sandbox_meta": sandbox.to_dict(),
        "description": desc,
        "plan": plan,
        "coder_model": coder_route[0],
        "attempts": attempts_log,
        "changed_files": final_summary["changed_files"],
        "diff_bytes": final_summary["diff_bytes"],
        "fingerprint": final_summary["fingerprint"],
        "syntax_ok": final_syntax_ok,
        "test_ok": final_test_ok,
        "review": final_review,
        "stop_reason": stop_reason,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    _save_record(root, record)
    notice = (
        f"Ο κύριος φάκελος έμεινε άθικτος. Παρουσίασε τα αλλαγμένα αρχεία και τον έλεγχο, "
        f"και κάλεσε coding_task(action='apply', task_id='{task_id}', fingerprint='{record['fingerprint']}') "
        f"για εφαρμογή ή action='discard' για απόρριψη."
        if stage == "awaiting_apply"
        else "Η εργασία στο απομονωμένο sandbox δεν πέρασε όλους τους ελέγχους· ο κύριος φάκελος δεν αγγίχτηκε."
    )
    return {"ok": True, **_public_view(record, notice=notice)}


def _execute_start_background(
    agent: Any,
    description: str,
    files: list[str] | None,
    test_command: str,
    max_repairs: int,
) -> dict[str, Any]:
    desc = str(description or "").strip()
    if not desc:
        return {"ok": False, "error": "Δώσε περιγραφή εργασίας (`description`) για το coding_task."}
    root = Path(agent.ws.root).resolve()
    task_id = f"ct-{int(time.time())}-{uuid.uuid4().hex[:6]}"
    initial = {
        "task_id": task_id,
        "stage": "running_background",
        "background": True,
        "description": desc,
        "changed_files": [],
        "fingerprint": "",
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    _save_record(root, initial)

    def _worker() -> None:
        try:
            res = _execute_start(agent, desc, files, test_command, max_repairs, preset_task_id=task_id)
            if not res.get("ok"):
                failed = dict(initial, stage="failed", error=str(res.get("error") or "Αποτυχία background task"))
                _save_record(root, failed)
        except (OSError, RuntimeError, ValueError) as exc:
            _save_record(root, dict(initial, stage="failed", error=str(exc)))
        if hasattr(agent, "events"):
            rec_now = _load_record(root, task_id) or initial
            agent.events.emit("coding_task_done", task_id=task_id, stage=rec_now.get("stage", "done"))

    _get_bg_pool().submit(_worker)
    return {
        "ok": True,
        "task_id": task_id,
        "stage": "running_background",
        "background": True,
        "description": desc,
        "notice": (
            f"Το coding_task `{task_id}` ξεκίνησε ασύγχρονα στο παρασκήνιο. "
            "Μπορείς να συνεχίσεις κανονικά τη συνομιλία και να ελέγξεις την πορεία με coding_task(action='status') "
            "ή από την καρτέλα Agents του Auxiliary Pane."
        ),
    }


def list_coding_tasks_snapshot(root: Path, limit: int = 12) -> list[dict[str, Any]]:
    """Return full summary rows of recent coding tasks for `/api/ag/agents-state`."""
    tdir = _tasks_dir(root)
    items: list[dict[str, Any]] = []
    for p in sorted(tdir.glob("ct-*.json"), reverse=True)[:limit]:
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                items.append({
                    "task_id": d.get("task_id", ""),
                    "stage": d.get("stage", ""),
                    "sandbox_kind": d.get("sandbox_kind", ""),
                    "description": str(d.get("description") or "")[:140],
                    "changed_files": list(d.get("changed_files") or []),
                    "fingerprint": str(d.get("fingerprint") or ""),
                    "syntax_ok": d.get("syntax_ok"),
                    "test_ok": d.get("test_ok"),
                    "review_approved": bool((d.get("review") or {}).get("approved")),
                    "error": str(d.get("error") or ""),
                })
        except (OSError, ValueError):
            continue
    return items


def _execute_status(root: Path, task_id: str) -> dict[str, Any]:
    if not str(task_id or "").strip():
        return {"ok": True, "tasks": list_coding_tasks_snapshot(root, limit=15)}
    rec = _load_record(root, task_id)
    if rec is None:
        return {"ok": False, "error": f"Δεν βρέθηκε coding_task με id '{task_id}'."}
    return {"ok": True, **_public_view(rec)}


def _execute_apply(agent: Any, root: Path, task_id: str, fingerprint: str) -> dict[str, Any]:
    rec = _load_record(root, task_id)
    if rec is None:
        return {"ok": False, "error": f"Δεν βρέθηκε coding_task με id '{task_id}'."}
    if rec.get("stage") not in ("awaiting_apply", "needs_attention"):
        return {"ok": False, "error": f"Το coding_task '{task_id}' είναι ήδη σε κατάσταση '{rec.get('stage')}'."}
    expected_fp = str(fingerprint or rec.get("fingerprint") or "").strip()
    if expected_fp != rec.get("fingerprint"):
        return {
            "ok": False,
            "error": "Fingerprint mismatch με το εγκεκριμένο review snapshot.",
            "expected_fingerprint": rec.get("fingerprint"),
        }
    sandbox = restore_sandbox(rec.get("sandbox_meta") or {})
    if sandbox is None:
        return {"ok": False, "error": "Το απομονωμένο worktree δεν υπάρχει πλέον στον δίσκο."}
    applied = sandbox.apply_to_parent(expected_fp)
    if not applied.get("ok"):
        return applied
    sandbox.cleanup()
    applied_list = list(applied.get("applied_files") or [])
    rec["stage"] = "applied"
    rec["applied_files"] = applied_list
    _save_record(root, rec)
    if hasattr(agent, "_task_writes") and isinstance(agent._task_writes, set):
        agent._task_writes.update(applied_list)
    if hasattr(agent, "events"):
        for rel in applied_list:
            agent.events.emit("file", path=rel, action="τροποποιήθηκε")
    audit_ok = True
    try:
        AuditLog(root).record(
            "coding_task_apply",
            tool="coding_task",
            status="ok",
            paths=applied_list,
            summary=f"Applied {task_id} ({expected_fp[:12]})",
        )
    except (OSError, ValueError, TypeError):
        audit_ok = False
    view = _public_view(rec, notice="Οι αλλαγές εφαρμόστηκαν με επαλήθευση SHA-256 και το προσωρινό worktree καθαρίστηκε.")
    view["audit_logged"] = audit_ok
    return {"ok": True, **view}


def _execute_discard(root: Path, task_id: str) -> dict[str, Any]:
    rec = _load_record(root, task_id)
    if rec is None:
        return {"ok": False, "error": f"Δεν βρέθηκε coding_task με id '{task_id}'."}
    sandbox = restore_sandbox(rec.get("sandbox_meta") or {})
    if sandbox is not None:
        sandbox.cleanup()
    rec["stage"] = "discarded"
    _save_record(root, rec)
    return {"ok": True, **_public_view(rec, notice="Το απομονωμένο worktree διαγράφηκε χωρίς καμία αλλαγή στον κύριο φάκελο.")}


def run_coding_task(
    agent: Any,
    action: str = "start",
    description: str = "",
    files: list[str] | None = None,
    task_id: str = "",
    fingerprint: str = "",
    test_command: str = "",
    max_repairs: int = DEFAULT_MAX_REPAIRS,
    background: bool = False,
) -> str:
    """Entry point for the `coding_task` special tool."""
    act = str(action or "").strip().casefold()
    root = Path(agent.ws.root).resolve()
    if act == "start":
        res = (
            _execute_start_background(agent, description, files, test_command, max_repairs)
            if background
            else _execute_start(agent, description, files, test_command, max_repairs)
        )
    elif act == "status":
        res = _execute_status(root, task_id)
    elif act == "apply":
        res = _execute_apply(agent, root, task_id, fingerprint)
    elif act == "discard":
        res = _execute_discard(root, task_id)
    else:
        res = {"ok": False, "error": f"Άγνωστο action '{action}' (επιτρέπονται: start, status, apply, discard)."}
    if not res.get("ok"):
        return f"ΣΦΑΛΜΑ: {res.get('error', 'Αποτυχία coding_task')}"
    return json.dumps(res, ensure_ascii=False)


CODING_TASK_SPECS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "coding_task",
            "description": (
                "Isolated multi-stage Coding Engine task (Impact Graph -> Plan -> Isolated Git Worktree / "
                "Folder Sandbox -> Coder <-> Independent Reviewer repair loop -> SHA-256 verified apply/discard). "
                "Works on both Git repos and plain non-Git folders while keeping the parent workspace untouched until apply."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["start", "status", "apply", "discard"],
                        "description": "Lifecycle action: start isolated task, check status, apply SHA-256 verified diff, or discard sandbox",
                    },
                    "description": {
                        "type": "string",
                        "description": "Complete coding goal and requirements (required for action='start')",
                    },
                    "files": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Optional explicit target relative file paths",
                    },
                    "task_id": {
                        "type": "string",
                        "description": "Coding task id (ct-...) for status, apply, or discard",
                    },
                    "fingerprint": {
                        "type": "string",
                        "description": "Expected 64-hex SHA-256 diff fingerprint for action='apply'",
                    },
                    "test_command": {
                        "type": "string",
                        "description": "Optional verification command to run inside the isolated sandbox",
                    },
                    "max_repairs": {
                        "type": "integer",
                        "description": "Max automatic Coder<->Reviewer repair passes (0-3, default 2)",
                    },
                    "background": {
                        "type": "boolean",
                        "description": "Run asynchronously in the background and return task_id immediately without blocking chat",
                    },
                },
                "required": ["action"],
                "additionalProperties": False,
            },
        },
    }
]
