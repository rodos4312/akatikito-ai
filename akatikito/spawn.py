"""Windows: every child process starts without a console window.

Call sites that pass ``creationflags=CREATE_NO_WINDOW`` by hand already behaved; the rest
used to flash a cmd window for a fraction of a second on every git / node / pytest call,
which steals focus from whatever the user is typing. Patching ``Popen`` covers
``subprocess.run`` and ``check_output`` too, because they all go through it.

A caller that really wants a visible console passes its own ``creationflags`` or
``startupinfo`` and is left alone.
"""

from __future__ import annotations

import os
import subprocess

_HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_installed = False


def hidden_kwargs(kwargs: dict | None = None) -> dict:
    """Return *kwargs* with a windowless ``creationflags`` added when the caller set none."""
    out = dict(kwargs or {})
    if not out.get("creationflags") and not out.get("startupinfo"):
        out["creationflags"] = _HIDDEN
    return out


def install() -> bool:
    """Route every child process through a windowless Popen. Idempotent; no-op off Windows."""
    global _installed
    if _installed or os.name != "nt" or not _HIDDEN:
        return _installed
    original = subprocess.Popen

    class _HiddenPopen(original):  # type: ignore[misc, valid-type]
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **hidden_kwargs(kwargs))

    subprocess.Popen = _HiddenPopen  # type: ignore[assignment]
    _installed = True
    return True


def installed() -> bool:
    return _installed
