"""End-to-end deterministic tests for Antigravity 2.0 Phase 1 & Phase 2 capabilities:
1. Rich `@` context mentions (`@folder/`, `@memory`, `@terminal`, `@git-diff`) & `suggest_at_mentions`.
2. Project Rules (`.agent/rules/*.md` with glob scoping & safety scan) & Zero-Token Post-Write Hooks (`.agent/hooks.json`).
3. Interactive Background Terminal `stdin` (`send_background_input`).
4. Async Background Subagents (`coding_task(..., background=True)`) + `antigravity_api` SHA-256 apply.
5. Visual Preview Inspector (`inject_preview_inspector`).
"""
from __future__ import annotations

import json
import sys
import threading
import time
from types import SimpleNamespace

import pytest

import akatikito.agent as engine
from akatikito import memory
from akatikito.agent import Akatikito
from akatikito.antigravity_api import post_agents_state, post_coding_task_decide, post_context_suggest
from akatikito.bg_processes import (
    get_registry,
    read_background_process,
    send_background_input,
    start_background_process,
    stop_all_background_processes,
)
from akatikito.coding_task_engine import run_coding_task
from akatikito.config import Config
from akatikito.context_references import expand_at_references, suggest_at_mentions
from akatikito.model import ScriptedModel, tool_call
from akatikito.preview_server import inject_preview_inspector, resolve_preview_file
from akatikito.pro_engineering import inspect_touched_files
from akatikito.project_rules_hooks import load_matching_project_rules
from akatikito.workspace import Workspace


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "DIR", tmp_path / "_mem")
    monkeypatch.setattr(engine.OpenAIModel, "chat", lambda *a, **kw: pytest.fail("Network call forbidden"))
    monkeypatch.setattr(engine.OpenAIModel, "chat_stream", lambda *a, **kw: pytest.fail("Network call forbidden"))


def _wait_until(pred, timeout: float = 20.0) -> bool:
    evt = threading.Event()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if pred():
            return True
        evt.wait(0.02)
    return bool(pred())


def test_rich_at_mentions_and_autocomplete_suggestions(tmp_path):
    proj = tmp_path / "ws"
    (proj / "src").mkdir(parents=True)
    (proj / "src" / "main.py").write_text("print('hi')\n", encoding="utf-8")
    (proj / ".env").write_text("SECRET=123\n", encoding="utf-8")
    ws = Workspace(str(proj))
    ws.append_memory("Use snake_case everywhere.")

    items = suggest_at_mentions(proj, query="")
    tokens = {it["token"] for it in items}
    assert {"@git-diff", "@terminal", "@memory", "@src/", "@src/main.py"} <= tokens
    assert "@.env" not in tokens

    expanded = expand_at_references(ws, "Check @src/ and @memory and @terminal please")
    assert "src/main.py" in expanded
    assert "Use snake_case everywhere." in expanded
    assert "@terminal" in expanded


def test_project_rules_scoping_and_zero_token_post_write_hooks(tmp_path):
    proj = tmp_path / "rules_ws"
    rules_dir = proj / ".agent" / "rules"
    rules_dir.mkdir(parents=True)
    (rules_dir / "py_style.md").write_text(
        "---\nglobs: *.py\n---\nAlways add type hints to public functions.\n",
        encoding="utf-8",
    )
    (rules_dir / "html_style.md").write_text(
        "---\nglobs: *.html\n---\nUse semantic HTML5 landmarks.\n",
        encoding="utf-8",
    )

    py_rules = load_matching_project_rules(proj, "Refactor app.py", ["app.py"])
    assert "Always add type hints" in py_rules
    assert "semantic HTML5" not in py_rules

    # Zero-token post_write hook: clean exit -> 0 tokens, failing exit -> diagnostic surfaced
    ws = Workspace(str(proj))
    ws.command_guard = lambda _c, _r: True
    (proj / "sample.py").write_text("VALUE = 1\n", encoding="utf-8")
    hooks_path = proj / ".agent" / "hooks.json"
    hooks_path.write_text(
        json.dumps({
            "post_write": [
                {"glob": "*.py", "command": f'"{sys.executable}" -c "import sys; sys.exit(0)"'}
            ]
        }),
        encoding="utf-8",
    )
    assert inspect_touched_files(ws, ["sample.py"]) == ""

    hooks_path.write_text(
        json.dumps({
            "post_write": [
                {"glob": "*.py", "command": f'"{sys.executable}" -c "import sys; print(\'HOOK_LINT_FAIL\'); sys.exit(1)"'}
            ]
        }),
        encoding="utf-8",
    )
    warn = inspect_touched_files(ws, ["sample.py"])
    assert "HOOK_LINT_FAIL" in warn


def test_interactive_background_process_stdin_roundtrip(tmp_path):
    ws = Workspace(str(tmp_path))
    ws.command_guard = lambda _c, _r: True
    cmd = (
        f'"{sys.executable}" -u -c '
        '"import sys; print(\'PROMPT_READY\', flush=True); '
        'line = sys.stdin.readline().strip(); print(\'ECHO:\' + line, flush=True)"'
    )
    try:
        started = start_background_process(ws, cmd, label="repl")
        assert started.startswith("ΕΓΙΝΕ: proc_id=")
        proc_id = started.split("proc_id=", 1)[1].split()[0]
        assert _wait_until(lambda: "PROMPT_READY" in read_background_process(ws, proc_id))

        reply = send_background_input(ws, proc_id, "hello_antigravity")
        assert reply.startswith("ΕΓΙΝΕ:")
        assert _wait_until(lambda: "ECHO:hello_antigravity" in read_background_process(ws, proc_id))
    finally:
        stop_all_background_processes(ws)
        assert get_registry(ws).running_count() == 0


def test_async_background_coding_task_and_api_apply(tmp_path):
    proj = tmp_path / "async_proj"
    proj.mkdir()
    (proj / "calc.py").write_text("def double(x):\n    return x\n", encoding="utf-8")

    scripted = ScriptedModel([
        {"tool_calls": [tool_call("edit_file", path="calc.py", edits=[{"search": "return x", "replace": "return x * 2"}])]},
        {"content": "Fixed double()."},
        {"content": "APPROVE\n- Verified."},
    ])
    agent = Akatikito(str(proj), Config(auto_mode=True, verify_command=""), scripted)
    agent.set_mode("code")

    started = json.loads(run_coding_task(agent, action="start", description="Fix double()", background=True))
    assert started["ok"] is True
    assert started["background"] is True
    tid = started["task_id"]

    state = SimpleNamespace(agent=agent, settings=SimpleNamespace(project=str(proj)))
    assert _wait_until(
        lambda: any(
            t["task_id"] == tid and t["stage"] == "awaiting_apply"
            for t in post_agents_state(state, {})["coding_tasks"]
        )
    )
    # Parent file still untouched while awaiting apply
    assert "return x * 2" not in (proj / "calc.py").read_text(encoding="utf-8")

    row = next(t for t in post_agents_state(state, {})["coding_tasks"] if t["task_id"] == tid)
    decided = post_coding_task_decide(state, {"task_id": tid, "decision": "apply", "fingerprint": row["fingerprint"]})
    assert decided["ok"] is True and decided["stage"] == "applied"
    assert "return x * 2" in (proj / "calc.py").read_text(encoding="utf-8")
    assert len(post_context_suggest(state, {"query": "calc"})["items"]) >= 1


def test_preview_inspector_injection_preserves_raw_preview_bytes(tmp_path):
    raw_html = b"<html><body><button id='play'>Start</button></body></html>"
    (tmp_path / "index.html").write_bytes(raw_html)
    body, ctype, code = resolve_preview_file(tmp_path, "index.html")
    assert code == 200 and body == raw_html

    inspected = inject_preview_inspector(body, ctype)
    assert b'data-ag-inspector="1"' in inspected
    assert b"akatikito_preview_pick" in inspected
    # Non-HTML assets are never modified
    assert inject_preview_inspector(b"console.log(1);", "text/javascript") == b"console.log(1);"
