"""Regression tests for PLAN-POINT2-EDGES Phase C slash commands, ~/.ssh/config guard, image drop path, & email skill."""
from __future__ import annotations

import base64
import io
from pathlib import Path

from PIL import Image
import pytest

from akatikito.agent import Akatikito
from akatikito.attachments import Attachments
from akatikito.config import Config
from akatikito.model import ScriptedModel
from akatikito.slash_commands import handle_local_slash_command
from akatikito.workspace import Workspace


def test_disk_cleanup_and_doctor_zero_token_slash_commands(tmp_path: Path):
    agent = Akatikito(str(tmp_path), Config(auto_mode=False, verify_command=" "), ScriptedModel([]))
    disk_out = handle_local_slash_command(agent, "/disk-cleanup")
    assert disk_out is not None and "Καθαρισμός Δίσκου" in disk_out and "0 tokens" in disk_out

    doc_out = handle_local_slash_command(agent, "/doctor")
    assert doc_out is not None and "Γιατρός Akatikito" in doc_out and "0 tokens" in doc_out


def test_ssh_config_requires_explicit_owner_confirmation_while_keys_stay_blocked(tmp_path: Path):
    proj = tmp_path / "proj"
    proj.mkdir()
    ssh = tmp_path / ".ssh"
    ssh.mkdir()
    ssh_cfg = ssh / "config"
    ssh_cfg.write_text("Host mybox\n  User demo\n", encoding="utf-8")
    ssh_key = ssh / "id_ed25519"
    ssh_key.write_text("SECRET_KEY\n", encoding="utf-8")

    ws = Workspace(proj, allow_external_paths=True)
    # Without external_guard approval, ~/.ssh/config is denied cleanly
    with pytest.raises(PermissionError, match="OWNER_DENIED"):
        ws.resolve(str(ssh_cfg))

    # With explicit owner confirmation via external_guard, ~/.ssh/config resolves cleanly
    seen = []
    ws.external_guard = lambda kind, details: seen.append((kind, details)) or True
    assert ws.resolve(str(ssh_cfg)) == ssh_cfg.resolve()
    assert seen and seen[0][0] == "ssh_config"

    # Private keys inside .ssh ALWAYS remain hard-blocked regardless of external_guard
    with pytest.raises(PermissionError, match="προστατευμένο αρχείο"):
        ws.resolve(str(ssh_key))


def test_image_attachment_includes_local_disk_path_for_in_place_edits(tmp_path: Path):
    proj = tmp_path / "proj"
    proj.mkdir()
    img_path = tmp_path / "photo.png"
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), color=(10, 20, 30)).save(buf, format="PNG")
    img_path.write_bytes(buf.getvalue())

    ws = Workspace(proj, allow_external_paths=False)
    att = Attachments(ws)
    uploaded = att.upload("photo.png", base64.b64encode(buf.getvalue()).decode("ascii"), local_path=str(img_path))
    blocks, names = att.content([uploaded], vision=True)
    assert names == ["photo.png"]
    assert any(b.get("type") == "image_url" for b in blocks)
    assert any(b.get("type") == "text" and "Αρχική διαδρομή στον δίσκο" in b.get("text", "") and str(img_path.resolve()) in b.get("text", "") for b in blocks)


def test_agent_auto_learn_skills_and_unified_alias_discovery(tmp_path: Path, monkeypatch):
    from akatikito import memory as global_memory
    from akatikito.features import propose_skill
    from akatikito.tool_search import tool_search

    mem_dir = tmp_path / "mem"
    mem_dir.mkdir()
    monkeypatch.setattr(global_memory, "DIR", mem_dir)

    proj = tmp_path / "proj"
    proj.mkdir()
    ws = Workspace(proj)
    ws.auto_learn_skills = True
    out = propose_skill(
        ws,
        name="quick-deploy-check",
        description="Έλεγχος deploy χωρίς προηγούμενη επανάληψη",
        steps=["Έλεγξε τα builds.", "Τρέξε τα smoke tests.", "Επιβεβαίωσε το artifact."],
    )
    assert "ΠΡΟΤΑΣΗ SKILL" in out

    desc_out = tool_search(ws, describe="search_files")
    assert "Ενοποιημένο εργαλείο `search_files`" in desc_out
    search_out = tool_search(ws, query="search_files")
    assert "`search_files`" in search_out

    # #3: When auto_learn_skills=True, multiple distinct skills are allowed in the same turn (no 1-skill quota cap)
    from types import SimpleNamespace
    from akatikito.agent_dispatch import _check_learning_quota
    from akatikito.activity import ActivityGuard

    dummy = SimpleNamespace(ws=ws, _learning_proposals={("skill", "existing skill")}, activity=ActivityGuard(ws))
    k2, err2 = _check_learning_quota(dummy, "propose_skill", {"name": "second-distinct-skill"})
    assert err2 is None and k2 == ("skill", "second distinct skill")
    _, dup_err = _check_learning_quota(dummy, "propose_skill", {"name": "existing-skill"})
    assert dup_err is not None
