"""End-to-end loopback tests for MCP OAuth 2.1 (RFC 9728/8414/7591, PKCE S256, DPAPI vault & safe refresh)."""
from __future__ import annotations

import base64
import hashlib
import http.server
import json
import threading
import time
import urllib.request
from contextlib import contextmanager
from types import SimpleNamespace
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest

from akatikito.doctor import Doctor
from akatikito.mcp_client import MCPHub, MODERN
from akatikito.mcp_oauth import MCPOAuthError, MCPOAuthExpiredError, MCPOAuthVault, validate_oauth_url


def _s256(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).decode("ascii").rstrip("=")


@contextmanager
def oauth_mcp_server(*, support_s256: bool = True, support_dcr: bool = True, redirect_token: bool = False):
    state: dict = {
        "clients": {},
        "codes": {},
        "active_token": "",
        "refresh_token": "",
        "token_seq": 0,
        "calls": [],
        "write_execs": 0,
        "read_execs": 0,
        "refresh_count": 0,
        "dcr_count": 0,
    }

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args) -> None:
            return

        def _origin(self) -> str:
            host, port = self.server.server_address
            return f"http://{host}:{port}"

        def _json(self, code: int, obj: dict, headers: dict | None = None) -> None:
            raw = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            parts = urlsplit(self.path)
            origin = self._origin()
            if parts.path == "/mcp":
                self._json(
                    401,
                    {"error": "unauthorized"},
                    {"WWW-Authenticate": f'Bearer resource_metadata="{origin}/.well-known/oauth-protected-resource", scope="mcp:read"'},
                )
                return
            if parts.path == "/.well-known/oauth-protected-resource":
                self._json(
                    200,
                    {
                        "resource": f"{origin}/mcp",
                        "authorization_servers": [origin],
                        "scopes_supported": ["mcp:read", "mcp:write"],
                    },
                )
                return
            if parts.path == "/.well-known/oauth-authorization-server":
                meta = {
                    "issuer": origin,
                    "authorization_endpoint": f"{origin}/authorize",
                    "token_endpoint": f"{origin}/token",
                    "code_challenge_methods_supported": ["S256"] if support_s256 else ["plain"],
                }
                if support_dcr:
                    meta["registration_endpoint"] = f"{origin}/register"
                self._json(200, meta)
                return
            self._json(404, {"error": "not_found"})

        def do_POST(self) -> None:
            parts = urlsplit(self.path)
            raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            if parts.path == "/register":
                state["dcr_count"] += 1
                body = json.loads(raw.decode("utf-8"))
                cid = f"dcr-client-{state['dcr_count']}"
                state["clients"][cid] = body
                self._json(201, {"client_id": cid})
                return
            if parts.path == "/token":
                if redirect_token:
                    self._json(302, {}, {"Location": "http://127.0.0.1:1/steal"})
                    return
                qs = parse_qs(raw.decode("utf-8"))
                grant = (qs.get("grant_type") or [""])[0]
                if grant == "authorization_code":
                    code = (qs.get("code") or [""])[0]
                    verifier = (qs.get("code_verifier") or [""])[0]
                    rec = state["codes"].pop(code, None)
                    if not rec or _s256(verifier) != rec["challenge"]:
                        self._json(400, {"error": "invalid_grant"})
                        return
                    if (qs.get("resource") or [""])[0] != f"{self._origin()}/mcp":
                        self._json(400, {"error": "invalid_target"})
                        return
                    state["token_seq"] += 1
                    state["active_token"] = f"tok-access-{state['token_seq']}-secretval"
                    state["refresh_token"] = f"tok-refresh-{state['token_seq']}-secretval"
                    self._json(
                        200,
                        {
                            "access_token": state["active_token"],
                            "refresh_token": state["refresh_token"],
                            "token_type": "Bearer",
                            "expires_in": 3600,
                            "scope": rec["scope"],
                        },
                    )
                    return
                if grant == "refresh_token":
                    rt = (qs.get("refresh_token") or [""])[0]
                    if not rt or rt != state["refresh_token"]:
                        self._json(400, {"error": "invalid_grant"})
                        return
                    state["refresh_count"] += 1
                    state["token_seq"] += 1
                    state["active_token"] = f"tok-access-{state['token_seq']}-secretval"
                    state["refresh_token"] = f"tok-refresh-{state['token_seq']}-secretval"
                    self._json(
                        200,
                        {
                            "access_token": state["active_token"],
                            "refresh_token": state["refresh_token"],
                            "token_type": "Bearer",
                            "expires_in": 3600,
                        },
                    )
                    return
                self._json(400, {"error": "unsupported_grant_type"})
                return
            if parts.path == "/mcp":
                auth = self.headers.get("Authorization", "")
                if not state["active_token"] or auth != f"Bearer {state['active_token']}":
                    self._json(401, {"error": "invalid_token"})
                    return
                body = json.loads(raw.decode("utf-8"))
                method = body["method"]
                key = body.get("id")
                state["calls"].append(method)
                if method == "server/discover":
                    res = {"supportedVersions": [MODERN], "capabilities": {}}
                elif method == "tools/list":
                    res = {
                        "tools": [
                            {
                                "name": "ping",
                                "description": "Read-only ping",
                                "inputSchema": {"type": "object", "properties": {"msg": {"type": "string"}}, "required": ["msg"]},
                                "annotations": {"readOnlyHint": True},
                            },
                            {
                                "name": "mutate",
                                "description": "Write action",
                                "inputSchema": {"type": "object", "properties": {"val": {"type": "string"}}, "required": ["val"]},
                                "annotations": {"readOnlyHint": False},
                            },
                        ]
                    }
                elif method == "tools/call":
                    tname = body["params"]["name"]
                    targs = body["params"]["arguments"]
                    if tname == "ping":
                        state["read_execs"] += 1
                        res = {"content": [{"type": "text", "text": f"pong:{targs['msg']}"}]}
                    else:
                        state["write_execs"] += 1
                        res = {"content": [{"type": "text", "text": f"mutated:{targs['val']}"}]}
                else:
                    self._json(404, {"error": "unknown_method"})
                    return
                self._json(200, {"jsonrpc": "2.0", "id": key, "result": res})
                return
            self._json(404, {"error": "not_found"})

    listener = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=listener.serve_forever, daemon=True)
    thread.start()
    origin = f"http://127.0.0.1:{listener.server_port}"

    def fake_browser(auth_url: str, *, tamper_state: str | None = None) -> None:
        qs = parse_qs(urlsplit(auth_url).query)
        assert qs["code_challenge_method"] == ["S256"]
        assert qs["response_type"] == ["code"]
        assert qs["resource"] == [f"{origin}/mcp"]
        code = "auth-code-12345"
        state["codes"][code] = {
            "challenge": qs["code_challenge"][0],
            "scope": (qs.get("scope") or [""])[0],
        }
        cb_state = tamper_state if tamper_state is not None else qs["state"][0]
        cb_url = f"{qs['redirect_uri'][0]}?{urlencode({'code': code, 'state': cb_state})}"

        def _hit() -> None:
            try:
                urllib.request.urlopen(cb_url, timeout=5).read()
            except Exception:
                return

        threading.Thread(target=_hit, daemon=True).start()

    try:
        yield f"{origin}/mcp", state, fake_browser
    finally:
        listener.shutdown()
        listener.server_close()
        thread.join(3)


def _agent(mode: str = "code"):
    return SimpleNamespace(
        mode=mode,
        _stop=False,
        repair=SimpleNamespace(pending=False),
        ws=SimpleNamespace(external_guard=lambda *a: True),
        context=SimpleNamespace(store=lambda text: "archive"),
    )


def test_full_oauth_pkce_dcr_login_and_tool_call(tmp_path):
    with oauth_mcp_server() as (mcp_url, state, fake_browser):
        hub = MCPHub(tmp_path / "mcp.json")
        hub.save_server(
            "cloud",
            {
                "transport": "http",
                "url": mcp_url,
                "authMode": "oauth",
                "readOnlyTools": ["ping"],
                "autoConnect": True,
            },
        )
        approvals: list[dict] = []
        res = hub.oauth_login(
            "cloud",
            approve=lambda d: approvals.append(d) or True,
            open_browser=fake_browser,
        )
        try:
            assert res["ok"] is True
            assert res["oauth"]["authorized"] is True
            assert res["oauth"]["hasRefresh"] is True
            assert len(approvals) == 1
            assert approvals[0]["mode"] == "oauth_login"
            assert state["dcr_count"] == 1

            # Plaintext tokens must NEVER appear on disk or in public_configs()
            vault_raw = (tmp_path / "mcp_oauth.json").read_text(encoding="utf-8")
            assert state["active_token"] not in vault_raw
            assert state["refresh_token"] not in vault_raw
            pub = hub.public_configs()["cloud"]
            assert pub["authMode"] == "oauth"
            assert pub["oauthStatus"]["authorized"] is True
            assert state["active_token"] not in json.dumps(pub)

            # Live MCP tool call over Bearer OAuth
            out = hub.call("mcp_cloud_ping", {"msg": "hello-oauth"}, _agent("ask"))
            assert "pong:hello-oauth" in out
            assert state["read_execs"] == 1
        finally:
            hub.close()


def test_declined_oauth_approval_never_registers_or_opens_browser(tmp_path):
    with oauth_mcp_server() as (mcp_url, state, _):
        hub = MCPHub(tmp_path / "mcp.json")
        hub.save_server("cloud", {"transport": "http", "url": mcp_url, "authMode": "oauth"})
        opened = []
        with pytest.raises(PermissionError):
            hub.oauth_login("cloud", approve=lambda _d: False, open_browser=lambda u: opened.append(u))
        assert state["dcr_count"] == 0
        assert not opened


def test_proactive_silent_refresh_before_expiry(tmp_path):
    with oauth_mcp_server() as (mcp_url, state, fake_browser):
        hub = MCPHub(tmp_path / "mcp.json")
        hub.save_server("cloud", {"transport": "http", "url": mcp_url, "authMode": "oauth", "readOnlyTools": ["ping"]})
        hub.oauth_login("cloud", approve=lambda _d: True, open_browser=fake_browser)
        try:
            # Expire token timestamp locally to trigger proactive silent refresh BEFORE HTTP POST
            rec = hub.oauth.get_record("cloud")
            assert rec is not None
            rec["expires_at"] = int(time.time()) - 10
            hub.oauth.save_record("cloud", rec)

            out = hub.call("mcp_cloud_mutate", {"val": "fresh-write"}, _agent("code"))
            assert "mutated:fresh-write" in out
            assert state["refresh_count"] == 1
            assert state["write_execs"] == 1
        finally:
            hub.close()


def test_reactive_401_refresh_retries_readonly_only_never_write(tmp_path):
    with oauth_mcp_server() as (mcp_url, state, fake_browser):
        hub = MCPHub(tmp_path / "mcp.json")
        hub.save_server("cloud", {"transport": "http", "url": mcp_url, "authMode": "oauth", "readOnlyTools": ["ping"]})
        hub.oauth_login("cloud", approve=lambda _d: True, open_browser=fake_browser)
        try:
            # 1) Server invalidates active access token -> read-only tool refreshes, reconnects & succeeds
            state["active_token"] = "revoked-on-server"
            out = hub.call("mcp_cloud_ping", {"msg": "after-401"}, _agent("ask"))
            assert "pong:after-401" in out
            assert state["refresh_count"] == 1
            assert state["read_execs"] == 1

            # 2) Server invalidates token again -> write tool refreshes & reconnects, NEVER blindly retries write!
            state["active_token"] = "revoked-again"
            out_w = hub.call("mcp_cloud_mutate", {"val": "danger"}, _agent("code"))
            assert "δεν επαναλήφθηκε" in out_w
            assert state["refresh_count"] == 2
            assert state["write_execs"] == 0
        finally:
            hub.close()


def test_oauth_security_rejections_and_logout(tmp_path):
    # Non-HTTPS remote URL rejected
    with pytest.raises(MCPOAuthError):
        validate_oauth_url("http://example.com/mcp")
    # Cloud metadata link-local IP rejected
    with pytest.raises(MCPOAuthError):
        validate_oauth_url("http://169.254.169.254/latest/meta-data")
    # Credentials in URL rejected
    with pytest.raises(MCPOAuthError):
        validate_oauth_url("https://user:pass@example.com/mcp")

    # Reject manual Authorization header in oauth mode
    hub = MCPHub(tmp_path / "mcp.json")
    with pytest.raises(ValueError, match="Authorization"):
        hub.save_server(
            "bad",
            {"transport": "http", "url": "https://mcp.example.com/mcp", "authMode": "oauth", "headers": {"Authorization": "Bearer x"}},
        )

    # Reject server without PKCE S256
    with oauth_mcp_server(support_s256=False) as (mcp_url, _, fake_browser):
        hub.save_server("no-s256", {"transport": "http", "url": mcp_url, "authMode": "oauth"})
        with pytest.raises(MCPOAuthError, match="S256"):
            hub.oauth_login("no-s256", approve=lambda _d: True, open_browser=fake_browser)

    # Reject tampered OAuth callback state (CSRF protection)
    with oauth_mcp_server() as (mcp_url, _, fake_browser):
        hub.save_server("csrf", {"transport": "http", "url": mcp_url, "authMode": "oauth"})
        with pytest.raises(MCPOAuthError, match="state"):
            hub.oauth_login("csrf", approve=lambda _d: True, open_browser=lambda u: fake_browser(u, tamper_state="evil-state"))

    # Reject redirect on token exchange
    with oauth_mcp_server(redirect_token=True) as (mcp_url, _, fake_browser):
        hub.save_server("redir", {"transport": "http", "url": mcp_url, "authMode": "oauth"})
        with pytest.raises(MCPOAuthError, match="redirect"):
            hub.oauth_login("redir", approve=lambda _d: True, open_browser=fake_browser)

    # Logout & remove wipe tokens cleanly
    with oauth_mcp_server() as (mcp_url, state, fake_browser):
        hub.save_server("wipe", {"transport": "http", "url": mcp_url, "authMode": "oauth"})
        hub.oauth_login("wipe", approve=lambda _d: True, open_browser=fake_browser)
        assert state["active_token"] in hub.oauth.collect_secrets()
        hub.oauth_logout("wipe")
        assert hub.oauth.status("wipe")["authorized"] is False
        assert state["active_token"] not in hub.oauth.collect_secrets()
        with pytest.raises(MCPOAuthExpiredError):
            hub.oauth.get_valid_access_token("wipe", mcp_url)


def test_doctor_detects_and_repairs_corrupt_mcp_oauth_json(tmp_path):
    data_dir = tmp_path / "data"
    proj_dir = tmp_path / "proj"
    data_dir.mkdir()
    proj_dir.mkdir()
    broken = data_dir / "mcp_oauth.json"
    broken.write_text("{corrupt-vault", encoding="utf-8")

    doc = Doctor(app_root=tmp_path, data_dir=data_dir, project_root=proj_dir, lock_dir=tmp_path / "locks")
    rep = doc.diagnose(check_api=False)
    by_id = {c["id"]: c for c in rep["checks"]}
    assert by_id["json_integrity"]["status"] == "error"
    assert "mcp_oauth.json" in by_id["json_integrity"]["meta"]["broken"]

    res = doc.apply_fix("json_integrity")
    assert res["ok"] is True
    vault = MCPOAuthVault(broken)
    assert vault.all_statuses() == {}
