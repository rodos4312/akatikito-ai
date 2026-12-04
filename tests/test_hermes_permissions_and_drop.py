"""Tests for Hermes-style external permissions, in-place drag & drop, and safe CLI installs."""
from __future__ import annotations

import base64
from pathlib import Path

import pytest

from akatikito.attachments import Attachments
from akatikito.command_policy import command_risk
from akatikito.file_safety import is_sensitive_path
from akatikito.tools import dispatch, edit_file
from akatikito.workspace import Workspace


def test_external_in_place_edit_backup_restore_and_sensitive_blocks(tmp_path: Path):
    proj = tmp_path / "proj"
    proj.mkdir()
    outside_dir = tmp_path / "desktop_files"
    outside_dir.mkdir()
    note = outside_dir / "todo.txt"
    note.write_text("line1\nline2\n", encoding="utf-8")
    env_file = outside_dir / ".env"
    env_file.write_text("SECRET=abc\n", encoding="utf-8")
    ssh_dir = tmp_path / ".ssh"
    ssh_dir.mkdir()
    key_file = ssh_dir / "id_rsa"
    key_file.write_text("PRIVATE\n", encoding="utf-8")

    # Default workspace rejects external paths
    strict_ws = Workspace(proj)
    with pytest.raises(PermissionError):
        strict_ws.resolve(str(note))

    # Hermes-enabled workspace edits external normal user files in place with backup/restore
    ws = Workspace(proj, allow_external_paths=True)
    res = edit_file(ws, path=str(note), edits=[{"search": "line2", "replace": "line2_edited"}])
    assert res.startswith("ΕΓΙΝΕ"), res
    assert "line2_edited" in note.read_text(encoding="utf-8")
    backups = ws.list_backups()
    assert backups
    restored = ws.restore(backups[0]["backup"])
    assert str(note) == restored
    assert "line2\n" in note.read_text(encoding="utf-8")

    # Sensitive files remain blocked even with allow_external_paths=True!
    for blocked in (env_file, key_file):
        assert is_sensitive_path(blocked) is not None
        with pytest.raises(PermissionError):
            ws.resolve(str(blocked))


def test_drag_and_drop_local_path_grants_in_place_access(tmp_path: Path):
    proj = tmp_path / "proj"
    proj.mkdir()
    ext_file = tmp_path / "script.py"
    ext_file.write_text("x = 1\n", encoding="utf-8")

    ws = Workspace(proj, allow_external_paths=False)
    att = Attachments(ws)
    b64 = base64.b64encode(ext_file.read_bytes()).decode("ascii")
    uploaded = att.upload("script.py", b64, local_path=str(ext_file))
    assert uploaded["local_path"] == str(ext_file.resolve())

    blocks, names = att.content([uploaded], vision=False)
    assert names == ["script.py"]
    assert "Αρχική διαδρομή στον δίσκο" in blocks[0]["text"]
    assert str(ext_file.resolve()) in blocks[0]["text"]

    # After drop content() is attached, workspace grants in-place access for that dropped file!
    res = dispatch(ws, "edit_file", {"path": uploaded["local_path"], "edits": [{"search": "x = 1", "replace": "x = 2"}]})
    assert res.startswith("ΕΓΙΝΕ"), res
    assert ext_file.read_text(encoding="utf-8") == "x = 2\n"


def test_command_risk_allows_cli_installs_and_external_user_dirs_but_blocks_destructive(tmp_path: Path):
    proj = tmp_path / "proj"
    proj.mkdir()
    music_dir = tmp_path / "Music"
    music_dir.mkdir()

    assert command_risk("python -m pip install -U yt-dlp", proj, allow_external=True) == "normal"
    assert command_risk("winget install -e --id Gyan.FFmpeg", proj, allow_external=True) == "normal"
    assert command_risk(f'yt-dlp -x --audio-format mp3 -P "{music_dir}" https://youtu.be/abc', proj, allow_external=True) == "normal"

    # Strict mode keeps outside folder dangerous as before
    assert command_risk(f'yt-dlp -P "{music_dir}" https://youtu.be/abc', proj, allow_external=False) == "dangerous"
    # Destructive commands stay ALWAYS dangerous even with allow_external=True
    assert command_risk("del /s *.mp3", proj, allow_external=True) == "dangerous"
    assert command_risk("rm -rf /", proj, allow_external=True) == "dangerous"
