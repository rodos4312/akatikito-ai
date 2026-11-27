"""Hardened MCP Resources client helpers (resources/list, resources/read) without binary/injection leaks.

Security invariants:
- Strictly read-only capability; binary blobs and non-textual MIME types are rejected safely.
- Resource URIs must use a safe scheme (never javascript:, data:, vbscript:, blob:, about:) and contain
  no control characters or excessive length.
- All external metadata (names, descriptions, MIME types) is stripped of control/newline chars and bounded.
- Oversized textual payloads (> 16,000 chars) are truncated in-band and archived into agent.context.
"""
from __future__ import annotations

import base64
import contextlib
import json
import re
from typing import Any

RESOURCE_LIST_TOOL = "mcp_list_resources"
RESOURCE_READ_TOOL = "mcp_read_resource"
RESOURCE_TOOL_NAMES = frozenset((RESOURCE_LIST_TOOL, RESOURCE_READ_TOOL))

MAX_RESOURCES_PER_SERVER = 200
MAX_RESOURCE_PAGES = 10
MAX_RESOURCE_URI_LEN = 1024
MAX_RESOURCE_ITEMS = 20
MAX_RESOURCE_TEXT_CHARS = 16000
MAX_BLOB_DECODED_BYTES = 1024 * 1024

_URI_SCHEME_RE = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.-]{0,31}):")
_FORBIDDEN_SCHEMES = frozenset(("javascript", "data", "vbscript", "blob", "about", "filesystem"))
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]+")
_ALLOWED_APP_MIMES = frozenset((
    "application/json",
    "application/ld+json",
    "application/xml",
    "application/xhtml+xml",
    "application/yaml",
    "application/x-yaml",
    "application/javascript",
    "application/typescript",
    "application/sql",
    "application/graphql",
    "application/toml",
    "application/csv",
    "application/x-ndjson",
    "image/svg+xml",
))


def sanitize_meta_text(raw: Any, limit: int = 200) -> str:
    """Strip newlines/control chars from untrusted server metadata to prevent prompt formatting tricks."""
    if not raw:
        return ""
    cleaned = _CONTROL_RE.sub(" ", str(raw)).strip()
    return cleaned[:limit]


def validate_resource_uri(uri: Any) -> str:
    """Validate an MCP resource URI before listing or requesting resources/read."""
    if not isinstance(uri, str) or not uri or len(uri) > MAX_RESOURCE_URI_LEN:
        raise ValueError("Μη έγκυρο μήκος URI για MCP resource.")
    if any(ord(c) <= 32 or ord(c) == 127 for c in uri):
        raise ValueError("Το URI του MCP resource δεν επιτρέπεται να περιέχει κενά ή control χαρακτήρες.")
    match = _URI_SCHEME_RE.match(uri)
    if not match:
        raise ValueError("Το URI του MCP resource πρέπει να έχει έγκυρο scheme (π.χ. file://, https://, resource://).")
    if match.group(1).casefold() in _FORBIDDEN_SCHEMES:
        raise ValueError("Απορρίφθηκε μη ασφαλές URI scheme σε MCP resource.")
    return uri


def is_textual_mime(mime: str) -> bool:
    """Return True if mime type represents safe readable text (or is unspecified)."""
    clean = str(mime or "").split(";", 1)[0].strip().casefold()
    if not clean:
        return True
    if clean.startswith("text/"):
        return True
    if clean in _ALLOWED_APP_MIMES:
        return True
    if "/" in clean:
        subtype = clean.split("/", 1)[1]
        if subtype.endswith(("+json", "+xml", "+yaml")):
            return True
    return False


def _is_unsupported_method(exc: Exception) -> bool:
    err = getattr(exc, "error", None)
    if isinstance(err, dict):
        return err.get("code") in (-32601, -32600)
    return False


def _normalize_resource_entry(row: Any) -> dict[str, str] | None:
    if not isinstance(row, dict):
        return None
    try:
        uri = validate_resource_uri(row.get("uri", ""))
    except ValueError:
        return None
    mime = sanitize_meta_text(row.get("mimeType", ""), 80)
    if mime and not re.fullmatch(r"[A-Za-z0-9.+-]+/[A-Za-z0-9.+-]+(?:\s*;[^;\r\n]{1,40})?", mime):
        mime = ""
    return {
        "uri": uri,
        "name": sanitize_meta_text(row.get("name") or row.get("title") or uri, 120),
        "mimeType": mime,
        "description": sanitize_meta_text(row.get("description", ""), 180),
    }


def list_server_resources(client) -> tuple[list[dict[str, str]], bool]:
    """Fetch bounded, validated resources/list pages from a connected MCP client.

    Returns (normalized_resources, server_supports_resources).
    Servers that do not implement resources/list (-32601) return ([], False).
    """
    from .mcp_client import MCPError, RPCError

    rows: list[dict[str, str]] = []
    cursor = None
    seen_cursors: set[str] = set()
    for _ in range(MAX_RESOURCE_PAGES):
        try:
            result = client.request("resources/list", {"cursor": cursor} if cursor else {})
        except RPCError as exc:
            if _is_unsupported_method(exc):
                return [], False
            raise
        raw_list = result.get("resources")
        if raw_list is None:
            return [], True
        if not isinstance(raw_list, list):
            raise MCPError("Μη έγκυρη λίστα MCP resources.")
        for item in raw_list:
            clean = _normalize_resource_entry(item)
            if clean is not None:
                rows.append(clean)
            if len(rows) > MAX_RESOURCES_PER_SERVER:
                raise MCPError(f"Όριο {MAX_RESOURCES_PER_SERVER} MCP resources ανά server.")
        cursor = result.get("nextCursor")
        if not cursor:
            return rows, True
        if cursor in seen_cursors:
            raise MCPError("Επαναλαμβανόμενος δείκτης σελιδοποίησης MCP resources.")
        seen_cursors.add(cursor)
    raise MCPError("Υπερβολική σελιδοποίηση MCP resources.")


def _extract_item_text(item: dict[str, Any]) -> str:
    mime = sanitize_meta_text(item.get("mimeType", ""), 80)
    if "text" in item and item["text"] is not None:
        if mime and not is_textual_mime(mime):
            return f"[Απορρίφθηκε μη κειμενικό MCP resource ({mime}) για ασφάλεια]"
        raw_text = item["text"]
        if not isinstance(raw_text, str):
            return "[Απορρίφθηκε μη έγκυρο περιεχόμενο κειμένου MCP resource]"
        if "\x00" in raw_text:
            return "[Απορρίφθηκε περιεχόμενο MCP resource με NUL bytes]"
        header = f"[{mime}] " if mime else ""
        return header + raw_text
    if "blob" in item and item["blob"] is not None:
        raw_blob = str(item.get("blob") or "")
        approx_bytes = (len(raw_blob) * 3) // 4
        if len(raw_blob) <= MAX_BLOB_DECODED_BYTES:
            with contextlib.suppress(ValueError, TypeError):
                approx_bytes = len(base64.b64decode(raw_blob, validate=True))
        label = mime or "application/octet-stream"
        return f"[Απορρίφθηκε δυαδικό περιεχόμενο (blob) MCP resource για ασφάλεια: mimeType={label}, {approx_bytes} bytes]"
    return ""


def format_resource_result(result: dict[str, Any], *, context_store=None) -> str:
    """Safely format a resources/read JSON-RPC result with binary/size guards."""
    if not isinstance(result, dict):
        raise ValueError("Μη έγκυρο αποτέλεσμα MCP resources/read.")
    contents = result.get("contents")
    if not isinstance(contents, list):
        raise ValueError("Λείπει η λίστα contents από το MCP resources/read.")
    parts: list[str] = []
    truncated_items = len(contents) > MAX_RESOURCE_ITEMS
    for item in contents[:MAX_RESOURCE_ITEMS]:
        if not isinstance(item, dict):
            continue
        piece = _extract_item_text(item)
        if piece:
            parts.append(piece)
    if truncated_items:
        parts.append(f"[Εμφανίζονται τα πρώτα {MAX_RESOURCE_ITEMS} στοιχεία του resource]")
    combined = "\n\n".join(parts) if parts else "[Κενό MCP resource]"
    if len(combined) > MAX_RESOURCE_TEXT_CHARS:
        key = context_store(combined) if context_store else "archived"
        combined = combined[:MAX_RESOURCE_TEXT_CHARS] + f"\n[πλήρες archive={key}]"
    return "[MCP εξωτερικό δεδομένο]\n" + combined


def resource_tool_specs(connected_servers: list[str]) -> list[dict[str, Any]]:
    """Build read-only tool specs for listing and reading resources on capable MCP servers."""
    srv_desc = "Όνομα συνδεδεμένου MCP server" + (f" ({', '.join(connected_servers[:10])})" if connected_servers else "")
    server_prop: dict[str, Any] = {"type": "string", "description": srv_desc}
    if connected_servers:
        server_prop["enum"] = list(connected_servers[:20])
    return [
        {
            "type": "function",
            "function": {
                "name": RESOURCE_LIST_TOOL,
                "description": "[MCP εξωτερικό δεδομένο] Εμφανίζει τα διαθέσιμα read-only resources (έγγραφα, schemas, δεδομένα) των συνδεδεμένων MCP servers.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "server": {"type": "string", "description": "Προαιρετικό όνομα MCP server για φιλτράρισμα/ανανέωση."},
                        "refresh": {"type": "boolean", "description": "Αν true, ζητά φρέσκια λίστα resources/list από τον server."},
                    },
                    "additionalProperties": False,
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": RESOURCE_READ_TOOL,
                "description": "[MCP εξωτερικό δεδομένο] Διαβάζει read-only κειμενικό περιεχόμενο ενός MCP resource (resources/read).",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "server": server_prop,
                        "uri": {"type": "string", "description": "Το ακριβές URI του resource προς ανάγνωση."},
                    },
                    "required": ["server", "uri"],
                    "additionalProperties": False,
                },
            },
        },
    ]


def format_resources_listing(grouped: dict[str, list[dict[str, str]]], filter_server: str = "") -> str:
    """Format cached resource entries as compact read-only JSON/text for the model."""
    rows = []
    for srv, items in sorted(grouped.items()):
        if filter_server and srv != filter_server:
            continue
        for row in items[:100]:
            rows.append({"server": srv, **row})
    return "[MCP εξωτερικό δεδομένο]\n" + json.dumps({"resources": rows, "count": len(rows)}, ensure_ascii=False)
