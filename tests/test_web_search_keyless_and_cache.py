"""Unit tests for keyless web search fallback (Parallel/Exa/Keenable + Tavily) and disk cache."""
from __future__ import annotations

import json
import time

import pytest

from akatikito import network_tools as net
from akatikito import web_search_keyless as keyless
from akatikito.web_cache import SingleFlightTTLCache, clear_web_cache
from akatikito.workspace import Workspace


def test_disk_backed_ttl_cache_persists_across_instances_and_prunes(tmp_path):
    disk_dir = tmp_path / "webcache"
    cache1 = SingleFlightTTLCache(ttl_seconds=60.0, max_entries=8, max_disk_entries=8, disk_dir=disk_dir)
    calls = [0]

    def fetch_once():
        calls[0] += 1
        return [{"title": "Doc", "url": "https://example.org", "snippet": "cached"}]

    val1, hit1 = cache1.get_or_fetch(("k1",), fetch_once, should_cache=bool, disk_key="search:doc:3")
    assert not hit1 and calls[0] == 1 and val1[0]["title"] == "Doc"

    # Fresh cache instance simulating restart reads from disk without calling fetcher.
    cache2 = SingleFlightTTLCache(ttl_seconds=60.0, max_entries=8, max_disk_entries=8, disk_dir=disk_dir)
    val2, hit2 = cache2.get_or_fetch(("k1",), fetch_once, should_cache=bool, disk_key="search:doc:3")
    assert hit2 and calls[0] == 1 and val2 == val1

    # Pruning bounds disk file count cleanly.
    for idx in range(12):
        cache2._write_disk(f"search:item:{idx}", [{"idx": idx}])
    assert len(list(disk_dir.glob("*.json"))) <= 8

    # Clearing removes both memory and disk entries.
    cache2.clear()
    assert list(disk_dir.glob("*.json")) == []


def test_disk_backed_cache_ignores_expired_entries(tmp_path):
    disk_dir = tmp_path / "expired"
    cache = SingleFlightTTLCache(ttl_seconds=60.0, max_entries=8, disk_dir=disk_dir)
    target = cache._disk_path(disk_dir, "search:old:1")
    disk_dir.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps({"key": "search:old:1", "expires_at": time.time() - 5.0, "value": [{"stale": True}]}),
        encoding="utf-8",
    )
    calls = [0]
    val, hit = cache.get_or_fetch(
        ("old",),
        lambda: (calls.__setitem__(0, calls[0] + 1) or [{"fresh": True}]),
        disk_key="search:old:1",
    )
    assert not hit and calls[0] == 1 and val == [{"fresh": True}]


def test_keyless_ring_failover_across_parallel_exa_keenable(tmp_path, monkeypatch):
    clear_web_cache()
    calls: list[str] = []

    def fake_get(url, accept="text/html", api_only=False):
        if "duckduckgo.com" in url:
            return net.Response(url, b"<html><body>anomaly challenge</body></html>", {"content-type": "text/html"})
        return net.Response(url, json.dumps({"query": {"search": []}}).encode("utf-8"), {"content-type": "application/json"})

    def fake_post(url, payload, *, headers=None, timeout=15):
        calls.append(url)
        if "parallel.ai" in url:
            raise net.NetworkError("HTTP 429 rate limit")
        if "mcp.exa.ai" in url:
            sse = (
                "event: message\n"
                + "data: "
                + json.dumps({
                    "result": {
                        "content": [{
                            "type": "text",
                            "text": (
                                "Title: Exa Live Result\n"
                                "URL: https://docs.python.org/3/\n"
                                "Highlights:\n"
                                "Official Python 3 documentation.\n"
                            ),
                        }]
                    }
                })
            )
            return sse.encode("utf-8")
        return json.dumps({
            "results": [{"title": "Keenable Backup", "url": "https://pypi.org/", "snippet": "PyPI index"}]
        }).encode("utf-8")

    monkeypatch.setattr(net, "_get", fake_get)
    monkeypatch.setattr(net, "_public_url", lambda u: ("https", "example.org", 443, "/", ["93.184.216.34"]))
    monkeypatch.setattr(keyless, "_post_json", fake_post)

    out = net.web_search(Workspace(tmp_path), "python documentation", max_results=2)
    assert "Exa Live Result" in out
    assert "https://docs.python.org/3/" in out
    assert "Keenable Backup" in out
    assert len(calls) >= 2


def test_tavily_used_only_when_api_key_configured(tmp_path, monkeypatch):
    clear_web_cache()
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test-key")
    seen_headers: list[dict] = []

    def fake_post(url, payload, *, headers=None, timeout=15):
        seen_headers.append(dict(headers or {}))
        return json.dumps({
            "results": [{"title": "Tavily Hit", "url": "https://tavily.com/docs", "content": "Fast AI search"}]
        }).encode("utf-8")

    monkeypatch.setattr(keyless, "_post_json", fake_post)
    out = net.web_search(Workspace(tmp_path), "tavily search", max_results=1)
    assert "Tavily Hit" in out
    assert seen_headers[0].get("Authorization") == "Bearer tvly-test-key"


def test_keyless_post_json_enforces_ssrf_guard():
    with pytest.raises(PermissionError):
        keyless._post_json("http://127.0.0.1:8080/mcp", {"ping": 1})
    with pytest.raises(PermissionError):
        keyless._post_json("http://192.168.1.10/mcp", {"ping": 1})


def test_web_fetch_falls_back_to_markdown_extractor_on_403_and_js_shell(tmp_path, monkeypatch):
    clear_web_cache()
    ws = Workspace(tmp_path)

    def fake_get(url, accept="text/html", api_only=False):
        if "spa.example.org" in url:
            return net.Response(url, b'<html><body><div id="root"></div><script src="app.js"></script></body></html>', {"content-type": "text/html"})
        raise net.NetworkError("HTTP 403: forbidden bot challenge")

    def fake_post(url, payload, *, headers=None, timeout=15):
        if "parallel.ai" in url:
            return json.dumps({
                "result": {
                    "content": [{
                        "text": json.dumps({
                            "results": [{
                                "title": "Clean Extracted Page",
                                "content": "Detailed extracted Markdown content. " * 4,
                            }]
                        })
                    }]
                }
            }).encode("utf-8")
        raise net.NetworkError("unavailable")

    monkeypatch.setattr(net, "_get", fake_get)
    monkeypatch.setattr(net, "_public_url", lambda u: ("https", "example.org", 443, "/", ["93.184.216.34"]))
    monkeypatch.setattr(keyless, "_post_json", fake_post)

    r1 = net.web_fetch(ws, "https://blocked.example.org/post")
    assert "Clean Extracted Page" in r1 and "Detailed extracted Markdown content." in r1

    r2 = net.web_fetch(ws, "https://spa.example.org/app")
    assert "Detailed extracted Markdown content." in r2


def test_vision_analyze_uses_auxiliary_vision_model_when_primary_is_text_only(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from akatikito import vision_tools as vt
    from akatikito.api_security import endpoint_identity
    from akatikito.config import Config
    from akatikito.settings import Settings
    from akatikito.tool_registry import build

    assert not build().gaps()

    img = tmp_path / "shot.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)

    settings = Settings()
    settings.vision_models = [endpoint_identity("https://openrouter.ai/api/v1") + "|openai/gpt-4o-mini"]
    settings.set_key("OpenRouter", "sk-or-test-1234")

    ws = Workspace(tmp_path)
    ws.advanced_settings = settings
    cfg = Config(model="deepseek-chat", base_url="https://api.deepseek.com/v1", api_key="sk-ds-test")
    cfg.supports_vision = False
    agent = SimpleNamespace(ws=ws, config=cfg)

    seen_calls: list[tuple[str, str, str]] = []

    def fake_vision_call(base_url, model, api_key, mime, b64, question):
        seen_calls.append((base_url, model, api_key))
        return "Login button is visible at top right."

    monkeypatch.setattr(vt, "_call_vision_model", fake_vision_call)
    out = vt.vision_analyze_tool(agent, "shot.png", "What button is shown?")
    assert "openai/gpt-4o-mini" in out
    assert "Login button is visible" in out
    assert seen_calls == [("https://openrouter.ai/api/v1", "openai/gpt-4o-mini", "sk-or-test-1234")]

    bad_ext = tmp_path / "note.txt"
    bad_ext.write_text("hi", encoding="utf-8")
    assert "Μη υποστηριζόμενη μορφή εικόνας" in vt.vision_analyze_tool(agent, "note.txt")


def test_open_session_rejected_target_does_not_corrupt_busy_foreground(tmp_path):
    from akatikito.app_api import AppState

    state = AppState()
    state.connect(
        provider="DeepSeek", base_url="", model="deepseek-chat", api_key="sk-test-1234",
        project=str(tmp_path), max_steps=10, verify="",
    )
    orig_agent = state.agent
    state.busy = True
    res = state.open_session("nonexistent123", project=str(tmp_path))
    assert "error" in res
    assert state.busy is True
    assert state.agent is orig_agent


def test_check_feedback_emits_verify_once_on_inconclusive_output(tmp_path):
    from akatikito.agent import Akatikito
    from akatikito.config import Config

    agent = Akatikito(root=str(tmp_path), config=Config(api_key="sk-test-1234"))
    events = []
    agent.events.subscribe(events.append)
    msg = agent._check_feedback(False, "returncode=1", step=1)
    assert "ΕΛΕΓΧΟΣ ΧΩΡΙΣ ΣΥΜΠΕΡΑΣΜΑ" in msg
    verify_events = [e for e in events if e.kind == "verify"]
    assert len(verify_events) == 1 and verify_events[0].data["ok"] is False
