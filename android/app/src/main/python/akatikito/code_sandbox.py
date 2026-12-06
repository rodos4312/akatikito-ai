"""MEU-style Programmatic Tool Calling (`execute_code`) sandbox for Akatikito.

Lets the model run a single Python script in the workspace that invokes Akatikito
tools (`read_file`, `write_file`, `edit_file`, `patch`, `list_files`, `search_project`,
`search_in_file`, `read_symbol`, `replace_symbol`, `smoke_check`, `web_search`, `web_fetch`)
over a local ephemeral HTTP RPC bridge — collapsing 10-20 tool turns into ONE inference step
and returning only compact stdout to the model context.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .command_danger import authorize_shell_command, is_hardline_dangerous
from .editing import EditResult
from .job_sandbox import ProcessJob
from .toolchain_env import build_command_env
from .workspace import Workspace

MAX_RPC_CALLS = 40
MAX_STDOUT_BYTES = 50_000
MAX_STDERR_BYTES = 10_000
MAX_SPILL_BYTES = 2_000_000
_ALLOWED_RPC_TOOLS = frozenset({
    "list_files", "read_file", "write_file", "edit_file", "patch",
    "search_project", "search_in_file", "read_symbol", "replace_symbol",
    "smoke_check", "web_search", "web_fetch",
})

EXECUTE_CODE_SPEC = {
    "type": "function",
    "function": {
        "name": "execute_code",
        "description": (
            "Run a Python script in the project with `akatikito_tools` (`read_file`, `write_file`, "
            "`edit_file`, `patch`, `list_files`, `search_project`, `read_symbol`, `replace_symbol`, "
            "`smoke_check`, `web_search`, `web_fetch`) to batch multi-file analysis/transforms in ONE turn; "
            "only stdout is returned."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "Python 3 code to execute. Print concise results to stdout."},
                "timeout": {"type": "integer", "description": "Max seconds (5-180, default 60)."},
            },
            "required": ["code"],
            "additionalProperties": False,
        },
    },
}

_CLIENT_MODULE_TEMPLATE = '''"""Auto-generated RPC tool client inside execute_code sandbox."""
import json, urllib.request

_RPC_URL = {rpc_url!r}
_RPC_TOKEN = {rpc_token!r}

def call_tool(name: str, **kwargs):
    data = json.dumps({{"tool": name, "args": {{k: v for k, v in kwargs.items() if v is not None}}}}).encode("utf-8")
    req = urllib.request.Request(
        _RPC_URL,
        data=data,
        headers={{"Content-Type": "application/json", "X-Exec-Token": _RPC_TOKEN}},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    if not payload.get("ok", True):
        raise RuntimeError(payload.get("error") or "RPC tool error")
    return payload.get("result", "")

def list_files(path: str = ".", recursive: bool = False, max_entries: int = 200) -> str:
    return call_tool("list_files", path=path, recursive=recursive, max_entries=max_entries)

def read_file(path: str, start: int = 1, end: int = None, full: bool = True) -> str:
    return call_tool("read_file", path=path, start=start, end=end, full=full)

def write_file(path: str, content: str, overwrite: bool = True) -> str:
    return call_tool("write_file", path=path, content=content, overwrite=overwrite)

def edit_file(path: str = None, edits: list = None, diff_text: str = None, files: list = None) -> str:
    return call_tool("edit_file", path=path, edits=edits, diff_text=diff_text, files=files)

def patch(path: str = None, old_string: str = None, new_string: str = None, mode: str = "replace", patch: str = None) -> str:
    if mode == "patch" or (patch and "***" in str(patch)):
        return call_tool("edit_file", diff_text=patch)
    return call_tool("edit_file", path=path, edits=[{{"search": old_string, "replace": new_string}}])

def search_project(keyword: str, path: str = None, regex: bool = False, max_files: int = 20) -> str:
    return call_tool("search_project", keyword=keyword, path=path, regex=regex, max_files=max_files)

def search_files(pattern: str, path: str = ".", limit: int = 20) -> str:
    return search_project(keyword=pattern, path=path, max_files=limit)

def search_in_file(path: str, keyword: str) -> str:
    return call_tool("search_in_file", path=path, keyword=keyword)

def read_symbol(path: str, symbol: str = "") -> str:
    return call_tool("read_symbol", path=path, symbol=symbol)

def replace_symbol(path: str, symbol: str, new_code: str) -> str:
    return call_tool("replace_symbol", path=path, symbol=symbol, new_code=new_code)

def smoke_check(path: str = ".") -> str:
    return call_tool("smoke_check", path=path)

def web_search(query: str, max_results: int = 5) -> str:
    return call_tool("web_search", query=query, max_results=max_results)

def web_fetch(url: str, max_chars: int = 8000) -> str:
    return call_tool("web_fetch", url=url, max_chars=max_chars)

web_extract = web_fetch
'''


def _start_rpc_bridge(ws: Workspace, token: str, mutated: list[str], counter: list[int]) -> ThreadingHTTPServer:
    from .execution import mutation_paths
    from .tool_search import resolve_tool_alias
    from .tools import dispatch

    lock = threading.Lock()

    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args: Any) -> None:
            return

        def _reply(self, code: int, obj: dict[str, Any]) -> None:
            raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self) -> None:
            got = str(self.headers.get("X-Exec-Token") or "")
            if not hmac.compare_digest(got.encode("utf-8"), token.encode("utf-8")):
                self._reply(403, {"ok": False, "error": "unauthorized"})
                return
            length = int(self.headers.get("Content-Length") or "0")
            body = json.loads(self.rfile.read(max(0, min(length, 8_000_000))).decode("utf-8"))
            raw_tool = str(body.get("tool") or "").strip()
            raw_args = dict(body.get("args") or {})
            if raw_tool not in _ALLOWED_RPC_TOOLS:
                self._reply(400, {"ok": False, "error": f"Μη επιτρεπτό εργαλείο RPC: {raw_tool}"})
                return
            with lock:
                if counter[0] >= MAX_RPC_CALLS:
                    self._reply(429, {"ok": False, "error": f"Όριο {MAX_RPC_CALLS} κλήσεων εργαλείων ανά execute_code."})
                    return
                counter[0] += 1
                tool_name, args = resolve_tool_alias(raw_tool, raw_args)
                out = dispatch(ws, tool_name, args)
                for p in mutation_paths(tool_name, args, out):
                    if p not in mutated:
                        mutated.append(p)
            self._reply(200, {"ok": True, "result": str(out)})

    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True, name="akatikito-exec-rpc").start()
    return srv


def _cap_stdout(ws: Workspace, text: str) -> str:
    raw = text.encode("utf-8", errors="replace")
    if len(raw) <= MAX_STDOUT_BYTES:
        return text
    head = raw[:20_000].decode("utf-8", errors="replace")
    tail = raw[-30_000:].decode("utf-8", errors="replace")
    spill_note = ""
    try:
        spill_dir = ws.resolve(".agent/exec_spill")
        spill_dir.mkdir(parents=True, exist_ok=True)
        capped = text[:MAX_SPILL_BYTES]
        digest = hashlib.sha256(capped.encode("utf-8", errors="replace")).hexdigest()[:12]
        dest = spill_dir / f"stdout-{digest}.txt"
        dest.write_text(capped, encoding="utf-8")
        rel = ws.relative(dest)
        spill_note = f" Πλήρης έξοδος αποθηκεύτηκε στο '{rel}'."
    except OSError:
        spill_note = ""
    omitted = len(raw) - MAX_STDOUT_BYTES
    return f"{head}\n...[παραλείφθηκαν {omitted} bytes stdout.{spill_note}]...\n{tail}"


def _authorize_sandbox(ws: Workspace, code: str) -> str | None:
    if getattr(ws, "update_validator", None) is not None:
        return "ΑΠΟΡΡΙΨΗ: στην αυτοαναβάθμιση επιτρέπεται μόνο η εντολή verify."
    live = Path(__file__).resolve().parents[1]
    if ws.root == live or live in ws.root.parents:
        return "ΑΠΟΡΡΙΨΗ: για αλλαγές/ελέγχους της εφαρμογής χρησιμοποίησε Αυτοαναβάθμιση."
    danger = is_hardline_dangerous(code)
    if danger:
        return f"ΑΠΟΡΡΙΨΗ [HARDLINE]: Ανεπανόρθωτη εντολή δεν εκτελείται ποτέ ({danger})."
    preview = " ".join(code.strip().splitlines()[:1])[:60]
    return authorize_shell_command(ws, f'python -c "# execute_code: {preview}"')


def execute_code_tool(ws: Workspace, code: str, timeout: int = 60) -> str:
    """Execute a Python script with local RPC access to workspace tools."""
    src = str(code or "")
    if not src.strip():
        return "ΣΦΑΛΜΑ: κενός κώδικας στο execute_code."
    denied = _authorize_sandbox(ws, src)
    if denied:
        return denied
    try:
        timeout_s = max(5, min(180, int(timeout or 60)))
    except (TypeError, ValueError):
        timeout_s = 60

    token = secrets.token_urlsafe(24)
    mutated: list[str] = []
    counter = [0]
    srv = _start_rpc_bridge(ws, token, mutated, counter)
    rpc_url = f"http://127.0.0.1:{srv.server_address[1]}/rpc"
    job = ProcessJob()
    try:
        with tempfile.TemporaryDirectory(prefix="akatikito-ptc-") as tmp_dir:
            tmp = Path(tmp_dir)
            stub = _CLIENT_MODULE_TEMPLATE.format(rpc_url=rpc_url, rpc_token=token)
            (tmp / "akatikito_tools.py").write_text(stub, encoding="utf-8")
            (tmp / "hermes_tools.py").write_text(stub, encoding="utf-8")
            script_path = tmp / "_run_ptc.py"
            script_path.write_text(src, encoding="utf-8")

            env = build_command_env(ws)
            existing_pp = env.get("PYTHONPATH", "")
            env["PYTHONPATH"] = f"{tmp}{';' if sys.platform == 'win32' else ':'}{existing_pp}" if existing_pp else str(tmp)
            env["PYTHONIOENCODING"] = "utf-8"

            proc = subprocess.Popen(
                [sys.executable, "-u", str(script_path)],
                cwd=str(ws.root),
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdin=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            job.assign(proc)
            try:
                out_b, err_b = proc.communicate(timeout=timeout_s)
                rc = proc.returncode
            except subprocess.TimeoutExpired:
                job.close()
                proc.kill()
                out_b, err_b = proc.communicate()
                return f"returncode=124\nTimeoutError: το execute_code ξεπέρασε τα {timeout_s}s."
    finally:
        job.close()
        srv.shutdown()
        srv.server_close()

    stdout_txt = _cap_stdout(ws, (out_b or b"").decode("utf-8", errors="replace").strip())
    stderr_txt = (err_b or b"").decode("utf-8", errors="replace").strip()[:MAX_STDERR_BYTES]
    parts = [f"returncode={rc} (rpc_calls={counter[0]})"]
    if stdout_txt:
        parts.append(stdout_txt)
    if stderr_txt:
        parts.append(f"[stderr]\n{stderr_txt}")
    if not stdout_txt and not stderr_txt:
        parts.append("(καμία έξοδος stdout)")
    rendered = "\n".join(parts)
    if mutated:
        prefix = f"ΕΓΙΝΕ: execute_code τροποποίησε {len(mutated)} αρχεία ({', '.join(mutated)}).\n"
        return EditResult(prefix + rendered, tuple(mutated))
    return rendered
