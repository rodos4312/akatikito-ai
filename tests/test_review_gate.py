"""Tests for Independent Reviewer wiring in code-engine turns and deterministic review rules."""
from __future__ import annotations

from akatikito.agent import Akatikito
from akatikito.code_engine_orchestrator import parse_review_verdict, status_snapshot
from akatikito.config import Config
from akatikito.model import ScriptedModel, tool_call
from akatikito.review_rules import evaluate_review_rules, merge_review_verdicts
from akatikito.settings import Settings


def test_independent_reviewer_actually_runs_in_advanced_code_engine_turn(tmp_path):
    """Test 1: Reviewer is invoked in a real advanced code-engine turn, retries on reject, and exposes status."""
    review_calls: list[dict] = []

    model = ScriptedModel([
        {"content": "", "tool_calls": [tool_call("write_file", path="app.py", content="def add(a, b):\n    return a + b\n")]},
        {"content": "", "tool_calls": [tool_call("write_file", path="tests/test_app.py", content="def test_add():\n    assert 1 + 1 == 2\n")]},
        {"content": "", "tool_calls": [tool_call("complete_task", outcome="completed", summary="Έτοιμο.", evidence="tests ok")]},
        {"content": "", "tool_calls": [tool_call("complete_task", outcome="completed", summary="Διορθώθηκε.", evidence="tests ok")]},
    ])
    cfg = Config(auto_mode=False, verify_command=" ", code_engine_mode="advanced", turn_budget_seconds=0)
    agent = Akatikito(str(tmp_path), cfg, model)
    agent._set_mode("code", reason="test")

    def fake_run_subtask(task, mode, **kwargs):
        review_calls.append({"task": task, "mode": mode, "kwargs": kwargs})
        if len(review_calls) == 1:
            return "Απάντηση:\nCHANGES_REQUIRED:\n- Λείπει έλεγχος edge case."
        return "Απάντηση:\nAPPROVE"

    agent._run_subtask = fake_run_subtask
    # Mark tests/test_app.py as declared in pending completion so rule 3 allows it and rule 4 passes
    orig_exec = agent._execute_call

    def wrapped_exec(call, turn_tools):
        res = orig_exec(call, turn_tools)
        if call.get("name") == "complete_task" and agent._pending_completion:
            agent._pending_completion["changed_files"] = ["app.py", "tests/test_app.py"]
        return res

    agent._execute_call = wrapped_exec

    ans = agent.chat("Φτιάξε add")
    assert len(review_calls) == 2
    assert review_calls[0]["mode"] == "ask"
    assert "Διορθώθηκε." in ans
    snap = status_snapshot(Settings(code_engine_mode="advanced"), agent)
    assert snap["last_review"] is not None
    assert snap["last_review"]["approved"] is True
    assert snap["last_review"]["verdict"] == "approve"


def test_model_approve_cannot_override_deterministic_rule_violation(tmp_path):
    """Test 2: Model says APPROVE ('tests passed') + rule finds violation -> final verdict NOT approve."""
    (tmp_path / "broken.py").write_text("def bad(:\n    pass\n", encoding="utf-8")
    rules_v = evaluate_review_rules(tmp_path, ["broken.py"])
    model_v = parse_review_verdict("APPROVE\nΠέρασαν τα τεστ.")

    merged = merge_review_verdicts(rules_v, model_v)
    assert merged["approved"] is False
    assert merged["severity"] == "BLOCK"
    assert merged["verdict"] == "block"
    assert any("Συντακτικό λάθος" in i for i in merged["issues"])


def test_empty_change_is_block(tmp_path):
    """Test 3: Empty changed_files -> BLOCK, even if model says APPROVE."""
    rules_v = evaluate_review_rules(tmp_path, [])
    assert rules_v["approved"] is False
    assert rules_v["verdict"] == "block"
    assert rules_v["severity"] == "BLOCK"

    merged = merge_review_verdicts(rules_v, parse_review_verdict("APPROVE"))
    assert merged["approved"] is False
    assert merged["verdict"] == "block"


def test_behavior_change_without_tests_is_advisory_and_protected_paths_block(tmp_path):
    """Code without tests -> ADVISORY; scope creep & forbidden paths -> BLOCK."""
    (tmp_path / "calc.py").write_text("def mul(a, b):\n    return a * b\n", encoding="utf-8")
    rules_v = evaluate_review_rules(tmp_path, ["calc.py"])
    assert rules_v["approved"] is True
    assert rules_v["severity"] == "ADVISORY"
    assert rules_v["verdict"] == "advisory"
    assert any("τεστ" in i and "advisory, δεν μπλοκάρει" in i for i in rules_v["issues"])

    # Protected path (.github/) and scope creep produce BLOCK
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "ci.yml").write_text("name: ci\n", encoding="utf-8")
    prot = evaluate_review_rules(tmp_path, ["calc.py", ".github/ci.yml"], declared_files=["calc.py"])
    assert prot["approved"] is False
    assert prot["severity"] == "BLOCK"
    assert any("scope creep" in i for i in prot["issues"])
    assert any("Απαγορευμένο" in i for i in prot["issues"])


def test_classic_mode_blocks_empty_change_without_subtask(tmp_path):
    """Classic mode + empty change -> does NOT complete as ready, no subtask spawned."""
    from akatikito.agent_loop import _maybe_run_code_engine_review

    cfg = Config(auto_mode=False, verify_command=" ", code_engine_mode="classic", turn_budget_seconds=0)
    agent = Akatikito(str(tmp_path), cfg, ScriptedModel([]))
    agent._set_mode("code", reason="test")
    subtask_called = []
    agent._run_subtask = lambda *a, **kw: subtask_called.append((a, kw)) or "APPROVE"
    agent._task_writes = set()
    agent._pending_completion = {"outcome": "completed", "summary": "Έτοιμο.", "evidence": ""}

    # Round 1: rejected, _pending_completion cleared
    assert _maybe_run_code_engine_review(agent, step=1) is None
    assert agent._pending_completion is None
    assert agent._review_rounds == 1
    assert agent._last_review["approved"] is False
    assert not subtask_called

    # Round 2: stops with rejection report
    agent._pending_completion = {"outcome": "completed", "summary": "Έτοιμο.", "evidence": ""}
    stop_msg = _maybe_run_code_engine_review(agent, step=2)
    assert stop_msg is not None and "δεν εγκρίθηκε" in stop_msg
    assert not subtask_called


def test_classic_mode_code_change_without_tests_completes_with_advisory_and_no_subtask(tmp_path):
    """Classic mode + code change without tests -> completes with advisory in last_review, no subtask."""
    model = ScriptedModel([
        {"content": "", "tool_calls": [tool_call("write_file", path="calc.py", content="def f(x):\n    return x + 1\n")]},
        {"content": "", "tool_calls": [tool_call("complete_task", outcome="completed", summary="Έγινε.", evidence="calc.py")]},
    ])
    cfg = Config(auto_mode=False, verify_command=" ", code_engine_mode="classic", turn_budget_seconds=0)
    agent = Akatikito(str(tmp_path), cfg, model)
    agent._set_mode("code", reason="test")
    subtask_called = []
    agent._run_subtask = lambda *a, **kw: subtask_called.append((a, kw)) or "APPROVE"

    ans = agent.chat("Φτιάξε calc.py")
    assert "Έγινε." in ans
    assert agent.task.status == "complete"
    assert not subtask_called
    assert agent._last_review is not None and agent._last_review["approved"] is True
    assert any("advisory, δεν μπλοκάρει" in i for i in agent._last_review["issues"])


def test_classic_mode_clean_change_completes_without_subtask(tmp_path):
    """Classic mode + clean non-code change -> completes cleanly with zero issues and no subtask."""
    model = ScriptedModel([
        {"content": "", "tool_calls": [tool_call("write_file", path="notes.md", content="# OK\n")]},
        {"content": "", "tool_calls": [tool_call("complete_task", outcome="completed", summary="Έτοιμο.", evidence="notes.md")]},
    ])
    cfg = Config(auto_mode=False, verify_command=" ", code_engine_mode="classic", turn_budget_seconds=0)
    agent = Akatikito(str(tmp_path), cfg, model)
    agent._set_mode("code", reason="test")
    subtask_called = []
    agent._run_subtask = lambda *a, **kw: subtask_called.append((a, kw)) or "APPROVE"

    ans = agent.chat("Γράψε notes.md")
    assert "Έτοιμο." in ans
    assert agent.task.status == "complete"
    assert not subtask_called
    assert agent._last_review is not None and agent._last_review["approved"] is True
    assert agent._last_review["issues"] == []


def test_classic_mode_new_test_file_completes_with_zero_findings(tmp_path):
    """Classic: creating a new tests/test_*.py alongside code completes cleanly with zero findings."""
    model = ScriptedModel([
        {"content": "", "tool_calls": [tool_call("write_file", path="mod.py", content="def ok():\n    return True\n")]},
        {"content": "", "tool_calls": [tool_call("write_file", path="tests/test_mod.py", content="def test_ok():\n    assert True\n")]},
        {"content": "", "tool_calls": [tool_call("complete_task", outcome="completed", summary="Προστέθηκαν κώδικας και τεστ.", evidence="mod.py, tests/test_mod.py")]},
    ])
    cfg = Config(auto_mode=False, verify_command=" ", code_engine_mode="classic", turn_budget_seconds=0)
    agent = Akatikito(str(tmp_path), cfg, model)
    agent._set_mode("code", reason="test")

    ans = agent.chat("Φτιάξε mod.py και τεστ")
    assert "Προστέθηκαν κώδικας και τεστ." in ans
    assert agent.task.status == "complete"
    assert agent._last_review["approved"] is True
    assert agent._last_review["issues"] == []


def test_classic_mode_modifying_existing_test_completes_with_advisory(tmp_path):
    """Classic: modifying an existing test file completes with an advisory note in last_review."""
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_old.py").write_text("def test_old():\n    assert 1 == 1\n", encoding="utf-8")
    model = ScriptedModel([
        {"content": "", "tool_calls": [tool_call("edit_file", path="tests/test_old.py", edits=[{"search": "assert 1 == 1", "replace": "assert 2 == 2"}])]},
        {"content": "", "tool_calls": [tool_call("complete_task", outcome="completed", summary="Ενημερώθηκε το τεστ.", evidence="tests/test_old.py")]},
    ])
    cfg = Config(auto_mode=False, verify_command=" ", code_engine_mode="classic", turn_budget_seconds=0)
    agent = Akatikito(str(tmp_path), cfg, model)
    agent._set_mode("code", reason="test")

    ans = agent.chat("Άλλαξε το test_old.py")
    assert "Ενημερώθηκε το τεστ." in ans
    assert agent.task.status == "complete"
    assert agent._last_review["approved"] is True
    assert any("Άλλαξε υπάρχον τεστ: εξήγησε γιατί" in i for i in agent._last_review["issues"])


def test_classic_mode_blocks_forbidden_paths(tmp_path):
    """BLOCK: data/, .github/, .git/, .venv/, node_modules/, .env are always BLOCK even if declared."""
    for rel in ("data/settings.json", ".github/ci.yml", ".git/config", ".venv/pyvenv.cfg", "node_modules/pkg/index.js", ".env"):
        v = evaluate_review_rules(tmp_path, [rel], declared_files=[rel])
        assert v["approved"] is False and v["severity"] == "BLOCK", f"Expected BLOCK for {rel}"


def test_fix_only_when_goal_requests_new_test_and_none_added(tmp_path):
    """FIX: task explicitly asks for a new test and no new test file was added."""
    (tmp_path / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    v_fix = evaluate_review_rules(tmp_path, ["calc.py"], goal="Πρόσθεσε νέο τεστ για calc.py")
    assert v_fix["approved"] is False
    assert v_fix["severity"] == "FIX"
    assert v_fix["verdict"] == "changes_required"

    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_calc.py").write_text("def test_add():\n    assert True\n", encoding="utf-8")
    v_ok = evaluate_review_rules(
        tmp_path, ["calc.py", "tests/test_calc.py"], new_files=["tests/test_calc.py"], goal="Πρόσθεσε νέο τεστ για calc.py",
    )
    assert v_ok["approved"] is True and v_ok["severity"] == "PASS"


def test_advisory_for_security_sensitive_and_full_rewrite(tmp_path):
    """ADVISORY: security-sensitive files and full rewrites log advisories without blocking."""
    (tmp_path / "auth_service.py").write_text("def login():\n    return True\n", encoding="utf-8")
    v = evaluate_review_rules(tmp_path, ["auth_service.py"], rewritten_files=["auth_service.py"])
    assert v["approved"] is True
    assert v["severity"] == "ADVISORY"
    assert any("security-sensitive" in i for i in v["issues"])
    assert any("Ολικό rewrite" in i for i in v["issues"])
