"""Tests for Interactive CDP Browser Actions (click, fill, select, wait, extract)."""
from __future__ import annotations

import json
import time
import pytest

from akatikito.browser_web import MAX_BROWSER_ACTIONS, normalize_browser_actions, run_cdp_actions
from akatikito.network_tools import NETWORK_SPECS, NetworkError


class _FakeCDP:
    def __init__(self, responses: list[dict]) -> None:
        self.calls: list[tuple[str, dict]] = []
        self._responses = list(responses)

    def command(self, method: str, params: dict | None = None, session: bool = True) -> dict:
        self.calls.append((method, dict(params or {})))
        val = self._responses.pop(0) if self._responses else {"ok": True}
        return {"result": {"value": json.dumps(val, ensure_ascii=False)}}


def test_normalize_browser_actions_validates_and_caps():
    steps = normalize_browser_actions([
        {"type": "fill", "selector": "input#q", "value": "akatikito"},
        {"type": "click", "selector": "button[type=submit]"},
        {"type": "select", "selector": "select#lang", "value": "el"},
        {"type": "wait", "ms": 200},
        {"type": "extract", "selector": ".result"},
    ])
    assert [s["type"] for s in steps] == ["fill", "click", "select", "wait", "extract"]
    assert steps[0]["value"] == "akatikito"
    assert steps[3]["ms"] == 200

    # Rejects unknown type or missing selector
    with pytest.raises(NetworkError):
        normalize_browser_actions([{"type": "eval", "selector": "body"}])
    with pytest.raises(NetworkError):
        normalize_browser_actions([{"type": "click"}])

    # Caps at MAX_BROWSER_ACTIONS
    many = normalize_browser_actions([{"type": "click", "selector": f"#b{i}"} for i in range(20)])
    assert len(many) == MAX_BROWSER_ACTIONS


def test_run_cdp_actions_executes_and_reports_results():
    cdp = _FakeCDP([
        {"ok": True},
        {"ok": True},
        {"ok": False, "error": "not_found"},
        {"ok": True, "text": "Score: 100"},
    ])
    steps = normalize_browser_actions([
        {"type": "fill", "selector": "#name", "value": "Nikos"},
        {"type": "click", "selector": "#start"},
        {"type": "click", "selector": "#missing"},
        {"type": "extract", "selector": "#hud"},
    ])
    res = run_cdp_actions(cdp, steps, stopped=lambda: False, deadline=time.monotonic() + 10)
    assert len(res) == 4
    assert res[0]["ok"] is True and res[1]["ok"] is True
    assert res[2]["ok"] is False and res[2]["error"] == "not_found"
    assert res[3]["ok"] is True and res[3]["text"] == "Score: 100"
    assert len(cdp.calls) == 4

    # Tool schema advertises actions array
    bf = next(s for s in NETWORK_SPECS if s["function"]["name"] == "browser_fetch")
    assert "actions" in bf["function"]["parameters"]["properties"]
