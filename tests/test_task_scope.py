"""Tests for session-level task subfolder scope (narrowing planning without blocking)."""
from __future__ import annotations

from akatikito.agent import Akatikito
from akatikito.config import Config
from akatikito.model import ScriptedModel, tool_call
from akatikito.review_rules import evaluate_review_rules
from akatikito.task_plan import build_task_plan, confirm_task_plan, format_task_plan_line
from akatikito.task_scope import lock_scope_on_write, task_scope, task_scopes


def test_two_subfolders_locks_to_first_and_plan_excludes_other(tmp_path):
    """Test 1: app_a/main.py + app_b/other.py -> scope=['app_a'] and plan excludes app_b."""
    (tmp_path / "app_a").mkdir()
    (tmp_path / "app_b").mkdir()
    (tmp_path / "app_a" / "main.py").write_text("def handle_order():\n    return 1\n", encoding="utf-8")
    (tmp_path / "app_b" / "other.py").write_text("def handle_order():\n    return 2\n", encoding="utf-8")

    agent = Akatikito(str(tmp_path), Config(auto_mode=False, verify_command=" ", turn_budget_seconds=0), ScriptedModel([]))
    lock_scope_on_write(agent, ["app_a/main.py"])
    lock_scope_on_write(agent, ["app_b/other.py"])

    assert task_scope(agent) == "app_a"
    assert task_scopes(agent) == ["app_a"]

    plan = build_task_plan(agent, "Διόρθωσε το handle_order")
    assert plan["files"] == ["app_a/main.py"]
    assert all(not f.startswith("app_b/") for f in plan["files"])
    assert "Πιθανά σχετικά αρχεία (φάκελος: app_a):" in format_task_plan_line(plan)


def test_nested_src_and_tests_under_same_app_have_zero_findings(tmp_path):
    """Test 2: app_a/src/main.py + app_a/tests/test_main.py -> scope='app_a', zero findings."""
    (tmp_path / "app_a" / "src").mkdir(parents=True)
    (tmp_path / "app_a" / "tests").mkdir(parents=True)
    (tmp_path / "app_a" / "src" / "main.py").write_text("def run():\n    return True\n", encoding="utf-8")
    (tmp_path / "app_a" / "tests" / "test_main.py").write_text("def test_run():\n    assert True\n", encoding="utf-8")

    agent = Akatikito(str(tmp_path), Config(auto_mode=False, verify_command=" ", turn_budget_seconds=0), ScriptedModel([]))
    lock_scope_on_write(agent, ["app_a/src/main.py"])
    assert task_scope(agent) == "app_a"

    v = evaluate_review_rules(
        tmp_path,
        ["app_a/src/main.py", "app_a/tests/test_main.py"],
        new_files=["app_a/tests/test_main.py"],
        task_scopes=task_scopes(agent),
    )
    assert v["approved"] is True
    assert v["severity"] == "PASS"
    assert v["issues"] == []


def test_write_in_app_b_without_plan_task_is_advisory_and_approved(tmp_path):
    """Test 3: Write in app_b without plan_task -> ADVISORY, approved=True (never blocks)."""
    (tmp_path / "app_a").mkdir()
    (tmp_path / "app_b").mkdir()
    (tmp_path / "app_a" / "main.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "app_b" / "other.py").write_text("y = 2\n", encoding="utf-8")

    v = evaluate_review_rules(
        tmp_path,
        ["app_a/main.py", "app_b/other.py"],
        task_scopes=["app_a"],
    )
    assert v["approved"] is True
    assert v["severity"] == "ADVISORY"
    assert any("app_b/other.py" in i and "άλλη εφαρμογή" in i and "advisory" in i for i in v["issues"])


def test_write_in_app_b_with_plan_task_expands_scope_with_zero_findings(tmp_path):
    """Test 4: plan_task naming app_b expands scope to ['app_a', 'app_b'] silently -> zero scope findings."""
    (tmp_path / "app_a").mkdir()
    (tmp_path / "app_b").mkdir()
    (tmp_path / "app_a" / "main.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "app_b" / "other.py").write_text("y = 2\n", encoding="utf-8")

    agent = Akatikito(str(tmp_path), Config(auto_mode=False, verify_command=" ", turn_budget_seconds=0), ScriptedModel([]))
    lock_scope_on_write(agent, ["app_a/main.py"])
    confirm_task_plan(agent, files=["app_a/main.py", "app_b/other.py"], symbols=[])

    assert task_scopes(agent) == ["app_a", "app_b"]
    v = evaluate_review_rules(
        tmp_path,
        ["app_a/main.py", "app_b/other.py"],
        task_scopes=task_scopes(agent),
    )
    assert v["approved"] is True
    assert not any("άλλη εφαρμογή" in i for i in v["issues"])


def test_no_write_keeps_scope_none_and_reset_clears_scope(tmp_path):
    """Test 5: No writes => task_scope is None; agent.reset() clears scope for new session."""
    model = ScriptedModel([
        {"content": "", "tool_calls": [tool_call("write_file", path="app_a/a.txt", content="ok\n")]},
        {"content": "", "tool_calls": [tool_call("complete_task", outcome="completed", summary="Έτοιμο.", evidence="app_a/a.txt")]},
    ])
    agent = Akatikito(str(tmp_path), Config(auto_mode=False, verify_command=" ", turn_budget_seconds=0), model)
    agent._set_mode("code", reason="test")
    assert task_scope(agent) is None

    agent.chat("Γράψε app_a/a.txt")
    assert task_scope(agent) == "app_a"

    agent.reset()
    assert task_scope(agent) is None
    assert task_scopes(agent) == []
