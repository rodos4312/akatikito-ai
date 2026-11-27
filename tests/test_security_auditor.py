"""Tests for defensive Security & Secret Auditor (code/secrets, OSV offline, local ports, SSRF web guard)."""
from __future__ import annotations

from pathlib import Path

from akatikito.mobile_transfer_ops import build_safe_folder_zip
from akatikito.security_auditor import (
    audit_code_and_secrets,
    audit_dependencies_osv,
    audit_local_ports,
    audit_web_posture,
)


def test_code_and_secret_audit_masks_secrets(tmp_path: Path):
    fake_secret = "sk-proj-" + "A" * 32
    (tmp_path / "app.py").write_text(
        f'API = "{fake_secret}"\neval("1+1")\n',
        encoding="utf-8",
    )
    (tmp_path / ".env").write_text("SECRET=123\n", encoding="utf-8")

    rep = audit_code_and_secrets(tmp_path)
    assert rep["ok"] is True
    rules = {f["rule"] for f in rep["findings"]}
    assert "SEC-KEY-OPENAI" in rules
    assert "SAST-EVAL" in rules
    assert "SEC-ENV-FILE" in rules
    # Matched secret must be masked (never leaked verbatim)
    secret_finding = next(f for f in rep["findings"] if f["rule"] == "SEC-KEY-OPENAI")
    assert fake_secret not in secret_finding["snippet"]


def test_deps_osv_offline_and_local_ports(tmp_path: Path):
    (tmp_path / "requirements.txt").write_text("requests==2.32.3\n", encoding="utf-8")
    rep = audit_dependencies_osv(tmp_path, online=False)
    assert rep["ok"] is True
    assert rep["checked"] == 1

    ports = audit_local_ports()
    assert ports["ok"] is True
    assert isinstance(ports["ports"], list)


def test_web_posture_blocks_ssrf_private_hosts():
    res1 = audit_web_posture("http://127.0.0.1:8000")
    assert res1["ok"] is False
    res2 = audit_web_posture("http://localhost/admin")
    assert res2["ok"] is False
    res3 = audit_web_posture("http://169.254.169.254/latest/meta-data/")
    assert res3["ok"] is False


def test_safe_folder_zip_export(tmp_path: Path):
    sub = tmp_path / "demo"
    sub.mkdir()
    (sub / "hello.txt").write_text("hi", encoding="utf-8")
    (sub / ".git").mkdir()
    (sub / ".git" / "HEAD").write_text("ref", encoding="utf-8")

    zpath, zname, sha = build_safe_folder_zip(tmp_path, "demo")
    try:
        assert zname == "demo.zip"
        assert len(sha) == 64
        assert zpath.is_file()
    finally:
        zpath.unlink(missing_ok=True)
