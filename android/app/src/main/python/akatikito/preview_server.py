"""Jailed local static file resolver for Akatikito Live Game/App Preview & Inline Screenshots.

Strictly confines reads inside the active workspace root, blocks path traversal ('..'),
symlinks escaping root, hidden/secret paths (.git, .akatikito, .env, *.key), and oversized files.
"""
from __future__ import annotations

import mimetypes
from pathlib import Path
from urllib.parse import unquote

MAX_PREVIEW_BYTES = 20 * 1024 * 1024
_BLOCKED_PARTS = frozenset({".git", ".akatikito", ".agent", ".agent_backups", ".env", "node_modules", "__pycache__"})
_BLOCKED_EXTS = frozenset({".key", ".pem", ".p12", ".jks", ".keystore", ".env", ".db", ".sqlite"})
_EXTRA_MIME = {
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".ico": "image/x-icon",
    ".mp3": "audio/mpeg",
    ".ogg": "audio/ogg",
    ".wav": "audio/wav",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
    ".ttf": "font/ttf",
    ".wasm": "application/wasm",
}


def resolve_preview_file(root: Path | None, raw_rel: str) -> tuple[bytes | None, str, int]:
    """Resolve a workspace-relative path safely -> (body_bytes | None, content_type, http_status)."""
    if root is None:
        return None, "text/plain; charset=utf-8", 404
    cleaned = unquote(str(raw_rel or "")).lstrip("/").replace("\\", "/")
    if not cleaned or "\0" in cleaned:
        return None, "text/plain; charset=utf-8", 400
    parts = [p for p in cleaned.split("/") if p]
    if not parts or any(p in (".", "..") or p.casefold() in _BLOCKED_PARTS or p.casefold().startswith(".env") for p in parts):
        return None, "text/plain; charset=utf-8", 403

    try:
        base = Path(root).resolve()
        target = (base / Path(*parts)).resolve()
        target.relative_to(base)
    except (OSError, ValueError):
        return None, "text/plain; charset=utf-8", 403

    if target.suffix.lower() in _BLOCKED_EXTS:
        return None, "text/plain; charset=utf-8", 403
    if not target.is_file():
        return None, "text/plain; charset=utf-8", 404
    try:
        if target.stat().st_size > MAX_PREVIEW_BYTES:
            return None, "text/plain; charset=utf-8", 413
        body = target.read_bytes()
    except OSError:
        return None, "text/plain; charset=utf-8", 500

    ext = target.suffix.lower()
    ctype = _EXTRA_MIME.get(ext) or mimetypes.guess_type(target.name)[0] or "application/octet-stream"
    return body, ctype, 200
