"""Background Session Runner & Projects Hub Auto-Focus detector.

Allows opening another chat or starting a new chat while an existing chat
continues running safely in the background (with per-session agent, transcript,
running spinner & unread completion badge).
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .projects_hub import _IGNORED_DIRS, is_projects_hub_root
from .sessions import SessionStore


def session_key(root: Path | str, session_id: str) -> tuple[str, str]:
    try:
        norm_root = str(Path(root).expanduser().resolve()).casefold()
    except OSError:
        norm_root = str(root).casefold()
    return (norm_root, str(session_id or ""))


@dataclass
class BackgroundSessionSlot:
    session_id: str
    root: Path
    agent: Any
    store: SessionStore
    transcript: list[dict] = field(default_factory=list)
    files: list[dict] = field(default_factory=list)
    streaming: dict | None = None
    busy: bool = True
    error: str = ""
    stop_flag: bool = False
    unread: bool = False
    started_at: float = 0.0
    sub_token: Any = None
    bg_events: list[dict] = field(default_factory=list)


def ensure_bg_store(state: Any) -> dict[tuple[str, str], BackgroundSessionSlot]:
    runs = getattr(state, "_bg_runs", None)
    if runs is None:
        runs = {}
        state._bg_runs = runs
    return runs


def ensure_unread_set(state: Any) -> set[tuple[str, str]]:
    unread = getattr(state, "_unread_sessions", None)
    if unread is None:
        unread = set()
        state._unread_sessions = unread
    return unread


def save_slot_to_disk(slot: BackgroundSessionSlot) -> None:
    if slot.store is None or slot.agent is None or not slot.session_id:
        return
    slot.store.save(
        slot.session_id,
        messages=slot.agent.messages,
        tokens=slot.agent.tokens,
        transcript=slot.transcript,
        repair=slot.agent.repair.snapshot(),
        task_state=slot.agent.task.snapshot(),
        request_cache={
            "key": slot.agent.cache_id,
            "context": slot.agent.context.snapshot_transport(slot.agent.messages),
        },
        files=slot.files,
    )


def clone_fresh_agent(state: Any, root: Path) -> Any:
    """Create a fresh Akatikito instance for foreground while a background run keeps its own agent."""
    from . import advanced
    from .agent import Akatikito
    from .config import Config

    src = state.agent.config
    cfg = Config(
        model=getattr(state.agent, "_default_model_name", src.model),
        fast_provider=src.fast_provider,
        fast_model=src.fast_model,
        fast_base_url=src.fast_base_url,
        fast_api_key=src.fast_api_key,
        smart_provider=src.smart_provider,
        smart_model=src.smart_model,
        smart_base_url=src.smart_base_url,
        smart_api_key=src.smart_api_key,
        fallback_provider=src.fallback_provider,
        fallback_model=src.fallback_model,
        fallback_base_url=src.fallback_base_url,
        fallback_api_key=src.fallback_api_key,
        base_url=getattr(state.agent, "_default_base_url", src.base_url),
        api_key=getattr(state.agent, "_default_api_key", src.api_key),
        max_steps=src.max_steps,
        verify_command=src.verify_command,
        checkpoints=src.checkpoints,
        code_engine_mode=state.settings.code_engine_mode,
        code_engine_workers=state.settings.code_engine_workers,
        reasoning_effort=state.settings.reasoning_effort,
        ui_language=state.settings.ui_language,
        notes_folder=state.settings.notes_folder,
        email_account_path=src.email_account_path,
    )
    fresh = Akatikito(root=str(root), config=cfg)
    fresh._blocked_advanced_tools = advanced.blocked_tools(state.settings)
    fresh.ws.advanced_settings = state.settings
    fresh._ui_sub = fresh.events.subscribe(state.emit_event)
    state._bind_permissions(fresh)
    return fresh


def _detach_agent_ui(agent: Any) -> None:
    sub = getattr(agent, "_ui_sub", None)
    if sub is not None and hasattr(agent, "events") and hasattr(agent.events, "unsubscribe"):
        agent.events.unsubscribe(sub)
        agent._ui_sub = None


def _attach_agent_ui(state: Any, agent: Any) -> None:
    if getattr(agent, "_ui_sub", None) is None and hasattr(agent, "events"):
        agent._ui_sub = agent.events.subscribe(state.emit_event)


_BG_WRITE_TOOLS = frozenset((
    "edit_file", "replace_symbol", "write_file",
    "create_word_document", "create_excel_sheet", "create_pdf_document", "convert_data_file",
))


def _record_bg_file(slot: BackgroundSessionSlot, data: dict) -> None:
    if data.get("name") not in _BG_WRITE_TOOLS:
        return
    res_str = str(data.get("result", ""))
    if not (res_str.startswith(("ΕΓΙΝΕ", "OK:")) or data.get("recovery_required")):
        return
    paths = data.get("paths") or ([data.get("path")] if data.get("path") else [])
    action = (
        "ατελής επαναφορά" if data.get("recovery_required")
        else ("νέο" if data.get("name") != "edit_file" and data.get("name") != "replace_symbol" else "αλλαγή")
    )
    for rel in paths:
        if not rel:
            continue
        rel_s = str(rel)
        slot.files = [f for f in slot.files if f.get("path") != rel_s]
        slot.files.insert(0, {"path": rel_s, "action": action})


def _make_bg_listener(slot: BackgroundSessionSlot):
    """Capture background progress, reasoning & modified files so switching back restores full live state."""
    def _on_event(event: Any) -> None:
        kind = getattr(event, "kind", "")
        data = getattr(event, "data", None) or {}
        if kind == "stream_start":
            slot.streaming = {"id": data.get("stream_id", ""), "text": "", "reasoning": "", "status": "active", "model": data.get("model", "")}
            return
        if kind in ("stream_delta", "stream_reasoning", "stream_end"):
            if slot.streaming is None:
                slot.streaming = {"id": data.get("stream_id", ""), "text": "", "reasoning": "", "status": "active", "model": ""}
            if kind == "stream_reasoning" or data.get("channel") == "reasoning":
                slot.streaming["reasoning"] = slot.streaming.get("reasoning", "") + str(data.get("text", ""))
            elif kind == "stream_delta":
                slot.streaming["text"] = slot.streaming.get("text", "") + str(data.get("text", ""))
            else:
                st = str(data.get("status", "complete"))
                slot.streaming = None if st == "tools" else {**slot.streaming, "status": st}
            return
        if kind == "tool_result":
            _record_bg_file(slot, data)
        if kind:
            slot.bg_events.append({"kind": kind, "data": dict(data)})
            if len(slot.bg_events) > 80:
                del slot.bg_events[:-80]
    return _on_event


def _detach_bg_listener(slot: BackgroundSessionSlot) -> None:
    if slot.sub_token is not None and hasattr(slot.agent, "events") and hasattr(slot.agent.events, "unsubscribe"):
        slot.agent.events.unsubscribe(slot.sub_token)
        slot.sub_token = None


def park_active_run(state: Any) -> BackgroundSessionSlot | None:
    """Move the currently running foreground chat into _bg_runs so the user can switch chats freely."""
    if not getattr(state, "busy", False) or state.agent is None:
        return None
    if not state.session_id and state.store is not None:
        state.session_id = state.store.create()
    sid = str(state.session_id or "")
    if not sid:
        return None
    root = Path(state.agent.ws.root).resolve()
    slot = BackgroundSessionSlot(
        session_id=sid,
        root=root,
        agent=state.agent,
        store=state.store or SessionStore(root),
        transcript=state.transcript,
        files=state.files,
        streaming=state.streaming,
        busy=True,
        error=state.error,
        stop_flag=state.stop_flag,
        started_at=getattr(state, "started_at", 0.0),
    )
    _detach_agent_ui(state.agent)
    if hasattr(state.agent, "events"):
        slot.sub_token = state.agent.events.subscribe(_make_bg_listener(slot))
    state.agent._bg_slot = slot
    state.agent._session_id = sid
    ensure_bg_store(state)[session_key(root, sid)] = slot
    try:
        save_slot_to_disk(slot)
    except (OSError, ValueError) as save_exc:
        slot.error = slot.error or f"Δεν αποθηκεύτηκε η συνομιλία: {save_exc}"
    state.busy = False
    state.streaming = None
    state.stop_flag = False
    state.error = ""
    return slot


def pop_background_run(state: Any, root: Path, session_id: str) -> BackgroundSessionSlot | None:
    """If the requested session is currently running in the background, bring it back to foreground."""
    runs = ensure_bg_store(state)
    key = session_key(root, session_id)
    slot = runs.pop(key, None)
    ensure_unread_set(state).discard(key)
    if slot is None:
        return None
    slot.unread = False
    _detach_bg_listener(slot)
    if hasattr(slot.agent, "_bg_slot"):
        slot.agent._bg_slot = None
    _attach_agent_ui(state, slot.agent)
    state.agent = slot.agent
    state.store = slot.store
    state.session_id = slot.session_id
    state.transcript = slot.transcript
    state.files = slot.files
    state.streaming = slot.streaming
    state.busy = slot.busy
    state.error = slot.error
    state.stop_flag = slot.stop_flag
    state.started_at = slot.started_at
    return slot


def finish_run_for_agent(state: Any, run_agent: Any, *, answer: str | None, err: str | None, meta: dict) -> None:
    """Finalize a turn whether run_agent is still in foreground or was parked in background."""
    slot: BackgroundSessionSlot | None = getattr(run_agent, "_bg_slot", None)
    if slot is None and state.agent is run_agent:
        if answer is not None:
            state.transcript.append({"role": "assistant", "text": answer or "(χωρίς απάντηση)", **meta})
            state.push("answer", text=answer)
            state._save_session()
        elif err is not None:
            state.error = err
            state.push("fatal", text=err)
        return
    if slot is None:
        return
    _detach_bg_listener(slot)
    if answer is not None:
        slot.transcript.append({"role": "assistant", "text": answer or "(χωρίς απάντηση)", **meta})
    elif err is not None:
        slot.error = err
    slot.busy = False
    slot.streaming = None
    slot.unread = True
    try:
        save_slot_to_disk(slot)
    except (OSError, ValueError) as save_exc:
        slot.error = slot.error or f"Δεν αποθηκεύτηκε η συνομιλία: {save_exc}"
    key = session_key(slot.root, slot.session_id)
    ensure_bg_store(state).pop(key, None)
    ensure_unread_set(state).add(key)
    first_user = next((m.get("text", "") for m in slot.transcript if m.get("role") == "user"), "")
    title = (first_user[:50] or slot.root.name)
    state.push("bg_session_done", session_id=slot.session_id, project=str(slot.root), title=title, error=err or "")


def annotate_session_rows(state: Any, rows: list[dict]) -> list[dict]:
    """Attach live `running`, `unread`, and `needs_approval` flags to session rows."""
    runs = ensure_bg_store(state)
    unread = ensure_unread_set(state)
    approvals = getattr(state, "approvals", None)
    clarify = getattr(state, "clarify", None)
    waiting_sids = {
        str(p.get("session_id") or "")
        for p in (
            (approvals.pending() if approvals is not None else [])
            + (clarify.pending() if clarify is not None else [])
        )
        if p.get("session_id")
    }
    fg_key = (
        session_key(state.agent.ws.root, state.session_id)
        if (state.agent is not None and state.session_id)
        else None
    )
    seen: set[tuple[str, str]] = set()
    out: list[dict] = []
    for row in rows:
        key = session_key(row.get("project", ""), row.get("id", ""))
        seen.add(key)
        is_fg_running = bool(state.busy and fg_key == key)
        is_bg_running = bool(key in runs and runs[key].busy)
        out.append({
            **row,
            "running": is_fg_running or is_bg_running,
            "unread": key in unread and not is_fg_running,
            "needs_approval": str(row.get("id", "")) in waiting_sids,
        })
    for key, slot in runs.items():
        if key in seen or not slot.busy:
            continue
        first_user = next((m.get("text", "") for m in slot.transcript if m.get("role") == "user"), "")
        out.insert(0, {
            "id": slot.session_id,
            "title": (first_user[:60] or "Ενεργή συνομιλία"),
            "project": str(slot.root),
            "project_name": slot.root.name,
            "updated_at": slot.started_at or 0.0,
            "pinned": False,
            "running": True,
            "unread": False,
            "needs_approval": slot.session_id in waiting_sids,
        })
    return out


def snapshot_hub_subdirs(root: Path, settings: Any) -> set[str] | None:
    """Capture existing direct child folders when working in the Projects Hub root."""
    if not is_projects_hub_root(root, settings):
        return None
    try:
        return {
            p.name.casefold()
            for p in Path(root).iterdir()
            if p.is_dir() and p.name not in _IGNORED_DIRS and not p.name.startswith(".")
        }
    except OSError:
        return None


def detect_created_project_dir(root: Path, settings: Any, before: set[str] | None) -> dict | None:
    """If a single brand-new project subfolder was created in the Projects Hub during this turn, return it."""
    if before is None or not is_projects_hub_root(root, settings):
        return None
    try:
        created = [
            p.resolve()
            for p in Path(root).iterdir()
            if p.is_dir()
            and p.name not in _IGNORED_DIRS
            and not p.name.startswith(".")
            and p.name.casefold() not in before
        ]
    except OSError:
        return None
    if len(created) == 1:
        return {"path": str(created[0]), "name": created[0].name}
    return None


def _finalize_foreground_turn(state: Any) -> None:
    try:
        state._save_session()
    except (OSError, ValueError, RuntimeError) as exc:
        state.error = f"Δεν αποθηκεύτηκε η συνομιλία: {exc}"
    state.busy = False
    state.push("done")
    if not state.stop_flag:
        try:
            from .message_queue import drain_message_queue

            if not drain_message_queue(state):
                state._drain_auto_tasks()
        except Exception:  # quality: allow BLE001 — queue/auto-task drain must not crash worker thread
            return


def _resolve_actual_model_and_provider(run_agent: Any, settings: Any, fallback_model: str, fallback_provider: str) -> tuple[str, str]:
    actual_model = str(getattr(run_agent.config, "model", "") or fallback_model)
    tier = str(getattr(run_agent, "_session_route_tier", "") or "")
    actual_prov = fallback_provider
    if tier == "smart" and getattr(settings, "smart_provider", "") and actual_model == getattr(settings, "smart_model", ""):
        actual_prov = str(settings.smart_provider)
    elif tier == "fast" and getattr(settings, "fast_provider", "") and actual_model == getattr(settings, "fast_model", ""):
        actual_prov = str(settings.fast_provider)
    return actual_model, actual_prov


def run_chat_turn(
    state: Any,
    run_agent: Any,
    text: str,
    attachment_blocks: list,
    model_name: str,
    provider: str,
) -> None:
    """Execute one chat turn with full support for background parking and Projects Hub auto-focus."""
    from .process_lock import session_lock
    from .usage_ledger import summarize_turn_delta

    hub_before = snapshot_hub_subdirs(run_agent.ws.root, state.settings)
    tok_before = dict(run_agent.tokens)
    lock_sid = str(getattr(state, "session_id", "") or id(run_agent))
    try:
        with session_lock(run_agent.ws.root, lock_sid):
            answer = run_agent.chat(text, attachments=attachment_blocks) if attachment_blocks else run_agent.chat(text)
        actual_model, actual_prov = _resolve_actual_model_and_provider(run_agent, state.settings, model_name, provider)
        meta = {
            "model": actual_model,
            "provider": actual_prov,
            "checkpoint": run_agent.last_checkpoint,
            "usage": summarize_turn_delta(
                tok_before,
                run_agent.tokens,
                (state.settings.model_prices or {}).get(actual_model),
            ),
        }
        finish_run_for_agent(state, run_agent, answer=answer, err=None, meta=meta)
        created = detect_created_project_dir(run_agent.ws.root, state.settings, hub_before)
        if created and state.agent is run_agent:
            state.suggested_project_focus = created
            state.push("project_focus_suggested", **created)
        # Μια γνώση που βρέθηκε και δούλεψε δεν χάνεται: γίνεται συνταγή του έργου.
        try:
            from .turn_lessons import capture as capture_lesson
            lesson = capture_lesson(run_agent)
            if lesson:
                state.notice = f"🧠 Καταγράφηκε γνώση: {lesson['name']}"
                state.push("lesson_saved", **lesson)
        except Exception:  # quality: allow BLE001 — η καταγραφή δεν σπάει ποτέ τον γύρο
            lesson = None
    except Exception as exc:  # quality: allow BLE001 — turn boundary reports any failure cleanly to UI
        finish_run_for_agent(state, run_agent, answer=None, err=f"{type(exc).__name__}: {exc}", meta={})
    finally:
        if getattr(run_agent, "_bg_slot", None) is None and state.agent is run_agent:
            _finalize_foreground_turn(state)


def _acquire_send_slot(state: Any, text: str, attachments, submission_id: str) -> dict | None:
    """Atomically check/claim `state.busy` under `state._lock`; return early response if busy or blocked."""
    with state._lock:
        if state.restart_required:
            return {"error": "Η αναβάθμιση εφαρμόστηκε. Κλείσε και άνοιξε την εφαρμογή."}
        if state.agent is None:
            return {"error": "Δεν έχεις συνδεθεί ακόμα."}
        if state.busy:
            from .message_queue import enqueue_if_busy
            res = enqueue_if_busy(state, text, attachments)
            if res.get("ok"):
                state.submissions.record(submission_id, res)
            return res
        voice_job = state.voice.status().get("job") or {}
        if state.voice.busy() and voice_job.get("kind") == "transcribe":
            return {"error": "Ολοκλήρωσε ή ακύρωσε πρώτα την υπαγόρευση."}
        state.busy = True
        return None


def send_chat_message(state: Any, text: str, attachments=None, submission_id: str = "") -> dict:
    """Thread-safe entry point for `AppState.send`: claims `busy` atomically before attachments/routing."""
    prev = state.submissions.get(submission_id) if submission_id else None
    if prev is not None:
        return {**prev, "duplicate": True}
    early = _acquire_send_slot(state, text, attachments, submission_id)
    if early is not None:
        return early
    started = False
    try:
        text = (text or "").strip()
        from .code_engine_orchestrator import sync_pending_to_agent
        sync_pending_to_agent(state)
        if not text:
            return {"error": "Κενό μήνυμα."}
        from .attachments import Attachments
        from .vision_detect import resolve_supports_vision
        if not state.agent.config.supports_vision:
            state.agent.config.supports_vision = resolve_supports_vision(
                state.agent.config.base_url, state.agent.config.model, state.settings.vision_models
            )
        try:
            attachment_blocks, attachment_names = Attachments(state.agent.ws).content(
                attachments or [], state.agent.config.supports_vision
            )
        except (OSError, ValueError, TypeError) as exc:
            return {"error": str(exc)}
        from .intent import resolve_selection
        from .projects_hub import maybe_auto_isolate_new_project
        resolved, _ = resolve_selection(text, state.agent.messages)
        boundary_seq = state.event_seq
        route_err, routed = state._maybe_route_self_upgrade(resolved)
        if route_err:
            return route_err
        routed = maybe_auto_isolate_new_project(state, resolved, already_routed=routed)
        if routed:
            boundary_seq = state.event_seq
        if resolved != text:
            state.agent._pending_owner_goal = resolved
            state.agent.task.begin(resolved, state.agent.messages)
        state.streaming = None
        state.stop_flag = False
        state.error = ""
        state.started_at = time.time()
        model_name, provider = state.agent.config.model, state.settings.provider
        state.transcript.append({"role": "user", "text": text, "attachments": attachment_names})
        state._save_session()
        state.agent._session_id = str(state.session_id or "")
        state.push("user", text=text)
        run_agent = state.agent
        state.suggested_project_focus = None
        threading.Thread(
            target=run_chat_turn,
            args=(state, run_agent, text, attachment_blocks, model_name, provider),
            daemon=True,
        ).start()
        started = True
        out = {"ok": True, "conversation_changed": True, "last_seq": boundary_seq} if routed else {"ok": True}
        state.submissions.record(submission_id, out)
        return out
    finally:
        if not started:
            with state._lock:
                state.busy = False
