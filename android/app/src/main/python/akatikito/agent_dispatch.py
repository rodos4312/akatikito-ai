"""Single tool-call dispatch, guards, policy checks, and post-call accounting."""
from __future__ import annotations

import json
import time

from . import modes
from .audit_log import AuditLog
from .editing import EditResult
from .execution import arguments as call_arguments, mutation_paths
from .injection_guard import guard_untrusted_text
from .mcp_resources import RESOURCE_TOOL_NAMES
from .profile import topic_key
from .project_profiles import ProjectProfiles
from .project_focus import focus_search
from .read_widening import WIDEN_NOTE, widen_sliced_read
from .repair import FILTER_NOTE, is_filtered_test, is_test_command, strip_output_filter
from .tools import validate_arguments

LEARNING_TOOLS = ("propose_memory", "propose_skill", "patch_skill")
UNTRUSTED_SOURCES = {
    "web_search", "web_fetch", "browser_fetch", "web_news", "youtube_transcript", "read_document", "email_summary",
}
ASSISTANT_TEXT_EXTS = (".md", ".txt", ".csv", ".json")
ASSISTANT_DOC_TOOLS = ("create_word_document", "create_excel_sheet", "create_pdf_document")
ERROR_PREFIXES = ("ΣΦΑΛΜΑ", "ΑΠΟΡΡΙΨΗ", "ΑΠΟΤΡΟΠΗ")


def _safe_audit(root, event_type: str, **kwargs) -> bool:
    try:
        AuditLog(root).record(event_type, **kwargs)
        return True
    except (OSError, ValueError, TypeError):
        return False


def _handle_set_mode(agent, args: dict, turn_tools: set[str]) -> str:
    target = args.get("mode") or args.get("name") or ""
    req_tools = agent._filter_disabled_tools(set(modes.allowed_tools(target))) if target in modes.MODES else set()
    ok = target in modes.MODES and req_tools <= turn_tools
    if agent.repair.pending and target not in ("code", "debug"):
        ok = False
    if ok:
        agent._set_mode(target, reason="πρόταση μοντέλου")
        return f"Λειτουργία: {modes.label(agent.mode)}"
    return "ΑΠΟΡΡΙΨΗ: η λειτουργία υπερβαίνει την εργασία ή αφήνει εκκρεμή διόρθωση tests."


def _handle_recall_context(agent, args: dict, _turn_tools: set[str]) -> str:
    page = agent.context.request_recall(**args)
    if page.get("blocked"):
        return agent.activity.block(page["text"])
    return agent.context.recall_text(page)


def _handle_record_diagnosis(agent, args: dict, _turn_tools: set[str]) -> str:
    result = agent.repair.diagnose(**args)
    if result.startswith("ΔΙΑΓΝΩΣΗ"):
        agent.events.emit("repair", phase="diagnosis", text=args["cause"], paths=args["paths"])
    return result


def _handle_plan_task(agent, args: dict, _turn_tools: set[str]) -> str:
    from .task_plan import confirm_task_plan

    plan = confirm_task_plan(agent, files=args.get("files"), symbols=args.get("symbols"))
    return (
        f"ΠΛΑΝΟ ΕΠΙΒΕΒΑΙΩΘΗΚΕ: {len(plan['files'])} αρχεία "
        f"({', '.join(plan['files'][:6]) or '—'}), "
        f"{len(plan['symbols'])} σύμβολα ({', '.join(plan['symbols'][:6]) or '—'})."
    )


def _handle_bridge_call(agent, args: dict, turn_tools: set[str], dispatch_fn) -> tuple[str, bool]:
    target = str(args.get("call") or "").strip()
    if not target:
        return "ΣΦΑΛΜΑ: λείπει το όνομα εργαλείου (call) για το tool_search.", False
    if target == "tool_search":
        return "ΑΠΟΡΡΙΨΗ: δεν επιτρέπεται αναδρομική κλήση του «tool_search» μέσω call=.", False
    raw_inner = args.get("arguments")
    if raw_inner is None:
        inner_args: dict = {}
    elif isinstance(raw_inner, dict):
        inner_args = raw_inner
    elif isinstance(raw_inner, str):
        try:
            parsed = json.loads(raw_inner) if raw_inner.strip() else {}
        except ValueError as exc:
            return f"ΣΦΑΛΜΑ: μη έγκυρο JSON στα arguments του bridge: {exc}", False
        if not isinstance(parsed, dict):
            return "ΣΦΑΛΜΑ: τα arguments του bridge πρέπει να είναι JSON object.", False
        inner_args = parsed
    else:
        return "ΣΦΑΛΜΑ: τα arguments του bridge πρέπει να είναι JSON object.", False
    from .tool_search import resolve_tool_alias

    target, resolved_args = resolve_tool_alias(target, inner_args)
    return execute_call(
        agent,
        {"name": target, "arguments": json.dumps(resolved_args, ensure_ascii=False)},
        turn_tools,
        dispatch_fn,
    )


def _handle_vision_analyze(agent, args: dict, _turn_tools=None) -> str:
    from .vision_tools import vision_analyze_tool

    return vision_analyze_tool(agent, **args)


def _handle_coding_task(agent, args: dict, _turn_tools=None) -> str:
    from .coding_task_engine import run_coding_task

    return run_coding_task(agent, **args)


SPECIAL_HANDLERS = {
    "run_subtask": lambda agent, args, _t: agent._run_subtask(**args),
    "run_subtasks": lambda agent, args, _t: agent._run_subtasks(**args),
    "coding_task": _handle_coding_task,
    "complete_task": lambda agent, args, _t: agent._accept_completion(args),
    "plan_task": _handle_plan_task,
    "set_mode": _handle_set_mode,
    "recall_context": _handle_recall_context,
    "record_diagnosis": _handle_record_diagnosis,
    "vision_analyze": _handle_vision_analyze,
}


def _check_learning_quota(agent, name: str, args: dict) -> tuple[tuple[str, str] | None, str | None]:
    if name not in LEARNING_TOOLS:
        return None, None
    proposals = getattr(agent, "_learning_proposals", set())
    kind_group = "skill" if name in ("propose_skill", "patch_skill") else "memory"
    key = (kind_group, topic_key(args.get("topic") or args.get("name") or ""))
    if key in proposals:
        return key, agent.activity.block("Η πρόταση καταγράφηκε ήδη ή έφτασε το όριο αυτού του αιτήματος.")
    if kind_group == "skill" and bool(getattr(agent.ws, "auto_learn_skills", False)):
        return key, None
    limit = 1 if kind_group == "skill" else 3
    if sum(k[0] == kind_group for k in proposals) >= limit:
        return key, agent.activity.block("Η πρόταση καταγράφηκε ήδη ή έφτασε το όριο αυτού του αιτήματος.")
    return key, None


def _target_paths(args: dict) -> list[str]:
    if isinstance(args.get("files"), list):
        return [item.get("path", "") if isinstance(item, dict) else str(item) for item in args.get("files", [])]
    return [args.get("path", "")]


def _has_hidden_part(agent, path) -> bool:
    try:
        parts = path.relative_to(agent.ws.root).parts
    except ValueError:
        parts = (path.name,)
    return any(part.startswith(".") for part in parts)


def _check_mode_write_policy(agent, name: str, args: dict) -> str | None:
    targets = _target_paths(args)
    if agent.mode == "architect" and name in ("write_file", "edit_file"):
        if any(agent.ws.resolve(path) != agent.ws.root / "PLAN.md" for path in targets):
            return "ΑΠΟΡΡΙΨΗ: ο Αρχιτέκτονας γράφει μόνο το PLAN.md."
        return None
    if agent.mode != "assistant":
        return None
    if name in ("write_file", "edit_file", "convert_data_file"):
        check_targets = [args.get("output_path", "")] if name == "convert_data_file" else targets
        for target in check_targets:
            if not target:
                continue
            path = agent.ws.resolve(target)
            if path.suffix.lower() not in ASSISTANT_TEXT_EXTS or _has_hidden_part(agent, path):
                return "ΑΠΟΡΡΙΨΗ: ο Βοηθός γράφει μόνο απλά έγγραφα στον φάκελο project."
    elif name in ASSISTANT_DOC_TOOLS:
        for target in targets:
            if target and _has_hidden_part(agent, agent.ws.resolve(target)):
                return "ΑΠΟΡΡΙΨΗ: ο Βοηθός δεν γράφει σε κρυφούς φακέλους/αρχεία."
    return None


def _check_repair_command_policy(agent, name: str, command: str, checking: bool) -> str | None:
    """Ο ίδιος αποτυχημένος ή ήδη πράσινος έλεγχος χωρίς ενδιάμεση αλλαγή δεν ξανατρέχει."""
    if not (name == "run_command" and checking):
        return None
    if agent.repair.pending:
        required = agent.repair.failure.get("command") or agent.config.verify_command
        if command == required and not agent.repair.can_verify():
            return "ΑΠΟΡΡΙΨΗ: ο ίδιος έλεγχος μόλις απέτυχε και δεν άλλαξε τίποτα από τότε. Διόρθωσε πρώτα την αιτία."
        return None
    if getattr(agent, "_last_green_test", None) == (command, getattr(agent, "_mutation_generation", 0)):
        return (
            "returncode=0\n[ΙΔΙΟ ΑΠΟΤΕΛΕΣΜΑ ΜΕ ΠΡΙΝ] Ο ίδιος έλεγχος μόλις πέρασε και δεν άλλαξε τίποτα από τότε. "
            "Ολοκλήρωσε τώρα με την αναφορά σου."
        )
    return None


def _maybe_checkpoint_outside(agent, name: str, args: dict) -> None:
    if name not in ("write_file", "edit_file", "edit_block", "create_file", "apply_patch"):
        return
    cp_out = getattr(agent, "_checkpoint_outside", None)
    if not callable(cp_out):
        return
    from .v4a_patch import extract_v4a_paths

    candidates: list[str] = []
    if args.get("path"):
        candidates.append(str(args["path"]))
    if isinstance(args.get("files"), list):
        candidates.extend(str(it.get("path") or "") for it in args["files"] if isinstance(it, dict) and it.get("path"))
    if args.get("diff_text"):
        candidates.extend(extract_v4a_paths(str(args["diff_text"])))
    for path in dict.fromkeys(candidates):
        cp_out(path)


def _dispatch_tool(agent, name: str, args: dict, proj_profile: str, dispatch_fn) -> str:
    agent.ws.organization_scope = "full" if (agent.mode in ("code", "debug") and proj_profile == "developer") else "documents"
    _maybe_checkpoint_outside(agent, name, args)
    if name in ("run_command", "run_tests") and agent._shared_command_lock is not None:
        with agent._shared_command_lock:
            result = dispatch_fn(agent.ws, name, args)
    elif getattr(agent, "mcp", None) and (name in agent.mcp.entries or name in RESOURCE_TOOL_NAMES):
        result = agent.mcp.call(name, args, agent)
    else:
        result = dispatch_fn(agent.ws, name, args)
    if name in UNTRUSTED_SOURCES or name.startswith("mcp_"):
        result = guard_untrusted_text(result, source=name)
    return result


def _record_call_effects(agent, name: str, args: dict, result, checking: bool, command: str, learning_key) -> tuple[str, bool]:
    if learning_key is not None and not result.startswith((*ERROR_PREFIXES, "ΕΝΤΟΠΙΣΤΗΚΕ ΠΑΡΟΜΟΙΟ SKILL")):
        proposals = getattr(agent, "_learning_proposals", set())
        proposals.add(learning_key)
        agent._learning_proposals = proposals
    if "[OWNER_DENIED]" in result:
        agent._owner_denied = True
    checking = checking and result.startswith("returncode=")
    if checking:
        agent._last_verify_command = command
        if result.startswith("returncode=0"):
            agent._last_green_test = (command, getattr(agent, "_mutation_generation", 0))
    if name in ("read_file", "read_symbol") and not args.get("outline") and not result.startswith(ERROR_PREFIXES):
        agent.repair.note_read(args["path"])
    changed = mutation_paths(name, args, result)
    try:
        for path in changed:
            agent.repair.note_change(path)
    except Exception as exc:  # quality: allow BLE001 — preserve written-file error contract if repair tracking fails
        result = EditResult(
            "ΣΦΑΛΜΑ ΜΕΤΑ ΤΗΝ ΕΓΓΡΑΦΗ: τα αρχεία γράφτηκαν αλλά η καταγραφή απέτυχε: " + str(exc),
            changed,
            True,
            getattr(result, "recovery_paths", ()),
        )
    if (
        changed
        and name in ("write_file", "edit_file", "replace_symbol")
        and not getattr(result, "recovery_required", False)
        and not str(result).startswith(ERROR_PREFIXES)
    ):
        from .pro_engineering import append_auto_check_result, inspect_touched_files

        result = append_auto_check_result(result, inspect_touched_files(agent.ws, changed))
    if getattr(result, "recovery_required", False):
        agent._filesystem_failure = str(result)
    status_tag = "denied" if str(result).startswith("ΑΠΟΡΡΙΨΗ") else ("error" if str(result).startswith("ΣΦΑΛΜΑ") else "ok")
    _safe_audit(agent.ws.root, "tool_call", tool=name, mode=agent.mode, status=status_tag, paths=changed, summary=str(result)[:220])
    return result, checking


def _clamp_command_timeout(agent, name: str, args: dict) -> None:
    """Κόβει το timeout της εντολής στο υπόλοιπο της χρονικής παρτίδας, ώστε μια μεγάλη
    εντολή να μην ξεπεράσει το turn_budget_seconds κατά λεπτά."""
    if name != "run_command":
        return
    deadline = getattr(agent, "_turn_deadline", None)
    if not deadline:
        return
    remaining = int(deadline - time.monotonic())
    if remaining <= 0:
        return
    try:
        current = int(args.get("timeout")) if args.get("timeout") is not None else None
    except (TypeError, ValueError):
        current = None
    if current is None or current > remaining:
        args["timeout"] = max(5, remaining)


def _prepare_call(agent, name: str, args: dict) -> tuple[str, bool, str]:
    """(εντολή, είναι έλεγχος, σημείωση). Όπως ο Meu: η κλήση διορθώνεται αντί να απορριφθεί — test με φίλτρο
    εξόδου τρέχει χωρίς φίλτρο, η συνεχόμενη σάρωση αρχείου γίνεται μία κλήση, και η αναζήτηση στη ρίζα πολλών
    έργων μένει στο έργο της δουλειάς."""
    if name == "read_file" and not any(k in args for k in ("start", "end", "anchor_line", "outline", "full")):
        args["full"] = True
    note = (WIDEN_NOTE if widen_sliced_read(agent, name, args) else "") + focus_search(agent, name, args)
    command = (args.get("command") or "").strip()
    if name == "run_command" and is_filtered_test(command):
        args["command"] = command = strip_output_filter(command)
        note = FILTER_NOTE
    checking = (name == "run_tests") or (
        name == "run_command" and bool(command) and (command == agent.config.verify_command.strip() or is_test_command(command))
    )
    return command, checking, note


def execute_call(agent, call: dict, turn_tools: set[str], dispatch_fn) -> tuple[str, bool]:
    name = call["name"]
    if agent._stop or getattr(agent, "_owner_denied", False):
        return "ΑΠΟΡΡΙΨΗ: ο χρήστης σταμάτησε ή δεν ενέκρινε την εκτέλεση.", False
    try:
        args = call_arguments(call)
        from .tool_search import resolve_tool_alias

        name, args = resolve_tool_alias(name, args)
        blocked = agent._tool_guard_error(name, turn_tools, allow_mode_change=True)
        if blocked:
            return blocked, False
        invalid = validate_arguments(name, args)
        if invalid:
            return f"ΣΦΑΛΜΑ: {invalid}", False
        if name == "tool_search" and str(args.get("call") or "").strip():
            return _handle_bridge_call(agent, args, turn_tools, dispatch_fn)
        learning_key, quota_err = _check_learning_quota(agent, name, args)
        if quota_err:
            return quota_err, False
        activity_err = agent.activity.before(name, args)
        if activity_err:
            return activity_err, False
        special = SPECIAL_HANDLERS.get(name)
        if special is not None:
            return special(agent, args, turn_tools), False
        mode_err = _check_mode_write_policy(agent, name, args)
        if mode_err:
            return mode_err, False
        command, checking, note = _prepare_call(agent, name, args)
        repair_err = _check_repair_command_policy(agent, name, command, checking)
        if repair_err:
            return repair_err, False
        proj_profile = getattr(agent.ws, "project_profile", None) or ProjectProfiles().get(agent.ws.root)
        profile_denial = ProjectProfiles.check_tool(proj_profile, name)
        if profile_denial:
            _safe_audit(agent.ws.root, "tool_denied", tool=name, mode=agent.mode, status="denied", summary=profile_denial)
            return profile_denial, False
        from .task_plan import ensure_task_plan_before_write

        ensure_task_plan_before_write(agent, name)
        _clamp_command_timeout(agent, name, args)
        result = _dispatch_tool(agent, name, args, proj_profile, dispatch_fn)
        out, effects = _record_call_effects(agent, name, args, result, checking, command, learning_key)
        return (out + note if note else out), effects  # out κρατά πεδία (changed_paths κ.λπ.)· το + τα χάνει
    except PermissionError as exc:
        return f"ΑΠΟΡΡΙΨΗ: {exc}", False
    except Exception as exc:  # quality: allow BLE001 — tool boundary converts unexpected errors into model-visible text
        return f"ΣΦΑΛΜΑ: {type(exc).__name__}: {exc}", False
