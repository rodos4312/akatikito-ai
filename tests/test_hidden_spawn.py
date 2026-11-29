"""No child process may flash a console window on Windows.

Every git / node / pytest call used to open a cmd window for a fraction of a second and steal
focus. ``akatikito.spawn`` patches ``Popen`` once, so ``run``/``check_output``/``call`` are
covered without touching 20+ call sites.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

from akatikito import spawn

windows_only = pytest.mark.skipif(os.name != "nt", reason="Windows only")


def test_install_is_idempotent_and_platform_aware():
    first = spawn.install()
    second = spawn.install()
    if os.name == "nt":
        assert first is True
        assert second is True
        assert spawn.installed() is True
    else:
        assert first is False
        assert second is False


@windows_only
def test_hidden_kwargs_add_the_windowless_flag():
    kwargs = spawn.hidden_kwargs({})
    assert kwargs["creationflags"] & subprocess.CREATE_NO_WINDOW


@windows_only
def test_run_and_check_output_are_covered():
    out = subprocess.run([sys.executable, "-c", "print('ok')"], capture_output=True, text=True, timeout=120)
    assert out.stdout.strip() == "ok"
    assert subprocess.Popen.__name__ == "_HiddenPopen"
    assert subprocess.check_output([sys.executable, "-c", "print('2')"], timeout=120).strip() == b"2"


@windows_only
def test_a_caller_that_passes_its_own_flags_is_left_alone():
    own = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
    kwargs = spawn.hidden_kwargs({"creationflags": own})
    assert kwargs["creationflags"] == own
    assert not kwargs["creationflags"] & subprocess.CREATE_NO_WINDOW


@windows_only
def test_an_explicit_startupinfo_is_respected():
    info = subprocess.STARTUPINFO()
    kwargs = spawn.hidden_kwargs({"startupinfo": info})
    assert kwargs["startupinfo"] is info
    assert "creationflags" not in kwargs
