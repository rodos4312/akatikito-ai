"""Tests for deterministic task_plan + plan-aware review gate + status/UI visibility."""
from __future__ import annotations

from akatikito.agent import Akatikito
from akatikito.code_engine_orchestrator import status_snapshot
from akatikito.config import Config
from akatikito.model import ScriptedModel, tool_call
from akatikito.review_rules import evaluate_review_rules
from akatikito.settings import Settings
from akatikito.task_plan import build_task_plan


def test_build_task_plan_is_deterministic_with_zero_model_calls(tmp_path):
    """Test 1: Same goal + same repo => identical plan, 0 model calls."""
    (tmp_path / "billing.py").write_text("def compute_invoice(total):\n    return total * 1.24\n", encoding="utf-8")
    (tmp_path / "other.py").write_text("def unrelated():\n    return 0\n", encoding="utf-8")
    model = ScriptedModel([])
    agent = Akatikito(str(tmp_path), Config(auto_mode=False, verify_command="pytest -q"), model)

    plan1 = build_task_plan(agent, "Διόρθωσε το compute_invoice στο billing.py")
    plan2 = build_task_plan(agent, "Διόρθωσε το compute_invoice στο billing.py")

    assert plan1 == plan2
    assert "billing.py" in plan1["files"]
    assert "compute_invoice" in plan1["symbols"]
    assert plan1["verify"] == "pytest -q"
    assert plan1["confirmed"] is False
    assert model.calls == 0


def test_confirmed_plan_change_outside_plan_is_fix(tmp_path):
    """Test 2: Confirmed plan + edit outside planned files => FIX."""
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("y = 2\n", encoding="utf-8")
    v = evaluate_review_rules(
        tmp_path, ["a.py", "b.py"], plan_files=["a.py"], plan_symbols=[], plan_confirmed=True,
    )
    assert v["approved"] is False
    assert v["severity"] == "FIX"
    assert any("b.py" in i and "δεν είναι στο πλάνο" in i for i in v["issues"])


def test_confirmed_plan_untouched_file_and_missing_symbol_are_advisory(tmp_path):
    """Confirmed plan + untouched candidate file / missing symbol => ADVISORY, approved True."""
    (tmp_path / "a.py").write_text("def alpha():\n    return 1\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("def beta():\n    return 2\n", encoding="utf-8")
    v = evaluate_review_rules(
        tmp_path,
        ["a.py"],
        plan_files=["a.py", "b.py"],
        plan_symbols=["alpha", "missing_fn"],
        plan_confirmed=True,
    )
    assert v["approved"] is True
    assert v["severity"] == "ADVISORY"
    assert any("b.py" in i and "δεν άλλαξε" in i and "advisory" in i for i in v["issues"])
    assert any("missing_fn" in i and "δεν αναφέρεται" in i and "advisory" in i for i in v["issues"])


def test_confirmed_plan_excludes_new_tests_from_out_of_plan_findings(tmp_path):
    """Confirmed plan + new tests/test_x.py => ZERO plan findings and PASS."""
    (tmp_path / "mod.py").write_text("def ok():\n    return True\n", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_x.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    v = evaluate_review_rules(
        tmp_path,
        ["mod.py", "tests/test_x.py"],
        new_files=["tests/test_x.py"],
        plan_files=["mod.py"],
        plan_symbols=["ok"],
        plan_confirmed=True,
    )
    assert v["approved"] is True
    assert v["severity"] == "PASS"
    assert v["issues"] == []


def test_unconfirmed_plan_out_of_plan_non_test_is_only_a_hint(tmp_path):
    """Αλλαγή σχεδίασης 2026-12-01: η αυτόματη λίστα αρχείων είναι υπόδειξη, όχι δέσμευση.
    Μόνο πλάνο που δήλωσε το μοντέλο (plan_task, confirmed) μπλοκάρει αλλαγές εκτός πλάνου."""
    (tmp_path / "billing.py").write_text("def compute_invoice(x):\n    return x\n", encoding="utf-8")
    (tmp_path / "extra.py").write_text("def helper():\n    return 1\n", encoding="utf-8")
    v = evaluate_review_rules(
        tmp_path,
        ["extra.py"],
        plan_files=["billing.py"],
        plan_symbols=["compute_invoice"],
        plan_confirmed=False,
    )
    assert v["approved"] is True
    assert not any("δεν είναι στο πλάνο" in i for i in v["issues"])


def test_unconfirmed_plan_new_test_file_has_zero_plan_findings(tmp_path):
    """Unconfirmed plan + new tests/test_x.py => ZERO plan findings."""
    (tmp_path / "billing.py").write_text("def compute_invoice(x):\n    return x\n", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_x.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    v = evaluate_review_rules(
        tmp_path,
        ["billing.py", "tests/test_x.py"],
        new_files=["tests/test_x.py"],
        plan_files=["billing.py"],
        plan_symbols=["compute_invoice"],
        plan_confirmed=False,
    )
    assert v["approved"] is True
    assert v["severity"] == "PASS"
    assert v["issues"] == []


def test_code_mode_builds_and_shows_plan_in_first_turn_prompt(tmp_path):
    """Code mode builds plan at turn start and injects 'Πλάνο εργασίας:' into the first model prompt."""
    (tmp_path / "billing.py").write_text("def compute_invoice(x):\n    return x\n", encoding="utf-8")
    model = ScriptedModel([{"content": "Κατάλαβα το πλάνο."}])
    agent = Akatikito(str(tmp_path), Config(auto_mode=False, verify_command=" ", turn_budget_seconds=0), model)
    agent._set_mode("code", reason="test")

    agent.chat("Διόρθωσε το compute_invoice στο billing.py")
    assert agent._task_plan is not None
    assert "billing.py" in agent._task_plan["files"]
    first_prompt = "\n".join(str(m.get("content", "")) for m in model.seen[0])
    assert "Πιθανά σχετικά αρχεία:" in first_prompt
    assert "billing.py" in first_prompt


def test_ask_mode_builds_no_plan_and_adds_no_plan_line(tmp_path):
    """Ask mode builds NO plan and does not add 'Πλάνο εργασίας:' to the prompt."""
    (tmp_path / "billing.py").write_text("def compute_invoice(x):\n    return x\n", encoding="utf-8")
    model = ScriptedModel([{"content": "Εξήγηση."}])
    agent = Akatikito(str(tmp_path), Config(auto_mode=False, verify_command=" ", turn_budget_seconds=0), model)
    agent._set_mode("ask", reason="test")

    ans = agent.chat("Τι κάνει το compute_invoice στο billing.py;")
    assert ans == "Εξήγηση."
    assert agent._task_plan is None
    first_prompt = "\n".join(str(m.get("content", "")) for m in model.seen[0])
    assert "Πιθανά σχετικά αρχεία:" not in first_prompt


def test_no_plan_produces_zero_plan_findings(tmp_path):
    """Test 5: Without a plan (plan_files=None, plan_symbols=None) => zero plan findings."""
    (tmp_path / "notes.md").write_text("ok\n", encoding="utf-8")
    v = evaluate_review_rules(tmp_path, ["notes.md"])
    assert v["approved"] is True
    assert v["severity"] == "PASS"
    assert v["issues"] == []


def test_plan_task_tool_confirms_plan_and_exposes_in_status_snapshot(tmp_path):
    """Test 6: plan_task confirms plan and exposes it in status_snapshot for UI rendering."""
    (tmp_path / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    model = ScriptedModel([
        {"content": "", "tool_calls": [tool_call("plan_task", files=["calc.py"], symbols=["add"])]},
        {"content": "", "tool_calls": [tool_call("edit_file", path="calc.py", edits=[{"search": "a + b", "replace": "int(a) + int(b)"}])]},
        {"content": "", "tool_calls": [tool_call("complete_task", outcome="completed", summary="Έτοιμο.", evidence="calc.py")]},
    ])
    agent = Akatikito(str(tmp_path), Config(auto_mode=False, verify_command=" ", turn_budget_seconds=0), model)
    agent._set_mode("code", reason="test")

    ans = agent.chat("Βελτίωσε την add στο calc.py")
    assert "Έτοιμο." in ans
    snap = status_snapshot(Settings(), agent)
    assert snap["task_plan"] == {
        "files": ["calc.py"],
        "symbols": ["add"],
        "verify": "",
        "confirmed": True,
    }


def test_suffix_test_files_and_new_files_on_unconfirmed_plan_are_not_rejected(tmp_path):
    """*_test.js files count as tests, and brand-new files on unconfirmed plan do not trigger FIX."""
    (tmp_path / "air-tycoon").mkdir()
    (tmp_path / "air-tycoon" / "core.js").write_text("function run() { return 1; }\n", encoding="utf-8")
    (tmp_path / "air-tycoon" / "_air_test.js").write_text("if (1 !== 1) throw new Error();\n", encoding="utf-8")
    v = evaluate_review_rules(
        tmp_path,
        ["air-tycoon/core.js", "air-tycoon/_air_test.js"],
        new_files=["air-tycoon/core.js", "air-tycoon/_air_test.js"],
        plan_files=["other-app/index.html"],
        plan_confirmed=False,
    )
    assert v["approved"] is True
    assert not any("δεν άλλαξε κανένα τεστ" in i for i in v["issues"])
    assert not any("δεν είναι στο πλάνο" in i for i in v["issues"])
