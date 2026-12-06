"""Jailed Local Web/Game Preview & Console/Screenshot Inspector (`preview_page`).

Opens workspace HTML/JS/CSS apps and games (e.g. `bunker-47/index.html`) in the
user's already-installed local Chromium/Edge/Chrome over CDP — requiring ZERO
`puppeteer` or `playwright` packages (0 MB overhead) while isolating network access
strictly to the active workspace's static files via `preview_server.resolve_preview_file`.
"""
from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .browser_web import CDP, find_chromium_binary, normalize_browser_actions, run_cdp_actions, writable_dir
from .editing import EditResult
from .file_policy import protect_live_source
from .preview_server import resolve_preview_file
from .workspace import Workspace

PREVIEW_PAGE_SPEC = {
    "type": "function",
    "function": {
        "name": "preview_page",
        "description": (
            "Open a local workspace HTML page/game in headless Chrome/Edge (zero puppeteer/playwright), "
            "run optional UI actions (click/type/press/wait), capture JS console/runtime errors, visible DOM text, "
            "and optionally save a PNG screenshot inside the workspace."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Workspace-relative HTML path (e.g. 'bunker-47/index.html')."},
                "screenshot_path": {"type": "string", "description": "Optional workspace path to save PNG screenshot (e.g. 'bunker-47/preview.png')."},
                "wait_ms": {"type": "integer", "description": "Initial render wait in ms (100-5000, default 800)."},
                "actions": {
                    "type": "array",
                    "description": "Optional UI steps: [{type:'click'|'fill'|'press'|'wait', selector:'#btn', text:'...', key:'Space', ms:300}].",
                    "items": {"type": "object"},
                },
            },
            "required": ["path"],
            "additionalProperties": False,
        },
    },
}

_ERROR_HOOK_JS = """
window.__akErrors = [];
window.addEventListener('error', function(e) {
  var msg = e && (e.message || (e.error && e.error.stack) || 'Script error');
  window.__akErrors.push(String(msg));
});
window.addEventListener('unhandledrejection', function(e) {
  window.__akErrors.push('UnhandledRejection: ' + String(e && e.reason));
});
(function() {
  var orig = console.error;
  console.error = function() {
    var parts = [];
    for (var i = 0; i < arguments.length; i++) parts.push(String(arguments[i]));
    window.__akErrors.push('console.error: ' + parts.join(' '));
    if (orig) orig.apply(console, arguments);
  };
})();
"""

_INSPECT_DOM_JS = """
(() => {
  const errs = Array.isArray(window.__akErrors) ? window.__akErrors.slice(0, 20) : [];
  const inter = document.querySelectorAll('button, a[href], input, select, textarea, canvas, [role="button"], [data-act]');
  const sample = Array.from(inter).slice(0, 20).map((el, i) => {
    const tag = el.tagName.toLowerCase();
    const id = el.id ? '#' + el.id : '';
    const label = (el.innerText || el.getAttribute('aria-label') || el.value || '').trim().replace(/\\s+/g, ' ').slice(0, 40);
    return `@e${i + 1} <${tag}${id}> ${label}`.trim();
  });
  const text = (document.body ? document.body.innerText : '').trim().slice(0, 3000);
  return JSON.stringify({
    title: document.title || '',
    errors: errs,
    interactive_count: inter.length,
    elements: sample,
    canvas_count: document.querySelectorAll('canvas').length,
    text: text
  });
})()
"""


def _start_jailed_preview_server(root: Path, missed_assets: list[str]) -> ThreadingHTTPServer:
    expected_port = [0]

    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, *_a: Any) -> None:
            return

        def do_CONNECT(self) -> None:
            self.send_error(403, "External tunnels blocked in local preview")

        def do_GET(self) -> None:
            host_hdr = str(self.headers.get("Host") or "").strip()
            allowed_host = f"127.0.0.1:{expected_port[0]}"
            if host_hdr != allowed_host:
                self.send_error(403, "Jailed to active workspace preview port only")
                return
            raw_path = self.path
            if raw_path.startswith("http://"):
                idx = raw_path.find("/", 7)
                raw_path = raw_path[idx:] if idx >= 0 else "/"
            rel = raw_path.split("?", 1)[0].split("#", 1)[0].lstrip("/")
            if rel == "favicon.ico":
                self.send_response(204)
                self.end_headers()
                return
            body, ctype, status = resolve_preview_file(root, rel)
            if body is None:
                missed_assets.append(f"{status}: {rel}")
                self.send_error(status, "Not found")
                return
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    srv.daemon_threads = True
    expected_port[0] = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True, name="akatikito-local-preview").start()
    return srv


def _wait_devtools_endpoint(proc: subprocess.Popen, active: Path, deadline: float) -> tuple[str, str]:
    while time.monotonic() <= deadline:
        if proc.poll() is not None:
            break
        if active.is_file():
            try:
                lines = active.read_text(encoding="utf-8").splitlines()
            except OSError:
                lines = []
            if len(lines) >= 2 and lines[0].isdigit() and re.fullmatch(r"/devtools/browser/[A-Za-z0-9-]+", lines[1]):
                return lines[0], lines[1]
        time.sleep(0.05)
    proc.kill()
    raise RuntimeError("Δεν ξεκίνησε ο τοπικός Chromium για προεπισκόπηση.")


def _launch_jailed_chromium(binary: str, work: Path, preview_port: int) -> tuple[subprocess.Popen, Any]:
    from websockets.sync.client import connect

    flags = [
        binary,
        "--headless",
        "--disable-gpu",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-extensions",
        "--disable-background-networking",
        "--disable-sync",
        "--window-size=1280,820",
        f"--proxy-server=http://127.0.0.1:{preview_port}",
        "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
        "--remote-debugging-port=0",
        "--remote-debugging-address=127.0.0.1",
        f"--user-data-dir={work}",
        "about:blank",
    ]
    env = {
        k: v for k, v in os.environ.items()
        if not any(w in k.upper() for w in ("API_KEY", "TOKEN", "SECRET", "PASSWORD", "PROXY"))
    }
    env.update(TEMP=str(work), TMP=str(work), TMPDIR=str(work))
    proc = subprocess.Popen(
        flags,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=env,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    port_s, path_s = _wait_devtools_endpoint(proc, work / "DevToolsActivePort", time.monotonic() + 15.0)
    ws_conn = connect(f"ws://127.0.0.1:{port_s}{path_s}", proxy=None, open_timeout=4, close_timeout=1, max_size=12 * 1024 * 1024)
    return proc, ws_conn


def _save_screenshot(ws: Workspace, screenshot_path: str, png_b64: str) -> str:
    dest = ws.resolve(screenshot_path)
    if not getattr(ws, "update_validator", None):
        protect_live_source(dest)
    if dest.suffix.lower() != ".png":
        dest = dest.with_suffix(".png")
    dest.parent.mkdir(parents=True, exist_ok=True)
    raw = base64.b64decode(png_b64)
    dest.write_bytes(raw)
    return ws.relative(dest)


def _format_preview_report(rel_html: str, info: dict[str, Any], missed: list[str], shot_rel: str) -> str:
    errs = list(info.get("errors") or []) + [f"MissingAsset({m})" for m in missed[:10]]
    status = "OK (0 σφάλματα JS/assets)" if not errs else f"ΠΡΟΣΟΧΗ ({len(errs)} σφάλματα JS/assets)"
    lines = [
        f"[Προεπισκόπηση σελίδας · {rel_html} · {status}]",
        f"Τίτλος: {info.get('title') or '(χωρίς τίτλο)'} · Στοιχεία UI: {info.get('interactive_count', 0)} · Canvas: {info.get('canvas_count', 0)}",
    ]
    if shot_rel:
        lines.append(f"Screenshot: {shot_rel}")
    if errs:
        lines.append("Σφάλματα κονσόλας / πόρων:")
        for e in errs[:12]:
            lines.append(f"  - {e}")
    elems = info.get("elements") or []
    if elems:
        lines.append("Διαδραστικά στοιχεία (δείγμα): " + ", ".join(elems[:10]))
    txt = str(info.get("text") or "").strip()
    if txt:
        lines.append("Ορατό κείμενο:\n" + txt[:1800])
    return "\n".join(lines)


def preview_page_tool(
    ws: Workspace,
    path: str,
    screenshot_path: str = "",
    wait_ms: int = 800,
    actions: list[dict] | None = None,
) -> str:
    """Render a local workspace HTML page in jailed Chromium, run optional UI steps, and report JS errors/screenshot."""
    rel_clean = str(path or "").strip().replace("\\", "/").lstrip("/")
    body, _ctype, status = resolve_preview_file(ws.root, rel_clean)
    if body is None:
        return f"ΣΦΑΛΜΑ: δεν βρέθηκε ή δεν επιτρέπεται το αρχείο προεπισκόπησης '{path}' (HTTP {status})."
    binary = find_chromium_binary()
    if not binary:
        return "ΣΦΑΛΜΑ: δεν βρέθηκε εγκατεστημένος Chrome/Edge/Chromium στο σύστημα για τοπική προεπισκόπηση."

    missed_assets: list[str] = []
    srv = _start_jailed_preview_server(ws.root, missed_assets)
    cands = [Path(tempfile.gettempdir()) / "akatikito-preview"]
    if Path("D:/").exists():
        cands.insert(0, Path("D:/Meu-Temp/akatikito-preview"))
    base_tmp = writable_dir(*cands)
    tmp_ctx = tempfile.TemporaryDirectory(prefix="akatikito-prev-", dir=base_tmp, ignore_cleanup_errors=True)
    proc = None
    ws_conn = None
    shot_rel = ""
    try:
        proc, ws_conn = _launch_jailed_chromium(binary, Path(tmp_ctx.name), srv.server_address[1])
        deadline = time.monotonic() + 25.0
        cdp = CDP(ws_conn, lambda: False, deadline)
        target_id = cdp.command("Target.createTarget", {"url": "about:blank"}, False)["targetId"]
        cdp.session = cdp.command("Target.attachToTarget", {"targetId": target_id, "flatten": True}, False)["sessionId"]
        cdp.command("Page.enable")
        cdp.command("Runtime.enable")
        cdp.command("Page.addScriptToEvaluateOnNewDocument", {"source": _ERROR_HOOK_JS})
        cdp.command("Page.navigate", {"url": f"http://127.0.0.1:{srv.server_address[1]}/{rel_clean}"})
        delay = max(0.1, min(5.0, int(wait_ms or 800) / 1000.0))
        time.sleep(delay)
        if actions:
            norm_acts = normalize_browser_actions(actions)
            if norm_acts:
                run_cdp_actions(cdp, norm_acts, lambda: False, deadline)
        eval_res = cdp.command("Runtime.evaluate", {"expression": _INSPECT_DOM_JS, "returnByValue": True})
        raw_val = ((eval_res.get("result") or {}).get("value")) or "{}"
        info = json.loads(raw_val) if isinstance(raw_val, str) else {}
        if str(screenshot_path or "").strip():
            shot = cdp.command("Page.captureScreenshot", {"format": "png"})
            if shot.get("data"):
                shot_rel = _save_screenshot(ws, screenshot_path, shot["data"])
    finally:
        if ws_conn is not None:
            try:
                ws_conn.close()
            except OSError:  # quality: allow S110 — best-effort socket teardown before killing headless browser
                ws_conn = None
        if proc is not None:
            proc.kill()
            proc.wait(timeout=3)
        srv.shutdown()
        srv.server_close()
        tmp_ctx.cleanup()

    report = _format_preview_report(rel_clean, info, missed_assets, shot_rel)
    if shot_rel:
        return EditResult(f"ΕΓΙΝΕ: αποθηκεύτηκε screenshot προεπισκόπησης στο {shot_rel}.\n{report}", (shot_rel,))
    return report
