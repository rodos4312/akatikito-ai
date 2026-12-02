"""Red-Green security tests for Phase A (BRIEF-BUGFIX-2026-11-30 / BRIEF-NEXT-2026-12-02)."""
from __future__ import annotations

import pytest

from akatikito.command_policy import command_risk


@pytest.mark.parametrize(
    "cmd",
    [
        'taskkill /F /IM notepad.exe "',
        'netsh advfirewall set allprofiles state off "',
        'schtasks /create /tn x /tr calc "',
        'powershell -c x "',
    ],
)
def test_a1_unparsable_commands_are_dangerous(cmd):
    assert command_risk(cmd) == "dangerous"


def test_a1_valid_commands_keep_expected_risk():
    assert command_risk('echo "hello"') == "normal"
    assert command_risk("git status") == "safe"


def test_a2_preview_blocks_case_insensitive_and_agent_dirs(tmp_path):
    from akatikito.preview_server import resolve_preview_file

    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config").write_text("secret", encoding="utf-8")
    (tmp_path / ".agent").mkdir()
    (tmp_path / ".agent" / "x").write_text("secret", encoding="utf-8")
    (tmp_path / ".agent_backups").mkdir()
    (tmp_path / ".agent_backups" / "y").write_text("secret", encoding="utf-8")
    (tmp_path / ".ENV.local").write_text("API=1", encoding="utf-8")

    for bad in (".GIT/config", ".git/config", ".agent/x", ".AGENT/x", ".agent_backups/y", ".ENV.local"):
        body, _, status = resolve_preview_file(tmp_path, bad)
        assert body is None and status in (403, 404), f"{bad} -> {status}"


def test_a2_preview_http_csp_header_and_null_origin_rejected(tmp_path):
    import threading
    import urllib.request

    from akatikito.api_security import request_allowed
    from akatikito.app_api import AppState
    from akatikito.app_api_server import start_server

    assert request_allowed(
        {"Host": "127.0.0.1:8765", "Origin": "null", "X-Akatikito-Token": "tok", "Content-Type": "application/json"},
        8765,
        "tok",
        api=True,
        post=True,
    ) is False

    (tmp_path / "index.html").write_text("<h1>Hi</h1>", encoding="utf-8")
    state = AppState()
    state.settings.project = str(tmp_path)
    url, server = start_server(state)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        with urllib.request.urlopen(f"{url}/preview/index.html", timeout=5) as resp:
            csp = resp.headers.get("Content-Security-Policy", "")
            assert "sandbox" in csp and "allow-scripts" in csp and "allow-same-origin" not in csp
    finally:
        server.shutdown()
        server.server_close()


def test_a3_destructive_git_commands_are_dangerous(tmp_path):
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    for cmd in (
        "git checkout .",
        "git checkout -- a.py",
        "git checkout a.py",
        "git stash drop",
        "git stash clear",
        "git stash pop",
        "git rm a.py",
        "git restore a.py",
        "git clean -fd",
    ):
        assert command_risk(cmd, root=tmp_path) == "dangerous", cmd
    assert command_risk("git checkout main", root=tmp_path) == "normal"
    assert command_risk("git stash list", root=tmp_path) == "normal"


def test_a4_drive_root_paths_count_as_outside(tmp_path):
    for cmd in (
        r"dir \Users",
        r"copy a.txt \Windows\x.txt",
        "ls /etc/passwd",
    ):
        assert command_risk(cmd) == "dangerous", cmd
        assert command_risk(cmd, root=tmp_path) == "dangerous", cmd
