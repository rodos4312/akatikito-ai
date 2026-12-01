"""Ο ελεγκτής πρέπει να βλέπει τον ΚΩΔΙΚΑ και ΟΛΗ τη δουλειά (δοκιμή 2026-12-01: έβλεπε κυρίως τα _tests,
μόνο την τελευταία αλλαγή κάθε αρχείου, και έτρεχε έως 100 βήματα)."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from akatikito.code_engine_orchestrator import _model_review
from akatikito.review_packet import build_change_packet


def _ws(root: Path, rows: list[dict]):
    return SimpleNamespace(root=root, list_backups=lambda limit=400: rows)


def _setup(tmp_path):
    (tmp_path / ".agent_backups").mkdir()
    (tmp_path / "core.js").write_text("const a = 3;\n", encoding="utf-8")            # 3η εκδοχή
    (tmp_path / ".agent_backups" / "core.v1").write_text("const a = 1;\n", encoding="utf-8")  # αρχή δουλειάς
    (tmp_path / ".agent_backups" / "core.v2").write_text("const a = 2;\n", encoding="utf-8")  # πιο πρόσφατο
    (tmp_path / "_game_test.js").write_text("x\n" * 400, encoding="utf-8")
    rows = [{"original": "core.js", "backup": "core.v2"}, {"original": "core.js", "backup": "core.v1"}]
    return SimpleNamespace(ws=_ws(tmp_path, rows), _task_pre_backup={"core.js": "core.v1"})


def test_code_comes_before_tests_and_every_file_is_listed(tmp_path):
    agent = _setup(tmp_path)
    packet = build_change_packet(agent, ["_game_test.js", "core.js"], budget=3000)
    assert packet.startswith("Αλλαγμένα αρχεία") and "_game_test.js" in packet.splitlines()[0]
    assert packet.index("a/core.js") < packet.index("_game_test.js", len(packet.splitlines()[0]))


def test_diff_is_from_the_start_of_the_task_not_the_last_edit(tmp_path):
    packet = build_change_packet(_setup(tmp_path), ["core.js"])
    assert "-const a = 1;" in packet and "+const a = 3;" in packet


def test_automatic_second_model_review_is_off_by_default():
    calls = []
    agent = SimpleNamespace(config=SimpleNamespace(), _run_subtask=lambda *a, **k: calls.append(a))
    verdict, raw = _model_review(agent, "goal", ["a.js", "b.js", "c.js", "d.js"], {}, {"approved": True})
    assert verdict == {"approved": True} and raw == "" and calls == []
