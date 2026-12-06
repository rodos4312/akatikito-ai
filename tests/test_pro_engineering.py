"""Tests for Akatikito Pro Engineering guardrails (`pro_engineering.py` & `workspace_snapshot.py`)."""
from __future__ import annotations

from pathlib import Path

from akatikito.editing import EditResult
from akatikito.pro_engineering import append_auto_check_result, detect_subprojects, inspect_touched_files
from akatikito.workspace import Workspace
from akatikito.workspace_snapshot import build_workspace_snapshot


def test_inspect_touched_files_silent_on_valid_code(tmp_path: Path):
    ws = Workspace(tmp_path)
    (tmp_path / "app.py").write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
    (tmp_path / "cfg.json").write_text('{"ok": true, "port": 8080}\n', encoding="utf-8")
    (tmp_path / "game.js").write_text("const score = 10;\nconsole.log(score);\n", encoding="utf-8")
    (tmp_path / "index.html").write_text(
        "<!doctype html><html><body><script src='game.js'></script></body></html>",
        encoding="utf-8",
    )
    note = inspect_touched_files(ws, ("app.py", "cfg.json", "game.js", "index.html"))
    assert note == ""


def test_inspect_touched_files_catches_python_json_and_html_errors(tmp_path: Path):
    ws = Workspace(tmp_path)
    (tmp_path / "bad.py").write_text("def broken(:\n    return 1\n", encoding="utf-8")
    (tmp_path / "bad.json").write_text('{"trailing": 1,}\n', encoding="utf-8")
    (tmp_path / "page.html").write_text(
        "<!doctype html><html><body><script src='missing_engine.js'></script><script>var x=1;</body></html>",
        encoding="utf-8",
    )
    note = inspect_touched_files(ws, ("bad.py", "bad.json", "page.html"))
    assert "[AUTO-CHECK ΠΡΟΣΟΧΗ" in note
    assert "bad.py" in note and "Python SyntaxError" in note
    assert "bad.json" in note and "JSON" in note
    assert "missing_engine.js" in note
    assert "<script>" in note

    wrapped = append_auto_check_result(EditResult("ΕΓΙΝΕ: ενημερώθηκε", ("bad.py",)), note)
    assert isinstance(wrapped, EditResult)
    assert wrapped.changed_paths == ("bad.py",)
    assert "[AUTO-CHECK ΠΡΟΣΟΧΗ" in str(wrapped)


def test_subproject_stack_discovery_in_projects_hub(tmp_path: Path):
    bunker = tmp_path / "bunker-47"
    bunker.mkdir()
    (bunker / "index.html").write_text("<html></html>", encoding="utf-8")

    ea = tmp_path / "gold-scalper"
    ea.mkdir()
    (ea / "scalper.mq5").write_text("// MQL5 EA\n", encoding="utf-8")

    subs = detect_subprojects(tmp_path)
    assert "bunker-47/ [HTML5/Web]" in subs
    assert "gold-scalper/ [MQL5/EA]" in subs
    # Base workspace snapshot stays empty/byte-stable for KV cache on hub roots without root manifests
    assert build_workspace_snapshot(tmp_path) == ""


def test_preview_fallback_roots_strip_duplicate_prefix_and_allow_null_origin_subrequests(tmp_path: Path):
    import threading
    import urllib.error
    import urllib.request

    from akatikito.app_api import AppState
    from akatikito.app_api_server import start_server

    hub = tmp_path / "hub"
    bunker = hub / "bunker-47"
    bunker.mkdir(parents=True)
    (bunker / "index.html").write_text("<h1>BUNKER_OK</h1>", encoding="utf-8")
    (bunker / "manifest.json").write_text('{"name":"Bunker 47"}', encoding="utf-8")

    st = AppState()
    # Case 1: settings.project points to a deleted temp folder, while projects_root is valid
    st.settings.project = str(tmp_path / "deleted-temp-dir")
    st.settings.projects_root = str(hub)
    url, srv = start_server(st, port=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        with urllib.request.urlopen(f"{url}/preview/bunker-47/index.html", timeout=5) as r1:
            assert r1.status == 200
            assert b"BUNKER_OK" in r1.read()

        # Sandboxed sub-request (Origin: null) to /preview/manifest.json succeeds
        req_sub = urllib.request.Request(f"{url}/preview/bunker-47/manifest.json", headers={"Origin": "null"})
        with urllib.request.urlopen(req_sub, timeout=5) as r_sub:
            assert r_sub.status == 200

        # Case 2: active project focused into bunker-47, while chat card still requests /preview/bunker-47/index.html
        st.settings.project = str(bunker)
        with urllib.request.urlopen(f"{url}/preview/bunker-47/index.html", timeout=5) as r2:
            assert r2.status == 200
            assert b"BUNKER_OK" in r2.read()

        # Case 3: missing preview file returns SAMEORIGIN HTML card (never X-Frame-Options: DENY)
        try:
            urllib.request.urlopen(f"{url}/preview/bunker-47/missing.html", timeout=5)
            raise AssertionError("Expected 404")
        except urllib.error.HTTPError as err:
            assert err.code == 404
            assert err.headers.get("X-Frame-Options") == "SAMEORIGIN"
    finally:
        srv.shutdown()
        srv.server_close()
        st.close()
