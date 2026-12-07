"""Phased turn-loop execution for Akatikito._chat."""
from __future__ import annotations

import json
import re
import time

from . import last_work, modes, plan_gate, review_command, unfinished_reply
from .agent_routing import apply_model_routing
from .execution import mutation_paths
from .intent import implementation_requested, normal, read_only
from .model import ModelError
from .revert import record_pre_task_backup as _record_pre_task_backup, revert_on_block as _revert_on_block
from .pacing import append_note as _append_internal_nudge, is_test_file as _is_test_file, maybe_effort_nudge as _maybe_effort_nudge
from .pacing import maybe_step_budget_nudge as _maybe_step_budget_nudge, note_green_check as _note_green_check
from .skills import Skills
from .tool_spill import spill_large_output
from .tools import TOOL_SPECS

ERROR_PREFIXES = ("ΣΦΑΛΜΑ", "ΑΠΟΡΡΙΨΗ", "ΑΠΟΤΡΟΠΗ")
ACTION_TOOLS = ("add_reminder", "done_reminder", "propose_skill", "patch_skill", "create_word_document", "create_excel_sheet", "create_pdf_document", "convert_data_file")


def _parse_turn_intent(agent, text: str, internal: bool):
    is_slash_learn = not internal and bool(re.match(r"^\s*/learn\b", text or "", re.I))
    is_learn_intent = is_slash_learn or (
        not internal
        and bool(re.search(r"\b(?:φτιαξε|δημιουργησε|αποθηκευσε|κρατα|μαθε|κανε|προτεινε)\b.*\b(?:skill|συνταγη)\b", normal(text or "")))
    )
    agent.ws.learn_requested = is_learn_intent
    is_direct_skill = False
    direct_skill_info = None
    if is_slash_learn:
        learn_topic = re.sub(r"^\s*/learn\b", "", text or "", flags=re.I).strip()
        scope_text = (" για: " + learn_topic) if learn_topic else " από την τρέχουσα συνομιλία"
        text = (
            f"[ΕΝΤΟΛΗ ΕΚΜΑΘΗΣΗΣ /learn] Αποστάξε (distill) τη διαδικασία/λύση{scope_text} σε Skill.\n"
            "1) Έλεγξε πρώτα αν υπάρχει ήδη παρόμοιο skill (list_skills).\n"
            "2) Αν υπάρχει παρόμοιο skill, διάβασέ το με use_skill και βελτίωσέ το με patch_skill ή propose_skill.\n"
            "3) Αλλιώς, κάλεσε propose_skill με σαφή steps (3+ βήματα), category, triggers και notes (παγίδες/σημειώσεις)."
        )
    elif not internal:
        from .slash_commands import expand_prompt_slash_command

        expanded_text, matched_cmd = expand_prompt_slash_command(text, agent)
        if matched_cmd:
            return expanded_text, False, False, False, None
        m_skill = re.match(r"^\s*/([a-z][a-z0-9-]{1,63})\b(.*)$", text or "", re.S)
        if m_skill:
            s_name, s_rest = m_skill.group(1), m_skill.group(2).strip()
            s_store = Skills(agent.ws.root)
            s_entry = s_store._entries().get(s_name)
            if s_entry is not None:
                is_direct_skill = True
                agent._used_skills_in_turn.add(s_name)
                direct_skill_info = (s_store, s_name, s_rest, s_entry.get("description", ""))
                text = s_rest or f"Εκτέλεσε τα βήματα της συνταγής /{s_name}: {s_entry.get('description', '')}"
    return text, is_slash_learn, is_learn_intent, is_direct_skill, direct_skill_info


def _reset_turn_state(agent, effective: str) -> None:
    agent._pending_owner_goal = ""
    agent._current_task = effective
    agent._pending_completion = None
    agent._trusted_blocker = ""
    agent._owner_denied = False
    agent._filesystem_failure = ""
    agent._task_writes, agent._task_reads = set(), set()
    agent._task_new_writes, agent._task_started_at = set(), time.time()
    agent._task_full_rewrites = set()
    agent._task_actions = set()
    agent._rewrite_counts = {}
    agent._new_tests = set()
    agent._green_checks = 0
    agent._effort_nudged = set()
    agent._task_pre_backup = {}
    agent._task_checks = agent._mutation_generation = agent._ptc_refunds = 0
    agent._verified_generation = -1
    agent.subtasks = []
    agent._subtask_tokens_total = 0
    agent._turn_event_start = len(agent.events.log)
    agent.context.begin_turn()
    agent.activity.begin_turn()
    agent._stop = False
    agent._verify_failures = 0
    agent._review_rounds = 0
    agent._last_review = None
    agent._task_plan = None
    agent.repair.attempts = 0


def _append_turn_messages(
    agent, text: str, internal: bool, fresh: bool, can_repair: bool,
    *, plan_line: str = "", context_refs: str = "",
) -> None:
    if fresh:
        agent.messages.append({"role": "system", "content": agent.policy_prompt()})
    elif agent.messages[0].get("role") == "system":
        agent.messages[0] = {"role": "system", "content": agent.policy_prompt()}
    content = [{"type": "text", "text": text}] + agent._attachment_blocks if getattr(agent, "_attachment_blocks", None) else text
    user_msg: dict = {"role": "user", "content": content, "_origin": "internal" if internal else "owner"}
    if context_refs:
        user_msg["_context_refs"] = context_refs
    if plan_line:
        user_msg["_plan_line"] = plan_line
    agent.messages.append(user_msg)
    if agent.repair.pending and can_repair:
        agent._set_mode("debug", reason="συνέχεια εκκρεμούς διόρθωσης")
        agent.messages.append({
            "role": "user",
            "content": "[ΕΚΚΡΕΜΗΣ ΑΠΟΤΥΧΙΑ] " + agent.repair.terminal() + "\nΔιάβασε ξανά τα σχετικά αρχεία και συνέχισε τη διάγνωση.",
            "_origin": "internal",
        })


def _turn_outbound_metadata(agent, effective: str, text: str, internal: bool) -> tuple[str, str]:
    if internal:
        return "", ""
    from .context_references import build_turn_context_refs
    from .task_plan import format_task_plan_line, init_turn_task_plan

    plan = init_turn_task_plan(agent, effective)
    plan_line = format_task_plan_line(plan) if plan is not None else ""
    return plan_line, build_turn_context_refs(agent.ws, text, getattr(agent, "_task_writes", ()))


def _begin_turn(agent, text: str, internal: bool) -> tuple[str, bool]:
    with agent._sub_lock:
        agent._turn_id += 1; agent._pending_steer.clear()
    agent.turn_usage = {"prompt_tokens": 0, "completion_tokens": 0, "model_calls": 0, "recall_calls": 0, "remember_calls": 0}
    agent._used_skills_in_turn = set()
    agent._skill_healing_hints = {}
    text, is_slash_learn, is_learn_intent, is_direct_skill, direct_skill_info = _parse_turn_intent(agent, text, internal)
    plan_locked, plan_goal = plan_gate.resolve_turn(agent, text, internal)
    if internal:
        effective = agent.task.goal or agent.task.begin("Διόρθωσε την εκκρεμή αποτυχία του ελέγχου", agent.messages)
    else:
        effective = agent.task.begin(agent._pending_owner_goal or plan_goal, agent.messages)
    _reset_turn_state(agent, effective)
    fresh = not agent.messages
    if not fresh and not internal:
        from .compaction import maybe_auto_compact
        maybe_auto_compact(agent)
    if agent.config.auto_mode and not agent._manual_mode:
        proposed = "assistant" if is_slash_learn else modes.classify(effective)
        agent._set_mode(modes.sticky_mode(agent, proposed), reason="αυτόματα από την εργασία")
    apply_model_routing(agent, effective, fresh=fresh, is_direct_skill=is_direct_skill)
    agent._turn_tools = set(agent.allowed_tools())
    is_slash_review = text.startswith("[ΕΝΤΟΛΗ CODE REVIEW /review]")
    if is_slash_review:
        review_read_tools = set(modes.allowed_tools("ask")) | {
            "git_status_diff", "lint_check", "find_references", "read_symbol", "smoke_check",
        }
        agent._turn_tools &= review_read_tools
    elif read_only(effective) and not is_learn_intent and not is_direct_skill:
        agent._turn_tools &= set(modes.allowed_tools("ask"))
    agent.ws.turn_allowed_tools = agent._turn_tools
    agent.ws.unattended = bool(getattr(agent.config, "unattended", False))
    agent._verify_stop_nudges = 0
    if direct_skill_info is not None:
        s_store, s_name, s_rest, _ = direct_skill_info
        preloaded = s_store.read(s_name, available_tools=agent._turn_tools)
        text = (
            f"[ΑΜΕΣΗ ΕΚΤΕΛΕΣΗ SKILL /{s_name}]\n{preloaded}\n\n"
            f"Οδηγία χρήστη: {s_rest or ('Εκτέλεσε τα βήματα της συνταγής /' + s_name)}"
        )
    can_repair = {"edit_file", "run_command", "record_diagnosis"} <= agent._turn_tools
    agent._turn_requires_completion = bool(
        can_repair and implementation_requested(effective) and getattr(agent.model, "requires_completion_evidence", False)
    )
    text, can_repair = plan_gate.apply(agent, plan_locked, plan_goal, text, can_repair)
    plan_line, context_refs = _turn_outbound_metadata(agent, effective, text, internal)
    _append_turn_messages(agent, text, internal, fresh, can_repair, plan_line=plan_line, context_refs=context_refs)
    agent.events.emit("user", text=text)
    agent.events.emit("mode", mode=agent.mode, label=modes.label(agent.mode), reason=agent.mode_reason)
    return effective, can_repair


def _track_cache_frame(agent, request: list[dict], tools: list[dict]) -> None:
    from .session_frame import SessionFrame

    guard = getattr(agent, "cache_guard", None)
    if guard is None:
        return
    sys_text = request[0].get("content", "") if request and request[0].get("role") == "system" else ""
    model_name = str(getattr(agent.config, "model", "") or "")
    if guard.frame is None:
        frame = guard.freeze(sys_text, tools, model_name)
        agent.cache_frame_fingerprint = frame.fingerprint()
        return
    current_fp = SessionFrame.build(sys_text, tools, model_name).fingerprint()
    if current_fp != agent.cache_frame_fingerprint:
        res = guard.on_setting_change(
            "policy_or_tools",
            apply_now=True,
            new_system=sys_text,
            new_tools=tools,
            new_model=model_name,
        )
        agent.cache_frame_fingerprint = res["fingerprint"]
        agent.events.emit("cache_notice", label="policy_or_tools", **res)


def _apply_model_window_policy(agent, continuous: bool) -> None:
    native = max(0, int(getattr(agent.model, "context_window_tokens", 0) or 0))
    max_out = max(0, int(getattr(agent.model, "max_output_tokens", 0) or 0))
    configured = max(0, int(agent.config.context_active_max_bytes))
    if continuous or native:
        automatic = max(1024, int(native * 0.6)) if native else 160000
        agent.context.active_max_bytes = min(configured, automatic) if configured else automatic
        agent.context.native_context_tokens = native
    agent.context.max_output_tokens = max_out
    policy = agent.policy_prompt()
    if agent.mode in ("code", "debug") and (native or max_out):
        from .model_limits import format_window_hint

        whint = format_window_hint(native, max_out)
        if whint:
            policy = policy + "\n\n" + whint
    agent.messages[0] = {"role": "system", "content": policy}


def _select_advertised_specs(agent, allowed: set[str]) -> list[dict]:
    from .tool_search import build_tool_search_spec, select_slim_tools

    advertised = select_slim_tools(agent.mode, agent._current_task, allowed, agent._ask_unlocked_tools)
    mcp_specs = agent.mcp.specs() if getattr(agent, "mcp", None) else []
    seen: set[str] = set()
    specs: list[dict] = []
    for spec in TOOL_SPECS + mcp_specs:
        name = str((spec.get("function") or {}).get("name") or "")
        if not name or name in seen or name not in advertised:
            continue
        seen.add(name)
        if name == "tool_search":
            specs.append(build_tool_search_spec(allowed, advertised))
        else:
            specs.append(spec)
    return specs


def _prepare_step_request(agent, step: int):
    agent.events.emit("step", step=step, of=_current_step_limit(agent), phase="think")
    agent.events.emit("plan_step", step=step)
    agent.context.reasoning_identity = (agent.config.model, agent.config.base_url)
    continuous = bool(
        getattr(agent.model, "keeps_active_history", False) or getattr(agent.model, "preserves_tool_reasoning", False)
    )
    _apply_model_window_policy(agent, continuous)
    from .turn_recovery import close_interrupted_tool_sequence
    if close_interrupted_tool_sequence(agent.messages):
        agent.context.reset_transport()
    agent._drain_steer()
    agent._observe_request_state()
    request = agent.context.prepare(agent.messages, agent.repair, agent.activity, continuous=continuous)
    agent.activity.update_visible(request)
    agent.context.metrics["real_prompt_tokens"] = int(getattr(agent, "_last_prompt_tokens", 0) or 0)
    agent.events.emit("context", **agent.context.metrics)
    agent.events.emit("checkpoint")
    prev_ri = agent.runtime_instructions
    reason = getattr(agent, "before_model", lambda: "")()
    if reason:
        return None, None, agent._progress_report(reason)
    if agent.runtime_instructions != prev_ri:
        agent.messages[0] = {"role": "system", "content": agent.policy_prompt()}
        if request and request[0].get("role") == "system":
            request[0] = dict(agent.messages[0])
    tools = _select_advertised_specs(agent, set(agent.allowed_tools()) & agent._turn_tools)  # μετά το before_model
    agent._last_advertised_tools = tools
    _track_cache_frame(agent, request, tools)
    return request, tools, None


def _accumulate_usage(agent, usage: dict) -> None:
    for key in agent.tokens:
        if key != "provider_cost":
            agent.tokens[key] += usage.get(key, 0)
    raw_c = usage.get("provider_cost")
    if isinstance(raw_c, (int, float)) and not isinstance(raw_c, bool) and raw_c >= 0:
        agent.tokens["provider_cost"] = round(float(agent.tokens.get("provider_cost", 0.0) or 0.0) + float(raw_c), 8)
    agent.turn_usage["model_calls"] += 1
    agent.turn_usage["prompt_tokens"] += usage.get("prompt_tokens", 0)
    agent.turn_usage["completion_tokens"] += usage.get("completion_tokens", 0)
    if int(usage.get("prompt_tokens", 0) or 0) > 0:
        agent._last_prompt_tokens = int(usage["prompt_tokens"])


def _record_model_reply(agent, reply: dict, usage: dict, step: int) -> tuple[list[dict], str, bool]:
    _accumulate_usage(agent, usage)
    getattr(agent, "usage_hook", lambda _u: None)(usage)
    if agent._stop:
        agent.events.emit("stopped", step=step)
        return [], "", True
    agent.events.emit("usage", step=step, **{k: usage.get(k, 0) for k in agent.tokens})
    reasoning = (reply.get("reasoning") or "").strip()
    if reasoning:
        agent.events.emit("reasoning", text=reasoning, step=step)
    from .parallel_segments import expand_tool_search_batches
    calls = expand_tool_search_batches(reply.get("tool_calls") or [])
    content = (reply.get("content") or "").strip()
    assistant = {"role": "assistant", "content": content}
    for field in ("reasoning_content", "reasoning_details", "thinking_signature", "thought_signatures"):
        if field in reply:
            assistant[field] = reply[field]
    if any(k in assistant for k in ("reasoning_content", "reasoning_details", "thinking_signature", "thought_signatures")):
        assistant["_reasoning_identity"] = [agent.config.model, agent.config.base_url]
    if calls:
        assistant["tool_calls"] = [
            {"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": c["arguments"]}}
            for c in calls
        ]
    agent.messages.append(assistant)
    if calls and content:  # κείμενο δίπλα σε εργαλεία (π.χ. σχέδιο) είναι απάντηση προς τον χρήστη
        agent.events.emit("interim", text=content, step=step)
    if calls:
        agent.events.emit("act_step", step=step, count=len(calls))
    return calls, content, False


def _handle_no_tool_reply(agent, content: str, step: int, dirty: bool, can_repair: bool, effective: str) -> tuple[str | None, bool]:
    if dirty and can_repair and agent.config.verify_command:
        agent.messages.append({"role": "user", "content": agent._verification_cycle(step), "_origin": "internal"})
        dirty = False
    if agent.repair.pending and can_repair:
        if agent.repair.attempts >= max(1, agent.config.max_retries):
            return agent._repair_report(), dirty
        msg = (
            "[Η ΕΡΓΑΣΙΑ ΣΥΝΕΧΙΖΕΤΑΙ] Ο έλεγχος αποτυγχάνει: "
            + agent.repair.failure.get("error", "")
            + ". Μην δηλώσεις ολοκλήρωση και μην ζητήσεις νέα έγκριση. Δες το σφάλμα, διόρθωσε στοχευμένα και επανέλεγξε."
        )
        agent.messages.append({"role": "user", "content": msg, "_origin": "internal"})
        return None, dirty
    if unfinished_reply.nudge_if_unfinished(agent, content):
        return None, dirty  # «Let me run tests.» χωρίς εργαλείο ≠ τελική απάντηση
    nudged, verified = unfinished_reply.nudge_verify_on_stop(agent, can_repair)
    if nudged:
        return None, dirty
    if agent._turn_requires_completion:
        if not agent._has_implementation_changes() or not verified:
            return agent._progress_report("Ο agent τερμάτισε χωρίς τεκμηριωμένη υλοποίηση.\nΤελευταία ανεπιβεβαίωτη απάντηση: " + content), dirty
        agent.task.status = "complete"
    if (agent._has_implementation_changes() and verified) or (agent._task_checks and not implementation_requested(effective)):
        agent.task.status = "complete"
    if agent.mode == "assistant" and agent._task_actions:
        agent.task.status = "complete"
    if agent.mode == "architect" and "PLAN.md" in agent._task_writes:
        agent.task.status = "complete"
    agent.events.emit("report_step", step=step)
    agent.events.emit("answer", text=content, steps=step, tokens=dict(agent.tokens))
    return content, dirty


def _update_turn_tracking(agent, name: str, args: dict, result: str) -> None:
    if name == "recall_context":
        agent.turn_usage["recall_calls"] += 1
    elif name == "remember":
        agent.turn_usage["remember_calls"] += 1
    is_err = result.startswith(ERROR_PREFIXES)
    if name == "use_skill" and args.get("name") and not is_err:
        agent._used_skills_in_turn.add(str(args["name"]).strip())
    if name in ("patch_skill", "propose_skill") and args.get("name") and result.startswith("ΠΡΟΤΑΣΗ SKILL"):
        agent._skill_healing_hints.pop(str(args["name"]).strip(), None)
    if is_err:
        agent._batch_failed = True
        first_line = result.splitlines()[0][:100] if result.splitlines() else ""
        for sname in getattr(agent, "_used_skills_in_turn", ()):
            agent._skill_healing_hints.setdefault(sname, f"{name}: {first_line}")
    if name == "read_file" and not args.get("outline") and not is_err:
        agent._task_reads.add(args.get("path", ""))
    if name in ACTION_TOOLS and (result.startswith("ΕΓΙΝΕ") or result.startswith("ΠΡΟΤΑΣΗ SKILL")):
        agent._task_actions.add(name)


def _current_step_limit(agent) -> int:
    """Internal safety step ceiling for this turn (hard_step_ceiling, not user-facing max_steps)."""
    return int(getattr(agent, "_effective_step_limit", 0) or getattr(agent.config, "hard_step_ceiling", 400) or 400)


def _append_step_budget_hint(agent, step: int, content: str) -> str:
    limit = _current_step_limit(agent)
    steps_left = max(0, limit - step)
    if 0 < steps_left <= 10:
        return f"{content}\n[budget: απομένουν {steps_left}/{limit} βήματα — προτεραιότητα σε επαλήθευση & ολοκλήρωση]"
    return content


def _record_write_paths(agent, name: str, paths: tuple[str, ...] | list[str], result) -> None:
    from .task_scope import lock_scope_on_write

    last_work.note_writes(agent, paths)
    lock_scope_on_write(agent, paths)
    if name == "write_file":
        if "γράφτηκε νέο αρχείο" in str(result):
            agent._task_new_writes = getattr(agent, "_task_new_writes", set()) | set(paths)
            tests = getattr(agent, "_new_tests", set()) or set()
            agent._new_tests = tests | {p for p in paths if _is_test_file(p)}
        else:
            agent._task_full_rewrites = getattr(agent, "_task_full_rewrites", set()) | set(paths)
            counts = getattr(agent, "_rewrite_counts", {}) or {}
            for path in paths:
                counts[path] = int(counts.get(path, 0)) + 1
            agent._rewrite_counts = counts
    for path in paths:
        _record_pre_task_backup(agent, str(path))
    agent._mutation_generation += 1
    _maybe_effort_nudge(agent)


def _process_tool_result(agent, call: dict, result, checking: bool, step: int, dirty: bool, feedback: list[str]) -> bool:
    try:
        raw_args = call["arguments"]
        args = json.loads(raw_args or "{}") if isinstance(raw_args, str) else dict(raw_args or {})
    except (ValueError, TypeError):
        args = {}
    if not isinstance(args, dict):
        args = {}
    name = call["name"]
    paths = mutation_paths(name, args, result)
    result = spill_large_output(agent.ws.root, name, result)
    agent.events.emit(
        "tool_result",
        name=name,
        path=paths[0] if len(paths) == 1 else (args.get("path") or args.get("output_path") or ""),
        paths=list(paths),
        recovery_required=getattr(result, "recovery_required", False),
        diff=getattr(result, "diff", ""),
        organization_changes=getattr(result, "organization_changes", []),
        transaction_id=getattr(result, "transaction_id", ""),
        result=result,
        step=step,
    )
    llm_content = result
    guardrails = getattr(agent, "_turn_guardrails", None)
    if guardrails is not None:
        outcome = guardrails.observe(name, args, result)
        llm_content = outcome.content
        agent._last_tool_deduplicated = bool(outcome.deduplicated)
        if outcome.kind:
            agent.events.emit("guardrail", guardrail_kind=outcome.kind, tool=name, step=step, text=outcome.notice)
    llm_content = _append_step_budget_hint(agent, step, llm_content)
    agent.messages.append({"role": "tool", "tool_call_id": call["id"], "content": llm_content, "_written_paths": list(paths)})
    _update_turn_tracking(agent, name, args, result)
    if agent.activity.record(name, args, result):  # νέο στοιχείο (νέα αναζήτηση/γραμμές): μετρά ως πρόοδος
        agent.context.note_progress(); agent._evidence_count = getattr(agent, "_evidence_count", 0) + 1
    if paths:
        dirty = True
        _record_write_paths(agent, name, paths, result)
    if checking:
        agent.events.emit("verify_step", step=step, command=agent._last_verify_command)
        _handle_check_result(agent, result, step, agent._last_verify_command, feedback)
        dirty = False
    return dirty


def _handle_check_result(agent, result, step: int, command: str, feedback: list[str]) -> None:
    """Fold one check result into feedback, healing hints and the pacing counters."""
    ok = result.startswith("returncode=0")
    if not ok:
        for sname in getattr(agent, "_used_skills_in_turn", ()):
            agent._skill_healing_hints.setdefault(sname, "Αποτυχία ελέγχου verify")
    feedback.append(agent._check_feedback(ok, result, step, command))
    if not ok:
        return
    if agent.config.verify_command and command == agent.config.verify_command:
        _note_green_check(agent)
    elif agent.config.verify_command:
        feedback.append(agent._verification_cycle(step))


def _maybe_run_code_engine_review(agent, step: int) -> str | None:
    """Gate complete_task with deterministic review rules in every mode (+ LLM reviewer in advanced, max 2 rounds)."""
    from .code_engine_orchestrator import run_independent_review

    pending = getattr(agent, "_pending_completion", None) or {}
    if (
        getattr(agent, "_child_depth", 0) > 0
        or agent.mode not in ("code", "debug")
        or pending.get("outcome") != "completed"
    ):
        return None
    verdict = run_independent_review(agent, step)
    if verdict.get("approved"):
        notes = verdict.get("issues") or []
        if notes:
            bullets = "\n".join(f"- {item}" for item in notes)
            agent.messages.append({
                "role": "user",
                "content": f"[ΣΗΜΕΙΩΣΗ REVIEW (advisory, δεν μπλοκάρει)]\n{bullets}",
                "_origin": "internal",
            })
        return None
    revert_note = _revert_on_block(agent, verdict)
    if revert_note:
        _append_internal_nudge(agent, "[REVIEW BLOCK] " + revert_note)
    agent._review_rounds = int(getattr(agent, "_review_rounds", 0) or 0) + 1
    agent._pending_completion = None
    issues = verdict.get("issues") or ["Απαιτούνται διορθώσεις."]
    bullets = "\n".join(f"- {item}" for item in issues)
    if agent._review_rounds >= 2:
        return agent._progress_report(
            f"Η εργασία δεν εγκρίθηκε από τον Independent Reviewer (2/2 γύροι):\n{bullets}"
        )
    agent.messages.append({
        "role": "user",
        "content": (
            f"[INDEPENDENT REVIEW — ΔΕΝ ΕΓΚΡΙΘΗΚΕ (γύρος {agent._review_rounds}/2)]\n"
            f"{bullets}\nΔιόρθωσε τα ευρήματα και κάλεσε ξανά complete_task."
        ),
        "_origin": "internal",
    })
    return None


def _post_batch_decision(agent, step: int, dirty: bool, can_repair: bool, feedback: list[str]) -> tuple[str | None, bool]:
    if agent._filesystem_failure:
        agent.events.emit("checkpoint")
        return agent._progress_report(agent._filesystem_failure), dirty
    if agent._stop:
        agent.events.emit("stopped", step=step)
        return agent._stopped_report(), dirty
    # Evidence follows all tool responses, preserving the tool-call protocol.
    for message in feedback:
        agent.messages.append({"role": "user", "content": message, "_origin": "internal"})
    if dirty and can_repair and agent.config.verify_command:
        agent.messages.append({"role": "user", "content": agent._verification_cycle(step), "_origin": "internal"})
        dirty = False
    agent.events.emit("checkpoint")
    if agent._owner_denied:
        return agent._progress_report("Ο χρήστης δεν ενέκρινε την ενέργεια. Δεν εκτελώ άλλες ενέργειες σε αυτό το αίτημα."), dirty
    if agent._trusted_blocker:
        return agent._progress_report("Ο έλεγχος εμποδίζεται από το περιβάλλον ή την κατάσταση του υποψηφίου: " + agent._trusted_blocker), dirty
    if agent._pending_completion and not agent.repair.pending:
        review_stop = _maybe_run_code_engine_review(agent, step)
        if review_stop is not None:
            return review_stop, dirty
        if agent._pending_completion:
            return agent._finish_completion(), dirty
    if agent.activity.stalled:
        agent.events.emit("loop_guard", text=agent.activity.last_reason)
        return agent._progress_report("Σταμάτησα επαναλαμβανόμενες κλήσεις χωρίς νέα στοιχεία."), dirty
    if agent.repair.pending and agent.repair.attempts >= max(1, agent.config.max_retries):
        agent.events.emit("give_up", attempts=agent.repair.attempts, error=agent.repair.failure.get("error"))
        return agent._repair_report(), dirty
    return None, dirty


def _merge_usage_totals(total_usage: dict, delta: dict | None) -> None:
    for k, v in (delta or {}).items():
        if isinstance(v, (int, float)) and isinstance(total_usage.get(k, 0), (int, float)):
            total_usage[k] = total_usage.get(k, 0) + v


def _continue_truncated_text(agent, reply: dict, usage: dict, step: int) -> tuple[dict, dict]:
    """Guard against repetition loops and seamlessly stitch pure-text length continuations."""
    from .model import ModelError
    from .repetition_guard import (
        REPETITION_ABORT_MESSAGE,
        RUNAWAY_STOP_MIN_CHARS,
        is_repetition_dominated,
        stitch_continuation,
    )

    if reply.get("tool_calls"):
        return reply, usage
    text = str(reply.get("content") or "")
    truncated = bool(reply.get("truncated_text"))
    if (truncated or len(text) >= RUNAWAY_STOP_MIN_CHARS) and is_repetition_dominated(text):
        agent.events.emit("recovery", recovery_kind="repetition_abort", text=REPETITION_ABORT_MESSAGE)
        cleaned = {**reply, "content": REPETITION_ABORT_MESSAGE}
        cleaned.pop("truncated_text", None)
        return cleaned, usage
    if not truncated or agent._stop:
        return reply, usage

    parts = [text]
    total_usage = dict(usage or {})
    probe_messages = list(agent.messages)
    nudge = (
        "[ΣΥΝΕΧΕΙΑ ΑΠΑΝΤΗΣΗΣ] Η προηγούμενη απάντηση κόπηκε στο όριο εξόδου (length). "
        "Συνέχισε ακριβώς από εκεί που σταμάτησες χωρίς να επαναλάβεις προηγούμενο κείμενο."
    )
    for _ in range(2):
        probe_messages = probe_messages + [
            {"role": "assistant", "content": parts[-1]},
            {"role": "user", "content": nudge},
        ]
        try:
            cont, cont_usage = agent._model_reply(probe_messages, [], step)
        except ModelError:
            break
        _merge_usage_totals(total_usage, cont_usage)
        chunk = str(cont.get("content") or "")
        if chunk and is_repetition_dominated(chunk):
            agent.events.emit("recovery", recovery_kind="repetition_abort", text=REPETITION_ABORT_MESSAGE)
            break
        if chunk:
            parts.append(chunk)
        if not cont.get("truncated_text"):
            break

    out = {**reply, "content": stitch_continuation(parts)}
    out.pop("truncated_text", None)
    if len(parts) > 1:
        agent.events.emit("recovery", recovery_kind="text_continuation", parts=len(parts), text="Η απάντηση συνεχίστηκε αυτόματα.")
    return out, total_usage


def _call_model_with_recovery(agent, request, tools, step: int, attempted: set[str]):
    from .turn_recovery import attempt_turn_recovery

    while True:
        try:
            reply, usage = agent._model_reply(request, tools, step)
            return _continue_truncated_text(agent, reply, usage, step)
        except ModelError as exc:
            recovered, _detail = attempt_turn_recovery(agent, exc, attempted)
            if not recovered:
                raise
            request, tools, early = _prepare_step_request(agent, step)
            if early is not None:
                return {"content": early, "tool_calls": [], "_early_aborted": True}, {}


def _grace_final_summary(agent, step: int) -> str | None:
    """Give the model one final tool-free grace call on step-limit exhaustion for a clean summary."""
    limit = _current_step_limit(agent)
    if limit < 5 or agent._stop or agent.repair.pending:
        return None
    _append_internal_nudge(
        agent,
        f"[ΟΡΙΟ ΒΗΜΑΤΩΝ {limit}/{limit} — ΤΕΛΙΚΗ ΣΥΝΟΨΗ ΧΩΡΙΣ ΕΡΓΑΛΕΙΑ] "
        "Έφτασες στο όριο βημάτων. Δεν υπάρχουν άλλα εργαλεία σε αυτή την κλήση. "
        "Γράψε τώρα μια σύντομη, ξεκάθαρη σύνοψη για τον χρήστη: τι ολοκληρώθηκε, "
        "ποια αρχεία άλλαξαν/ελέγχθηκαν, και τι απομένει αν χρειάζεται συνέχεια.",
    )
    request, _tools, early = _prepare_step_request(agent, step)
    if early is not None:
        return early
    try:
        reply, usage = agent._model_reply(request, [], step)
    except ModelError:
        return None
    _calls, content, stopped = _record_model_reply(agent, reply, usage, step)
    if stopped or not content:
        return None
    agent.events.emit("report_step", step=step)
    agent.events.emit("answer", text=content, steps=step, tokens=dict(agent.tokens))
    return content



def _check_time_budget(agent, turn_started: float, step: int, nudged: set[str]) -> str | None:
    """Enforce wall-clock turn_budget_seconds with an 85% wrap-up nudge and graceful stop."""
    budget = int(getattr(agent.config, "turn_budget_seconds", 0) or 0)
    if budget <= 0:
        return None
    elapsed = max(0.0, time.monotonic() - turn_started)
    if elapsed >= budget:
        agent.events.emit("limit", steps=step, reason="time_budget", elapsed_s=round(elapsed, 1))
        if agent.repair.pending:
            return agent._repair_report()
        # Το βήμα μπορεί να ξεπέρασε το όριο κατά πολύ (μία εντολή διάρκειας λεπτών):
        # σε αυτή την περίπτωση μην ξοδέψεις άλλη κλήση μοντέλου, κλείσε αμέσως.
        if elapsed > budget + max(20, int(budget * 0.10)):
            return agent._progress_report(f"Έφτασα το χρονικό όριο των {budget}s.")
        grace = _grace_final_summary(agent, step)
        return grace if grace is not None else agent._progress_report(f"Έφτασα το χρονικό όριο των {budget}s.")
    if elapsed >= 0.85 * budget and "time_85" not in nudged:
        nudged.add("time_85")
        rem = max(5, int(budget - elapsed))
        _append_internal_nudge(
            agent,
            f"[Χρονικό όριο: απομένουν ~{rem}s — ολοκλήρωσε την επαλήθευση και δώσε καθαρή τελική σύνοψη.]",
        )
    return None


def _progress_sig(agent) -> tuple[int, int]:
    """Πρόοδος = πραγματικές μεταλλάξεις αρχείων + επιτυχείς έλεγχοι (όχι πλήθος διαφορετικών paths)."""
    return (int(getattr(agent, "_mutation_generation", 0) or 0), int(getattr(agent, "_task_checks", 0) or 0))


def _tool_result_sig(call: dict, result) -> tuple[str, str, str]:
    import hashlib

    raw_args = call.get("arguments")
    args_str = raw_args if isinstance(raw_args, str) else json.dumps(raw_args or {}, sort_keys=True, ensure_ascii=False)
    digest = hashlib.sha256(str(result or "").encode("utf-8", errors="replace")).hexdigest()[:16]
    return (str(call.get("name") or ""), args_str, digest)


def _check_no_progress(agent, step: int, last_progress_step: int, recent_tools: list[str]) -> str | None:
    """Stop the loop early when N consecutive steps make no mutation, check, or new tool result."""
    limit = int(getattr(agent.config, "no_progress_steps", 12) or 0)
    if limit <= 0 or (step - last_progress_step) < limit:
        return None
    agent.events.emit("limit", steps=step, reason="no_progress", last_progress_step=last_progress_step)
    tried = ", ".join(dict.fromkeys(recent_tools[-4:])) if recent_tools else "καμία νέα ενέργεια"
    return agent._progress_report(
        f"Σταμάτησα: {limit} βήματα χωρίς πρόοδο "
        f"(τελευταία πρόοδος στο βήμα {last_progress_step}· "
        f"δοκιμάστηκαν επαναλαμβανόμενα: {tried} χωρίς αλλαγή αρχείων, ελέγχων ή νέου αποτελέσματος)."
    )


def _pre_step_abort(agent, turn_started: float, step: int, budget_nudged: set[str]) -> str | None:
    if agent._filesystem_failure:
        agent.events.emit("checkpoint")
        return agent._progress_report(agent._filesystem_failure)
    if agent._stop:
        agent.events.emit("stopped", step=step)
        return agent._stopped_report()
    return _check_time_budget(agent, turn_started, step, budget_nudged)


def _run_tool_batch(
    agent,
    calls: list[dict],
    step: int,
    dirty: bool,
    feedback: list[str],
    seen_tool_sigs: set[tuple[str, str, str]],
    recent_tools: list[str],
) -> tuple[bool, bool]:
    batch_new_result = False
    for call, result, checking in agent._execute_calls(calls, agent._turn_tools, step):
        agent._last_tool_deduplicated = False
        dirty = _process_tool_result(agent, call, result, checking, step, dirty, feedback)
        recent_tools.append(str(call.get("name") or ""))
        rsig = _tool_result_sig(call, result)
        if not getattr(agent, "_last_tool_deduplicated", False) and rsig not in seen_tool_sigs:
            seen_tool_sigs.add(rsig)
            batch_new_result = True
    return dirty, batch_new_result

def _finalize_step_limit(agent, effective_limit: int) -> str:
    agent.events.emit("limit", steps=effective_limit)
    if agent.repair.pending:
        return agent._repair_report()
    grace = _grace_final_summary(agent, effective_limit)
    return grace if grace is not None else agent._progress_report(f"Έφτασα το όριο των {effective_limit} βημάτων.")

def run_chat_turn(agent, text: str, internal: bool = False) -> str:
    from .tool_guardrails import ToolLoopGuardrails

    effective, can_repair = _begin_turn(agent, text, internal)
    isolated = review_command.run_isolated(agent)  # /review: καθαρή υποεργασία μόνο με το diff
    if isolated is not None:
        return isolated
    dirty, recovery_attempted, budget_nudged = False, set(), set()
    agent._turn_guardrails = ToolLoopGuardrails()
    turn_started = time.monotonic()
    turn_budget = int(getattr(agent.config, "turn_budget_seconds", 0) or 0)
    agent._turn_deadline = (turn_started + turn_budget) if turn_budget > 0 else None
    effective_limit = max(1, int(getattr(agent.config, "hard_step_ceiling", 400) or 400))
    agent._effective_step_limit = effective_limit
    last_progress_sig = _progress_sig(agent)
    last_progress_step = 0
    seen_tool_sigs, recent_tools = set(), []
    step = 0
    while step < effective_limit:
        step += 1
        aborted = _pre_step_abort(agent, turn_started, step, budget_nudged)
        if aborted is not None:
            return aborted
        _maybe_step_budget_nudge(agent, step, budget_nudged, _current_step_limit(agent))
        request, tools, early = _prepare_step_request(agent, step)
        if early is not None:
            return early
        reply, usage = _call_model_with_recovery(agent, request, tools, step, recovery_attempted)
        if reply.get("_early_aborted"):
            return str(reply.get("content") or "")
        calls, content, stopped = _record_model_reply(agent, reply, usage, step)
        if stopped:
            return agent._stopped_report()
        if not calls:
            done, dirty = _handle_no_tool_reply(agent, content, step, dirty, can_repair, effective)
            if done is not None:
                return done
            continue
        if content and not any(call["name"] == "complete_task" for call in calls):
            agent.events.emit("thinking", text=content)
        feedback: list[str] = []
        agent._batch_failed = False
        dirty, batch_new_result = _run_tool_batch(agent, calls, step, dirty, feedback, seen_tool_sigs, recent_tools)
        from .parallel_segments import apply_ptc_step_refund
        effective_limit = apply_ptc_step_refund(agent, calls, effective_limit)
        sig = _progress_sig(agent)
        if sig != last_progress_sig or batch_new_result:
            last_progress_sig, last_progress_step = sig, step
        done, dirty = _post_batch_decision(agent, step, dirty, can_repair, feedback)
        if done is not None:
            return done
        stalled_msg = _check_no_progress(agent, step, last_progress_step, recent_tools)
        if stalled_msg is not None:
            return stalled_msg
    return _finalize_step_limit(agent, effective_limit)
