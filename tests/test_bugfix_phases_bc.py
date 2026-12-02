"""Red-Green tests for Phases B & C (BRIEF-BUGFIX-2026-11-30 / BRIEF-NEXT-2026-12-02)."""
from __future__ import annotations

from datetime import datetime, timedelta

from akatikito.agenda import Agenda
from akatikito.scheduler import ScheduledQueue


def test_b3_scheduler_skips_unauthorized_and_enqueues_valid_tasks(tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    agenda = Agenda(proj / ".agent" / "agenda.json")
    past = datetime.now().replace(second=0, microsecond=0) - timedelta(minutes=5)

    t1 = agenda.add("Task 1 OK", past.strftime("%Y-%m-%d"), past.strftime("%H:%M"), auto_run=True, auto_mode="assistant")
    agenda.add("Task 2 Unauth", past.strftime("%Y-%m-%d"), past.strftime("%H:%M"), auto_run=True, auto_mode="assistant")
    t3 = agenda.add("Task 3 OK", past.strftime("%Y-%m-%d"), past.strftime("%H:%M"), auto_run=True, auto_mode="assistant")

    queue = ScheduledQueue(tmp_path / "queue.json")
    queue.authorize_task(proj, t1)
    queue.authorize_task(proj, t3)

    queue.collect(proj)
    titles = [j["title"] for j in queue.view()]
    assert "Task 1 OK" in titles
    assert "Task 3 OK" in titles
    assert "Task 2 Unauth" not in titles


def test_b4_send_busy_lock_prevents_concurrent_turns(tmp_path, monkeypatch):
    import threading
    from akatikito import attachments as att_mod
    from akatikito import session_runner
    from akatikito.app_api import AppState

    state = AppState()
    state.connect(
        provider="DeepSeek", base_url="", model="deepseek-chat", api_key="sk-test-1234",
        project=str(tmp_path), max_steps=10, verify="",
    )

    orig_content = att_mod.Attachments.content

    def slow_content(self, items, vision=False):
        threading.Event().wait(0.002)
        return orig_content(self, items, vision)

    monkeypatch.setattr(att_mod.Attachments, "content", slow_content)

    for _ in range(50):
        started_turns = []
        gate = threading.Event()

        def fake_turn(st, *_a, **_k):
            started_turns.append(1)
            gate.wait(0.2)
            st.busy = False

        monkeypatch.setattr(session_runner, "run_chat_turn", fake_turn)
        state.busy = False
        state.msg_queue.clear()

        barrier = threading.Barrier(2)
        results = []

        def worker(idx):
            barrier.wait()
            results.append(state.send(f"msg-{idx}"))

        t1 = threading.Thread(target=worker, args=(1,))
        t2 = threading.Thread(target=worker, args=(2,))
        t1.start()
        t2.start()
        t1.join(timeout=2)
        t2.join(timeout=2)
        gate.set()
        assert len(started_turns) == 1, f"expected 1 turn, got {len(started_turns)} ({results})"
        assert any(r.get("queued") or r.get("error") for r in results)
