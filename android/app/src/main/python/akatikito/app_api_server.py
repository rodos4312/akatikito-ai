"""Local HTTP API server and request handler extracted from app_api.py."""
from __future__ import annotations

import json
import logging
import os
import secrets
import socket
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TYPE_CHECKING

from .antigravity_api import ANTIGRAVITY_POST_ROUTES
from .api_security import MAX_BODY, request_allowed

if TYPE_CHECKING:
    from .app_api import AppState

APP_ROOT = Path(__file__).resolve().parents[1]
UI_FILE = APP_ROOT / "akatikito" / "ui.html"
UI_DIR = APP_ROOT / "akatikito" / "ui"


def _version() -> str:
    from . import __version__

    return __version__


def _post_connect(state: AppState, d: dict) -> dict:
    return state.connect(
        provider=d.get("provider", ""),
        base_url=d.get("base_url", ""),
        model=d.get("model", ""),
        api_key=d.get("api_key", ""),
        project=d.get("project", ""),
        verify=d.get("verify", ""),
        confirm_key_destination=d.get("confirm_key_destination") is True,
        context_active_max_bytes=d.get("context_active_max_bytes"),
        auto_compact_threshold=d.get("auto_compact_threshold"),
    )


def _post_mcp_disconnect(state: AppState, d: dict) -> dict:
    if state.busy:
        return {"error": "Περίμενε να ολοκληρωθεί η εργασία."}
    state.mcp.disconnect(d.get("name", ""))
    return {"ok": True}


def _post_mcp_oauth_login(state: AppState, d: dict) -> dict:
    import threading

    name = str(d.get("name") or "").strip()
    with state._lock:
        if state.busy or not state.agent:
            return {"error": "Συνδέσου και ολοκλήρωσε την τρέχουσα εργασία πριν το OAuth login."}
        state.busy = True
        state.stop_flag = False

    def _run() -> None:
        try:
            state.mcp.oauth_login(
                name,
                lambda details: state.approvals.request(
                    state.agent.ws.root,
                    "mcp_oauth",
                    details,
                    "dangerous",
                    stopped=lambda: state.stop_flag,
                    reason=f"Για σύνδεση MCP OAuth ({name})",
                ),
                stopped=lambda: state.stop_flag,
            )
        except (PermissionError, RuntimeError, OSError, ValueError) as exc:
            state.error = str(exc)
            state.push("fatal", text=str(exc))
        finally:
            with state._lock:
                state.busy = False
            state.push("done")

    threading.Thread(target=_run, daemon=True, name="akatikito-mcp-oauth-ui").start()
    return {"ok": True}


def _post_mcp_oauth_logout(state: AppState, d: dict) -> dict:
    if state.busy:
        return {"error": "Περίμενε να ολοκληρωθεί η εργασία."}
    try:
        state.mcp.oauth_logout(str(d.get("name") or "").strip())
        return {"ok": True, "mcp": state.mcp_status()}
    except (OSError, ValueError) as exc:
        return {"error": str(exc)}


def _post_mcp_health(state: AppState, d: dict) -> dict:
    """Owner-initiated MCP health probe / safe reconnect (approved configs only, never replays writes)."""
    from .mcp_client import _config_digest
    from .mcp_health import probe_server

    if state.busy:
        return {"error": "Περίμενε να ολοκληρωθεί η εργασία."}
    state.busy = True
    try:
        row = probe_server(
            state.mcp,
            str(d.get("name") or "").strip(),
            auto_reconnect=d.get("reconnect") is True,
            manual=True,
            stopped=lambda: state.stop_flag,
            digest_fn=_config_digest,
        )
        return {"ok": True, "health": row, "mcp": state.mcp_status()}
    except (OSError, ValueError) as exc:
        return {"error": str(exc)}
    finally:
        state.busy = False


def _post_projects_list(state: AppState, _d: dict) -> dict:
    from .projects_hub import list_projects

    active = str(state.agent.ws.root) if state.agent is not None else state.settings.project
    return {"ok": True, **list_projects(state.settings, active)}


def _post_projects_create(state: AppState, d: dict) -> dict:
    from .projects_hub import create_project, list_projects, resolve_projects_root

    if state.busy or state.self_update:
        return {"error": "Περίμενε να ολοκληρωθεί η τρέχουσα εργασία."}
    name = str(d.get("name") or "").strip()
    parent_raw = str(d.get("parent") or "").strip()
    root = Path(parent_raw).expanduser().resolve() if parent_raw else resolve_projects_root(state.settings)
    try:
        created = create_project(root, name, app_root=APP_ROOT)
    except (OSError, ValueError) as exc:
        return {"error": str(exc)}
    switched = state.switch_project(str(created))
    if isinstance(switched, dict) and switched.get("error"):
        return switched
    return {
        "ok": True,
        "created": str(created),
        "status": switched,
        **list_projects(state.settings, str(created)),
    }


def _post_projects_set_root(state: AppState, d: dict) -> dict:
    from .projects_hub import hide_recent_project, is_app_install_path, list_projects

    if state.busy:
        return {"error": "Περίμενε να ολοκληρωθεί η εργασία."}
    raw = str(d.get("root") or "").strip()
    if raw:
        cand = Path(raw).expanduser().resolve()
        if not cand.is_dir():
            return {"error": f"Ο φάκελος δεν βρέθηκε: {raw}"}
        if is_app_install_path(cand, APP_ROOT):
            return {"error": "Δεν επιτρέπεται ο φάκελος εγκατάστασης του Akatikito ως Χώρος Έργων."}
        state.settings.projects_root = str(cand)
        hide_recent_project(state.settings, str(cand))
    else:
        state.settings.projects_root = ""
    state._save_settings()
    active = str(state.agent.ws.root) if state.agent is not None else state.settings.project
    return {"ok": True, **list_projects(state.settings, active)}


def _post_projects_hide(state: AppState, d: dict) -> dict:
    from .projects_hub import hide_recent_project, list_projects

    target = str(d.get("project") or "").strip()
    if hide_recent_project(state.settings, target):
        state._save_settings()
    active = str(state.agent.ws.root) if state.agent is not None else state.settings.project
    return {"ok": True, **list_projects(state.settings, active)}


def _post_projects_open_folder(state: AppState, d: dict) -> dict:
    import os
    import subprocess
    from .projects_hub import list_projects

    target = str(d.get("project") or "").strip()
    active = str(state.agent.ws.root) if state.agent is not None else state.settings.project
    listing = list_projects(state.settings, active)
    hub_root = listing["projects_root"]
    allowed = {row["path"].casefold(): row["path"] for row in listing["projects"]}
    allowed[hub_root.casefold()] = hub_root
    resolved = allowed.get(str(Path(target).expanduser().resolve()).casefold()) if target else None
    if not resolved:
        return {"error": "Ο φάκελος έργου δεν βρέθηκε στη λίστα έργων."}
    resolved_path = Path(resolved)
    if resolved.casefold() == hub_root.casefold() and not resolved_path.exists():
        resolved_path.mkdir(parents=True, exist_ok=True)
    if not resolved_path.is_dir():
        return {"error": "Ο φάκελος έργου δεν υπάρχει στον δίσκο."}
    if os.name == "nt":
        subprocess.Popen(["explorer.exe", resolved])  # quality: allow FG-DETACHED — launches Windows Explorer UI
    return {"ok": True, "path": resolved}


def _post_disk_cleanup_scan(state: AppState, d: dict) -> dict:
    from .disk_cleanup import scan_disk_cleanup

    scope = str(d.get("scope") or "all").strip().lower()
    if scope not in ("all", "pc", "akatikito"):
        scope = "all"
    drive = str(d.get("drive") or "").strip()
    proj = state.agent.ws.root if state.agent is not None else (Path(state.settings.project) if state.settings.project else None)
    try:
        return scan_disk_cleanup(scope=scope, drive=drive, project_root=proj)
    except ValueError as exc:
        return {"error": str(exc)}


def _post_disk_cleanup_clean(state: AppState, d: dict) -> dict:
    from .disk_cleanup import run_disk_cleanup

    cats = d.get("categories")
    confirm = d.get("confirm") is True
    drive = str(d.get("drive") or "").strip()
    proj = state.agent.ws.root if state.agent is not None else (Path(state.settings.project) if state.settings.project else None)
    try:
        return run_disk_cleanup(cats if isinstance(cats, list) else [], confirm=confirm, drive=drive, project_root=proj)
    except (OSError, ValueError) as exc:
        return {"error": str(exc)}


def _post_disk_cleanup_reveal(state: AppState, d: dict) -> dict:
    from .disk_cleanup_pc import reveal_large_file

    drive = str(d.get("drive") or "").strip()
    proj = state.agent.ws.root if state.agent is not None else (Path(state.settings.project) if state.settings.project else None)
    return reveal_large_file(str(d.get("path") or ""), project_root=proj, drive=drive)


def _post_queue_list(state: AppState, _d: dict) -> dict:
    from .message_queue import active_queue_key

    return {"ok": True, "queued_messages": state.msg_queue.list_items(active_queue_key(state))}


def _post_queue_remove(state: AppState, d: dict) -> dict:
    from .message_queue import active_queue_key

    skey = active_queue_key(state)
    removed = state.msg_queue.remove(str(d.get("id") or ""), session_key=skey)
    items = state.msg_queue.list_items(skey)
    state.push("queue_changed", items=items)
    return {"ok": True, "removed": removed, "queued_messages": items}


def _post_queue_clear(state: AppState, _d: dict) -> dict:
    from .message_queue import active_queue_key

    skey = active_queue_key(state)
    cleared = state.msg_queue.clear(session_key=skey)
    state.push("queue_changed", items=[])
    return {"ok": True, "cleared": cleared, "queued_messages": []}


def _post_security_audit(state: AppState, d: dict) -> dict:
    from .security_auditor import audit_code_and_secrets, audit_dependencies_osv, audit_local_ports, audit_web_posture

    kind = str(d.get("kind") or "code").strip().lower()
    proj = state.agent.ws.root if state.agent is not None else Path(state.settings.project or ".")
    if kind == "code":
        return audit_code_and_secrets(proj)
    if kind == "deps":
        return audit_dependencies_osv(proj)
    if kind == "ports":
        return audit_local_ports()
    if kind == "web":
        return audit_web_posture(str(d.get("url") or ""))
    return {"error": f"Άγνωστος έλεγχος ασφαλείας: '{kind}'."}


def _post_reasoning_effort(state: AppState, d: dict) -> dict:
    val = str(d.get("effort") or "").strip().casefold()
    state.settings.reasoning_effort = val if val in ("low", "medium", "high") else ""
    state._save_settings()
    if state.agent is not None:
        state.agent.config.reasoning_effort = state.settings.reasoning_effort
    return {"ok": True, "reasoning_effort": state.settings.reasoning_effort}


def _post_settings_save(state: AppState, d: dict) -> dict:
    """Save whitelisted settings live without reconnecting or touching active chat/session."""
    from .settings import clamp_auto_compact_threshold

    with state._lock:
        if "auto_compact_threshold" in d:
            thr = clamp_auto_compact_threshold(
                d.get("auto_compact_threshold"),
                state.settings.auto_compact_threshold,
                accept_percent=True,
            )
            state.settings.auto_compact_threshold = thr
            if state.agent is not None:
                state.agent.config.auto_compact_threshold = thr
        if "context_active_max_bytes" in d:
            state.settings.context_active_max_bytes = 0
            if state.agent is not None:
                state.agent.config.context_active_max_bytes = 0
        if "verify_command" in d:
            vcmd = str(d.get("verify_command") or "").strip()
            state.settings.verify_command = vcmd
            if state.agent is not None:
                state.agent.config.verify_command = vcmd
        state._save_settings()
    return {
        "ok": True,
        "auto_compact_threshold": state.settings.auto_compact_threshold,
        "context_active_max_bytes": state.settings.context_active_max_bytes,
        "verify_command": state.settings.verify_command,
    }


def _get_approvals_allowed(state: AppState) -> dict:
    items = [
        {"hash": str(e.get("hash") or "")[:8], "command": str(e.get("command") or ""), "at": float(e.get("at") or 0.0)}
        for e in state.approvals_allowed()
    ]
    return {"items": items}


def _post_approvals_revoke(state: AppState, d: dict) -> dict:
    try:
        ok = state.approvals_revoke(str(d.get("hash") or ""))
    except ValueError as exc:
        return {"error": str(exc)}
    remaining = len(state.approvals_allowed())
    if not ok:
        return {"ok": False, "remaining": remaining, "error": "Δεν βρέθηκε έγκριση."}
    return {"ok": True, "remaining": remaining}


def _post_approvals_revoke_all(state: AppState, _d: dict) -> dict:
    removed = state.approvals_revoke_all()
    return {"ok": True, "removed": removed}


def _post_session_new(state: AppState, d: dict) -> dict:
    if not (isinstance(d, dict) and d.get("keep_project")) and not state.busy and state.agent is not None:
        raw_hub = str(getattr(state.settings, "projects_root", "") or "").strip()
        if raw_hub:
            try:
                hub = Path(raw_hub).expanduser().resolve()
                cur = state.agent.ws.root.resolve()
                if hub.is_dir() and cur != hub and cur.parent == hub:
                    sw = state.switch_project(str(hub))
                    if isinstance(sw, dict) and not sw.get("error"):
                        return sw
            except OSError as exc:
                logging.getLogger(__name__).debug("new_session hub return skipped: %s", exc)
    return state.new_session()


def _post_session_rename(state: AppState, d: dict) -> dict:
    from .sessions import SessionStore

    sid = str(d.get("id") or "").strip()
    title = " ".join(str(d.get("title") or "").split()).strip()
    if not sid or not title:
        return {"error": "Χρειάζεται αναγνωριστικό και νέο όνομα συνομιλίας."}
    proj = str(d.get("project") or "").strip() or (str(state.agent.ws.root) if state.agent is not None else "")
    if not proj:
        return {"error": "Δεν βρέθηκε project για τη συνομιλία."}
    store = state.store if (state.store is not None and state.agent is not None and str(state.agent.ws.root) == proj) else SessionStore(proj)
    rec = store.rename(sid, title)
    if rec is None:
        return {"error": "Η συνομιλία δεν βρέθηκε."}
    return {"ok": True, "id": sid, "title": rec["title"], "sessions": state.sessions()}


POST_ROUTES = {
    "/api/connect": _post_connect,
    "/api/settings/save": _post_settings_save,
    "/api/plugins/action": lambda s, d: s.plugin_action(d),
    "/api/channel/session": lambda s, d: s.channel_session(d.get("id", ""), d.get("project", "")),
    "/api/send": lambda s, d: s.send(d.get("text", ""), d.get("attachments")),
    "/api/steer": lambda s, d: s.steer(d.get("text", "")),
    "/api/clarify/respond": lambda s, d: {"ok": s.clarify.respond(d.get("id", ""), d.get("answers"), str(d.get("outcome") or "submitted"))},
    "/api/reasoning_effort": _post_reasoning_effort,
    "/api/btw": lambda s, d: __import__("akatikito.side_question", fromlist=["answer_side_question"]).answer_side_question(s, d.get("text", "")),
    "/api/stop": lambda s, _d: s.stop(),
    "/api/poll": lambda s, d: s.poll(int(d.get("since", 0))),
    "/api/mode": lambda s, d: s.set_mode(d.get("mode", "")),
    "/api/model": lambda s, d: s.change_model(d.get("model", "")),
    "/api/models": lambda s, d: s.load_models(d.get("provider", ""), d.get("base_url", ""), d.get("api_key", "")),
    "/api/session/open": lambda s, d: s.open_session(d.get("id", ""), d.get("project", "")),
    "/api/session/new": _post_session_new,
    "/api/session/rename": _post_session_rename,
    "/api/session/delete": lambda s, d: s.delete_session(d.get("id", ""), d.get("project", "")),
    "/api/session/pin": lambda s, d: s.pin_session(d.get("id", ""), d.get("pinned") is True, d.get("project", "")),
    "/api/session/branch": lambda s, d: __import__("akatikito.session_branch_export", fromlist=["handle_post_branch"]).handle_post_branch(s, d),
    "/api/session/export": lambda s, d: __import__("akatikito.session_branch_export", fromlist=["handle_post_export"]).handle_post_export(s, d),
    "/api/compact": lambda s, d: s.compact_session(d.get("use_llm", True) is not False),
    "/api/sessions/search": lambda s, d: s.search_sessions(d.get("query", ""), d.get("limit", 20)),
    "/api/restore": lambda s, d: s.restore(d.get("backup", "")),
    "/api/pick-folder": lambda s, _d: s.pick_folder(),
    "/api/voice/config": lambda s, d: s.configure_voice(d),
    "/api/voice/prepare": lambda s, d: s.start_voice(d, True),
    "/api/voice/transcribe": lambda s, d: s.start_voice(d),
    "/api/voice/cancel": lambda s, d: {"ok": s.voice.cancel(d.get("id"))},
    "/api/mcp/connect": lambda s, d: s.mcp_connect(d.get("name", "")),
    "/api/mcp/disconnect": _post_mcp_disconnect,
    "/api/mcp/save": lambda s, d: s.mcp_save(d),
    "/api/mcp/import": lambda s, d: s.mcp_import(d),
    "/api/mcp/remove": lambda s, d: s.mcp_remove(d.get("name", "")),
    "/api/mcp/oauth/login": _post_mcp_oauth_login,
    "/api/mcp/oauth/logout": _post_mcp_oauth_logout,
    "/api/mcp/health": _post_mcp_health,
    "/api/attachments/upload": lambda s, d: s.upload_attachment(d),
    "/api/attachments/screenshot": lambda s, d: s.capture_screenshot(d),
    "/api/reminder/done": lambda s, d: s.finish_reminder(d.get("id", "")),
    "/api/agenda/list": lambda s, _d: s.agenda_list(),
    "/api/agenda/add": lambda s, d: s.agenda_add(d),
    "/api/agenda/toggle": lambda s, d: s.agenda_toggle(d.get("id", ""), d.get("done", True)),
    "/api/agenda/delete": lambda s, d: s.agenda_delete(d.get("id", "")),
    "/api/scheduled/list": lambda s, _d: s.scheduled_list(),
    "/api/scheduled/action": lambda s, d: s.scheduled_action(d.get("id", ""), d.get("action", "")),
    "/api/scheduled/history": lambda s, d: s.scheduled_history(d.get("id", "")),
    "/api/diagnostics/health": lambda s, _d: s.diagnostics_health(),
    "/api/doctor/diagnose": lambda s, d: s.doctor_diagnose(d),
    "/api/doctor/fix": lambda s, d: s.doctor_fix(d),
    "/api/doctor/snapshot": lambda s, d: s.doctor_snapshot(d),
    "/api/diagnostics/export": lambda s, d: s.diagnostics_export(d),
    "/api/i18n": lambda s, d: s.i18n_bundle(d.get("lang")),
    "/api/update/check": lambda s, _d: s.github_update_check(),
    "/api/update/apply": lambda s, d: s.github_update_apply(d),
    "/api/project-profile": lambda s, d: s.project_profile(d),
    "/api/audit": lambda s, d: s.audit_view(d.get("limit", 60)),
    "/api/docs/search": lambda s, d: s.docs_search(d.get("query", ""), d.get("limit", 8)),
    "/api/routines/list": lambda s, _d: s.routines_list(),
    "/api/routines/add": lambda s, d: s.routines_add(d),
    "/api/routines/delete": lambda s, d: s.routines_delete(d.get("id", "")),
    "/api/project/switch": lambda s, d: s.switch_project(d.get("project", "")),
    "/api/projects/list": _post_projects_list,
    "/api/projects/create": _post_projects_create,
    "/api/projects/set-root": _post_projects_set_root,
    "/api/projects/hide": _post_projects_hide,
    "/api/projects/open-folder": _post_projects_open_folder,
    "/api/disk-cleanup/scan": _post_disk_cleanup_scan,
    "/api/disk-cleanup/clean": _post_disk_cleanup_clean,
    "/api/disk-cleanup/reveal": _post_disk_cleanup_reveal,
    "/api/queue/list": _post_queue_list,
    "/api/queue/remove": _post_queue_remove,
    "/api/queue/clear": _post_queue_clear,
    "/api/security-audit": _post_security_audit,
    "/api/files/open-os": lambda s, d: s.open_in_os(d.get("path", ""), d.get("reveal") is True),
    "/api/mobile-bridge/status": lambda s, _d: s.mobile_bridge_status(),
    "/api/mobile-bridge/start": lambda s, d: s.mobile_bridge_start(d.get("port", 0)),
    "/api/mobile-bridge/stop": lambda s, _d: s.mobile_bridge_stop(),
    "/api/approval": lambda s, d: s.answer_approval(
        d.get("id", ""), d.get("allow") is True, d.get("always") is True, d.get("autonomous") is True, d.get("session") is True
    ),
    "/api/approvals/revoke": _post_approvals_revoke,
    "/api/approvals/revoke_all": _post_approvals_revoke_all,
    "/api/learning": lambda s, d: s.learning_view(d.get("offset", 0)),
    "/api/learning/action": lambda s, d: s.learning_action(d),
    "/api/memory": lambda s, d: s.memory_view(d),
    "/api/memory/action": lambda s, d: s.memory_action(d),
    "/api/checkpoint/diff": lambda s, d: s.checkpoint_action(d.get("id", "")),
    "/api/checkpoint/undo": lambda s, d: s.checkpoint_action(d.get("id", ""), True),
    "/api/preferences": lambda s, d: s.set_preferences(d),
    "/api/code_engine": lambda s, d: __import__("akatikito.code_engine_orchestrator", fromlist=["set_code_engine"]).set_code_engine(s, d),
    "/api/provider/save_key": lambda s, d: __import__("akatikito.code_engine_orchestrator", fromlist=["test_and_save_provider_key"]).test_and_save_provider_key(s, d),
    "/api/files/pick": lambda s, _d: s.pick_file(),
    "/api/files/tree": lambda s, d: s.list_project_tree(
        d.get("path", "."), d.get("project"), d.get("offset", 0), d.get("limit", 100), d.get("version", "")
    ),
    "/api/files/plan": lambda s, d: s.files_organize("plan", d),
    "/api/files/apply": lambda s, d: s.files_organize("apply", d),
    "/api/files/undo-plan": lambda s, d: s.files_organize("undo_plan", d),
    "/api/files/undo": lambda s, d: s.files_organize("undo", d),
    "/api/files/history": lambda s, d: s.files_organize("history", d),
    "/api/files/open": lambda s, d: s.open_file(d.get("path", ""), d.get("offset", 0), d.get("version", ""), d.get("project"), d.get("session_id")),
    "/api/files/diff": lambda s, d: s.file_diff(d.get("path", ""), d.get("backup_id", "")),
    "/api/upgrade/start": lambda s, _d: s.start_upgrade(),
    "/api/upgrade/check": lambda s, _d: s.check_upgrade(),
    "/api/upgrade/apply": lambda s, _d: s.apply_upgrade(),
    "/api/upgrade/cancel": lambda s, _d: s.cancel_upgrade(),
    "/api/usage/insights": lambda s, d: s.usage_insights(d.get("month", "")),
    "/api/copy": lambda s, d: s.copy_text(d.get("text", "")),
    "/api/paste": lambda s, d: s.paste_text(d),
    "/api/chat/export": lambda s, d: s.export_chat(d),
    "/api/profiles/action": lambda s, d: s.family_profile_action(d),
    "/api/email/action": lambda s, d: s.email_draft_action(d),
    "/api/background/stop": lambda s, _d: s.background_service_stop(),
    "/api/onboarding/detect-local": lambda s, _d: s.detect_local_ai(),
    "/api/diagnostics/preview": lambda s, _d: s.diagnostics_preview(),
    "/api/open-external": lambda s, d: s.open_external_page(d),
    "/api/goal": lambda s, d: __import__("akatikito.openai_api_bridge", fromlist=["handle_post_goal"]).handle_post_goal(s, d),
    **ANTIGRAVITY_POST_ROUTES,
}


UI_ASSETS = {
    '/ui/style.css': ('style.css', 'text/css; charset=utf-8'),
    '/ui/approvals.js': ('approvals.js', 'text/javascript; charset=utf-8'),
    '/ui/studio.css': ('studio.css', 'text/css; charset=utf-8'),
    '/ui/chat_pro.css': ('chat_pro.css', 'text/css; charset=utf-8'),
    '/ui/chat_ux.css': ('chat_ux.css', 'text/css; charset=utf-8'),
    '/ui/chat.js': ('chat.js', 'text/javascript; charset=utf-8'),
    '/ui/file_cards.js': ('file_cards.js', 'text/javascript; charset=utf-8'),
    '/ui/chat_pro.js': ('chat_pro.js', 'text/javascript; charset=utf-8'),
    '/ui/live_chat.js': ('live_chat.js', 'text/javascript; charset=utf-8'),
    '/ui/icons.js': ('icons.js', 'text/javascript; charset=utf-8'),
    '/ui/menu.js': ('menu.js', 'text/javascript; charset=utf-8'),
    '/ui/session_menu.js': ('session_menu.js', 'text/javascript; charset=utf-8'),
    '/ui/menu.css': ('menu.css', 'text/css; charset=utf-8'),
    '/ui/panel.css': ('panel.css', 'text/css; charset=utf-8'),
    '/ui/chat_polish.css': ('chat_polish.css', 'text/css; charset=utf-8'),
    '/ui/forms.css': ('forms.css', 'text/css; charset=utf-8'),
    '/ui/topbar.css': ('topbar.css', 'text/css; charset=utf-8'),
    '/ui/manage.css': ('manage.css', 'text/css; charset=utf-8'),
    '/ui/sessions.css': ('sessions.css', 'text/css; charset=utf-8'),
    '/ui/icon_bar.js': ('icon_bar.js', 'text/javascript; charset=utf-8'),
    '/ui/page_dock.js': ('page_dock.js', 'text/javascript; charset=utf-8'),
    '/ui/plan_gate.js': ('plan_gate.js', 'text/javascript; charset=utf-8'),
    '/ui/chat_ux.js': ('chat_ux.js', 'text/javascript; charset=utf-8'),
    '/ui/files.js': ('files.js', 'text/javascript; charset=utf-8'),
    '/ui/attachments.js': ('attachments.js', 'text/javascript; charset=utf-8'),
    '/ui/learning.js': ('learning.js', 'text/javascript; charset=utf-8'),
    '/ui/settings.js': ('settings.js', 'text/javascript; charset=utf-8'),
    '/ui/ctx_save.js': ('ctx_save.js', 'text/javascript; charset=utf-8'),
    '/ui/mcp_oauth.js': ('mcp_oauth.js', 'text/javascript; charset=utf-8'),
    '/ui/mcp_health.js': ('mcp_health.js', 'text/javascript; charset=utf-8'),
    '/ui/projects_hub.js': ('projects_hub.js', 'text/javascript; charset=utf-8'),
    '/ui/disk_cleanup.js': ('disk_cleanup.js', 'text/javascript; charset=utf-8'),
    '/ui/msg_queue.js': ('msg_queue.js', 'text/javascript; charset=utf-8'),
    '/ui/security_auditor.js': ('security_auditor.js', 'text/javascript; charset=utf-8'),
    '/ui/code_engine.js': ('code_engine.js', 'text/javascript; charset=utf-8'),
    '/ui/session_tabs.js': ('session_tabs.js', 'text/javascript; charset=utf-8'),
    '/ui/clarify_card.js': ('clarify_card.js', 'text/javascript; charset=utf-8'),
    '/ui/live_preview.js': ('live_preview.js', 'text/javascript; charset=utf-8'),
    '/ui/studio.js': ('studio.js', 'text/javascript; charset=utf-8'),
    '/ui/memory.js': ('memory.js', 'text/javascript; charset=utf-8'),
    '/ui/pro_studio.css': ('pro_studio.css', 'text/css; charset=utf-8'),
    '/ui/pro_studio.js': ('pro_studio.js', 'text/javascript; charset=utf-8'),
    '/ui/antigravity_studio.css': ('antigravity_studio.css', 'text/css; charset=utf-8'),
    '/ui/antigravity_studio.js': ('antigravity_studio.js', 'text/javascript; charset=utf-8'),
}


def make_handler(state: AppState) -> type:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args) -> None:  # σιωπηλό logging
            pass

        def _send(self, payload: dict, code: int = 200) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('X-Frame-Options','DENY')
            self.send_header('Referrer-Policy','no-referrer')
            self.end_headers()
            self.wfile.write(body)

        def _reject(self,payload,code):
            # Closing with unread body bytes can reset TCP before the client sees 403.
            # Discard only bounded raw input; rejected requests never reach JSON/actions.
            self.close_connection=True
            if self.command=="POST" and not getattr(self,'_body_consumed',False) and not self.headers.get('Expect'):
                try:length=max(0,min(65536,int(self.headers.get('Content-Length','0'))))
                except ValueError:length=0
                previous=self.connection.gettimeout()
                deadline=time.monotonic()+.25
                try:
                    while length>0:
                        remaining=deadline-time.monotonic()
                        if remaining<=0:break
                        self.connection.settimeout(remaining)
                        data=self.rfile.read1(min(length,8192))
                        if not data:break
                        length-=len(data)
                except (OSError,ValueError):
                    pass
                finally:
                    self.connection.settimeout(previous)
            self._send(payload,code)

        def _authorized(self, api=True, post=False, allow_bearer=False):
            if not request_allowed(
                self.headers, self.server.server_address[1], self.server.auth_token, api, post, allow_bearer=allow_bearer
            ):
                self._reject({'error':'Η τοπική πρόσβαση απορρίφθηκε.'},403)
                return False
            if post:
                from . import advanced
                denial = advanced.route_denial(state.settings, self.path.split("?")[0])
                if denial:
                    self._reject({'error': denial}, 403)
                    return False
            return True

        def _body(self):
            try:
                length = int(self.headers.get('Content-Length','0'))
                if length < 1 or length > MAX_BODY:
                    self._reject({'error':'Μη έγκυρο μέγεθος αιτήματος.'},413);return None
                if self.headers.get('Transfer-Encoding'):
                    self._reject({'error':'Δεν υποστηρίζεται transfer encoding.'},400);return None
                raw=self.rfile.read(length)
                self._body_consumed=True
                data = json.loads(raw.decode('utf-8'))
                if not isinstance(data,dict):raise ValueError('Expected object')
                return data
            except (ValueError,UnicodeError):
                self._send({'error':'Χρειάζεται έγκυρο JSON object.'},400)
                return None

        def _serve_preview(self, rel_path: str, *, inspect: bool = False) -> None:
            from .preview_server import build_preview_error_html, inject_preview_inspector, resolve_state_preview

            body, ctype, code = resolve_state_preview(state, rel_path)
            if body is None:
                err_html = build_preview_error_html(rel_path, code)
                self.send_response(code)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(err_html)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("X-Frame-Options", "SAMEORIGIN")
                self.end_headers()
                self.wfile.write(err_html)
                return
            if inspect:
                body = inject_preview_inspector(body, ctype)
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "SAMEORIGIN")
            self.send_header("Content-Security-Policy", "sandbox allow-scripts allow-forms allow-modals allow-popups")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            path, _, query = self.path.partition("?")
            _ui_assets = UI_ASSETS
            if path.startswith("/preview/"):
                from .preview_server import preview_request_allowed
                if not preview_request_allowed(self.headers, self.server.server_address[1]):
                    self._reject({"error": "Η τοπική πρόσβαση απορρίφθηκε."}, 403); return
                self._serve_preview(path[len("/preview/"):], inspect=("ag_inspect=1" in query)); return
            if not self._authorized(
                api=path not in ('/', '/onboarding.js', *_ui_assets),
                allow_bearer=path.startswith("/v1/"),
            ):return
            if path == "/":
                body = UI_FILE.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif path in _ui_assets:
                fname, ctype = _ui_assets[path]
                body = (UI_DIR / fname).read_bytes()
                self.send_response(200)
                self.send_header('Content-Type', ctype)
                self.send_header('Content-Length', str(len(body)))
                self.send_header('Cache-Control', 'no-store')
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.end_headers();self.wfile.write(body)
            elif path == '/onboarding.js':
                body=UI_FILE.with_name('onboarding.js').read_bytes()
                self.send_response(200)
                self.send_header('Content-Type','text/javascript; charset=utf-8')
                self.send_header('Content-Length',str(len(body)))
                self.send_header('Cache-Control','no-store')
                self.send_header('X-Content-Type-Options','nosniff')
                self.end_headers();self.wfile.write(body)
            elif path == "/api/status":
                self._send(state.status())
            elif path == "/api/providers":
                self._send(state.providers())
            elif path == "/api/plugins":
                self._send(state.plugins_view())
            elif path == "/api/sessions":
                self._send({"sessions": state.sessions()})
            elif path == "/api/backups":
                self._send({"backups": state.backups()})
            elif path == "/api/profiles":
                self._send(state.family_profiles_view())
            elif path == "/api/email/drafts":
                self._send(state.email_drafts_view())
            elif path == "/api/background/status":
                self._send(state.background_service_status())
            elif path == "/api/diagnostics/preview":
                self._send(state.diagnostics_preview())
            elif path == "/api/approvals/allowed":
                self._send(_get_approvals_allowed(state))
            elif path == "/v1/models":
                from .openai_api_bridge import handle_v1_models

                self._send(handle_v1_models(state))
            else:
                self._send({"error": "άγνωστη διαδρομή"}, 404)

        def do_OPTIONS(self):
            self._send({'error':'Cross-origin requests are not allowed.'},403)

        def _handle_webhook_post(self) -> None:
            from .openai_api_bridge import handle_webhook_payload, verify_webhook_hmac, webhook_secret

            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length < 1 or length > MAX_BODY:
                    self._reject({"error": "Μη έγκυρο μέγεθος αιτήματος."}, 413)
                    return
                raw = self.rfile.read(length)
                self._body_consumed = True
            except ValueError:
                self._send({"error": "Μη έγκυρο Content-Length."}, 400)
                return
            ok, info = verify_webhook_hmac(self.headers, raw, webhook_secret(state))
            if not ok:
                self._reject({"error": info}, 403)
                return
            try:
                payload = json.loads(raw.decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("Expected object")
            except (ValueError, UnicodeError):
                self._send({"error": "Χρειάζεται έγκυρο JSON object."}, 400)
                return
            self._send(handle_webhook_payload(state, payload, info))

        def do_POST(self) -> None:
            path = self.path.split("?")[0]
            if path == "/api/webhook":
                self._handle_webhook_post()
                return
            if not self._authorized(post=True, allow_bearer=path.startswith("/v1/")):
                return
            data = self._body()
            if data is None:
                return
            if path == "/v1/chat/completions":
                from .openai_api_bridge import handle_v1_chat_completions

                out, code = handle_v1_chat_completions(state, data)
                self._send(out, code)
                return
            handler = POST_ROUTES.get(path)
            if handler is None:
                self._send({"error": "άγνωστη διαδρομή"}, 404)
                return
            self._send(handler(state, data))

    return Handler


DEFAULT_UI_PORT = 39476


class _ExclusiveHTTPServer(ThreadingHTTPServer):
    """Prevent Windows SO_REUSEADDR port sharing across two running Akatikito instances."""

    allow_reuse_address = False

    def server_bind(self) -> None:
        excl = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
        if excl is not None:
            self.socket.setsockopt(socket.SOL_SOCKET, excl, 1)
        super().server_bind()


def start_server(state: AppState, port: int | None = None) -> tuple[str, ThreadingHTTPServer]:
    """Ανοίγει τοπικό server στην πόρτα 39476 (ή AKATIKITO_API_PORT / τυχαία σε tests), μόνο localhost."""
    if port is not None:
        preferred = max(0, int(port))
    else:
        in_test = bool(os.environ.get("PYTEST_CURRENT_TEST") or os.environ.get("AKATIKITO_TESTING") == "1")
        env_port = "" if in_test else str(os.environ.get("AKATIKITO_API_PORT") or "").strip()
        preferred = int(env_port) if env_port.isdigit() and 1 <= int(env_port) <= 65535 else (0 if in_test else DEFAULT_UI_PORT)
    try:
        server = _ExclusiveHTTPServer(("127.0.0.1", preferred), make_handler(state))
    except OSError:
        server = _ExclusiveHTTPServer(("127.0.0.1", 0), make_handler(state))
    url = f"http://127.0.0.1:{server.server_address[1]}"
    setattr(state, "server_url", url)  # το χρειάζονται τα endpoints που ανοίγουν σελίδες στον browser
    server.auth_token = secrets.token_urlsafe(32)
    server.ui_url = url + '/#token=' + server.auth_token
    return url, server
