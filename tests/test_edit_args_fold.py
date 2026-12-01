"""edit_file με αλλαγές και μέσα και έξω από το files: διορθώνεται ό,τι είναι μονοσήμαντο (δοκιμή 2026-12-01:
το μοντέλο έγραφε τις ίδιες αλλαγές δύο φορές και έπαιρνε σφάλμα, 2 χαμένες κλήσεις)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from akatikito.tools import validate_arguments

EDIT = [{"search": "a", "replace": "b"}]


def test_duplicate_outer_edits_are_dropped():
    args = {"files": [{"path": "x.js", "edits": list(EDIT)}], "edits": list(EDIT)}
    assert validate_arguments("edit_file", args) is None
    assert "edits" not in args and args["files"][0]["edits"] == EDIT


def test_outer_edits_go_to_the_single_file_without_edits():
    args = {"files": [{"path": "x.js"}], "edits": list(EDIT)}
    assert validate_arguments("edit_file", args) is None
    assert args["files"] == [{"path": "x.js", "edits": EDIT}]


def test_ambiguous_outer_edits_still_get_the_error():
    args = {"files": [{"path": "x.js"}, {"path": "y.js"}], "edits": list(EDIT)}
    assert "πρέπει να βρίσκονται" in validate_arguments("edit_file", args)
