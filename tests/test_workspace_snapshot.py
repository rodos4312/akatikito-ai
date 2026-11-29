"""Tests for MEU-style Frozen Workspace Snapshot & Auto-Verify Command Detection."""
from __future__ import annotations

import json

from akatikito.agent import Akatikito
from akatikito.config import Config
from akatikito.model import ScriptedModel
from akatikito.workspace_snapshot import build_workspace_snapshot, detect_project_facts


def test_detect_project_facts_node_python_and_empty(tmp_path):
    # Empty folder -> empty snapshot (zero prompt clutter)
    assert build_workspace_snapshot(tmp_path) == ""

    # Node + pnpm + scripts
    (tmp_path / "package.json").write_text(
        json.dumps({"scripts": {"test": "vitest", "build": "vite build", "dev": "vite"}}),
        encoding="utf-8",
    )
    (tmp_path / "pnpm-lock.yaml").write_text("lockfileVersion: 9\n", encoding="utf-8")
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")

    facts = detect_project_facts(tmp_path)
    assert "package.json" in facts["manifests"]
    assert facts["package_managers"] == ["pnpm"]
    assert "pnpm run test" in facts["verify_commands"]
    assert "pnpm run build" in facts["verify_commands"]
    assert "pytest" in facts["verify_commands"]

    snap = build_workspace_snapshot(tmp_path)
    assert "Workspace snapshot" in snap
    assert "pnpm run test" in snap
    assert "pnpm" in snap


def test_workspace_snapshot_is_frozen_once_per_session_in_coding_modes(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[tool.pytest.ini_options]\n", encoding="utf-8")
    agent = Akatikito(
        tmp_path,
        config=Config(model="deepseek-chat"),
        model=ScriptedModel([{"content": "ok"}]),
    )
    first_prompt = agent.system_prompt()
    assert "Workspace snapshot" in first_prompt
    assert "Verify: pytest" in first_prompt

    # Adding a new file mid-session MUST NOT mutate the frozen snapshot (KV cache safety!)
    (tmp_path / "Cargo.toml").write_text("[package]\nname='x'\n", encoding="utf-8")
    second_prompt = agent.system_prompt()
    assert "cargo test" not in second_prompt

    # Ask mode omits the coding workspace snapshot
    ask_agent = Akatikito(
        tmp_path,
        config=Config(model="deepseek-chat"),
        model=ScriptedModel([{"content": "ok"}]),
    )
    ask_agent.mode = "ask"
    assert "Workspace snapshot" not in ask_agent.system_prompt()
