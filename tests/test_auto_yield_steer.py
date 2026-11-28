"""Tests for MEU-style Auto-Yield when steering during a long-running run_command."""
from __future__ import annotations

import sys
import threading

from akatikito.bg_processes import get_registry, stop_all_background_processes
from akatikito.tools import run_command
from akatikito.workspace import Workspace


def test_run_command_auto_yields_on_steer(tmp_path):
    ws = Workspace(tmp_path)
    ws._steer_yield_event = threading.Event()
    marker = tmp_path / "started.flag"
    result_box: list[str] = []

    cmd = (
        f'"{sys.executable}" -c '
        '"import pathlib, time; pathlib.Path(\'started.flag\').write_text(\'ok\'); '
        'print(\'started\', flush=True); time.sleep(10)"'
    )

    def _run():
        result_box.append(run_command(ws, cmd, timeout=30))

    t = threading.Thread(target=_run)
    t.start()
    waiter = threading.Event()
    for _ in range(150):
        if marker.exists():
            break
        waiter.wait(0.02)
    assert marker.exists(), "Child process did not start in time"
    ws._steer_yield_event.set()
    t.join(timeout=5.0)
    assert not t.is_alive(), "run_command did not yield promptly after steer event"
    assert result_box, "Expected auto-yield output"
    out = result_box[0]
    assert "[AUTO-YIELDED TO BACKGROUND]" in out
    assert "proc_id=bg-" in out

    reg = get_registry(ws)
    assert reg.running_count() == 1
    stopped = stop_all_background_processes(ws)
    assert stopped == 1
    assert reg.running_count() == 0
