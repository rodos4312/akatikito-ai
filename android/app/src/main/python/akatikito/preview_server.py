"""Jailed local static file resolver for Akatikito Live Game/App Preview & Inline Screenshots.

Strictly confines reads inside the active workspace root, blocks path traversal ('..'),
symlinks escaping root, hidden/secret paths (.git, .akatikito, .env, *.key), and oversized files.
"""
from __future__ import annotations

import html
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


def _candidate_preview_roots(state) -> list[Path]:
    roots: list[Path] = []
    if getattr(state, "agent", None) is not None:
        roots.append(Path(state.agent.ws.root))
    settings = getattr(state, "settings", None)
    for attr in ("project", "projects_root"):
        raw = str(getattr(settings, attr, "") or "").strip()
        if raw:
            p = Path(raw).expanduser()
            if p.is_dir() and p not in roots:
                roots.append(p)
    return roots


def resolve_state_preview(state, raw_rel: str) -> tuple[bytes | None, str, int]:
    """Resolve `/preview/<rel>` across active workspace, duplicate-subfolder prefix, and Projects Hub."""
    cleaned = unquote(str(raw_rel or "")).lstrip("/").replace("\\", "/")
    parts = [p for p in cleaned.split("/") if p]
    last_code = 404
    for root in _candidate_preview_roots(state):
        body, ctype, code = resolve_preview_file(root, cleaned)
        if body is not None:
            return body, ctype, 200
        if code == 403:
            return None, ctype, 403
        last_code = code
        if len(parts) >= 2 and root.name.casefold() == parts[0].casefold():
            stripped = "/".join(parts[1:])
            body2, ctype2, code2 = resolve_preview_file(root, stripped)
            if body2 is not None:
                return body2, ctype2, 200
    return None, "text/plain; charset=utf-8", last_code


def preview_request_allowed(headers, port: int) -> bool:
    """Allow loopback GET `/preview/*` including `Origin: null` from sandboxed preview sub-requests."""
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    host = str(headers.get("Host") or "").casefold()
    origin = headers.get("Origin")
    allowed_origins = {None, "null", *(f"http://{h}" for h in hosts)}
    return host in hosts and origin in allowed_origins


def build_preview_error_html(rel_path: str, code: int) -> bytes:
    safe_path = html.escape(unquote(str(rel_path or "")))
    msg = "Δεν επιτρέπεται η προεπισκόπηση αυτού του αρχείου." if code == 403 else "Δεν βρέθηκε το αρχείο προεπισκόπησης στον ενεργό φάκελο έργου."
    doc = (
        "<!DOCTYPE html><html lang='el'><head><meta charset='utf-8'>"
        "<style>body{margin:0;height:100vh;display:flex;align-items:center;justify-content:center;"
        "background:#0f1117;color:#e6e9f0;font-family:system-ui,Segoe UI,sans-serif;padding:24px;text-align:center}"
        ".card{max-width:460px;background:#161b26;border:1px solid rgba(148,163,184,.2);border-radius:12px;padding:20px}"
        "code{display:block;margin-top:8px;color:#8b95ab;font-size:12px;word-break:break-all}</style></head>"
        f"<body><div class='card'><strong>HTTP {code}</strong><p>{msg}</p><code>{safe_path}</code></div></body></html>"
    )
    return doc.encode("utf-8")


_INSPECTOR_SNIPPET = """<script data-ag-inspector="1">
(function(){
  var box=document.createElement('div');
  box.style.cssText=[
    'position:fixed','pointer-events:none','z-index:2147483646',
    'border:2px solid #4f8cff','background:rgba(79,140,255,0.12)',
    'border-radius:4px','display:none','transition:all .05s ease'
  ].join(';');
  var tip=document.createElement('div');
  tip.style.cssText=[
    'position:fixed','pointer-events:none','z-index:2147483647',
    'background:#0f172a','color:#f8fafc','font:600 11px Consolas,monospace',
    'padding:2px 6px','border-radius:4px','border:1px solid #4f8cff','display:none'
  ].join(';');
  document.documentElement.appendChild(box);
  document.documentElement.appendChild(tip);
  function cssSel(el){
    if(!el||!el.tagName)return 'body';
    var t=el.tagName.toLowerCase();
    if(el.id)return t+'#'+el.id;
    var cls=Array.from(el.classList||[]).slice(0,2).join('.');
    return cls?(t+'.'+cls):t;
  }
  document.addEventListener('mousemove',function(e){
    var el=e.target;if(!el||el===box||el===tip)return;
    var r=el.getBoundingClientRect();
    box.style.display='block';
    box.style.left=r.left+'px';box.style.top=r.top+'px';
    box.style.width=r.width+'px';box.style.height=r.height+'px';
    tip.style.display='block';
    tip.style.left=Math.max(4,r.left)+'px';
    tip.style.top=Math.max(4,r.top-22)+'px';
    tip.textContent=cssSel(el);
  },true);
  document.addEventListener('click',function(e){
    e.preventDefault();e.stopPropagation();
    var el=e.target,sel=cssSel(el);
    var raw=String(el.innerText||el.textContent||'').replace(/\\s+/g,' ').trim();
    var payload={type:'akatikito_preview_pick',selector:sel,tag:(el.tagName||'').toLowerCase(),text:raw.slice(0,64)};
    window.parent.postMessage(payload,'*');
  },true);
})();
</script>"""


def inject_preview_inspector(body: bytes, ctype: str) -> bytes:
    """Inject visual hover/click DOM picker ONLY when `?ag_inspect=1` is requested on HTML previews."""
    if not ctype.lower().startswith("text/html"):
        return body
    text = body.decode("utf-8", errors="replace")
    idx = text.lower().rfind("</body>")
    patched = (text[:idx] + _INSPECTOR_SNIPPET + text[idx:]) if idx >= 0 else (text + _INSPECTOR_SNIPPET)
    return patched.encode("utf-8")
