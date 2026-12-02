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
