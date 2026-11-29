"""The reviewer must judge the change, not re-read the repository.

A path plus "read it with fresh eyes" cost ~130k prompt tokens per round on a 900-line file.
The packet is a bounded diff built from the pre-edit backups the workspace already keeps.
"""
from __future__ import annotations

from types import SimpleNamespace

from akatikito.review_packet import PACKET_BUDGET, build_change_packet


def _ws(tmp_path):
    """Minimal workspace stand-in: root, backup dir and the backup index."""
    (tmp_path / ".agent_backups").mkdir()
    rows = []

    def list_backups(limit: int = 20):
        return list(reversed(rows))[:limit]

    return SimpleNamespace(root=tmp_path, list_backups=list_backups, _rows=rows)


def _add_backup(ws, rel: str, content: str) -> None:
    name = f"20260101-000000-aaaa{len(ws._rows)}__{rel.replace('/', '__')}"
    (ws.root / ".agent_backups" / name).write_text(content, encoding="utf-8")
    ws._rows.append({"backup": name, "original": rel, "at": "20260101-000000"})


def test_modified_file_becomes_a_diff_not_a_whole_file(tmp_path):
    ws = _ws(tmp_path)
    (tmp_path / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    _add_backup(ws, "calc.py", "def add(a, b):\n    return a - b\n")
    agent = SimpleNamespace(ws=ws)

    packet = build_change_packet(agent, ["calc.py"])
    assert "--- a/calc.py" in packet and "+++ b/calc.py" in packet
    assert "+    return a + b" in packet
    assert "-    return a - b" in packet


def test_new_file_is_labelled_and_truncated(tmp_path):
    ws = _ws(tmp_path)
    (tmp_path / "game.html").write_text("\n".join(f"line {i}" for i in range(200)), encoding="utf-8")
    agent = SimpleNamespace(ws=ws)

    packet = build_change_packet(agent, ["game.html"])
    assert "ΝΕΟ ΑΡΧΕΙΟ game.html" in packet
    assert "200 γραμμές" in packet
    assert packet.count("+line ") <= 40


def test_packet_respects_its_budget(tmp_path):
    ws = _ws(tmp_path)
    for name in ("a.py", "b.py", "c.py", "d.py"):
        (tmp_path / name).write_text("\n".join(f"x{i}" for i in range(400)), encoding="utf-8")
        _add_backup(ws, name, "\n".join(f"y{i}" for i in range(400)))
    agent = SimpleNamespace(ws=ws)

    packet = build_change_packet(agent, ["a.py", "b.py", "c.py", "d.py"], budget=1500)
    assert len(packet) <= 1600
    assert "κόπηκαν" in packet or packet.count("--- ") <= 2


def test_missing_file_is_reported_not_crashed(tmp_path):
    ws = _ws(tmp_path)
    agent = SimpleNamespace(ws=ws)
    packet = build_change_packet(agent, ["ghost.py"])
    assert "ghost.py" in packet
    assert "δεν υπάρχει" in packet


def test_no_changed_files_means_no_packet(tmp_path):
    ws = _ws(tmp_path)
    agent = SimpleNamespace(ws=ws)
    assert build_change_packet(agent, []) == ""
    assert isinstance(PACKET_BUDGET, int) and PACKET_BUDGET > 0
