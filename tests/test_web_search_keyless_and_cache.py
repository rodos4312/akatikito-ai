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
