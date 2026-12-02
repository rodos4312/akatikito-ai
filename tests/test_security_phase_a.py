"""Red-Green security tests for Phase A (BRIEF-BUGFIX-2026-11-30 / BRIEF-NEXT-2026-12-02)."""
from __future__ import annotations

import pytest

from akatikito.command_policy import command_risk


@pytest.mark.parametrize(
    "cmd",
    [
        'taskkill /F /IM notepad.exe "',
        'netsh advfirewall set allprofiles state off "',
        'schtasks /create /tn x /tr calc "',
        'powershell -c x "',
    ],
)
def test_a1_unparsable_commands_are_dangerous(cmd):
    assert command_risk(cmd) == "dangerous"


def test_a1_valid_commands_keep_expected_risk():
    assert command_risk('echo "hello"') == "normal"
    assert command_risk("git status") == "safe"
