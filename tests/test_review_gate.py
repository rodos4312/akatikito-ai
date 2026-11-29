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


def test_empty_change_is_changes_required(tmp_path):
    """Test 3: Empty changed_files -> changes_required (FIX), even if model says APPROVE."""
    rules_v = evaluate_review_rules(tmp_path, [])
    assert rules_v["approved"] is False
    assert rules_v["verdict"] == "changes_required"
    assert rules_v["severity"] == "FIX"

    merged = merge_review_verdicts(rules_v, parse_review_verdict("APPROVE"))
    assert merged["approved"] is False
    assert merged["verdict"] == "changes_required"


def test_behavior_change_without_tests_and_protected_paths_produce_findings(tmp_path):
    """Test 4: Code behavior changed while tests/ untouched -> finding; protected paths -> finding."""
    (tmp_path / "calc.py").write_text("def mul(a, b):\n    return a * b\n", encoding="utf-8")
    rules_v = evaluate_review_rules(tmp_path, ["calc.py"])
    assert rules_v["approved"] is False
    assert rules_v["verdict"] == "changes_required"
    assert any("τεστ" in i for i in rules_v["issues"])

    # Protected path (.github/) and scope creep both produce findings
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "ci.yml").write_text("name: ci\n", encoding="utf-8")
    prot = evaluate_review_rules(tmp_path, ["calc.py", ".github/ci.yml"], declared_files=["calc.py"])
    assert prot["approved"] is False
    assert any("scope creep" in i for i in prot["issues"])
    assert any("προστατευμένων" in i for i in prot["issues"])
