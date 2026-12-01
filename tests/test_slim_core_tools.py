"""Τα σπάνια εργαλεία είναι «κατά ζήτηση»: δεν στέλνονται σε κάθε κλήση, αλλά ξεκλειδώνουν από το θέμα και
εκτελούνται αν ζητηθούν (benchmark 2026-12-01: οι περιγραφές ήταν ~18.5k χαρακτήρες σε κάθε κλήση)."""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from akatikito.agent import Akatikito
from akatikito.agent_loop import _select_advertised_specs
from akatikito.config import Config
from akatikito.model import ScriptedModel

RARE = {"web_search", "web_fetch", "run_subtasks", "run_subtask", "start_background_process", "git_status_diff",
        "list_skills", "set_mode", "record_diagnosis"}


def _advertised(task):
    agent = Akatikito(tempfile.mkdtemp(), Config(api_key="t"), ScriptedModel([]))
    agent.set_mode("code")
    agent._current_task = task
    specs = _select_advertised_specs(agent, set(agent.allowed_tools()))
    return agent, {s["function"]["name"] for s in specs}, len(json.dumps(specs, ensure_ascii=False))


def test_a_plain_code_task_does_not_carry_rare_tools():
    _, names, size = _advertised("sto game to pliktro M na kanei pafsi")
    assert not (names & RARE) and {"edit_file", "read_file", "run_command", "tool_search"} <= names
    assert size < 15000


def test_topics_unlock_their_tools():
    assert {"web_search", "web_fetch"} <= _advertised("ψάξε στο web τα docs του API")[1]
    assert "start_background_process" in _advertised("τρέξε τον dev server στο localhost")[1]


def test_a_deferred_tool_still_runs_if_called():
    agent, names, _ = _advertised("sto game to pliktro M")
    assert "git_status_diff" not in names
    out, _ = agent._execute_call({"name": "git_status_diff", "arguments": {}}, set(agent.allowed_tools()))
    assert "δεν επιτρέπεται" not in out
