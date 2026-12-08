"""Regression tests for empty/duplicate LLM JSON placeholder normalization on write_file & edit_file."""
from __future__ import annotations

from akatikito import tools
from akatikito.workspace import Workspace


def test_write_file_accepts_empty_and_duplicate_placeholders_from_structured_llms(tmp_path):
    ws = Workspace(tmp_path)

    # Pattern 1 (sonic-dash calls 1-3): batch files=[...] with empty path="" and content=""
    out1 = tools.dispatch(
        ws,
        "write_file",
        {
            "path": "",
            "content": "",
            "files": [{"path": "game/README.md", "content": "# Sonic Dash\n"}],
        },
    )
    assert out1.startswith("ΕΓΙΝΕ"), out1
    assert (tmp_path / "game" / "README.md").read_text(encoding="utf-8") == "# Sonic Dash\n"

    # Pattern 2 (sonic-dash call 4): batch files=[...] with outer path mirroring files[0].path + overwrite=True
    out2 = tools.dispatch(
        ws,
        "write_file",
        {
            "path": "game/README.md",
            "content": "",
            "overwrite": True,
            "files": [{"path": "game/README.md", "content": "# Sonic Dash v2\n"}],
        },
    )
    assert out2.startswith("ΕΓΙΝΕ"), out2
    assert (tmp_path / "game" / "README.md").read_text(encoding="utf-8") == "# Sonic Dash v2\n"

    # Pattern 3: single-file path+content with empty files=[] array placeholder (including empty file content="")
    out3 = tools.dispatch(
        ws,
        "write_file",
        {"path": "game/empty.txt", "content": "", "files": []},
    )
    assert out3.startswith("ΕΓΙΝΕ"), out3
    assert (tmp_path / "game" / "empty.txt").read_text(encoding="utf-8") == ""

    # Genuine conflicting path+content vs different files=[...] MUST still be strictly refused!
    conflict = tools.dispatch(
        ws,
        "write_file",
        {
            "path": "game/a.txt",
            "content": "alpha",
            "files": [{"path": "game/b.txt", "content": "beta"}],
        },
    )
    assert conflict.startswith("ΣΦΑΛΜΑ"), conflict
    assert not (tmp_path / "game" / "a.txt").exists()
    assert not (tmp_path / "game" / "b.txt").exists()


def test_edit_file_accepts_empty_and_duplicate_placeholders_from_structured_llms(tmp_path):
    ws = Workspace(tmp_path)
    target = tmp_path / "app.js"
    target.write_text("const speed = 1;\n", encoding="utf-8")

    # Single-file edit with empty files=[] and empty diff_text=""
    r1 = tools.dispatch(
        ws,
        "edit_file",
        {
            "path": "app.js",
            "diff_text": "",
            "edits": [{"search": "const speed = 1;", "replace": "const speed = 2;"}],
            "files": [],
        },
    )
    assert r1.startswith("ΕΓΙΝΕ"), r1
    assert target.read_text(encoding="utf-8") == "const speed = 2;\n"

    # Single-file diff_text edit with empty edits=[] placeholder
    r2 = tools.dispatch(
        ws,
        "edit_file",
        {
            "path": "app.js",
            "edits": [],
            "diff_text": "<<<<<<< SEARCH\nconst speed = 2;\n=======\nconst speed = 3;\n>>>>>>> REPLACE",
        },
    )
    assert r2.startswith("ΕΓΙΝΕ"), r2
    assert target.read_text(encoding="utf-8") == "const speed = 3;\n"

    # Batch files=[...] edit with empty outer path="" / edits=[] / diff_text=""
    r3 = tools.dispatch(
        ws,
        "edit_file",
        {
            "path": "",
            "edits": [],
            "diff_text": "",
            "files": [
                {
                    "path": "app.js",
                    "edits": [{"search": "const speed = 3;", "replace": "const speed = 4;"}],
                }
            ],
        },
    )
    assert r3.startswith("ΕΓΙΝΕ"), r3
    assert target.read_text(encoding="utf-8") == "const speed = 4;\n"


def test_universal_coercion_across_all_tools():
    # 1. Optional None / "null" / "" on integer & boolean fields stripped cleanly + quoted ints/bools coerced
    read_args = {"path": "app.js", "start": "10", "end": None, "outline": "false"}
    assert tools.validate_arguments("read_file", read_args) is None
    assert read_args == {"path": "app.js", "start": 10, "outline": False}

    # 2. Optional empty enum "" stripped so tool default applies, and case-insensitive enum normalized
    rem_empty = {"note": "Use pytest", "scope": ""}
    assert tools.validate_arguments("remember", rem_empty) is None
    assert "scope" not in rem_empty

    rem_case = {"note": "Use pytest", "scope": "PROJECT"}
    assert tools.validate_arguments("remember", rem_case) is None
    assert rem_case["scope"] == "project"

    # 3. Invalid non-empty enum or non-numeric string on integer MUST still fail
    assert tools.validate_arguments("remember", {"note": "x", "scope": "invalid_scope"}) is not None
    assert tools.validate_arguments("list_files", {"max_entries": "not_an_int"}) is not None

    # 4. Bare string wrapped into 1-element list when schema expects array of strings
    ct_args = {"action": "start", "description": "Fix bug", "files": "akatikito/model.py", "max_repairs": "2"}
    assert tools.validate_arguments("coding_task", ct_args) is None
    assert ct_args["files"] == ["akatikito/model.py"]
    assert ct_args["max_repairs"] == 2

    # 5. Broken JSON string on array-of-objects MUST still fail
    assert tools.validate_arguments("write_file", {"files": "not json"}) is not None

