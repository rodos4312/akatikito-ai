"""Keyless multi-provider web search fallback (Parallel MCP, Exa MCP, Keenable) + optional Tavily.

Every outbound request validates destinations via `network_tools._public_url` and connects through
`network_tools.PinnedConnection` (strict SSRF protection + DNS pinning). No user identifiers or
workspace details are ever transmitted.
"""
from __future__ import annotations

import gzip
import http.client
import io
import json
import os
import re
import threading
import time
import uuid
from typing import Any

PARALLEL_MCP_URL = "https://search.parallel.ai/mcp"
EXA_MCP_URL = "https://mcp.exa.ai/mcp"
KEENABLE_SEARCH_URL = "https://api.keenable.ai/v1/search/public"
TAVILY_SEARCH_URL = "https://api.tavily.com/search"
JINA_READER_PREFIX = "https://r.jina.ai/"

_SESSION_ID = uuid.uuid4().hex
_RING_PROVIDERS = ("parallel", "exa", "keenable")
_ring_lock = threading.Lock()
_ring_cursor = int(_SESSION_ID, 16) % len(_RING_PROVIDERS)

_DDG_COOLDOWN_SECONDS = 600.0
_ddg_cooldown_until = 0.0
_EXA_LABELS = ("Title:", "URL:", "Highlights:", "Published:", "Author:")


def reset_provider_state() -> None:
    """Reset runtime cooldown/cursor state (primarily for tests)."""
    global _ddg_cooldown_until
    _ddg_cooldown_until = 0.0


def ddg_in_cooldown(*, is_live: bool) -> bool:
    return is_live and time.monotonic() < _ddg_cooldown_until


def note_ddg_outcome(*, found: bool, is_live: bool) -> None:
    global _ddg_cooldown_until
    if not is_live:
        return
    _ddg_cooldown_until = 0.0 if found else (time.monotonic() + _DDG_COOLDOWN_SECONDS)


def _decode_payload(data: bytes, content_encoding: str, max_bytes: int) -> bytes:
    enc = (content_encoding or "identity").lower()
    if enc == "gzip":
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as archive:
            out = archive.read(max_bytes + 1)
        if len(out) > max_bytes:
            raise ValueError("Η απάντηση υπερβαίνει το όριο μεγέθους.")
        return out
    return data


def _read_bounded_body(response: http.client.HTTPResponse, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    size = 0
    while True:
        chunk = response.read1(min(65536, max_bytes + 1 - size))
        if not chunk:
            break
        chunks.append(chunk)
        size += len(chunk)
        if size > max_bytes:
            raise ValueError("Η απάντηση υπερβαίνει το όριο μεγέθους.")
    return b"".join(chunks)


def _post_json(
    url: str,
    payload: dict[str, Any],
    *,
    headers: dict[str, str] | None = None,
    timeout: int = 15,
) -> bytes:
    from . import network_tools as net

    scheme, host, port, path, addresses = net._public_url(url)
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req_headers = {
        "User-Agent": "Akatikito/0.1 (public read-only)",
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "Accept-Encoding": "gzip, identity",
        "Content-Length": str(len(body)),
        "Connection": "close",
    }
    if headers:
        req_headers.update(headers)
    last_error: Exception | None = None
    for address in addresses[:4]:
        conn = net.PinnedConnection(host, port, address, scheme == "https", timeout)
        try:
            conn.request("POST", path, body=body, headers=req_headers)
            resp = conn.getresponse()
            resp_headers = {k.lower(): v for k, v in resp.getheaders()}
            raw = _read_bounded_body(resp, net.MAX_BYTES)
            raw = _decode_payload(raw, resp_headers.get("content-encoding", "identity"), net.MAX_BYTES)
            if not 200 <= resp.status < 300:
                raise net.NetworkError(f"HTTP {resp.status} από {host}")
            return raw
        except PermissionError:
            raise
        except (OSError, http.client.HTTPException, ValueError) as exc:
            last_error = exc
        finally:
            conn.close()
    raise net.NetworkError(f"Αποτυχία σύνδεσης με {host}.") from last_error


_ORIG_POST_JSON = _post_json


def _post_is_patched() -> bool:
    return _post_json is not _ORIG_POST_JSON


def _extract_mcp_text(raw: bytes) -> str:
    text = raw.decode("utf-8", errors="replace").strip()
    candidates = [text] if text.startswith("{") else []
    candidates.extend(
        line[len("data: "):].strip()
        for line in re.split(r"\r\n|\r|\n", text)
        if line.startswith("data: ")
    )
    for item in candidates:
        if not item.startswith("{"):
            continue
        try:
            data = json.loads(item)
        except json.JSONDecodeError:
            continue
        if data.get("error"):
            raise ValueError(str(data["error"]))
        result = data.get("result") or {}
        parts = [c.get("text", "") for c in (result.get("content") or []) if isinstance(c, dict)]
        joined = next((str(p) for p in parts if p), "")
        if result.get("isError"):
            raise ValueError(joined or "MCP search error")
        if joined:
            return joined
    raise ValueError("Empty or invalid MCP response")


def _append_hit(results: list[dict], seen: set[str], limit: int, title: str, url: str, snippet: str) -> None:
    clean_url = str(url or "").strip()
    clean_title = " ".join(str(title or "").split())[:200]
    clean_snip = " ".join(str(snippet or "").split())[:400]
    if not clean_url.startswith(("http://", "https://")) or clean_url in seen or not clean_title:
        return
    if len(results) >= limit:
        return
    seen.add(clean_url)
    results.append({"title": clean_title, "url": clean_url, "snippet": clean_snip})


def _search_parallel(query: str, count: int, results: list[dict], seen: set[str]) -> None:
    raw = _post_json(
        PARALLEL_MCP_URL,
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "web_search",
                "arguments": {"objective": query, "search_queries": [query], "session_id": _SESSION_ID},
            },
        },
    )
    payload = json.loads(_extract_mcp_text(raw))
    for item in payload.get("results") or []:
        if not isinstance(item, dict):
            continue
        excerpts = item.get("excerpts") or []
        snippet = " ".join(str(e) for e in excerpts if e) if isinstance(excerpts, list) else str(excerpts)
        _append_hit(results, seen, count, item.get("title", ""), item.get("url", ""), snippet)


def _search_exa(query: str, count: int, results: list[dict], seen: set[str]) -> None:
    raw = _post_json(
        EXA_MCP_URL,
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "web_search_exa", "arguments": {"query": query, "numResults": count}},
        },
    )
    text = _extract_mcp_text(raw)
    for block in re.split(r"\n---\n|\n\n(?=Title:)", text):
        title = url = ""
        highlights: list[str] = []
        in_highlights = False
        for line in (ln.strip() for ln in block.splitlines()):
            if line.startswith("Title:"):
                title = line[6:].strip()
            elif line.startswith("URL:"):
                url = line[4:].strip()
            elif in_highlights and line and not line.startswith(_EXA_LABELS):
                highlights.append(line)
            if line.startswith(_EXA_LABELS):
                in_highlights = line.startswith("Highlights:")
        _append_hit(results, seen, count, title, url, " ".join(highlights))


def _search_keenable(query: str, count: int, results: list[dict], seen: set[str]) -> None:
    raw = _post_json(
        KEENABLE_SEARCH_URL,
        {"query": query, "max_results": count},
        headers={"X-Keenable-Title": "akatikito"},
    )
    data = json.loads(raw.decode("utf-8", errors="replace"))
    for item in data.get("results") or []:
        if not isinstance(item, dict):
            continue
        snip = item.get("snippet") or item.get("description") or ""
        _append_hit(results, seen, count, item.get("title", ""), item.get("url", ""), snip)


def search_tavily_if_configured(
    query: str,
    count: int,
    results: list[dict],
    seen: set[str],
    *,
    allow_live: bool = True,
) -> None:
    """Use Tavily Search API when `TAVILY_API_KEY` is explicitly configured by the user."""
    if len(results) >= count or not (allow_live or _post_is_patched()):
        return
    api_key = os.environ.get("TAVILY_API_KEY", "").strip()
    if not api_key:
        return
    try:
        raw = _post_json(
            TAVILY_SEARCH_URL,
            {"query": query, "max_results": count, "include_raw_content": False, "include_images": False},
            headers={"Authorization": f"Bearer {api_key}"},
        )
        data = json.loads(raw.decode("utf-8", errors="replace"))
        for item in data.get("results") or []:
            if isinstance(item, dict):
                _append_hit(results, seen, count, item.get("title", ""), item.get("url", ""), item.get("content", ""))
    except (OSError, PermissionError, RuntimeError, TypeError, ValueError):
        return


_PROVIDER_FNS = {
    "parallel": _search_parallel,
    "exa": _search_exa,
    "keenable": _search_keenable,
}


def search_keyless_providers(
    query: str,
    count: int,
    results: list[dict],
    seen: set[str],
    *,
    allow_live: bool = True,
) -> None:
    """Walk rotating keyless providers (Parallel, Exa, Keenable) with automatic failover."""
    global _ring_cursor
    if len(results) >= count or not (allow_live or _post_is_patched()):
        return
    with _ring_lock:
        start = _ring_cursor
        _ring_cursor = (_ring_cursor + 1) % len(_RING_PROVIDERS)
    order = _RING_PROVIDERS[start:] + _RING_PROVIDERS[:start]
    for name in order:
        if len(results) >= count:
            break
        try:
            _PROVIDER_FNS[name](query, count, results, seen)
        except (OSError, PermissionError, RuntimeError, TypeError, ValueError):
            continue


def run_search_pipeline(query: str, count: int, *, ddg_fn, wiki_fn, is_live: bool) -> list[dict]:
    """Run Tavily (if keyed) -> DDG HTML -> keyless ring (Parallel/Exa/Keenable) -> Wikipedia."""
    results: list[dict] = []
    seen: set[str] = set()
    search_tavily_if_configured(query, count, results, seen, allow_live=is_live)
    if len(results) < count and not ddg_in_cooldown(is_live=is_live):
        ddg_results, _ = ddg_fn(query, count - len(results))
        note_ddg_outcome(found=bool(ddg_results), is_live=is_live)
        for item in ddg_results:
            if item["url"] not in seen and len(results) < count:
                seen.add(item["url"])
                results.append(item)
    if len(results) < count:
        search_keyless_providers(query, count, results, seen, allow_live=is_live)
    if len(results) < count:
        wiki_fn(query, count, results, seen)
    return results


def cached_web_search(
    q: str,
    count: int,
    *,
    ddg_fn,
    wiki_fn,
    get_fn,
    orig_get,
    pinned_cls,
    orig_pinned,
) -> list[dict]:
    """Execute web search through single-flight TTL memory + disk cache."""
    from .web_cache import WEB_SEARCH_CACHE, normalize_cache_text

    norm_q = normalize_cache_text(q)
    is_live = get_fn is orig_get and pinned_cls is orig_pinned and not _post_is_patched()
    cache_key = (norm_q, count, get_fn, pinned_cls, _post_json)
    disk_key = f"search:{norm_q}:{count}" if is_live else None
    results, _ = WEB_SEARCH_CACHE.get_or_fetch(
        cache_key,
        lambda: run_search_pipeline(q, count, ddg_fn=ddg_fn, wiki_fn=wiki_fn, is_live=is_live),
        should_cache=bool,
        disk_key=disk_key,
    )
    return results


def _extract_parallel(url: str) -> str:
    raw = _post_json(
        PARALLEL_MCP_URL,
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "web_fetch",
                "arguments": {"urls": [url], "objective": "Full page content", "session_id": _SESSION_ID},
            },
        },
    )
    data = json.loads(_extract_mcp_text(raw))
    rows = data.get("results") or []
    if not rows or not isinstance(rows[0], dict):
        return ""
    item = rows[0]
    excerpts = item.get("excerpts") or []
    text = item.get("full_content") or item.get("content") or ("\n\n".join(str(x) for x in excerpts) if excerpts else "")
    title = str(item.get("title") or "").strip()
    body = str(text or "").strip()
    return f"# {title}\n\n{body}" if title and body and not body.startswith("# ") else body


def _extract_exa(url: str) -> str:
    raw = _post_json(
        EXA_MCP_URL,
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "web_fetch_exa", "arguments": {"urls": [url]}},
        },
    )
    return _extract_mcp_text(raw).strip()


def _extract_jina(url: str) -> str:
    from . import network_tools as net

    if url.startswith(JINA_READER_PREFIX):
        return ""
    resp = net._get(JINA_READER_PREFIX + url, accept="text/markdown, text/plain, */*;q=0.1")
    return net._decode(resp.data, resp.headers.get("content-type", "text/plain")).strip()


_EXTRACTORS = (_extract_parallel, _extract_exa, _extract_jina)


def extract_fallback_text(url: str, *, allow_live: bool = True) -> str | None:
    """Fallback public-URL Markdown extractor (Parallel MCP -> Exa MCP -> Jina Reader)."""
    from . import network_tools as net

    if not (allow_live or _post_is_patched()):
        return None
    net._public_url(url)
    for fn in _EXTRACTORS:
        try:
            text = fn(url)
            if text and len(text.strip()) >= 60:
                return text.strip()
        except (OSError, PermissionError, RuntimeError, TypeError, ValueError):
            continue
    return None


def fetch_page_with_fallback(
    url: str,
    *,
    get_fn,
    orig_get,
    pinned_cls,
    orig_pinned,
    decode_fn,
    parser_cls,
) -> tuple[str, str]:
    """Direct SSRF-pinned fetch with keyless Markdown fallback on HTTP blocks or JS-empty SPAs."""
    from . import network_tools as net

    is_live = get_fn is orig_get and pinned_cls is orig_pinned
    clean_url = str(url or "").strip()
    try:
        response = get_fn(url)
    except net.NetworkError as exc:
        msg = str(exc)
        if "HTTP 404" in msg or "2 MiB" in msg:
            raise
        fb = extract_fallback_text(clean_url, allow_live=is_live)
        if fb:
            return clean_url, fb
        raise
    kind = response.headers.get("content-type", "").lower()
    if kind.startswith(("image/", "audio/", "video/")) or "application/pdf" in kind:
        raise net.NetworkError("Ο πόρος δεν είναι σελίδα κειμένου ή πηγαίος κώδικας.")
    raw_html = decode_fn(response.data, kind)
    body = raw_html
    if "html" in kind:
        parser = parser_cls()
        parser.feed(raw_html)
        body = "".join(parser.parts)
        body = re.sub(r"[ \t]+", " ", body)
        body = re.sub(r"\n\s*\n+", "\n\n", body).strip()
        low = raw_html.lower()
        looks_js = len(body) < 120 and ("<script" in low or 'id="root"' in low or 'id="app"' in low)
        if looks_js:
            fb = extract_fallback_text(response.url, allow_live=is_live)
            if fb and len(fb) > len(body):
                return response.url, fb
            body += (
                "\n[💡 Η σελίδα φαίνεται να απαιτεί εκτέλεση JavaScript. "
                "Κάλεσε browser_fetch(url=...) για ανάγνωση μέσω του ενσωματωμένου Chromium.]"
            )
    return response.url, body
