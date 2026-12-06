"""Persistent Stateful Python Kernel per workspace for `execute_code` (MEU `code_kernel` parity).

Keeps variables, functions, imports, and parsed datasets alive across consecutive
`execute_code` calls in the same session (Jupyter-style), while dynamically binding
each call's ephemeral `akatikito_tools` / `hermes_tools` RPC client endpoint.
"""
from __future__ import annotations

import json
import secrets
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

from .job_sandbox import ProcessJob
from .toolchain_env import build_command_env
from .workspace import Workspace

_KERNEL_SERVER_SCRIPT = '''"""Persistent workspace Python kernel daemon."""
import contextlib, hmac, io, json, os, sys, traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

_TOKEN = os.environ["AK_KERNEL_TOKEN"]
_PORT_FILE = os.environ["AK_KERNEL_PORT_FILE"]
_NS = {"__name__": "__main__", "__builtins__": __builtins__}

class _KernelHandler(BaseHTTPRequestHandler):
    def log_message(self, *_a):
        return

    def _send(self, code: int, obj: dict):
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        got = str(self.headers.get("X-Kernel-Token") or "")
        if not hmac.compare_digest(got.encode("utf-8"), _TOKEN.encode("utf-8")):
            self._send(403, {"ok": False, "error": "unauthorized"})
            return
        n = int(self.headers.get("Content-Length") or "0")
        body = json.loads(self.rfile.read(max(0, min(n, 8_000_000))).decode("utf-8"))
        if body.get("action") == "reset":
            _NS.clear()
            _NS.update({"__name__": "__main__", "__builtins__": __builtins__})
            self._send(200, {"ok": True})
            return
        stub_dir = str(body.get("stub_dir") or "")
        if stub_dir:
            if stub_dir not in sys.path:
                sys.path.insert(0, stub_dir)
            for mod_name in ("akatikito_tools", "hermes_tools"):
                sys.modules.pop(mod_name, None)
        out_buf, err_buf = io.StringIO(), io.StringIO()
        rc = 0
        try:
            with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
                exec(compile(str(body.get("code") or ""), "<execute_code>", "exec"), _NS, _NS)
        except SystemExit as se:
            rc = int(se.code) if isinstance(se.code, int) else (0 if se.code is None else 1)
        except BaseException:
            rc = 1
            traceback.print_exc(file=err_buf)
        self._send(200, {"ok": True, "returncode": rc, "stdout": out_buf.getvalue(), "stderr": err_buf.getvalue()})

srv = ThreadingHTTPServer(("127.0.0.1", 0), _KernelHandler)
srv.daemon_threads = True
with open(_PORT_FILE, "w", encoding="utf-8") as f:
    f.write(str(srv.server_address[1]))
srv.serve_forever()
'''


class _KernelInstance:
    def __init__(self, ws: Workspace) -> None:
        self.root_key = str(ws.root.resolve()).casefold()
        self.token = secrets.token_urlsafe(24)
        self.tmp_dir = tempfile.TemporaryDirectory(prefix="akatikito-kernel-", ignore_cleanup_errors=True)
        tmp = Path(self.tmp_dir.name)
        script = tmp / "_kernel_srv.py"
        port_file = tmp / "port.txt"
        script.write_text(_KERNEL_SERVER_SCRIPT, encoding="utf-8")

        env = build_command_env(ws)
        env["AK_KERNEL_TOKEN"] = self.token
        env["AK_KERNEL_PORT_FILE"] = str(port_file)
        env["PYTHONIOENCODING"] = "utf-8"

        self.job = ProcessJob()
        self.proc = subprocess.Popen(
            [sys.executable, "-u", str(script)],
            cwd=str(ws.root),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.job.assign(self.proc)
        deadline = time.monotonic() + 8.0
        while not port_file.is_file() or not port_file.read_text(encoding="utf-8").strip().isdigit():
            if self.proc.poll() is not None or time.monotonic() > deadline:
                self.close()
                raise RuntimeError("Αποτυχία εκκίνησης stateful Python kernel.")
            time.sleep(0.03)
        self.port = int(port_file.read_text(encoding="utf-8").strip())
        self.lock = threading.Lock()

    def alive(self) -> bool:
        return self.proc.poll() is None

    def request(self, payload: dict[str, Any], timeout_s: float) -> dict[str, Any]:
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/exec",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-Kernel-Token": self.token},
        )
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def close(self) -> None:
        self.job.close()
        if self.proc.poll() is None:
            self.proc.kill()
        try:
            self.proc.wait(timeout=2)
        except subprocess.TimeoutExpired:  # quality: allow S110 — process already killed above, proceed to temp cleanup
            self.proc.kill()
        self.tmp_dir.cleanup()


_KERNELS_LOCK = threading.Lock()
_KERNELS: dict[str, _KernelInstance] = {}


def _get_or_create_kernel(ws: Workspace) -> _KernelInstance:
    key = str(ws.root.resolve()).casefold()
    with _KERNELS_LOCK:
        inst = _KERNELS.get(key)
        if inst is not None and inst.alive():
            return inst
        if inst is not None:
            inst.close()
        inst = _KernelInstance(ws)
        _KERNELS[key] = inst
        return inst


def reset_workspace_kernel(ws: Workspace) -> None:
    """Stop and clear any persistent Python kernel associated with `ws`."""
    key = str(ws.root.resolve()).casefold()
    with _KERNELS_LOCK:
        inst = _KERNELS.pop(key, None)
    if inst is not None:
        inst.close()


def execute_in_kernel(ws: Workspace, code: str, stub_dir: Path, timeout_s: int, reset: bool = False) -> tuple[int, str, str, bool]:
    """Run `code` inside the workspace's persistent kernel; returns (rc, stdout, stderr, timed_out)."""
    if reset:
        reset_workspace_kernel(ws)
    inst = _get_or_create_kernel(ws)
    with inst.lock:
        try:
            res = inst.request({"action": "exec", "code": code, "stub_dir": str(stub_dir)}, timeout_s=float(timeout_s))
            return int(res.get("returncode", 0)), str(res.get("stdout") or ""), str(res.get("stderr") or ""), False
        except TimeoutError:
            reset_workspace_kernel(ws)
            return 124, "", "", True
        except OSError as exc:
            if "timed out" in str(exc).lower():
                reset_workspace_kernel(ws)
                return 124, "", "", True
            reset_workspace_kernel(ws)
            raise
