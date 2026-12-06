"""Ο Akatikito: βρόχος μοντέλο → εργαλείο → παρατήρηση → ξανά, μέχρι να βρεθεί η λύση."""

from __future__ import annotations

import hashlib
import threading
import uuid
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

from . import memory as global_memory  # noqa: F401
from . import modes
from .config import Config
from .activity import ActivityGuard
from .context import ContextWindow
from .events import Events
from .model import OpenAIModel, ModelStopped
from .streaming import DeltaBatcher
from .execution import _peel_call, arguments as call_arguments, read_resource, write_resources
from .repair import GREEN_DONE_HINT, RepairState, verification_blocker
from .task_state import TaskState
from .tools import dispatch
from .workspace import Workspace, detect_verify
from . import agent_prompts as _prompts


def _inconclusive_check(output: str) -> bool:
    """True όταν η έξοδος ελέγχου δεν περιέχει τίποτα εκτός από τον κωδικό εξόδου.

    Ένα φίλτρο με λάθος κωδικοσελίδα (ελληνικά σε findstr) δίνει exit 1 με κενή έξοδο,
    ενώ ο έλεγχος περνά. Χωρίς αυτόν τον διαχωρισμό, ο agent μπαίνει σε κύκλο διόρθωσης.
    """
    import re

    text = str(output or "").strip()
    if not text:
        return True
    for marker in ("(καμία έξοδος)", "(no output)", "[no output]"):
        text = text.replace(marker, "")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return True
    if any(re.match(r"^returncode=0(?:\s|$)", line) for line in lines):
        return False  # καθαρή επιτυχία, όχι ασάφεια
    return all(re.match(r"^returncode=\d+$", line) for line in lines)


class Akatikito:
    def __init__(self, root: str, config: Config | None = None, model=None) -> None:
        self.config = config or Config()
        self.config.verify_command=(self.config.verify_command or "").strip()
        if not self.config.verify_command:
            self.config.verify_command = detect_verify(root)
        self.ws = Workspace(root)
        self.ws.config = self.config
        self.ws.notes_folder = str(getattr(self.config, "notes_folder", "") or "").strip()
        self.ws.search_stopped = lambda: self._stop
        self.ws._run_subtasks_fn = self._run_subtasks
        self.ws.email_account_path = self.config.email_account_path
        self.context = ContextWindow(self.ws, self.config.context_max_chars, self.config.context_recent_groups, self.config.context_economy)
        self.activity = ActivityGuard(self.ws)
        self.task = TaskState()
        self.ws.task_state = self.task
        from .context_pin import ContextPinStore
        self.pins = ContextPinStore()
        self.ws.context_pins = self.pins
        from .features import RepoMap
        self.repo_map = RepoMap(self.ws.root)
        self._pending_owner_goal = ""
        self._pending_completion = None
        self.turn_usage = {"prompt_tokens":0,"completion_tokens":0,"model_calls":0,"recall_calls":0,"remember_calls":0}
        self._current_task = ""
        self.ws.context_store = self.context.store
        self.repair = RepairState(self.ws)
        self.ws.write_guard = self.repair.guard
        self.model = model or OpenAIModel(self.config)
        self._default_model_client = self.model
        self._default_model_name = self.config.model
        self._default_base_url = self.config.base_url
        self._default_api_key = self.config.api_key
        self._session_route_tier: str = ""; self._ask_unlocked_tools: set[str] = set()
        self.ws._unlocked_tools = self._ask_unlocked_tools
        self.events = Events()
        self.messages: list[dict] = []
        self.tokens = {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "cache_hit_tokens": 0,
            "cache_miss_tokens": 0,
        }
        self._stop = False
        self._verify_failures = 0
        self.mode = modes.DEFAULT_MODE
        self.mode_reason = ""
        self._manual_mode = False
        self.runtime_instructions = ""
        self.subtasks=[]
        self._subtask_tokens_total: int = 0
        self._child_depth=0
        self._active_child=None
        self._active_children: list = []
        self._sub_lock = threading.Lock()
        self._pending_steer: list[str] = []
        self._command_lock = threading.Lock()
        self._shared_command_lock: threading.Lock | None = None
        self._task_writes: set[str] = set()
        self._task_reads: set[str] = set()
        self._task_checks: int = 0
        self._mutation_generation: int = 0
        self._verified_generation: int = -1
        self._turn_id: int = 0
        self.last_checkpoint = ''
        from .checkpoints import Checkpoints
        from .session_frame import CacheGuard
        self.checkpoint_store = Checkpoints(self.ws.root) if self.config.checkpoints else None
        self.cache_id = uuid.uuid4().hex  # σταθερό routing key ανά συνεδρία· τα hits εξαρτώνται από το κείμενο
        self.cache_guard = CacheGuard()
        self.cache_frame_fingerprint: str = ""

    # ------------------------------------------------------------------ έλεγχος

    def stop(self) -> None:
        self._stop = True
        with self._sub_lock:
            children = list(self._active_children)
        if self._active_child is not None and self._active_child not in children:
            children.append(self._active_child)
        for child in children:
            try:
                child.stop()
            except Exception:
                pass
        cancel = getattr(self.model, "cancel_stream", None)
        if callable(cancel):
            cancel()
        from .bg_processes import stop_all_background_processes
        from .code_kernel import reset_workspace_kernel
        stop_all_background_processes(self.ws)
        reset_workspace_kernel(self.ws)

    def steer(self, text: str) -> bool:
        """Queue a mid-flight owner instruction for the next step boundary."""
        clean = str(text or "").strip()
        if not clean:
            return False
        with self._sub_lock:
            self._pending_steer.append(clean)
        yield_ev = getattr(self.ws, "_steer_yield_event", None)
        if yield_ev is not None:
            yield_ev.set()
        self.events.emit("steer_queued", text=clean)
        return True

    def _has_pending_steer(self) -> bool:
        with self._sub_lock:
            return bool(self._pending_steer)

    def _drain_steer(self) -> None:
        with self._sub_lock:
            if not self._pending_steer:
                return
            joined = "\n".join(self._pending_steer)
            self._pending_steer.clear()
        yield_ev = getattr(self.ws, "_steer_yield_event", None)
        if yield_ev is not None:
            yield_ev.clear()
        self.messages.append({"role": "user", "content": "[Οδηγία του χρήστη κατά την εκτέλεση]\n" + joined, "_origin": "owner"})
        self.events.emit("steer_applied", text=joined)

    def reset(self) -> None:
        with self._sub_lock:
            self._turn_id += 1
            self._pending_steer.clear()
        self._session_route_tier = ""; self._ask_unlocked_tools = set()
        self._task_scope = None; self._task_scopes = []
        self.ws._unlocked_tools = self._ask_unlocked_tools
        self.messages = []
        self.cache_id = uuid.uuid4().hex
        self.cache_guard.reset_for_new_session()
        self.cache_frame_fingerprint = ""
        self.context.reset_transport()
        self.context.begin_turn()
        self.activity.begin_turn()
        getattr(self.ws, "_read_fingerprints", {}).clear()
        self.repair.clear()
        self.task.clear()
        self.pins.clear()
        from .bg_processes import stop_all_background_processes
        from .code_kernel import reset_workspace_kernel
        stop_all_background_processes(self.ws)
        reset_workspace_kernel(self.ws)
        self._pending_owner_goal = ""
        self._pending_completion = None
        self._current_task = ""
        self.turn_usage = {"prompt_tokens":0,"completion_tokens":0,"model_calls":0,"recall_calls":0,"remember_calls":0}
        self.context.metrics = {}
        self.tokens = {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "cache_hit_tokens": 0,
            "cache_miss_tokens": 0,
        }
        self._verify_failures = 0
        if not self._manual_mode:
            self.mode = modes.DEFAULT_MODE
            self.mode_reason = ""

    def defer_setting_change(self, label: str, *, apply_now: bool = False) -> dict:
        """Record a mid-session setting change without breaking prompt cache unless apply_now=True."""
        res = self.cache_guard.on_setting_change(label, apply_now=apply_now)
        if apply_now and res.get("fingerprint"):
            self.cache_frame_fingerprint = res["fingerprint"]
        self.events.emit("cache_notice", label=label, **res)
        return res

    def _set_mode(self, mode: str, reason: str = "") -> None:
        if mode not in modes.MODES or mode == self.mode:
            return
        self.mode = mode
        self.mode_reason = reason
        self.events.emit("mode", mode=mode, label=modes.label(mode), reason=reason)
        if self.messages and self.messages[0].get("role") == "system":
            self.messages[0] = {"role": "system", "content": self.policy_prompt()}

    def set_mode(self, name: str) -> bool:
        if name == "auto":
            self._manual_mode = False
            self.config.auto_mode = True
            return True
        if name in modes.MODES:
            self._manual_mode = True
            self._set_mode(name, reason="χειροκίνητα")
            return True
        return False

    def change_model(self, name: str) -> None:
        """Αλλάζει μοντέλο χωρίς νέα σύνδεση — η συζήτηση μένει ως έχει."""
        name = (name or "").strip()
        if not name or name == self.config.model:
            return
        from .model import OpenAIModel

        self.config.model = name
        self.config.base_url = self._default_base_url
        self.model = OpenAIModel(self.config)
        self._default_model_client = self.model
        self._default_model_name = name
        self.events.emit("model", model=name)

    # ------------------------------------------------------------------ prompt

    def system_prompt(self) -> str:
        return _prompts.system_prompt(self)

    def _fixed_prompt_parts(self, about_user: str, include_task: bool = True) -> list[str]:
        return _prompts.fixed_prompt_parts(self, about_user, include_task=include_task)

    def policy_prompt(self) -> str:
        return "\n".join(self._fixed_prompt_parts('', include_task=False))

    def _observe_request_state(self):
        _prompts.observe_request_state(self)

    def _memory_prompt_parts(self, remaining: int, general: str) -> list[str]:
        return _prompts.memory_prompt_parts(self, remaining, general)

    # ------------------------------------------------------------------ βρόχος

    def _has_email_account(self) -> bool:
        if getattr(self.ws, 'email_assistant', None) is not None:
            return True
        raw = str(getattr(self.ws, 'email_account_path', '') or getattr(self.config, 'email_account_path', '') or '').strip()
        if not raw:
            return False
        from pathlib import Path
        path = Path(raw)
        if not path.is_file():
            return False
        from .email_assistant import EmailAccount
        acc = EmailAccount.load(path)
        return bool(acc.address and acc.secret_masked)

    def _filter_disabled_tools(self, tools: set[str]) -> set[str]:
        blocked = getattr(self, '_blocked_advanced_tools', None)
        if blocked:
            tools = tools - blocked
        if not str(getattr(self.config, 'notes_folder', '') or '').strip():
            tools = tools - {'search_notes', 'propose_note_edit'}
        if not self._has_email_account():
            tools = tools - {'email_summary', 'email_draft_reply'}
        return tools

    def allowed_tools(self, mode=None):
        mode=mode or self.mode
        tools=set(modes.allowed_tools(mode)) | set(self.mcp.names(mode) if getattr(self,'mcp',None) else [])
        tools = self._filter_disabled_tools(tools)
        ceiling=getattr(self,'capability_ceiling',None)
        return tools if ceiling is None else tools & ceiling

    def _run_subtask(self, task, mode, max_steps=None, declared_files=None, child_id=None, context="", **kwargs):
        from .agent_subtasks import run_subtask

        return run_subtask(
            self, task, mode, max_steps=max_steps, declared_files=declared_files, child_id=child_id, context=context, **kwargs
        )

    def _run_subtasks(self, tasks: list[dict]) -> str:
        from .agent_subtasks import run_subtasks

        return run_subtasks(self, tasks)

    def _tool_guard_error(self, name: str, turn_tools: set[str], allow_mode_change: bool = False) -> str | None:
        """Ενιαίος έλεγχος εργαλείων για σειριακή και παράλληλη εκτέλεση."""
        if getattr(self,'_filesystem_failure',''):
            return 'ΑΠΟΡΡΙΨΗ: η προηγούμενη επαναφορά δεν ολοκληρώθηκε. Δες την αναφορά ανάκτησης.'
        if allow_mode_change and name == "set_mode":
            return None
        allowed = self.allowed_tools()
        if name not in allowed or (turn_tools and name not in turn_tools):
            return self.activity.block(
                f"Το «{name}» δεν επιτρέπεται στη λειτουργία {modes.label(self.mode)}. Χρησιμοποίησε διαθέσιμο εργαλείο ή απάντησε."
            )
        return None

    def _execute_call(self, call: dict, turn_tools: set[str]) -> tuple[str, bool]:
        from . import agent_dispatch as _dispatch

        return _dispatch.execute_call(self, call, turn_tools, dispatch)

    def _execute_parallel_writes(self, write_group, turn_tools, step, workers: int):
        """Execute 2+ consecutive non-overlapping file writes/edits concurrently; guards & state stay on main thread."""
        from . import agent_dispatch as _dispatch

        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="akatikito-write") as pool:
            jobs = []
            for call in write_group:
                self.events.emit("tool_call", name=call["name"], arguments=call["arguments"], step=step)
                w_name, w_args, error = call["name"], {}, ""
                try:
                    w_name, w_args = _peel_call(call)
                    error = self._tool_guard_error(w_name, turn_tools) or ""
                    if not error and self._stop:
                        error = "ΑΠΟΡΡΙΨΗ: ο χρήστης σταμάτησε την εκτέλεση."
                    if not error:
                        error = _dispatch._check_mode_write_policy(self, w_name, w_args) or ""
                    if not error:
                        from .tools import validate_arguments

                        inv = validate_arguments(w_name, w_args)
                        if inv:
                            error = f"ΣΦΑΛΜΑ: {inv}"
                    if not error:
                        error = self.activity.before(w_name, w_args) or ""
                    if not error:
                        _dispatch._maybe_checkpoint_outside(self, w_name, w_args)
                except Exception as exc:
                    error = f"ΣΦΑΛΜΑ: {type(exc).__name__}: {exc}"

                def _run_write(name=w_name, params=w_args):
                    if self._stop:
                        return "ΑΠΟΡΡΙΨΗ: ο χρήστης σταμάτησε την εκτέλεση."
                    return dispatch(self.ws, name, params)

                jobs.append((call, w_name, w_args, None if error else pool.submit(_run_write), error))
            for call, w_name, w_args, future, error in jobs:
                try:
                    raw_res = error or future.result()
                except Exception as exc:
                    raw_res = f"ΣΦΑΛΜΑ: {type(exc).__name__}: {exc}"
                final_res, _ = _dispatch._record_call_effects(self, w_name, w_args, raw_res, False, "", None)
                yield call, final_res, False

    def _execute_parallel_reads(self, group, turn_tools, step, workers: int):
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="akatikito-read") as pool:
            jobs = []
            for call in group:
                self.events.emit("tool_call", name=call["name"], arguments=call["arguments"], step=step)
                r_name, args, error = call["name"], {}, ""
                try:
                    r_name, args = _peel_call(call)
                    if r_name == "read_file" and not any(k in args for k in ("start", "end", "anchor_line", "outline", "full")):
                        args["full"] = True
                    error = (
                        self._tool_guard_error(r_name, turn_tools)
                        or ("ΑΠΟΡΡΙΨΗ: ο χρήστης σταμάτησε την εκτέλεση." if self._stop else "")
                        or self.activity.before(r_name, args)
                        or ""
                    )
                except Exception as exc:
                    error = f"ΣΦΑΛΜΑ: {type(exc).__name__}: {exc}"

                def _read(name=r_name, params=args):
                    return "ΑΠΟΡΡΙΨΗ: ο χρήστης σταμάτησε την εκτέλεση." if self._stop else dispatch(self.ws, name, params)

                jobs.append((call, r_name, args, None if error else pool.submit(_read), error))
            for call, r_name, args, future, error in jobs:
                try:
                    result = error or future.result()
                except Exception as exc:
                    result = f"ΣΦΑΛΜΑ: {type(exc).__name__}: {exc}"
                if r_name == "read_file" and not args.get("outline") and not result.startswith(("ΣΦΑΛΜΑ", "ΑΠΟΡΡΙΨΗ", "ΑΠΟΤΡΟΠΗ")):
                    self.repair.note_read(args["path"])
                yield call, result, False

    def _collect_read_wave(self, calls, index: int, workers: int) -> list:
        group, resources = [], set()
        while index + len(group) < len(calls) and len(group) < workers:
            call = calls[index + len(group)]
            resource = read_resource(self.ws, call)
            if resource is None or resource in resources:
                break
            resources.add(resource)
            group.append(call)
        return group

    def _collect_write_wave(self, calls, index: int, workers: int) -> list:
        if workers <= 1:
            return []
        group, claimed = [], set()
        while index + len(group) < len(calls) and len(group) < workers:
            w_call = calls[index + len(group)]
            w_paths = write_resources(self.ws, w_call)
            if not w_paths or any(p in claimed for p in w_paths):
                break
            claimed.update(w_paths)
            group.append(w_call)
        return group

    def _execute_calls(self, calls, turn_tools, step):
        """MEU-style segmented batch execution: independent reads AND non-overlapping writes run in parallel waves."""
        workers = max(1, min(8, int(self.config.parallel_tool_workers)))
        index = 0
        while index < len(calls):
            read_group = self._collect_read_wave(calls, index, workers)
            if len(read_group) >= 2 and not self._stop:
                yield from self._execute_parallel_reads(read_group, turn_tools, step, workers)
                index += len(read_group)
                continue
            write_group = self._collect_write_wave(calls, index, workers)
            if len(write_group) >= 2 and not self._stop:
                yield from self._execute_parallel_writes(write_group, turn_tools, step, workers)
                index += len(write_group)
                continue
            call = calls[index]
            self.events.emit("tool_call", name=call["name"], arguments=call["arguments"], step=step)
            self._call_is_last = index == len(calls) - 1
            yield call, *self._execute_call(call, turn_tools)
            index += 1

    def _model_reply(self, request, tools, step):
        stream = getattr(self.model, "chat_stream", None)
        if not self.config.stream_responses or not callable(stream):
            try:
                return self.model.chat(request, tools, cache_key=self.cache_id)
            except Exception as exc:
                self._progress_report("Η κλήση μοντέλου απέτυχε: " + str(exc))
                raise
        stream_id = uuid.uuid4().hex
        self.events.emit("stream_start", stream_id=stream_id, step=step, model=self.config.model)
        batcher = DeltaBatcher(
            lambda text: self.events.emit("stream_delta", stream_id=stream_id, text=text)
        )
        reason_batcher = DeltaBatcher(
            lambda text: self.events.emit("stream_reasoning", stream_id=stream_id, text=text)
        )
        stream_kwargs = {"cache_key": self.cache_id, "on_delta": batcher.feed, "should_stop": lambda: self._stop}
        if getattr(self.model, "_supports_reasoning_stream", False):
            stream_kwargs["on_reasoning"] = reason_batcher.feed
        try:
            reply, usage = stream(request, tools, **stream_kwargs)
            reason_batcher.flush()
            batcher.flush()
            self.events.emit("stream_end", stream_id=stream_id,
                             status="tools" if reply.get("tool_calls") else "complete")
            return reply, usage
        except ModelStopped:
            self._stop = True
            reason_batcher.flush()
            batcher.flush()
            self.events.emit("stream_end", stream_id=stream_id, status="stopped")
            return {"content": "", "tool_calls": []}, {}
        except Exception as exc:
            reason_batcher.flush()
            batcher.flush()
            self.events.emit("stream_end", stream_id=stream_id, status="error")
            self._progress_report("Η ροή απάντησης απέτυχε: " + str(exc))
            raise

    def _has_implementation_changes(self):
        return _prompts.has_implementation_changes(self)

    def _accept_completion(self, args):
        return _prompts.accept_completion(self, args)

    def _finish_completion(self):
        return _prompts.finish_completion(self)

    def _check_feedback(self, ok: bool, output: str, step: int, command: str | None = None) -> str:
        if ok:
            self.events.emit("verify", ok=True, output=output, step=step)
            self._task_checks = getattr(self, "_task_checks", 0) + 1
            self._verified_generation = getattr(self, "_mutation_generation", 0)
            was_repairing = self.repair.pending
            self.repair.passed()
            self._verify_failures = 0
            if was_repairing:
                self.events.emit("repair", phase="passed", text="Η διόρθωση επαληθεύτηκε από τον ίδιο έλεγχο.")
            # Η υπενθύμιση εκεί που παίρνεται η απόφαση: η οδηγία του system prompt ξεχνιόταν και μετά τα πράσινα
            # tests γίνονταν 5 περιττές κινήσεις, ~40% του κόστους (δοκιμή 2026-12-01).
            done_hint = GREEN_DONE_HINT if getattr(self, "_task_writes", None) else ""
            return "[ΑΥΤΟΜΑΤΟΣ ΕΛΕΓΧΟΣ] πέρασε=True\n" + output + done_hint
        if '[OWNER_DENIED]' in output:
            self.events.emit("verify", ok=False, output=output, step=step)
            self._owner_denied=True
            self._trusted_blocker = output
            return '[ΑΥΤΟΜΑΤΟΣ ΕΛΕΓΧΟΣ] Δεν εκτελέστηκε: ' + output
        if _inconclusive_check(output):
            # Έξοδος μόνο με exit code και καθόλου περιεχόμενο: το πιο συχνό αίτιο είναι
            # φίλτρο με λάθος κωδικοσελίδα (π.χ. `| findstr /C:"πέρασαν"`), όχι πραγματική αποτυχία.
            # Δεν μπαίνουμε σε κύκλο διόρθωσης που απαιτεί αλλαγή αρχείου για να ξανατρέξει έλεγχος.
            self.events.emit("verify", ok=False, output=output, step=step)
            return ("[ΕΛΕΓΧΟΣ ΧΩΡΙΣ ΣΥΜΠΕΡΑΣΜΑ] Ο έλεγχος επέστρεψε μη μηδενικό exit code αλλά "
                    "καθόλου έξοδο. Τρέξε την κανονική εντολή ελέγχου χωρίς φίλτρα "
                    "(χωρίς `| findstr` ή `| grep`) και ανέφερε το πραγματικό αποτέλεσμα.")
        self.events.emit("verify", ok=False, output=output, step=step)
        if "record_diagnosis" in self._turn_tools:
            self._set_mode("debug", reason="απέτυχε ο έλεγχος — αυτόματη διάγνωση")
        feedback = self.repair.failed(output)
        if getattr(self.ws, "update_validator", None):
            self._trusted_blocker = verification_blocker(output)
            if self._trusted_blocker:
                self.repair.failure["external_blocker"] = True
        self.repair.failure["command"] = command or self.config.verify_command
        feedback += "\nΥποχρεωτικός επανέλεγχος: " + self.repair.failure["command"]
        self._verify_failures = self.repair.attempts
        self.events.emit("repair", phase="investigate", text=self.repair.failure["error"], test=self.repair.failure["test"])
        return feedback

    def _verification_cycle(self, step: int) -> str:
        ok, output = self._verify()
        command = self._last_verify_command
        feedback = self._check_feedback(ok, output, step, command)
        if ok and command != self.config.verify_command and self.config.verify_command:
            ok, output = self._verify()
            feedback += "\n" + self._check_feedback(ok, output, step, self._last_verify_command)
        return feedback

    def _try_local_slash(self, text: str, internal: bool) -> str | None:
        if internal or getattr(self, "_child_depth", 0):
            return None
        from .slash_commands import handle_local_slash_command

        return handle_local_slash_command(self, text)

    def _maybe_capture_skill(self, internal: bool) -> None:
        if (internal or getattr(self, "_child_depth", 0) or self._stop
                or self._owner_denied or self.repair.pending or self._filesystem_failure
                or not any(e.kind == "answer" for e in self.events.log[self._turn_event_start:])):
            return
        try:
            from .skills import Skills

            Skills(self.ws.root).capture(
                self.events.log[self._turn_event_start:], self.task.goal,
                allow_readback=self.mode in ("assistant", "architect"), completed=True,
                traits=getattr(getattr(self, "mcp", None), "entries", {}),
                used_skills=getattr(self, "_used_skills_in_turn", ()),
            )
        except (OSError, ValueError) as exc:
            self.events.emit("learning_error", text=str(exc))

    def _checkpoint_outside(self, file_path: str | Path) -> str | None:
        """Create a project-level shadow checkpoint before mutating an external folder."""
        if self.checkpoint_store is None:
            return None
        from .checkpoints import Checkpoints, external_checkpoint_target

        ext_root = external_checkpoint_target(self.ws.root, file_path)
        if ext_root is None:
            return None
        ext_map = getattr(self, "_external_checkpoints", None)
        if ext_map is None:
            ext_map = {}
            self._external_checkpoints = ext_map
        if ext_root in ext_map:
            return ext_map[ext_root][1]
        try:
            digest = hashlib.sha256(str(ext_root).encode("utf-8")).hexdigest()[:16]
            store_dir = self.ws.resolve(f".agent/external_checkpoints/{digest}")
            cp = Checkpoints(ext_root, folder=store_dir)
            ext_key = cp.begin()
            ext_map[ext_root] = (cp, ext_key)
            return ext_key
        except (OSError, ValueError) as exc:
            self.events.emit("checkpoint_error", text=f"({ext_root.name}): {exc}")
            return None

    def chat(self, text: str, internal: bool = False, attachments=None) -> str:
        pin_reply = self._try_local_slash(text, internal)
        if pin_reply is not None:
            self.events.emit("answer", text=pin_reply)
            return pin_reply
        self._attachment_blocks = list(attachments or [])
        self.last_checkpoint = ''
        self._external_checkpoints = {}
        key = ''
        if self.checkpoint_store is not None:
            try:
                key = self.checkpoint_store.begin()
                self.last_checkpoint = key
            except (OSError, ValueError) as exc:
                self.events.emit('checkpoint_error', text=str(exc))
        if not internal and not getattr(self,'_child_depth',0):
            self._learning_proposals=set()
        try:
            answer=self._chat(text,internal)
            self._maybe_capture_skill(internal)
            return answer
        finally:
            if key:
                try:self.checkpoint_store.finish(key)
                except (OSError, ValueError) as exc:self.events.emit('checkpoint_error',text=str(exc))
            for ext_cp, ext_key in list(self._external_checkpoints.values()):
                try:
                    ext_cp.finish(ext_key)
                except (OSError, ValueError) as exc:
                    self.events.emit('checkpoint_error', text=str(exc))

    def _chat(self, text: str, internal: bool = False) -> str:
        from . import agent_loop as _loop

        return _loop.run_chat_turn(self, text, internal)

    def _repair_report(self):
        if self.task.goal:
            self.task.status = "blocked"
        report = self.repair.terminal()
        self.messages.append({"role":"assistant","content":report})
        return report

    def _stopped_report(self):
        report = "Σταμάτησα όπως ζήτησες."
        self.messages.append({"role": "assistant", "content": report})
        return report

    def _progress_report(self, reason: str) -> str:
        return _prompts.progress_report(self, reason)

    def _verify(self) -> tuple[bool, str]:
        command = (self.repair.failure.get("command") if self.repair.pending else None) or self.config.verify_command
        self._last_verify_command = command
        output = dispatch(self.ws, "run_command", {"command": command})
        return output.startswith("returncode=0"), output
