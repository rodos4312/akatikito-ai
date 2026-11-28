"""Tests for Background Session Runner & Projects Hub Auto-Focus (Phase 2)."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from akatikito.session_runner import (
    annotate_session_rows,
    detect_created_project_dir,
    finish_run_for_agent,
    park_active_run,
    pop_background_run,
    snapshot_hub_subdirs,
)
from akatikito.sessions import SessionStore
from akatikito.settings import Settings


def _fake_agent(root: Path):
    subs = []
    return SimpleNamespace(
        ws=SimpleNamespace(root=root),
        messages=[{"role": "user", "content": "hi"}],
        tokens={"prompt_tokens": 10, "completion_tokens": 5},
        cache_id="a" * 32,
        last_checkpoint=None,
        repair=SimpleNamespace(snapshot=lambda: {}),
        task=SimpleNamespace(snapshot=lambda: {}),
        context=SimpleNamespace(snapshot_transport=lambda _m: {}),
        events=SimpleNamespace(
            subscribe=lambda fn: (subs.append(fn), fn)[1],
            unsubscribe=lambda fn: subs.remove(fn) if fn in subs else None,
        ),
        _ui_sub=None,
    )


def test_park_unpark_and_background_completion(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    store = SessionStore(root)
    sid = store.create()
    agent = _fake_agent(root)
    pushed: list[tuple] = []
    state = SimpleNamespace(
        agent=agent,
        store=store,
        session_id=sid,
        transcript=[{"role": "user", "text": "build game"}],
        files=[],
        streaming={"text": "working..."},
        busy=True,
        error="",
        stop_flag=False,
        started_at=1.0,
        emit_event=lambda _e: None,
        push=lambda kind, **kw: pushed.append((kind, kw)),
        _save_session=lambda: None,
    )

    # 1. Park active run -> foreground becomes free, background slot tracks running state
    slot = park_active_run(state)
    assert slot is not None
    assert state.busy is False
    rows = annotate_session_rows(state, [{"id": sid, "project": str(root), "title": "build game"}])
    assert rows[0]["running"] is True
    assert rows[0]["unread"] is False

    # 2. Simulate background run completing while user is on another chat
    state.agent = _fake_agent(root)
    state.session_id = "other"
    finish_run_for_agent(state, agent, answer="Done!", err=None, meta={"model": "m1", "provider": "p1"})
    assert any(k == "bg_session_done" and kw.get("session_id") == sid for k, kw in pushed)
    rows2 = annotate_session_rows(state, [{"id": sid, "project": str(root), "title": "build game"}])
    assert rows2[0]["running"] is False
    assert rows2[0]["unread"] is True

    # 3. Verify transcript was persisted to disk with the assistant answer
    saved = store.load(sid)
    assert saved is not None
    assert saved["transcript"][-1]["text"] == "Done!"


def test_pop_background_run_restores_live_slot(tmp_path):
    root = tmp_path / "proj2"
    root.mkdir()
    store = SessionStore(root)
    sid = store.create()
    agent = _fake_agent(root)
    state = SimpleNamespace(
        agent=agent,
        store=store,
        session_id=sid,
        transcript=[{"role": "user", "text": "hello"}],
        files=[],
        streaming=None,
        busy=True,
        error="",
        stop_flag=False,
        started_at=2.0,
        emit_event=lambda _e: None,
    )
    park_active_run(state)
    state.agent = _fake_agent(root)
    state.session_id = None
    restored = pop_background_run(state, root, sid)
    assert restored is not None
    assert state.agent is agent
    assert state.busy is True
    assert state.session_id == sid


def test_hub_auto_focus_detects_single_new_project_folder(tmp_path):
    hub = tmp_path / "hub"
    hub.mkdir()
    (hub / "old-proj").mkdir()
    st = Settings(projects_root=str(hub))

    before = snapshot_hub_subdirs(hub, st)
    assert before == {"old-proj"}

    # No new folder yet
    assert detect_created_project_dir(hub, st, before) is None

    # Agent creates 1 new project subfolder
    (hub / "strategy-game").mkdir()
    hit = detect_created_project_dir(hub, st, before)
    assert hit is not None
    assert hit["name"] == "strategy-game"
    assert Path(hit["path"]).resolve() == (hub / "strategy-game").resolve()


def test_park_persists_to_disk_captures_bg_events_and_allows_parallel_sessions(tmp_path):
    from akatikito.events import Events
    from akatikito.process_lock import session_lock

    root = tmp_path / "hub"
    root.mkdir()
    store = SessionStore(root)
    sid = store.create()
    agent = _fake_agent(root)
    agent.events = Events()
    state = SimpleNamespace(
        agent=agent,
        store=store,
        session_id=sid,
        transcript=[{"role": "user", "text": "build apk"}],
        files=[],
        streaming=None,
        busy=True,
        error="",
        stop_flag=False,
        started_at=3.0,
        emit_event=lambda _e: None,
    )

    slot = park_active_run(state)
    assert slot is not None
    # Saved immediately so it never disappears from sidebar/tabs while running
    assert store.load(sid) is not None
    # Still visible even if caller passes empty rows
    synth = annotate_session_rows(state, [])
    assert len(synth) == 1 and synth[0]["id"] == sid and synth[0]["running"] is True

    # Background events, reasoning & modified files are captured while parked
    agent.events.emit("tool_start", name="run_command", args={"command": "build"})
    agent.events.emit("tool_result", name="write_file", path="app.apk", result="ΕΓΙΝΕ")
    agent.events.emit("stream_start", stream_id="s1", model="m1")
    agent.events.emit("stream_reasoning", stream_id="s1", text="thinking...")
    agent.events.emit("stream_delta", stream_id="s1", text="hello ")
    assert len(slot.bg_events) == 2
    assert slot.bg_events[0]["kind"] == "tool_start"
    assert slot.streaming["text"] == "hello "
    assert slot.streaming["reasoning"] == "thinking..."
    assert slot.files[0]["path"] == "app.apk"

    # Scoped approvals: cancelling sessB does NOT cancel sessA's pending approval
    import threading
    from akatikito.approvals import ApprovalBroker

    broker = ApprovalBroker(timeout=5)
    got = []
    t_app = threading.Thread(
        target=lambda: got.append(broker.request(root, "command", {"command": "rm -rf"}, "dangerous", session_id=sid))
    )
    t_app.start()
    waiter = threading.Event()
    for _ in range(100):
        if broker.pending():
            break
        waiter.wait(0.01)
    state.approvals = broker
    attn_rows = annotate_session_rows(state, [])
    assert attn_rows[0]["needs_approval"] is True
    broker.cancel(session_id="other_session")
    assert len(broker.pending()) == 1  # untouched!
    broker.cancel(session_id=sid)
    t_app.join(timeout=3)
    assert got == [False]

    # Pop restores live slot and detaches bg listener
    restored = pop_background_run(state, root, sid)
    assert restored is not None
    assert restored.sub_token is None
    assert state.streaming["text"] == "hello "

    # Two different sessions in the same project/Hub do NOT block each other
    with session_lock(root, "sessA"):
        with session_lock(root, "sessB"):
            pass
