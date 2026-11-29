"""Tests for scripts/subsystem_audit.py and scripts/meu_benchmark_radar.py."""
from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_script(name: str):
    path = ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_subsystem_audit_runs_and_reports_healthy_metrics():
    mod = _load_script("subsystem_audit")
    rep = mod.run_audit(ROOT)
    assert rep["counts"]["error"] == 0
    assert rep["score"] >= 80
    by_id = {c["id"]: c for c in rep["checks"]}
    assert by_id["prompt_footprint"]["status"] == "ok"
    assert by_id["prompt_footprint"]["metrics"]["system_prompt_chars"] <= 3000
    assert by_id["tool_deferral"]["status"] == "ok"
    assert by_id["tool_deferral"]["metrics"]["token_reduction_pct"] >= 50.0
    assert by_id["workspace_snapshot"]["status"] == "ok"
    assert by_id["skills_security"]["status"] == "ok"
    assert by_id["code_engine"]["status"] == "ok"
    assert by_id["test_inventory"]["metrics"]["missing_key_tests"] == []


def test_meu_benchmark_radar_compares_fake_meu_and_handles_missing(tmp_path):
    mod = _load_script("meu_benchmark_radar")

    # Missing MEU path -> graceful error, never crashes
    missing = mod.run_radar(None, aka_root=ROOT)
    assert missing["ok"] is False

    # Synthetic MEU tree -> accurately detects MATCH, AKATIKITO_AHEAD & MEU_OPPORTUNITY
    fake_meu = tmp_path / "MEU-Chat-Simplicity"
    (fake_meu / "agent").mkdir(parents=True)
    (fake_meu / "tools").mkdir(parents=True)
    (fake_meu / "skills" / "software-development" / "dogfood").mkdir(parents=True)
    (fake_meu / "evals" / "prompt_footprint").mkdir(parents=True)
    (fake_meu / "tools" / "tool_search.py").write_text("# stub\n", encoding="utf-8")
    (fake_meu / "agent" / "background_review.py").write_text("# stub\n", encoding="utf-8")
    (fake_meu / "skills" / "software-development" / "dogfood" / "SKILL.md").write_text("# dogfood\n", encoding="utf-8")

    rep = mod.run_radar(fake_meu, aka_root=ROOT)
    assert rep["ok"] is True
    by_id = {r["id"]: r for r in rep["matrix"]}
    assert by_id["tool_search"]["status"] == "MATCH"
    assert by_id["native_apk_builder"]["status"] == "AKATIKITO_AHEAD"
    assert by_id["background_review"]["status"] == "MEU_OPPORTUNITY"
    assert any("background_review" in o for o in rep["opportunities"])
    assert "dogfood" in rep["meu_dev_skills"]
    assert rep["meu_evals_count"] == 1
