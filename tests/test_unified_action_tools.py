"""Tests for `run_command(background=True)` and unified `process_manage` / `reminders` helpers."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from akatikito.bg_processes import get_registry, process_manage
from akatikito.features import reminders
from akatikito.tools import SPEC_BY_NAME, dispatch, run_command
from akatikito.workspace import Workspace


def test_run_command_background_and_process_manage_lifecycle(tmp_path: Path):
    ws = Workspace(tmp_path)
    ws.command_guard = lambda _cmd, _risk: True

    assert "background" in (SPEC_BY_NAME["run_command"].get("properties") or {})
    assert "Δεν υπάρχουν background διεργασίες." in process_manage(ws, action="list")

    cmd = f'"{sys.executable}" -c "import time; print(\'BG_READY\', flush=True); time.sleep(10)"'
    try:
        started = run_command(ws, command=cmd, background=True)
        assert started.startswith("ΕΓΙΝΕ: proc_id=")
        proc_id = started.split("proc_id=", 1)[1].split()[0]

        listed = process_manage(ws, action="list")
        assert proc_id in listed

        polled = process_manage(ws, action="poll", proc_id=proc_id)
        assert proc_id in polled
        assert "BG_READY" in polled

        stopped = process_manage(ws, action="kill", proc_id=proc_id)
        assert stopped.startswith("ΕΓΙΝΕ: σταμάτησε")
    finally:
        get_registry(ws).stop_all()

    bad = process_manage(ws, action="unknown_op")
    assert bad.startswith("ΣΦΑΛΜΑ")


def test_dispatch_passes_background_flag_to_run_command(tmp_path: Path):
    ws = Workspace(tmp_path)
    ws.command_guard = lambda _cmd, _risk: True
    cmd = f'"{sys.executable}" -c "print(\'OK_BG\')"'
    try:
        out = dispatch(ws, "run_command", {"command": cmd, "background": True})
        assert out.startswith("ΕΓΙΝΕ: proc_id=")
    finally:
        get_registry(ws).stop_all()


def test_unified_reminders_action_matches_legacy(tmp_path: Path):
    ws = Workspace(tmp_path)
    assert json.loads(reminders(ws, action="list")) == []

    added = reminders(ws, action="add", title="Έλεγχος APK", date="2030-05-01", time="09:30")
    assert added.startswith("ΕΓΙΝΕ: ")
    item = json.loads(added[len("ΕΓΙΝΕ: "):])
    rid = item["id"]

    listed = json.loads(reminders(ws, action="list"))
    assert len(listed) == 1
    assert listed[0]["done"] is False

    done_out = reminders(ws, action="done", id=rid)
    assert done_out.startswith("ΕΓΙΝΕ: ")
    assert json.loads(reminders(ws, action="list"))[0]["done"] is True
    assert reminders(ws, action="bad").startswith("ΣΦΑΛΜΑ")
