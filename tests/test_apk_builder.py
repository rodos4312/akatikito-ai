"""Unit and end-to-end tests for the native WebView Android APK builder plugin."""
from __future__ import annotations

import zipfile

import pytest

from akatikito.apk_builder import build_web_apk, discover_android_tools
from akatikito.workspace import Workspace


def test_build_web_apk_rejects_missing_index(tmp_path):
    ws = Workspace(tmp_path)
    out = build_web_apk(ws, project_dir="empty_game")
    assert out.startswith("ΣΦΑΛΜΑ:")


def test_build_web_apk_end_to_end_signed_apk(tmp_path):
    ws = Workspace(tmp_path)
    tools, err = discover_android_tools(ws)
    if tools is None:
        pytest.skip(f"Local Android SDK/JDK not available: {err}")

    game_dir = tmp_path / "demo_game"
    game_dir.mkdir()
    (game_dir / "index.html").write_text(
        "<!doctype html><html><head><title>Demo</title></head>"
        "<body><h1>Hello APK</h1><script src='app.js'></script></body></html>",
        encoding="utf-8",
    )
    (game_dir / "app.js").write_text("console.log('ready');", encoding="utf-8")

    result = build_web_apk(
        ws,
        project_dir="demo_game",
        app_name="Demo Game",
        orientation="portrait",
        fullscreen=True,
        version_name="1.2.0",
        version_code=2,
    )
    assert result.startswith("ΕΓΙΝΕ:"), result
    assert "apksigner verified" in result

    apk_path = game_dir / "demogame.apk"
    assert apk_path.is_file()
    assert apk_path.stat().st_size > 4096

    with zipfile.ZipFile(apk_path, "r") as zf:
        names = set(zf.namelist())
        assert "classes.dex" in names
        assert "AndroidManifest.xml" in names
        assert "assets/index.html" in names
        assert "assets/app.js" in names
        arsc_info = zf.getinfo("resources.arsc")
        assert arsc_info.compress_type == zipfile.ZIP_STORED
