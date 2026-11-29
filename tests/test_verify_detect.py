"""Pin detect_verify() interpreter resolution (sys.executable, not bare PATH 'python') & pytest probe."""
from __future__ import annotations

import os
import subprocess
import sys

from akatikito import workspace
from akatikito.workspace import detect_verify


def test_detect_verify_pins_sys_executable_and_runs_in_subprocess(tmp_path):
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_ok.py").write_text("def test_one():\n    assert 1 + 1 == 2\n", encoding="utf-8")

    cmd = detect_verify(tmp_path)
    assert sys.executable in cmd
    assert not cmd.lstrip().startswith('"python"')

    # Execute the generated command with a stripped PATH (no python on PATH) -> must still return 0!
    env = dict(os.environ)
    env["PATH"] = r"C:\Windows\System32;C:\Windows" if os.name == "nt" else "/usr/bin:/bin"
    proc = subprocess.run(
        cmd,
        cwd=tmp_path,
        env=env,
        shell=True,
        capture_output=True,
        text=True,
        timeout=30,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    assert proc.returncode == 0, proc.stdout + "\n" + proc.stderr


def test_detect_verify_falls_back_to_standalone_when_pytest_missing(tmp_path, monkeypatch):
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_standalone.py").write_text("def main():\n    return 0\n", encoding="utf-8")
    (tests_dir / "test_unit.py").write_text("def test_x():\n    assert True\n", encoding="utf-8")

    monkeypatch.setattr(workspace, "_has_pytest", lambda _py: False)
    cmd = detect_verify(tmp_path)
    assert sys.executable in cmd
    assert "test_standalone.py" in cmd
    assert "-m pytest" not in cmd
    assert "test_unit.py" not in cmd
