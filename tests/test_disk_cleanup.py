"""Safety and functional tests for Disk Cleanup (PC + Akatikito Housekeeping)."""
from __future__ import annotations

import os
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from akatikito.disk_cleanup import (
    is_forbidden_path,
    run_disk_cleanup,
    scan_disk_cleanup,
    tool_disk_cleanup,
)
from akatikito.tool_plugins import ToolPlugins


def _age(path: Path, days: float) -> None:
    ts = time.time() - days * 86400.0
    os.utime(path, (ts, ts))


def test_forbidden_paths_are_blocked():
    assert is_forbidden_path(Path.home()) is True
    assert is_forbidden_path(Path.home() / "Documents") is True
    assert is_forbidden_path(Path.home() / "Desktop") is True
    assert is_forbidden_path(Path("C:/Windows/System32") if os.name == "nt" else Path("/etc/passwd")) is True
    assert is_forbidden_path(Path("D:/any/Cookies")) is True
    assert is_forbidden_path(Path("D:/any/Login Data")) is True


def test_pc_temp_and_browser_cache_safety(tmp_path: Path):
    now = time.time()
    fake_temp = tmp_path / "temp"
    fake_temp.mkdir()
    old_tmp = fake_temp / "old_installer.tmp"
    old_tmp.write_bytes(b"x" * 2048)
    _age(old_tmp, 1.0)
    fresh_tmp = fake_temp / "active_download.tmp"
    fresh_tmp.write_bytes(b"y" * 1024)  # < 10 min old -> must NEVER be deleted

    fake_local = tmp_path / "local"
    chrome_prof = fake_local / "Google" / "Chrome" / "User Data" / "Default"
    chrome_cache = chrome_prof / "Cache"
    chrome_cache.mkdir(parents=True)
    cached_img = chrome_cache / "f_00001"
    cached_img.write_bytes(b"c" * 4096)
    _age(cached_img, 2.0)

    cookies = chrome_prof / "Cookies"
    cookies.write_text("secret-cookie", encoding="utf-8")
    _age(cookies, 30.0)
    logins = chrome_prof / "Login Data"
    logins.write_text("secret-login", encoding="utf-8")
    _age(logins, 30.0)

    scan = scan_disk_cleanup(
        scope="pc",
        project_root=tmp_path / "proj",
        override_temp=fake_temp,
        override_local=fake_local,
        override_downloads=tmp_path / "dl",
        now=now,
    )
    by_id = {c["id"]: c for c in scan["categories"]}
    assert by_id["win_temp"]["files"] == 1
    assert by_id["win_temp"]["skipped_recent"] == 1
    assert by_id["browser_cache"]["files"] == 1

    # Clean requires confirm=True
    with pytest.raises(ValueError):
        run_disk_cleanup(["win_temp"], confirm=False, override_temp=fake_temp)

    # Large files is strictly read-only
    with pytest.raises(ValueError):
        run_disk_cleanup(["large_files"], confirm=True, override_temp=fake_temp)

    # Arbitrary paths rejected
    with pytest.raises(ValueError):
        run_disk_cleanup([str(cookies)], confirm=True, override_temp=fake_temp)

    res = run_disk_cleanup(
        ["win_temp", "browser_cache"],
        confirm=True,
        data_dir=tmp_path / "data",
        override_temp=fake_temp,
        override_local=fake_local,
        now=now,
    )
    assert res["ok"] is True
    assert res["deleted_total"] == 2
    assert not old_tmp.exists()
    assert fresh_tmp.exists()  # 10-min grace period respected
    assert not cached_img.exists()
    assert cookies.exists()  # browser state NEVER touched
    assert logins.exists()
    assert fake_temp.is_dir()  # root dir NEVER deleted
    assert chrome_cache.is_dir()


def test_akatikito_housekeeping_protects_state(tmp_path: Path):
    now = time.time()
    data_dir = tmp_path / "akatikito_data"
    (data_dir / "sessions").mkdir(parents=True)
    (data_dir / "memories").mkdir(parents=True)
    (data_dir / "cache").mkdir(parents=True)
    (data_dir / "logs").mkdir(parents=True)
    empty_scratch = data_dir / "scratch_work" / "empty_sub"
    empty_scratch.mkdir(parents=True)

    # Protected files that must NEVER be deleted
    sess_file = data_dir / "sessions" / "tmp_session.json"
    sess_file.write_text("{}", encoding="utf-8")
    _age(sess_file, 30.0)
    audit_log = data_dir / "logs" / "audit_chain.log"
    audit_log.write_text("audit", encoding="utf-8")
    _age(audit_log, 30.0)
    settings_file = data_dir / "settings.json"
    settings_file.write_text("{}", encoding="utf-8")
    _age(settings_file, 30.0)

    # Cleanable stale files
    stale_cache = data_dir / "cache" / "old_item.bin"
    stale_cache.write_bytes(b"z" * 1024)
    _age(stale_cache, 10.0)
    stale_log = data_dir / "logs" / "debug_2025.log"
    stale_log.write_text("old debug", encoding="utf-8")
    _age(stale_log, 20.0)
    ephemeral_root = data_dir / "tmp_scratch.txt"
    ephemeral_root.write_text("temp", encoding="utf-8")
    _age(ephemeral_root, 1.0)

    scan = scan_disk_cleanup(scope="akatikito", data_dir=data_dir, now=now)
    by_id = {c["id"]: c for c in scan["categories"]}
    assert by_id["akatikito_temp"]["files"] == 2
    assert by_id["akatikito_old_logs"]["files"] == 1
    assert by_id["akatikito_empty_dirs"]["files"] >= 1

    res = run_disk_cleanup(
        ["akatikito_temp", "akatikito_old_logs", "akatikito_empty_dirs"],
        confirm=True,
        data_dir=data_dir,
        now=now,
    )
    assert res["ok"] is True
    assert not stale_cache.exists()
    assert not stale_log.exists()
    assert not ephemeral_root.exists()
    assert not empty_scratch.exists()
    # Protected files intact!
    assert sess_file.exists()
    assert audit_log.exists()
    assert settings_file.exists()


def test_agent_tool_requires_owner_approval(tmp_path: Path):
    ws_no_guard = SimpleNamespace(root=tmp_path, command_guard=None)
    scan_out = tool_disk_cleanup(ws_no_guard, action="scan", scope="akatikito")
    assert "Σάρωση Δίσκου" in scan_out

    denied = tool_disk_cleanup(ws_no_guard, action="clean", categories=["akatikito_empty_dirs"])
    assert "OWNER_DENIED" in denied

    seen = []

    def _deny(details: str, risk: str) -> bool:
        seen.append((details, risk))
        return False

    ws_deny = SimpleNamespace(root=tmp_path, command_guard=_deny)
    denied2 = tool_disk_cleanup(ws_deny, action="clean", categories=["akatikito_empty_dirs"])
    assert "OWNER_DENIED" in denied2
    assert seen and seen[0][1] == "dangerous"


def test_disk_cleanup_registered_in_tool_plugins(tmp_path: Path):
    tp = ToolPlugins(path=tmp_path / "tool_plugins.json")
    ids = {row["id"] for row in tp.catalog()}
    assert "disk-cleanup" in ids
    assert tp.is_enabled("disk-cleanup") is True
