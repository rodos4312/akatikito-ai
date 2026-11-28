"""Unit tests for ChatMessageQueue and busy-state message queueing/draining."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from akatikito.message_queue import ChatMessageQueue, drain_message_queue, enqueue_if_busy


def test_fifo_enqueue_pop_remove_clear():
    q = ChatMessageQueue(max_size=3)
    a = q.enqueue("first")
    b = q.enqueue("second", [{"id": "att1"}])
    q.enqueue("third")
    assert len(q) == 3
    with pytest.raises(ValueError):
        q.enqueue("fourth")
    assert q.remove(b["id"]) is True
    assert q.remove("missing") is False
    items = q.list_items()
    assert [i["text"] for i in items] == ["first", "third"]
    assert q.pop_next()["id"] == a["id"]
    assert q.clear() == 1
    assert len(q) == 0


def test_enqueue_if_busy_and_drain():
    pushed = []
    sent = []

    state = SimpleNamespace(
        msg_queue=ChatMessageQueue(),
        agent=object(),
        busy=True,
        stop_flag=False,
        restart_required=False,
        push=lambda kind, **kw: pushed.append((kind, kw)),
        send=lambda text, att=None: (sent.append((text, att)), {"ok": True})[1],
    )
    res = enqueue_if_busy(state, "follow up 1")
    assert res["ok"] is True and res["queued"] is True
    assert len(res["queued_messages"]) == 1
    assert pushed[-1][0] == "queue_changed"

    # While busy, drain does nothing
    assert drain_message_queue(state) is False
    assert sent == []

    # Once idle, drain dispatches next message
    state.busy = False
    assert drain_message_queue(state) is True
    assert sent == [("follow up 1", [])]
    assert len(state.msg_queue) == 0


def test_multiclient_poll_does_not_steal_events():
    """Desktop and Mobile polling the same AppState must both receive every event."""
    from collections import deque
    import threading
    from akatikito.app_api import AppState

    dummy = object.__new__(AppState)
    dummy._lock = threading.RLock()
    dummy.event_seq = 0
    dummy.events = deque(maxlen=400)
    dummy.reminder_tick = lambda: None
    dummy.status = lambda: {"busy": True}

    dummy.push("tool", name="write_file", path="app.py")
    dummy.push("result", name="write_file", ok=True)

    desktop_poll = dummy.poll(0)
    mobile_poll = dummy.poll(0)
    assert len(desktop_poll["events"]) == 2
    assert len(mobile_poll["events"]) == 2
    assert desktop_poll["last_seq"] == 2
    assert mobile_poll["last_seq"] == 2

    # Subsequent poll with last_seq returns only newer events
    dummy.push("done")
    assert [e["kind"] for e in dummy.poll(2)["events"]] == ["done"]
    assert [e["kind"] for e in dummy.poll(2)["events"]] == ["done"]


def test_per_session_queue_isolation():
    q = ChatMessageQueue()
    q.enqueue("tab1 msg", session_key="proj::s1")
    q.enqueue("tab2 msg", session_key="proj::s2")

    assert [it["text"] for it in q.list_items("proj::s1")] == ["tab1 msg"]
    assert [it["text"] for it in q.list_items("proj::s2")] == ["tab2 msg"]

    popped = q.pop_next("proj::s2")
    assert popped is not None and popped["text"] == "tab2 msg"
    assert q.list_items("proj::s2") == []
    assert [it["text"] for it in q.list_items("proj::s1")] == ["tab1 msg"]
