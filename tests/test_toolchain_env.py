"""Tests for automatic local dev toolchain discovery (JDK, Android SDK, Flutter)."""
from __future__ import annotations

import os
from types import SimpleNamespace

from akatikito.toolchain_env import build_command_env, discover_toolchains


def test_discover_toolchains_finds_jdk_sdk_and_flutter(tmp_path):
    devtools = tmp_path / "DevTools"
    jdk_bin = devtools / "jdk17" / "bin"
    jdk_bin.mkdir(parents=True)
    java_name = "java.exe" if os.name == "nt" else "java"
    (jdk_bin / java_name).write_text("", encoding="utf-8")

    sdk_pt = devtools / "android-sdk" / "platform-tools"
    sdk_pt.mkdir(parents=True)

    fl_bin = devtools / "flutter" / "bin"
    fl_bin.mkdir(parents=True)
    fl_name = "flutter.bat" if os.name == "nt" else "flutter"
    (fl_bin / fl_name).write_text("", encoding="utf-8")

    updates = discover_toolchains(base_env={"PATH": ""}, extra_roots=[devtools])
    assert updates["JAVA_HOME"] == str(devtools / "jdk17")
    assert updates["ANDROID_HOME"] == str(devtools / "android-sdk")
    assert updates["ANDROID_SDK_ROOT"] == str(devtools / "android-sdk")
    assert str(jdk_bin) in updates["PATH"]
    assert str(fl_bin) in updates["PATH"]
    assert str(sdk_pt) in updates["PATH"]


def test_build_command_env_preserves_ws_overrides():
    ws = SimpleNamespace(command_env={"CUSTOM_TOOL_FLAG": "1"})
    env = build_command_env(ws)
    assert env["CUSTOM_TOOL_FLAG"] == "1"
