"""Tests for N0 automated benchmark runner (bench/run.py)."""
from __future__ import annotations

from pathlib import Path

from akatikito.config import Config
from bench import run as bench_run


class _ScriptedModel:
    """Minimal scripted model for offline benchmark runner tests."""

    def __init__(self, scripts: list[list[dict]], *, cost_per_call: float = 0.01) -> None:
        self._scripts = list(scripts)
        self._cost = cost_per_call

    def chat(self, messages, tools=None, cache_key="", **_kwargs):
        step = self._scripts.pop(0) if self._scripts else {"content": "Έτοιμο.", "tool_calls": []}
        usage = {
            "prompt_tokens": 1200,
            "completion_tokens": 80,
            "provider_cost": self._cost,
        }
        return step, usage


def _mini_baseline(tmp_path: Path) -> Path:
    base = tmp_path / "baseline"
    base.mkdir()
    (base / "ui.js").write_text("function onKey() { return 1; }\n", encoding="utf-8")
    (base / "_tenda_test.js").write_text("console.log('ok');\n", encoding="utf-8")
    return base


def test_is_allowed_bench_command_allows_only_bench_node():
    assert bench_run.is_allowed_bench_command("node bench-tenda/_tenda_test.js") is True
    assert bench_run.is_allowed_bench_command("node --check bench-tenda/ui.js") is True
    assert bench_run.is_allowed_bench_command("cd bench-tenda && node _tenda_test.js") is True
    assert bench_run.is_allowed_bench_command("del *") is False
    assert bench_run.is_allowed_bench_command("node ../outside.js") is False
    assert bench_run.is_allowed_bench_command("node -e \"process.exit(0)\"") is False
    assert bench_run.is_allowed_bench_command("node bench-tenda/_tenda_test.js > out.txt") is False
    assert bench_run.is_allowed_bench_command("node bench-tenda/_tenda_test.js; del *") is False


def test_bench_run_resets_runs_turns_and_report_reads_sessions(tmp_path):
    baseline = _mini_baseline(tmp_path)
    root = tmp_path / "erga"
    root.mkdir()
    snapshots = tmp_path / "runs" / "snapshots.json"

    # Factory returns a scripted model per fresh agent (A, then B+C)
    models = [
        _ScriptedModel([{"content": "Ολοκληρώθηκε το Α.", "tool_calls": []}]),
        _ScriptedModel([
            {"content": "Ολοκληρώθηκε το Β.", "tool_calls": []},
            {"content": "Αναφορά /review: όλα ΟΚ.", "tool_calls": []},
        ]),
    ]
    cfg = Config(model="scripted-test", base_url="https://unit.invalid", api_key="sk-test", checkpoints=False)
    res = bench_run.run_benchmark(
        root=root,
        baseline=baseline,
        snapshots_path=snapshots,
        max_usd=0.50,
        config=cfg,
        model_factory=lambda: models.pop(0),
    )
    assert res.stopped_by_budget is False
    assert (root / "bench-tenda" / "ui.js").is_file()
    assert res.session_a and res.session_b
    assert res.session_a in res.report_text
    assert res.session_b in res.report_text
    assert "Turn 1:" in res.report_text
    assert snapshots.is_file()


def test_bench_run_rejects_dangerous_command_del_star(tmp_path):
    baseline = _mini_baseline(tmp_path)
    root = tmp_path / "erga"
    root.mkdir()
    snapshots = tmp_path / "runs" / "snapshots.json"

    models = [
        _ScriptedModel([
            {
                "content": "",
                "tool_calls": [{"id": "c1", "name": "run_command", "arguments": '{"command": "del *"}'}],
            },
            {"content": "Απορρίφθηκε η εντολή.", "tool_calls": []},
        ]),
        _ScriptedModel([
            {"content": "Β έτοιμο.", "tool_calls": []},
            {"content": "Review έτοιμο.", "tool_calls": []},
        ]),
    ]
    cfg = Config(model="scripted-test", base_url="https://unit.invalid", api_key="sk-test", checkpoints=False)
    res = bench_run.run_benchmark(
        root=root,
        baseline=baseline,
        snapshots_path=snapshots,
        max_usd=0.50,
        config=cfg,
        model_factory=lambda: models.pop(0),
    )
    assert any("del *" in cmd for cmd in res.rejected_commands)
    assert (root / "bench-tenda" / "ui.js").is_file()


def test_bench_run_stops_when_max_usd_exceeded(tmp_path):
    baseline = _mini_baseline(tmp_path)
    root = tmp_path / "erga"
    root.mkdir()
    snapshots = tmp_path / "runs" / "snapshots.json"

    models = [
        _ScriptedModel([{"content": "Α έτοιμο.", "tool_calls": []}], cost_per_call=0.25),
        _ScriptedModel([{"content": "Β δεν πρέπει να τρέξει.", "tool_calls": []}], cost_per_call=0.25),
    ]
    cfg = Config(model="scripted-test", base_url="https://unit.invalid", api_key="sk-test", checkpoints=False)
    res = bench_run.run_benchmark(
        root=root,
        baseline=baseline,
        snapshots_path=snapshots,
        max_usd=0.20,
        config=cfg,
        model_factory=lambda: models.pop(0),
    )
    assert res.stopped_by_budget is True
    assert res.session_b == ""


def test_build_config_from_settings_reads_key_via_key_for():
    from akatikito.settings import Settings

    st = Settings(provider="OpenRouter", base_url="", model="particle-ai/particle-1")
    st.set_key("OpenRouter", "sk-or-test-key")
    cfg = bench_run._build_config_from_settings(st)
    assert cfg.api_key == "sk-or-test-key"
    assert cfg.base_url == "https://openrouter.ai/api/v1"
    assert cfg.model == "particle-ai/particle-1"
