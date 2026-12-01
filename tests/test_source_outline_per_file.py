"""Ο χάρτης κώδικα στέλνεται ανά αρχείο: μετά από αλλαγή ενός αρχείου ξαναστέλνεται μόνο αυτό (δοκιμή 2026-12-01:
ο πλήρης χάρτης ~3k χαρακτήρων προστέθηκε 6 φορές στο ιστορικό μιας μικρής δουλειάς)."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from akatikito.agent import Akatikito
from akatikito.config import Config
from akatikito.model import ScriptedModel, tool_call


def test_editing_one_file_resends_only_its_outline():
    root = Path(tempfile.mkdtemp(prefix="akatikito-outline-"))
    (root / "a.py").write_text("def alpha():\n    return 1\n", encoding="utf-8")
    (root / "b.py").write_text("def beta():\n    return 2\n", encoding="utf-8")
    edit = "<<<<<<< SEARCH\ndef alpha():\n=======\nX = 0\n\n\ndef alpha():\n>>>>>>> REPLACE"
    model = ScriptedModel([
        {"tool_calls": [tool_call("read_file", path="a.py"), tool_call("read_file", path="b.py")]},
        {"tool_calls": [tool_call("edit_file", path="a.py", diff_text=edit)]},
        {"content": "Έγινε."},
    ])
    agent = Akatikito(str(root), Config(api_key="t", auto_mode=False, hard_step_ceiling=8), model)
    agent.set_mode("code")
    agent.chat("βάλε X = 0 πριν το alpha")

    def notes(key):
        return [m["content"] for m in agent.messages if m.get("_context_key") == key]

    assert len(notes("κώδικας b.py")) == 1  # το b.py δεν άλλαξε: δεν ξαναστάλθηκε
    assert len(notes("κώδικας a.py")) == 2  # το a.py άλλαξε: μόνο η δική του δομή ξανά
    assert "a.py" in notes("τρέχων κώδικας")[-1] and "b.py" in notes("τρέχων κώδικας")[-1]
