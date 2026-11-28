"""Tests for MEU-style Interactive Clarify tool & per-session ClarifyBroker."""
from __future__ import annotations

import json
import threading
from types import SimpleNamespace

from akatikito.clarify import ClarifyBroker, clarify_user, mark_recommended, strip_recommended


def test_recommended_label_roundtrip():
    marked = mark_recommended(["Arcade", "Tycoon"])
    assert marked[0].endswith("(Recommended)")
    assert strip_recommended(marked[0]) == "Arcade"
    assert mark_recommended(marked) == marked  # idempotent


def test_clarify_broker_per_session_and_submit():
    broker = ClarifyBroker(timeout=5.0)
    ws = SimpleNamespace(
        clarify_callback=lambda qs: broker.request(qs, session_id="sess1")
    )
    out_box: list[str] = []

    def _ask():
        out_box.append(clarify_user(ws, [{"question": "Τι game θες;", "choices": ["Arcade", "Tycoon"]}]))

    t = threading.Thread(target=_ask)
    t.start()
    waiter = threading.Event()
    for _ in range(100):
        if broker.pending("sess1"):
            break
        waiter.wait(0.01)

    assert len(broker.pending("sess1")) == 1
    assert broker.pending("sess2") == []  # isolated per session

    req = broker.pending("sess1")[0]
    assert req["questions"][0]["choices"][0] == "Arcade (Recommended)"

    # Cancelling sess2 must NOT cancel sess1
    broker.cancel(session_id="sess2")
    assert len(broker.pending("sess1")) == 1

    assert broker.respond(req["id"], {"q0": "Arcade (Recommended)"}, outcome="submitted") is True
    t.join(timeout=3.0)
    parsed = json.loads(out_box[0])
    assert parsed["outcome"] == "submitted"
    assert parsed["responses"][0]["status"] == "answered"
    assert parsed["responses"][0]["user_response"] == "Arcade"
