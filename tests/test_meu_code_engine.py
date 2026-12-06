"""Tests for MEU-grade Code Engine parity:
1. 2,000-line / 80KB default one-shot read_file
2. V4A multi-file patch (Add/Update/Move/Delete + atomic syntax rollback + failure #2 escalation)
3. Programmatic Tool Calling sandbox (`execute_code` with `akatikito_tools` / `hermes_tools` RPC)
4. Segmented parallel batch execution (parallel aliased reads + parallel non-overlapping writes)
"""
from __future__ import annotations

import threading
from pathlib import Path

import akatikito.agent as engine
from akatikito.agent import Akatikito
from akatikito.config import Config
from akatikito.model import ScriptedModel, tool_call
from akatikito.tools import dispatch
from akatikito.workspace import Workspace


def test_default_read_file_reads_up_to_2000_lines_in_one_call(tmp_path: Path):
    src = tmp_path / "engine.js"
    src.write_text("\n".join(f"const step_{i} = {i};" for i in range(1, 1451)), encoding="utf-8")
    big = tmp_path / "huge_mod.py"
    big.write_text("\n".join(f"x_{i} = {i}" for i in range(1, 2301)), encoding="utf-8")

    # Bare LLM read_file(path) WITHOUT full=True returns up to 2,000 lines in ONE single call
    model = ScriptedModel([
        {"tool_calls": [tool_call("read_file", path="engine.js"), tool_call("read_file", path="huge_mod.py")]},
        {"content": "ok"},
    ])
    agent = Akatikito(str(tmp_path), Config(auto_mode=False, verify_command=" "), model)
    agent.set_mode("code")
    agent.chat("Διάβασε τα engine.js και huge_mod.py.")

    tool_outs = [m["content"] for m in agent.messages if m.get("role") == "tool"]
    out, out_big = tool_outs[0], tool_outs[1]
    assert "γραμμές 1-1450 από 1450" in out
    assert "const step_1 = 1;" in out and "const step_1450 = 1450;" in out
    assert "Περικόπηκε" not in out
    assert "γραμμές 1-2000 από 2300" in out_big
    assert "start=2001" in out_big


def test_v4a_multifile_patch_and_failure_escalation(tmp_path: Path):
    ws = Workspace(tmp_path)
    (tmp_path / "core.py").write_text("def calc(x):\n    return x + 1\n", encoding="utf-8")
    (tmp_path / "legacy.txt").write_text("obsolete\n", encoding="utf-8")
    (tmp_path / "old_util.py").write_text("VAL = 10\n", encoding="utf-8")

    v4a = (
        "*** Begin Patch\n"
        "*** Update File: core.py\n"
        "@@ def calc @@\n"
        " def calc(x):\n"
        "-    return x + 1\n"
        "+    return x * 10\n"
        "*** Add File: helper.py\n"
        "+def double(v):\n"
        "+    return v * 2\n"
        "*** Move File: old_util.py -> new_util.py\n"
        "@@\n"
        "-VAL = 10\n"
        "+VAL = 20\n"
        "*** Delete File: legacy.txt\n"
        "*** End Patch\n"
    )
    res = dispatch(ws, "edit_file", {"diff_text": v4a})
    assert str(res).startswith("ΕΓΙΝΕ:")
    assert "return x * 10" in (tmp_path / "core.py").read_text(encoding="utf-8")
    assert "return v * 2" in (tmp_path / "helper.py").read_text(encoding="utf-8")
    assert not (tmp_path / "old_util.py").exists()
    assert "VAL = 20" in (tmp_path / "new_util.py").read_text(encoding="utf-8")
    assert not (tmp_path / "legacy.txt").exists()

    # Broken syntax in one file must abort the ENTIRE V4A batch atomically
    bad_v4a = (
        "*** Begin Patch\n"
        "*** Update File: helper.py\n"
        "@@\n"
        "-    return v * 2\n"
        "+    return v * 3\n"
        "*** Update File: core.py\n"
        "@@\n"
        "-    return x * 10\n"
        "+    def broken(:\n"
        "*** End Patch\n"
    )
    err_batch = dispatch(ws, "edit_file", {"diff_text": bad_v4a})
    assert str(err_batch).startswith("ΣΦΑΛΜΑ:")
    assert "return v * 2" in (tmp_path / "helper.py").read_text(encoding="utf-8")

    # Consecutive single-file edit failures escalate on attempt #2 with MEU guidance
    e1 = dispatch(ws, "edit_file", {"path": "core.py", "edits": [{"search": "missing_1", "replace": "y"}]})
    e2 = dispatch(ws, "edit_file", {"path": "core.py", "edits": [{"search": "missing_2", "replace": "y"}]})
    assert "Αποτυχία #2" not in str(e1)
    assert "Αποτυχία #2" in str(e2) and "write_file" in str(e2)


def test_patch_alias_and_execute_code_programmatic_tool_calling(tmp_path: Path):
    (tmp_path / "a.js").write_text("const speed = 1;\n", encoding="utf-8")
    (tmp_path / "b.js").write_text("const power = 2;\n", encoding="utf-8")

    ptc_script = (
        "from hermes_tools import read_file, patch, write_file, smoke_check\n"
        "a = read_file('a.js')\n"
        "assert 'speed = 1' in a\n"
        "patch(path='a.js', old_string='const speed = 1;', new_string='const speed = 5;')\n"
        "patch(mode='patch', patch='*** Begin Patch\\n*** Update File: b.js\\n@@\\n-const power = 2;\\n+const power = 9;\\n*** End Patch')\n"
        "write_file('c.js', 'const total = 14;\\n')\n"
        "print('PTC_OK', smoke_check('a.js').splitlines()[0])\n"
    )
    model = ScriptedModel([
        {"tool_calls": [tool_call("execute_code", code=ptc_script)]},
        {"content": "Ολοκληρώθηκε σε 1 turn."},
    ])
    agent = Akatikito(str(tmp_path), Config(auto_mode=False, verify_command=" "), model)
    agent.set_mode("code")
    reply = agent.chat("Αναβάθμισε τα a.js, b.js, c.js μαζικά.")

    assert "Ολοκληρώθηκε" in reply
    assert "speed = 5" in (tmp_path / "a.js").read_text(encoding="utf-8")
    assert "power = 9" in (tmp_path / "b.js").read_text(encoding="utf-8")
    assert "total = 14" in (tmp_path / "c.js").read_text(encoding="utf-8")
    assert {"a.js", "b.js", "c.js"} <= agent._task_writes


def test_segmented_parallel_non_overlapping_writes_and_patch_alias(tmp_path: Path, monkeypatch):
    (tmp_path / "m1.py").write_text("A = 1\n", encoding="utf-8")
    (tmp_path / "m2.py").write_text("B = 2\n", encoding="utf-8")

    calls = [
        tool_call("patch", path="m1.py", old_string="A = 1", new_string="A = 10"),
        tool_call("write_file", path="m3.py", content="C = 30\n"),
        tool_call("read_file", path="m3.py"),
    ]
    agent = Akatikito(
        str(tmp_path),
        Config(auto_mode=False, parallel_tool_workers=4, verify_command=" "),
        ScriptedModel([{"tool_calls": calls}, {"content": "done"}]),
    )
    agent.set_mode("code")

    write_barrier = threading.Barrier(2)
    write_threads = set()
    original_dispatch = engine.dispatch

    def tracked_dispatch(ws, name, args):
        if name in ("edit_file", "write_file"):
            write_threads.add(threading.get_ident())
            write_barrier.wait(timeout=3)
        return original_dispatch(ws, name, args)

    monkeypatch.setattr(engine, "dispatch", tracked_dispatch)
    assert agent.chat("Ενημέρωσε παράλληλα m1 και m3 και διάβασε το m3.") == "done"
    assert len(write_threads) == 2 and threading.get_ident() not in write_threads
    assert "A = 10" in (tmp_path / "m1.py").read_text(encoding="utf-8")
    assert "C = 30" in (tmp_path / "m3.py").read_text(encoding="utf-8")
    tool_msgs = [m["content"] for m in agent.messages if m.get("role") == "tool"]
    assert "C = 30" in tool_msgs[-1]
