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


def test_build_web_apk_with_permissions_and_native_java_auto_detect(tmp_path):
    ws = Workspace(tmp_path)
    tools, err = discover_android_tools(ws)
    if tools is None:
        pytest.skip(f"Local Android SDK/JDK not available: {err}")

    # 1. Web app with INTERNET + VIBRATE permissions
    web_dir = tmp_path / "weather_app"
    web_dir.mkdir()
    (web_dir / "index.html").write_text("<html><body>Weather</body></html>", encoding="utf-8")
    res_web = build_web_apk(ws, project_dir="weather_app", app_name="Weather", permissions=["INTERNET", "VIBRATE"])
    assert res_web.startswith("ΕΓΙΝΕ:"), res_web
    assert (web_dir / "weather.apk").is_file()

    # 2. Pure Native Android Java app (auto-detected without Gradle!)
    native_dir = tmp_path / "native_hello"
    src_pkg = native_dir / "src" / "com" / "example" / "hello"
    src_pkg.mkdir(parents=True)
    (native_dir / "AndroidManifest.xml").write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="com.example.hello">\n'
        '  <uses-sdk android:minSdkVersion="24" android:targetSdkVersion="34"/>\n'
        '  <application android:label="NativeHello">\n'
        '    <activity android:name=".MainActivity" android:exported="true">\n'
        '      <intent-filter>\n'
        '        <action android:name="android.intent.action.MAIN"/>\n'
        '        <category android:name="android.intent.category.LAUNCHER"/>\n'
        '      </intent-filter>\n'
        '    </activity>\n'
        '  </application>\n'
        '</manifest>\n',
        encoding="utf-8",
    )
    (src_pkg / "MainActivity.java").write_text(
        "package com.example.hello;\n"
        "import android.app.Activity;\n"
        "import android.os.Bundle;\n"
        "import android.widget.TextView;\n"
        "public class MainActivity extends Activity {\n"
        "    @Override protected void onCreate(Bundle b) {\n"
        "        super.onCreate(b);\n"
        "        TextView tv = new TextView(this);\n"
        '        tv.setText("Hello Native Android!");\n'
        "        setContentView(tv);\n"
        "    }\n"
        "}\n",
        encoding="utf-8",
    )
    res_nat = build_web_apk(ws, project_dir="native_hello", app_name="NativeHello")
    assert res_nat.startswith("ΕΓΙΝΕ:"), res_nat
    assert "Native Java Android APK" in res_nat
    assert (native_dir / "nativehello.apk").is_file()
