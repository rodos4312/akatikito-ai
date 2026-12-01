"""«Σχέδιο πρώτα» και επαγγελματική ροή διόρθωσης tests (συνεδρία Tenda Courier, 2026-12-01)."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from akatikito.agent import Akatikito
from akatikito.config import Config
from akatikito.model import ScriptedModel, tool_call
from akatikito.plan_gate import APPROVE_TEXT, plan_reply_kind, wants_plan_first
from akatikito.repair import RepairState, is_diagnostic_probe, is_test_command
from akatikito.tools import edit_file
from akatikito.workspace import Workspace

LOG_REQUEST = ("ftiakse ena game courier , onoma game tenda courier me perioxes , kentra dianomis, stolo oximaton , "
               "prosfores , ktlp , parousiase prota ena sxedio prin ftiaksis na do an thelo alages")


@pytest.mark.parametrize("text", [
    LOG_REQUEST,
    "Φτιάξε μου ένα site. Δείξε μου πρώτα το σχέδιο.",
    "κάνε ένα πλάνο πριν ξεκινήσεις",
    "build a todo app but show me the plan first",
    "γράψε το σχέδιο να το εγκρίνω",
])
def test_plan_first_requests_are_recognised(text):
    assert wants_plan_first(text)


@pytest.mark.parametrize("text", [
    "φτιάξε ένα game courier με περιοχές",
    "υλοποίησε το σχέδιο",
    "σχεδίασε ένα λογότυπο",
    "διόρθωσε το bug στο engine.js",
])
def test_ordinary_requests_are_not_gated(text):
    assert not wants_plan_first(text)


@pytest.mark.parametrize("text,kind", [
    (APPROVE_TEXT, "approve"), ("ναι", "approve"), ("ok proxora", "approve"),
    ("Ακύρωση", "cancel"), ("ναι αλλά βάλε και μετρό", "changes"),
    ("όχι, κάνε το πιο απλό με λιγότερες οθόνες", "changes"), ("θέλω και πολυπαικτικό", "changes"),
])
def test_reply_to_plan(text, kind):
    assert plan_reply_kind(text) == kind


def _agent(root: Path, script: list[dict]) -> Akatikito:
    agent = Akatikito(str(root), Config(api_key="test", auto_mode=False, hard_step_ceiling=12), ScriptedModel(script))
    agent.set_mode("code")
    return agent


def _call(name, **args):
    return {"content": "", "tool_calls": [tool_call(name, **args)]}


def test_plan_first_turn_writes_nothing_and_waits_for_approval():
    root = Path(tempfile.mkdtemp(prefix="akatikito-plan-gate-"))
    plan = "# Σχέδιο\n1. Περιοχές\n2. Στόλος"
    agent = _agent(root, [
        _call("write_file", path="game.js", content="x"),
        _call("clarify_user", questions=[{"question": "Να ξεκινήσω;", "choices": ["Ναι", "Όχι"]}]),
        {"content": plan},
        _call("write_file", path="game.js", content="console.log(1)\n"),
        {"content": "Έτοιμο."},
    ])
    answer = agent.chat(LOG_REQUEST)
    assert answer == plan
    assert not (root / "game.js").exists()
    assert agent._awaiting_plan_approval is True
    assert "clarify_user" not in agent._turn_tools and "write_file" not in agent._turn_tools

    agent.chat(APPROVE_TEXT)
    assert (root / "game.js").read_text(encoding="utf-8") == "console.log(1)\n"
    assert agent._awaiting_plan_approval is False


def test_change_request_keeps_the_gate_and_the_original_goal():
    root = Path(tempfile.mkdtemp(prefix="akatikito-plan-gate-"))
    agent = _agent(root, [{"content": "Σχέδιο 1"}, {"content": "Σχέδιο 2 με μετρό"}])
    agent.chat(LOG_REQUEST)
    agent.chat("ναι αλλά πρόσθεσε και μετρό")
    assert agent._awaiting_plan_approval is True
    assert "write_file" not in agent._turn_tools
    assert "tenda courier" in agent._plan_gate_goal and "μετρό" in agent._plan_gate_goal


def test_text_written_alongside_tools_is_an_interim_answer():
    root = Path(tempfile.mkdtemp(prefix="akatikito-interim-"))
    agent = _agent(root, [
        {"content": "Ο φάκελος είναι άδειος, ξεκινάω.", "tool_calls": [tool_call("list_files")]},
        {"content": "Τέλος."},
    ])
    agent.chat("δες τι αρχεία υπάρχουν")
    interim = [e.data["text"] for e in agent.events.log if e.kind == "interim"]
    assert interim == ["Ο φάκελος είναι άδειος, ξεκινάω."]


@pytest.mark.parametrize("command,expected", [
    ("node --test tests/", True), ("node --test", True), ("npx vitest run", True), ("go test ./...", True),
    ("python -m pytest -q", True), ("node -e \"console.log(1)\"", False), ("dir /b", False),
])
def test_test_commands_are_recognised(command, expected):
    assert is_test_command(command) is expected


@pytest.mark.parametrize("command,expected", [
    ("node -e \"const E=require('./js/engine.js');console.log(E.assignJob({},'a','b'))\"", True),
    ("python -c \"print(1 > 0)\"", True),
    ("node -e \"x\" > out.txt", False),
    ("python -c \"print(1)\" && del data.json", False),
    ("node app.js", False),
])
def test_diagnostic_probes(command, expected):
    assert is_diagnostic_probe(command) is expected


NODE_FAILURE = """✔ createGame: αρχική κατάσταση (1.8ms)
✖ assignJob: σέβεται τη χωρητικότητα του κέντρου (1.1ms)
ℹ fail 1

✖ failing tests:

test at tests\\engine.test.js:3:1
✖ assignJob: σέβεται τη χωρητικότητα του κέντρου (1.1ms)
  AssertionError [ERR_ASSERTION]: Expected values to be strictly equal:

  false !== true

      at TestContext.<anonymous> ({root}\\tests\\engine.test.js:4:10)
      at Test.runInAsyncScope (node:async_hooks:226:14)
"""
JS_TEST = "const assert = require('node:assert');\ntest('x', () => {\n  const s = fresh();\n  assert.strictEqual(f(s).ok, true);\n});\n"


def _repair_with_node_failure(tmp_path: Path) -> tuple[RepairState, str]:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "engine.test.js").write_text(JS_TEST, encoding="utf-8")
    repair = RepairState(Workspace(tmp_path))
    return repair, repair.failed(NODE_FAILURE.replace("{root}", str(tmp_path)))


def test_node_failure_names_the_test_and_reads_the_js_line(tmp_path):
    repair, feedback = _repair_with_node_failure(tmp_path)
    assert repair.failure["test"] == "assignJob: σέβεται τη χωρητικότητα του κέντρου"
    assert "AssertionError" in repair.failure["error"]
    assert "tests/engine.test.js:4" in feedback.replace("\\", "/")
    assert "node -e" in feedback


def test_js_fixture_fix_is_allowed_but_weakening_is_not(tmp_path):
    repair, _ = _repair_with_node_failure(tmp_path)
    repair.diagnose("ο οδηγός μετακινήθηκε", "το assignJob επέστρεψε «Το όχημα δεν έχει οδηγό»",
                    ["tests/engine.test.js"], kind="test_fixture")
    target = tmp_path / "tests" / "engine.test.js"
    repair.guard(target, JS_TEST, JS_TEST.replace("const s = fresh();", "const s = fresh(); hire(s);"))
    with pytest.raises(PermissionError):
        repair.guard(target, JS_TEST, JS_TEST.replace("  assert.strictEqual(f(s).ok, true);\n", ""))
    with pytest.raises(PermissionError):
        repair.guard(target, JS_TEST, JS_TEST.replace("test('x'", "test.skip('x'"))


def test_edit_that_drops_a_closing_bracket_explains_why(tmp_path):
    (tmp_path / "a.test.js").write_text(JS_TEST, encoding="utf-8")
    result = edit_file(Workspace(tmp_path), "a.test.js", edits=[{
        "search": "  assert.strictEqual(f(s).ok, true);\n});", "replace": "  assert.strictEqual(f(s).ok, false);"}])
    assert "Πιθανή αιτία" in result and "«}»" in result
    assert (tmp_path / "a.test.js").read_text(encoding="utf-8") == JS_TEST


# --- Δεύτερη δοκιμή (2026-12-01): ό,τι ξέφυγε στη συνεδρία «eteria-courier-onomatoy» ---
from akatikito.repair import is_filtered_test
from akatikito.tools import run_command


def test_plan_request_without_first_or_before_is_recognised():
    assert wants_plan_first("ftiaksemou ena game me eteria courier , to onomatoy tenda courier , me perioxes , stolo , "
                            "prosfores , ftiakse ena sxedio na do an thelo alages tropopiisis ,")
    assert wants_plan_first("φτιάξε ένα σχέδιο να δω αν θέλω αλλαγές")


@pytest.mark.parametrize("command,expected", [
    ('cd app && node --test tests/ 2>&1 | findstr /C:"pass" /C:"fail"', True),
    ("node --test tests/ 2>&1 | tail -40", True),
    ("python -m pytest -q | grep FAILED", True),
    ("cd app && node --test tests/", False),
    ("node -e \"console.log(1)\" | findstr 1", False),
])
def test_filtered_test_runs_are_detected(command, expected):
    assert is_filtered_test(command) is expected


def test_expect_does_not_turn_a_failing_test_into_a_pass(tmp_path):
    (tmp_path / "t.test.js").write_text("require('node:test')('x', () => { throw new Error('boom') })\n", encoding="utf-8")
    out = run_command(Workspace(tmp_path), "node --test t.test.js", expect="pass")
    assert out.startswith("returncode=") and not out.startswith("returncode=0")
    assert "EXPECT=" not in out


def test_repeated_noop_edit_becomes_a_rejection(tmp_path):
    (tmp_path / "a.js").write_text("const a = 1;\n", encoding="utf-8")
    ws = Workspace(tmp_path)
    same = [{"search": "const a = 1;", "replace": "const a = 1;"}]
    assert edit_file(ws, "a.js", edits=same).startswith("ΠΡΟΕΙΔΟΠΟΙΗΣΗ [NO-OP]")
    assert edit_file(ws, "a.js", edits=same).startswith("ΑΠΟΡΡΙΨΗ [ΕΠΑΝΑΛΗΨΗ NO-OP")
    assert edit_file(ws, "a.js", edits=[{"search": "const a = 1;", "replace": "const a = 2;"}]).startswith("ΕΓΙΝΕ")
    assert edit_file(ws, "a.js", edits=[{"search": "const a = 2;", "replace": "const a = 2;"}]).startswith("ΠΡΟΕΙΔΟΠΟΙΗΣΗ")


# --- Τρίτη δοκιμή: ~40 βήματα χάθηκαν προσπαθώντας να «δει» τη σελίδα ---
from akatikito.network_tools import browser_fetch


@pytest.mark.parametrize("url", [
    "file:///D:/AKATIKITO%20FAKELOS%20ERGON2/game/index.html",
    "http://localhost:8777/index.html",
    "http://127.0.0.1:8000/",
])
def test_local_pages_are_refused_with_the_right_way_forward(tmp_path, url):
    with pytest.raises(PermissionError) as info:
        browser_fetch(Workspace(tmp_path), url)
    message = str(info.value)
    assert "smoke_check" in message and "Chrome" in message


def test_approval_asks_for_a_plan_checklist_once():
    root = Path(tempfile.mkdtemp(prefix="akatikito-plan-gate-"))
    agent = _agent(root, [{"content": "Σχέδιο"}, {"content": "ok"}, {"content": "ok"}])
    agent.chat(LOG_REQUEST)
    agent.chat(APPROVE_TEXT)
    owner = [m["content"] for m in agent.messages if m.get("role") == "user" and m.get("_origin") == "owner"]
    assert "update_todos" in owner[-1] and "[ΣΧΕΔΙΟ ΕΓΚΡΙΘΗΚΕ]" in owner[-1]
    agent.chat("πρόσθεσε και ήχους")
    owner = [m["content"] for m in agent.messages if m.get("role") == "user" and m.get("_origin") == "owner"]
    assert "[ΣΧΕΔΙΟ ΕΓΚΡΙΘΗΚΕ]" not in owner[-1]


def test_esm_file_url_frames_are_read_automatically(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "game.test.js").write_text(JS_TEST, encoding="utf-8")
    url_root = "file:///" + str(tmp_path).replace("\\", "/").replace(" ", "%20")
    output = ("✖ canAssign rejects missing courier (2.1ms)\n  AssertionError [ERR_ASSERTION]: boom\n"
              f"      at TestContext.<anonymous> ({url_root}/tests/game.test.js:4:10)\n")
    repair = RepairState(Workspace(tmp_path))
    feedback = repair.failed(output)
    assert "tests/game.test.js:4" in feedback.replace("\\", "/")
    assert "tests/game.test.js" in {p.replace("\\", "/") for p in repair.read_paths}


def test_numbers_are_calculated_after_approval_not_in_the_plan():
    root = Path(tempfile.mkdtemp(prefix="akatikito-plan-gate-"))
    agent = _agent(root, [{"content": "Σχέδιο"}, {"content": "ok"}])
    agent.chat(LOG_REQUEST)
    owner = [m["content"] for m in agent.messages if m.get("role") == "user" and m.get("_origin") == "owner"]
    assert "λογαριασμό" not in owner[-1]  # το σχέδιο μένει απλό· τα νούμερα υπολογίζονται μετά την έγκριση
    agent.chat(APPROVE_TEXT)
    owner = [m["content"] for m in agent.messages if m.get("role") == "user" and m.get("_origin") == "owner"]
    assert "πριν γράψεις τη λογική κάνε τον λογαριασμό" in owner[-1]


# --- Πέμπτη δοκιμή ---
from akatikito.tools import validate_arguments


@pytest.mark.parametrize("command,expected", [
    ("node _smoke.js", True), ("python smoke_check.py", True), ("node tools/check-save.mjs", True),
    ("node _balance.js", False), ("node --check js/game.js", False), ("node game.js", False),
])
def test_own_check_scripts_count_as_checks(command, expected):
    assert is_test_command(command) is expected


def test_smoke_script_through_a_filter_is_refused():
    assert is_filtered_test("node _smoke.js | tail -3")


def test_array_sent_as_json_text_is_accepted():
    args = {"files": '[{"path": "a.js", "content": "x"}]'}
    assert validate_arguments("write_file", args) is None
    assert args["files"] == [{"path": "a.js", "content": "x"}]
    assert validate_arguments("write_file", {"files": "not json"}) is not None


def test_all_copied_replaces_point_to_a_safer_way(tmp_path):
    (tmp_path / "a.js").write_text("function f() {\n  return 1;\n}\n", encoding="utf-8")
    ws = Workspace(tmp_path)
    copied = [{"search": "  return 1;", "replace": "  return 1;"}, {"search": "function f() {", "replace": "function f() {"}]
    first = edit_file(ws, "a.js", edits=copied)
    assert "αντίγραφα" in first and "replace_symbol" in first and "diff_text" in first
    second = edit_file(ws, "a.js", edits=copied)
    assert second.startswith("ΑΠΟΡΡΙΨΗ") and "replace_symbol" in second
