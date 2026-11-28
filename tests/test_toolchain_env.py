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


def test_checkpoints_skip_android_and_flutter_build_dirs():
    from akatikito.checkpoints import SKIP, SKIP_LARGE_EXTS

    for d in (".build", ".gradle", ".dart_tool", ".cxx", "build"):
        assert d in SKIP
    for ext in (".rar", ".zip", ".apk", ".mp4"):
        assert ext in SKIP_LARGE_EXTS


def test_android_apk_builder_skill_passes_skills_guard():
    from pathlib import Path
    from akatikito.skills_guard import scan_skill_text

    skill_path = Path(__file__).resolve().parents[1] / "skills" / "android-apk-builder.md"
    assert skill_path.is_file()
    res = scan_skill_text("android-apk-builder", skill_path.read_text(encoding="utf-8"))
    assert res.verdict == "safe"


def test_run_command_timeout_terminates_process_tree_without_hanging(tmp_path):
    import sys
    import time
    from akatikito.tools import run_command
    from akatikito.workspace import Workspace

    ws = Workspace(tmp_path)
    t0 = time.monotonic()
    cmd = f'"{sys.executable}" -c "import time; time.sleep(30)"'
    res = run_command(ws, cmd, timeout=1)
    elapsed = time.monotonic() - t0
    assert "returncode=124" in res
    assert elapsed < 8.0
