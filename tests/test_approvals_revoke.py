"""Tests for permanently allowed command approvals: migration, storage, live revoke & API."""
from __future__ import annotations

import concurrent.futures
import json
import threading

from akatikito.app_api import AppState
from akatikito.app_api_server import POST_ROUTES, _get_approvals_allowed
from akatikito.approvals import ApprovalBroker
from akatikito.settings import Settings


def test_settings_migrates_legacy_str_allowed_commands_and_roundtrips_dicts(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"allowed_commands": ["aaaa1111bbbb2222", "cccc3333dddd4444"]}), encoding="utf-8")

    loaded = Settings.load(path)
    assert loaded.allowed_commands == [
        {"hash": "aaaa1111bbbb2222", "command": "", "at": 0.0},
        {"hash": "cccc3333dddd4444", "command": "", "at": 0.0},
    ]

    loaded.allowed_commands.append({"hash": "eeee5555ffff6666", "command": "pytest -q", "at": 1700000000.0})
    loaded.save(path)
    reloaded = Settings.load(path)
    assert reloaded.allowed_commands[-1] == {"hash": "eeee5555ffff6666", "command": "pytest -q", "at": 1700000000.0}


def test_approvals_always_records_command_and_at_while_keeping_key_hash(tmp_path):
    saved: list[list[dict]] = []
    ready = threading.Event()
    broker = ApprovalBroker(
        notify=lambda: ready.set() if broker.pending() else None,
        remember=lambda entries: saved.append(entries),
        timeout=2,
    )
    expected_key = ApprovalBroker.key(tmp_path, "command", {"command": "pytest -q"})

    with concurrent.futures.ThreadPoolExecutor() as pool:
        fut = pool.submit(broker.request, tmp_path, "command", {"command": "pytest -q"})
        assert ready.wait(2.0)
        ticket = broker.pending()[0]["id"]
        assert broker.respond(ticket, allow=True, always=True)
        assert fut.result() is True

    assert saved and len(saved[-1]) == 1
    entry = saved[-1][0]
    assert entry["hash"] == expected_key
    assert entry["command"] == "pytest -q"
    assert isinstance(entry["at"], float) and entry["at"] > 0
    assert expected_key in broker.allowed


def test_approvals_revoke_and_revoke_all_update_settings_and_broker_live(tmp_path, monkeypatch):
    settings_path = tmp_path / "settings.json"
    monkeypatch.setenv("AKATIKITO_SETTINGS_FILE", str(settings_path))

    state = AppState()
    state._save_settings = lambda updated=None: (updated or state.settings).save(settings_path)
    key1 = ApprovalBroker.key(tmp_path, "command", {"command": "echo one"})
    key2 = ApprovalBroker.key(tmp_path, "command", {"command": "echo two"})
    state.approvals.sync_entries([
        {"hash": key1, "command": "echo one", "at": 100.0},
        {"hash": key2, "command": "echo two", "at": 200.0},
    ])
    state.settings.allowed_commands = state.approvals.allowed_entries()
    state._save_settings()

    # Allowed command passes without prompting
    assert state.approvals.request(tmp_path, "command", {"command": "echo one"}) is True

    # GET endpoint returns 8-char hash + command + at
    listed = _get_approvals_allowed(state)
    assert len(listed["items"]) == 2
    assert all(len(item["hash"]) == 8 for item in listed["items"])

    # Revoke via 8-char prefix
    res = POST_ROUTES["/api/approvals/revoke"](state, {"hash": key1[:8]})
    assert res == {"ok": True, "remaining": 1}
    assert key1 not in state.approvals.allowed
    assert len(Settings.load(settings_path).allowed_commands) == 1

    # Revoked command now requires approval again (stopped=True -> returns False immediately)
    assert state.approvals.request(tmp_path, "command", {"command": "echo one"}, stopped=lambda: True) is False

    # Ambiguous prefix (>1 matches) returns error
    state.approvals.sync_entries([
        {"hash": "deadbeef11111111", "command": "cmd a", "at": 1.0},
        {"hash": "deadbeef22222222", "command": "cmd b", "at": 2.0},
    ])
    amb = POST_ROUTES["/api/approvals/revoke"](state, {"hash": "deadbeef"})
    assert "error" in amb

    # Revoke all clears both settings and broker
    res_all = POST_ROUTES["/api/approvals/revoke_all"](state, {})
    assert res_all == {"ok": True, "removed": 2}
    assert not state.approvals.allowed
    assert Settings.load(settings_path).allowed_commands == []


def test_dangerous_command_never_saved_even_with_always(tmp_path):
    saved: list[list[dict]] = []
    ready = threading.Event()
    broker = ApprovalBroker(
        notify=lambda: ready.set() if broker.pending() else None,
        remember=lambda entries: saved.append(entries),
        timeout=2,
    )
    with concurrent.futures.ThreadPoolExecutor() as pool:
        fut = pool.submit(broker.request, tmp_path, "command", {"command": "format D:"}, "dangerous", True)
        assert ready.wait(2.0)
        ticket = broker.pending()[0]["id"]
        assert broker.respond(ticket, allow=True, always=True)
        assert fut.result() is True

    assert not broker.allowed
    assert not saved


def test_session_consent_allows_within_session_and_resets_on_new_session(tmp_path):
    ready = threading.Event()
    broker = ApprovalBroker(
        notify=lambda: ready.set() if broker.pending() else None,
        timeout=2,
    )
    with concurrent.futures.ThreadPoolExecutor() as pool:
        fut = pool.submit(
            broker.request, tmp_path, "command", {"command": "pytest -q"},
            session_id="sess-A", reason="Για να τρέξουν τα τεστ",
        )
        assert ready.wait(2.0)
        view = broker.pending()[0]
        assert view["reason"] == "Για να τρέξουν τα τεστ"
        assert broker.respond(view["id"], allow=True, always=False, session=True)
        assert fut.result() is True

    # Same session -> allowed without prompting (not persisted in permanent allowed)
    assert broker.request(tmp_path, "command", {"command": "pytest -q"}, session_id="sess-A") is True
    assert not broker.allowed

    # New session -> session consent cleared, must prompt again (stopped=True -> False immediately)
    assert broker.request(tmp_path, "command", {"command": "pytest -q"}, session_id="sess-B", stopped=lambda: True) is False


def test_dangerous_command_ignores_session_consent(tmp_path):
    ready = threading.Event()
    broker = ApprovalBroker(notify=lambda: ready.set() if broker.pending() else None, timeout=2)
    with concurrent.futures.ThreadPoolExecutor() as pool:
        fut = pool.submit(broker.request, tmp_path, "command", {"command": "format D:"}, "dangerous", True, session_id="s1")
        assert ready.wait(2.0)
        assert broker.respond(broker.pending()[0]["id"], allow=True, always=True, session=True)
        assert fut.result() is True

    assert not broker.allowed
    assert not broker._session_allowed


def test_denial_breaker_stops_prompting_after_3_denials_and_adds_tool_addendum(tmp_path):
    from akatikito.approvals import DENIAL_BREAKER_ADDENDUM
    from akatikito.tools import run_command
    from akatikito.workspace import Workspace

    ready = threading.Event()
    broker = ApprovalBroker(notify=lambda: ready.set() if broker.pending() else None, timeout=2)

    for i in range(3):
        ready.clear()
        with concurrent.futures.ThreadPoolExecutor() as pool:
            fut = pool.submit(broker.request, tmp_path, "command", {"command": f"echo {i}"}, session_id="sess-br")
            assert ready.wait(2.0)
            assert broker.respond(broker.pending()[0]["id"], allow=False)
            assert fut.result() is False

    assert broker.is_breaker_tripped("sess-br") is True
    # 4th request does NOT prompt and immediately returns False
    ready.clear()
    assert broker.request(tmp_path, "command", {"command": "echo 4"}, session_id="sess-br") is False
    assert not ready.is_set()

    # run_command includes the breaker addendum in its [OWNER_DENIED] tool result
    ws = Workspace(tmp_path)
    def guard(cmd, risk):
        return broker.request(tmp_path, "command", {"command": cmd}, risk, session_id="sess-br")
    guard.denial_breaker = lambda: broker.is_breaker_tripped("sess-br")
    ws.command_guard = guard
    out = run_command(ws, "echo 4")
    assert "[OWNER_DENIED]" in out
    assert DENIAL_BREAKER_ADDENDUM in out
