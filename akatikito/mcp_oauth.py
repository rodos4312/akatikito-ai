"""Security-hardened MCP OAuth 2.1 engine (RFC 9728, RFC 8414, RFC 7591, PKCE S256, RFC 8707).

Design invariants:
- Strictly HTTPS for all remote endpoints (loopback HTTP allowed only for local dev/testing).
- Zero automatic HTTP redirects on discovery, DCR, or token endpoints (prevents token/SSRF leaks).
- Mandatory PKCE S256 and cryptographic ``state`` verification on ephemeral 127.0.0.1 callback.
- Tokens (access_token, refresh_token, client_secret) are encrypted via Windows DPAPI (mask_secret)
  in a dedicated ``mcp_oauth.json`` vault so token refresh never mutates ``mcp.json`` or ``approvedHash``.
"""
from __future__ import annotations

import base64
import contextlib
import hashlib
import http.client
import http.server
import ipaddress
import json
import os
import re
import secrets
import socket
import threading
import time
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from urllib.parse import SplitResult, parse_qs, urlencode, urlsplit

from .settings import mask_secret, unmask_secret

MAX_OAUTH_BODY = 256 * 1024
MAX_TOKEN_LEN = 8192
TOKEN_REFRESH_SKEW_SECONDS = 60
DEFAULT_OAUTH_TIMEOUT = 180.0
_CLIENT_NAME = "Akatikito AI"
_AUTH_PARAM_RE = re.compile(r'([A-Za-z0-9_-]+)\s*=\s*(?:"([^"\\]*)"|([^\s,]+))')
_SAFE_SCOPE_RE = re.compile(r"^[A-Za-z0-9_.:/@+-]+(?:\s+[A-Za-z0-9_.:/@+-]+)*$")
_SAFE_CLIENT_ID_RE = re.compile(r"^[A-Za-z0-9_.:/@-]{1,256}$")
_SAFE_ERR_CODE_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_SAFE_TOKEN_RE = re.compile(r"^[\x21-\x7e]{1,8192}$")


class MCPOAuthError(RuntimeError):
    """Raised when MCP OAuth discovery, registration, or login fails."""


class MCPOAuthExpiredError(MCPOAuthError):
    """Raised when stored OAuth tokens are missing, expired, or cannot be refreshed."""


@dataclass(frozen=True)
class OAuthMetadata:
    resource: str
    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    registration_endpoint: str = ""
    scopes_supported: tuple[str, ...] = ()
    suggested_scope: str = ""


def _is_loopback_host(host: str) -> bool:
    low = host.casefold()
    if low == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _is_blocked_metadata_ip(host: str) -> bool:
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_link_local or ip.is_multicast or ip.is_unspecified


def _is_non_public_ip(raw_ip: str) -> bool:
    try:
        ip = ipaddress.ip_address(raw_ip)
    except ValueError:
        return False
    return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified


def _check_resolved_host(host: str, port: int | None, *, allow_loopback: bool) -> None:
    """Block DNS rebinding / SSRF to loopback, RFC1918 private, or cloud metadata IPs for remote OAuth."""
    if allow_loopback and _is_loopback_host(host):
        return
    if _is_non_public_ip(host):
        raise MCPOAuthError("Απορρίφθηκε ιδιωτική ή τοπική διεύθυνση IP για απομακρυσμένο OAuth MCP.")
    try:
        infos = socket.getaddrinfo(host, port or 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise MCPOAuthError("Αδυναμία επίλυσης DNS για OAuth MCP.") from exc
    for info in infos:
        addr = info[4][0]
        if _is_non_public_ip(addr):
            raise MCPOAuthError("Απορρίφθηκε διεύθυνση OAuth MCP που επιλύεται σε ιδιωτικό/τοπικό δίκτυο (SSRF guard).")


def _check_oauth_host(parts: SplitResult, *, allow_loopback: bool) -> None:
    host = parts.hostname or ""
    if _is_blocked_metadata_ip(host):
        raise MCPOAuthError("Απορρίφθηκε μη επιτρεπόμενη διεύθυνση δικτύου για OAuth MCP.")
    is_loop = _is_loopback_host(host)
    if is_loop and not allow_loopback:
        raise MCPOAuthError("Απομακρυσμένος MCP server δεν επιτρέπεται να ανακατευθύνει OAuth σε τοπικό loopback (SSRF).")
    if not allow_loopback and _is_non_public_ip(host):
        raise MCPOAuthError("Απομακρυσμένος MCP server δεν επιτρέπεται να χρησιμοποιεί ιδιωτική IP για OAuth (SSRF).")
    if parts.scheme == "http" and not is_loop:
        raise MCPOAuthError("Το OAuth MCP απαιτεί HTTPS (μόνο τοπικό loopback επιτρέπει HTTP).")


def validate_oauth_url(url: str, *, allow_query: bool = False, allow_loopback: bool = True) -> tuple[str, SplitResult]:
    """Validate an OAuth endpoint URL: HTTPS (or loopback HTTP if allowed), no credentials/fragments/SSRF."""
    if not isinstance(url, str) or not url or len(url) > 2048 or any(ord(c) <= 32 for c in url):
        raise MCPOAuthError("Μη έγκυρη διεύθυνση OAuth MCP.")
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise MCPOAuthError("Η διεύθυνση OAuth MCP πρέπει να είναι έγκυρο URL.")
    if parts.username or parts.password or parts.fragment or (parts.query and not allow_query):
        raise MCPOAuthError("Η διεύθυνση OAuth MCP δεν επιτρέπεται να περιέχει credentials ή fragment.")
    try:
        _ = parts.port
    except ValueError as exc:
        raise MCPOAuthError("Μη έγκυρη θύρα στη διεύθυνση OAuth MCP.") from exc
    _check_oauth_host(parts, allow_loopback=allow_loopback)
    return url, parts


def _resource_matches_url(resource: str, mcp_url: str) -> bool:
    """RFC 9728 check: resource must match origin of mcp_url and be a path prefix of mcp_url."""
    try:
        _, r_parts = validate_oauth_url(resource)
        _, m_parts = validate_oauth_url(mcp_url)
    except MCPOAuthError:
        return False
    r_port = r_parts.port or (443 if r_parts.scheme == "https" else 80)
    m_port = m_parts.port or (443 if m_parts.scheme == "https" else 80)
    if r_parts.scheme != m_parts.scheme or (r_parts.hostname or "").casefold() != (m_parts.hostname or "").casefold() or r_port != m_port:
        return False
    r_path = (r_parts.path or "/").rstrip("/")
    m_path = (m_parts.path or "/").rstrip("/")
    return not r_path or m_path == r_path or m_path.startswith(r_path + "/")


def _issuer_matches(returned: str, expected: str) -> bool:
    return returned.strip().rstrip("/").casefold() == expected.strip().rstrip("/").casefold()


def _origin(parts: SplitResult) -> str:
    host = f"[{parts.hostname}]" if ":" in (parts.hostname or "") else (parts.hostname or "")
    port = f":{parts.port}" if parts.port else ""
    return f"{parts.scheme}://{host}{port}"


def _http_exchange(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
    timeout: float = 15.0,
    allow_loopback: bool = True,
) -> tuple[int, dict[str, str], bytes]:
    """Bounded, zero-redirect HTTP/HTTPS request for OAuth discovery, DCR, and token exchange."""
    _, parts = validate_oauth_url(url, allow_query=True, allow_loopback=allow_loopback)
    _check_resolved_host(parts.hostname or "", parts.port, allow_loopback=allow_loopback)
    cls = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
    conn = cls(parts.hostname, parts.port, timeout=max(1.0, min(60.0, float(timeout))))
    target = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    req_headers = {"Accept": "application/json", "User-Agent": "Akatikito-MCP-OAuth/1.0"}
    if headers:
        req_headers.update(headers)
    response = None
    try:
        conn.request(method, target, body=body, headers=req_headers)
        response = conn.getresponse()
        if 300 <= response.status < 400:
            raise MCPOAuthError("Απορρίφθηκε ανακατεύθυνση (redirect) κατά το OAuth MCP.")
        raw = response.read(MAX_OAUTH_BODY + 1)
        if len(raw) > MAX_OAUTH_BODY:
            raise MCPOAuthError("Πολύ μεγάλη απάντηση από OAuth MCP server.")
        hdrs = {k.casefold(): v for k, v in response.getheaders()}
        return response.status, hdrs, raw
    except MCPOAuthError:
        raise
    except (OSError, http.client.HTTPException, TimeoutError) as exc:
        raise MCPOAuthError(f"Αποτυχία δικτύου OAuth MCP: {type(exc).__name__}.") from None
    finally:
        if response is not None:
            with contextlib.suppress(OSError):
                response.close()
        with contextlib.suppress(OSError):
            conn.close()


def parse_www_authenticate(header: str) -> dict[str, str]:
    """Extract key/value parameters from an HTTP WWW-Authenticate Bearer header."""
    if not header:
        return {}
    out: dict[str, str] = {}
    for m in _AUTH_PARAM_RE.finditer(header):
        key = m.group(1).casefold()
        val = m.group(2) if m.group(2) is not None else (m.group(3) or "")
        out[key] = val.strip()
    return out


def _fetch_json_metadata(url: str, *, timeout: float = 15.0, allow_loopback: bool = True) -> dict[str, Any] | None:
    try:
        status, _, raw = _http_exchange("GET", url, timeout=timeout, allow_loopback=allow_loopback)
    except MCPOAuthError:
        return None
    if status != 200:
        return None
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, UnicodeError):
        return None
    return data if isinstance(data, dict) else None


def _protected_resource_candidates(mcp_url: str, hint_url: str, *, allow_loopback: bool) -> list[str]:
    _, parts = validate_oauth_url(mcp_url, allow_loopback=allow_loopback)
    origin = _origin(parts)
    path = parts.path.rstrip("/")
    cands: list[str] = []
    if hint_url:
        validate_oauth_url(hint_url, allow_loopback=allow_loopback)
        cands.append(hint_url)
    if path:
        cands.append(f"{origin}/.well-known/oauth-protected-resource{path}")
    cands.append(f"{origin}/.well-known/oauth-protected-resource")
    return list(dict.fromkeys(cands))


def _auth_server_candidates(issuer: str, *, allow_loopback: bool) -> list[str]:
    clean = issuer.rstrip("/")
    _, parts = validate_oauth_url(clean, allow_loopback=allow_loopback)
    origin = _origin(parts)
    path = parts.path.rstrip("/")
    cands: list[str] = []
    if path:
        cands.append(f"{origin}/.well-known/oauth-authorization-server{path}")
        cands.append(f"{origin}/.well-known/openid-configuration{path}")
        cands.append(f"{clean}/.well-known/openid-configuration")
    else:
        cands.append(f"{origin}/.well-known/oauth-authorization-server")
        cands.append(f"{origin}/.well-known/openid-configuration")
    return list(dict.fromkeys(cands))


def _probe_www_authenticate(mcp_url: str, timeout: float, *, allow_loopback: bool) -> dict[str, str]:
    try:
        status, hdrs, _ = _http_exchange("GET", mcp_url, timeout=timeout, allow_loopback=allow_loopback)
    except MCPOAuthError:
        return {}
    if status == 401 and hdrs.get("www-authenticate"):
        return parse_www_authenticate(hdrs["www-authenticate"])
    return {}


def _clean_scopes(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for s in raw:
        if isinstance(s, str):
            val = s.strip()
            if val and len(val) <= 128 and _SAFE_SCOPE_RE.fullmatch(val):
                out.append(val)
    return out


def _sanitize_scope_str(raw: str) -> str:
    clean = " ".join(str(raw or "").split())
    if not clean or len(clean) > 512 or not _SAFE_SCOPE_RE.fullmatch(clean):
        return ""
    return clean


def _resolve_protected_resource(
    canonical_url: str, parts: SplitResult, hint_url: str, timeout: float, *, allow_loopback: bool
) -> tuple[str, str, list[str]]:
    prm: dict[str, Any] | None = None
    for cand in _protected_resource_candidates(canonical_url, hint_url, allow_loopback=allow_loopback):
        prm = _fetch_json_metadata(cand, timeout=timeout, allow_loopback=allow_loopback)
        if prm:
            break
    resource = canonical_url
    issuer = _origin(parts)
    scopes_supported: list[str] = []
    if prm:
        if isinstance(prm.get("resource"), str) and prm["resource"].strip():
            cand_res, _ = validate_oauth_url(prm["resource"].strip(), allow_loopback=allow_loopback)
            if not _resource_matches_url(cand_res, canonical_url):
                raise MCPOAuthError("Το resource στα OAuth metadata δεν ταιριάζει με τη διεύθυνση του MCP server.")
            resource = cand_res
        servers = prm.get("authorization_servers")
        if isinstance(servers, list) and servers and isinstance(servers[0], str):
            issuer, _ = validate_oauth_url(servers[0].strip(), allow_loopback=allow_loopback)
        scopes_supported = _clean_scopes(prm.get("scopes_supported"))
    return resource, issuer, scopes_supported


def _resolve_auth_server(issuer: str, timeout: float, *, allow_loopback: bool) -> dict[str, Any]:
    for cand in _auth_server_candidates(issuer, allow_loopback=allow_loopback):
        asm = _fetch_json_metadata(cand, timeout=timeout, allow_loopback=allow_loopback)
        if asm and asm.get("authorization_endpoint") and asm.get("token_endpoint"):
            returned_issuer = str(asm.get("issuer") or "").strip()
            if returned_issuer and not _issuer_matches(returned_issuer, issuer):
                raise MCPOAuthError("Ασυμφωνία issuer στα OAuth metadata (πιθανό mix-up attack).")
            return asm
    raise MCPOAuthError("Ο MCP server δεν εκθέτει έγκυρα OAuth 2.1 metadata (discovery).")


def discover_oauth(mcp_url: str, *, timeout: float = 15.0) -> OAuthMetadata:
    """Discover OAuth 2.1 endpoints for an MCP server via RFC 9728 + RFC 8414 / OIDC."""
    canonical_url, parts = validate_oauth_url(mcp_url)
    allow_loopback = _is_loopback_host(parts.hostname or "")
    challenge = _probe_www_authenticate(canonical_url, timeout, allow_loopback=allow_loopback)
    resource, issuer, scopes_supported = _resolve_protected_resource(
        canonical_url, parts, challenge.get("resource_metadata", ""), timeout, allow_loopback=allow_loopback
    )
    asm = _resolve_auth_server(issuer, timeout, allow_loopback=allow_loopback)
    methods = asm.get("code_challenge_methods_supported")
    if isinstance(methods, list) and methods and "S256" not in methods:
        raise MCPOAuthError("Ο OAuth server δεν υποστηρίζει υποχρεωτικό PKCE S256.")

    auth_ep, _ = validate_oauth_url(str(asm["authorization_endpoint"]).strip(), allow_loopback=allow_loopback)
    token_ep, _ = validate_oauth_url(str(asm["token_endpoint"]).strip(), allow_loopback=allow_loopback)
    reg_raw = str(asm.get("registration_endpoint") or "").strip()
    reg_ep = validate_oauth_url(reg_raw, allow_loopback=allow_loopback)[0] if reg_raw else ""
    if not scopes_supported:
        scopes_supported = _clean_scopes(asm.get("scopes_supported"))
    suggested = _sanitize_scope_str(challenge.get("scope", "")) or (" ".join(scopes_supported[:8]) if scopes_supported else "")
    resolved_issuer = str(asm.get("issuer") or issuer).strip()
    return OAuthMetadata(
        resource=resource,
        issuer=resolved_issuer,
        authorization_endpoint=auth_ep,
        token_endpoint=token_ep,
        registration_endpoint=reg_ep,
        scopes_supported=tuple(scopes_supported[:32]),
        suggested_scope=suggested,
    )


def register_client(meta: OAuthMetadata, redirect_uri: str, *, timeout: float = 15.0, allow_loopback: bool = True) -> dict[str, str]:
    """Perform RFC 7591 Dynamic Client Registration for a public PKCE desktop client."""
    if not meta.registration_endpoint:
        raise MCPOAuthError("Ο server δεν υποστηρίζει Dynamic Client Registration. Συμπλήρωσε Client ID στις ρυθμίσεις OAuth.")
    payload = {
        "client_name": _CLIENT_NAME,
        "redirect_uris": [redirect_uri],
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
    }
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    status, _, body = _http_exchange(
        "POST",
        meta.registration_endpoint,
        headers={"Content-Type": "application/json"},
        body=raw,
        timeout=timeout,
        allow_loopback=allow_loopback,
    )
    if status not in (200, 201):
        raise MCPOAuthError(f"Αποτυχία Dynamic Client Registration (HTTP {status}).")
    try:
        data = json.loads(body.decode("utf-8-sig"))
    except (ValueError, UnicodeError) as exc:
        raise MCPOAuthError("Μη έγκυρη απάντηση από OAuth registration endpoint.") from exc
    client_id = str((data or {}).get("client_id") or "").strip()
    if not client_id or not _SAFE_CLIENT_ID_RE.fullmatch(client_id):
        raise MCPOAuthError("Το OAuth registration δεν επέστρεψε έγκυρο client_id.")
    out = {"client_id": client_id}
    client_secret = str((data or {}).get("client_secret") or "").strip()
    if client_secret:
        if not _SAFE_TOKEN_RE.fullmatch(client_secret):
            raise MCPOAuthError("Το OAuth registration επέστρεψε μη έγκυρο client_secret.")
        out["client_secret"] = client_secret
    return out


def pkce_pair() -> tuple[str, str]:
    """Generate RFC 7636 PKCE (code_verifier, S256 code_challenge)."""
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(48)).decode("ascii").rstrip("=")
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    return verifier, challenge


def validate_oauth_config(raw: Any) -> dict[str, str]:
    """Validate public OAuth settings stored inside mcp.json (never stores tokens or secrets)."""
    if not raw:
        return {}
    if not isinstance(raw, dict):
        raise ValueError("Μη έγκυρες ρυθμίσεις OAuth MCP.")
    out: dict[str, str] = {}
    client_id = str(raw.get("clientId") or "").strip()
    if client_id:
        if not _SAFE_CLIENT_ID_RE.fullmatch(client_id):
            raise ValueError("Μη έγκυρο OAuth Client ID.")
        out["clientId"] = client_id
    scopes = " ".join(str(raw.get("scopes") or "").split())
    if scopes:
        if len(scopes) > 512 or not _SAFE_SCOPE_RE.fullmatch(scopes):
            raise ValueError("Μη έγκυρα OAuth Scopes.")
        out["scopes"] = scopes
    return out


_CALLBACK_OK_HTML = (
    "<!doctype html><meta charset='utf-8'><title>Akatikito MCP OAuth</title>"
    "<body style='font-family:Segoe UI,sans-serif;background:#0f172a;color:#e2e8f0;padding:40px;text-align:center'>"
    "<h2>✅ Η σύνδεση OAuth ολοκληρώθηκε</h2>"
    "<p>Μπορείς να κλείσεις αυτή την καρτέλα και να επιστρέψεις στο Akatikito.</p></body>"
)
_CALLBACK_ERR_HTML = (
    "<!doctype html><meta charset='utf-8'><title>Akatikito MCP OAuth</title>"
    "<body style='font-family:Segoe UI,sans-serif;background:#0f172a;color:#fecaca;padding:40px;text-align:center'>"
    "<h2>❌ Η σύνδεση OAuth δεν ολοκληρώθηκε</h2>"
    "<p>Επίστρεψε στο Akatikito για λεπτομέρειες.</p></body>"
)


class _LoopbackCallback:
    """Ephemeral 127.0.0.1 callback server capturing a single OAuth authorization code."""

    def __init__(self, expected_state: str):
        self.expected_state = expected_state
        self.done = threading.Event()
        self.code = ""
        self.error = ""
        parent = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:
                return

            def _send_html(self, status: int, html: str) -> None:
                body = html.encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Frame-Options", "DENY")
                self.send_header("Referrer-Policy", "no-referrer")
                self.end_headers()
                with contextlib.suppress(OSError):
                    self.wfile.write(body)

            def do_GET(self) -> None:
                if parent.done.is_set():
                    self._send_html(409, _CALLBACK_ERR_HTML)
                    return
                parts = urlsplit(self.path)
                if parts.path != "/callback":
                    self._send_html(404, _CALLBACK_ERR_HTML)
                    return
                qs = parse_qs(parts.query, keep_blank_values=False)
                state = (qs.get("state") or [""])[0]
                if not state or not secrets.compare_digest(state, parent.expected_state):
                    parent.error = "Απορρίφθηκε callback OAuth με μη έγκυρο state."
                    parent.done.set()
                    self._send_html(400, _CALLBACK_ERR_HTML)
                    return
                if qs.get("error"):
                    raw_err = (qs.get("error") or ["access_denied"])[0]
                    err_code = raw_err if _SAFE_ERR_CODE_RE.fullmatch(raw_err) else "access_denied"
                    parent.error = f"Ο πάροχος OAuth απέρριψε τη σύνδεση ({err_code})."
                    parent.done.set()
                    self._send_html(400, _CALLBACK_ERR_HTML)
                    return
                code = (qs.get("code") or [""])[0].strip()
                if not code or len(code) > 2048 or any(ord(c) <= 32 or ord(c) > 126 for c in code):
                    parent.error = "Μη έγκυρος κωδικός εξουσιοδότησης (code) στο OAuth callback."
                    parent.done.set()
                    self._send_html(400, _CALLBACK_ERR_HTML)
                    return
                parent.code = code
                parent.done.set()
                self._send_html(200, _CALLBACK_OK_HTML)

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.redirect_uri = f"http://127.0.0.1:{self.server.server_port}/callback"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True, name="akatikito-mcp-oauth")

    def start(self) -> str:
        self.thread.start()
        return self.redirect_uri

    def wait(self, timeout: float, stopped: Callable[[], bool]) -> str:
        deadline = time.monotonic() + max(1.0, float(timeout))
        while not self.done.wait(0.05):
            if stopped():
                raise MCPOAuthError("Ο χρήστης ακύρωσε τη σύνδεση OAuth MCP.")
            if time.monotonic() > deadline:
                raise MCPOAuthError("Έληξε ο χρόνος αναμονής για την έγκριση OAuth στον browser.")
        if self.error:
            raise MCPOAuthError(self.error)
        return self.code

    def close(self) -> None:
        with contextlib.suppress(OSError):
            self.server.shutdown()
        with contextlib.suppress(OSError):
            self.server.server_close()
        self.thread.join(2.0)


def _validate_token_string(val: Any, label: str) -> str:
    if not isinstance(val, str) or not _SAFE_TOKEN_RE.fullmatch(val):
        raise MCPOAuthError(f"Μη έγκυρο {label} από τον OAuth server (απορρίφθηκαν control chars ή υπερβολικό μέγεθος).")
    return val


def _exchange_token(token_endpoint: str, form: dict[str, str], *, timeout: float = 15.0, allow_loopback: bool = True) -> dict[str, Any]:
    encoded = urlencode(form).encode("utf-8")
    status, _, raw = _http_exchange(
        "POST",
        token_endpoint,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        body=encoded,
        timeout=timeout,
        allow_loopback=allow_loopback,
    )
    if status != 200:
        raise MCPOAuthError(f"Αποτυχία ανταλλαγής OAuth token (HTTP {status}).")
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, UnicodeError) as exc:
        raise MCPOAuthError("Μη έγκυρη απόκριση OAuth token.") from exc
    if not isinstance(data, dict):
        raise MCPOAuthError("Ο OAuth server δεν επέστρεψε έγκυρο αντικείμενο token.")
    data["access_token"] = _validate_token_string(data.get("access_token"), "access_token")
    if data.get("refresh_token") is not None and str(data.get("refresh_token") or ""):
        data["refresh_token"] = _validate_token_string(data.get("refresh_token"), "refresh_token")
    return data


def _compute_expires_at(token_data: dict[str, Any], now: float) -> int:
    raw = token_data.get("expires_in")
    if isinstance(raw, (int, float)) and raw > 0:
        return int(now + min(float(raw), 365 * 86400))
    return 0


class MCPOAuthVault:
    """DPAPI-encrypted per-server OAuth token store (separate from mcp.json)."""

    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.lock = threading.RLock()

    def _load(self) -> dict[str, dict[str, Any]]:
        if not self.path.exists():
            return {}
        if self.path.stat().st_size > 512_000:
            raise MCPOAuthError("Πολύ μεγάλο αρχείο mcp_oauth.json.")
        data = json.loads(self.path.read_text(encoding="utf-8-sig"))
        tokens = data.get("tokens", {}) if isinstance(data, dict) else {}
        return tokens if isinstance(tokens, dict) else {}

    def _save(self, tokens: dict[str, dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"version": 1, "tokens": tokens}, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def save_record(self, server_name: str, record: dict[str, Any]) -> None:
        stored = {
            "issuer": str(record.get("issuer") or ""),
            "resource": str(record.get("resource") or ""),
            "token_endpoint": str(record.get("token_endpoint") or ""),
            "client_id": str(record.get("client_id") or ""),
            "scope": str(record.get("scope") or ""),
            "expires_at": int(record.get("expires_at") or 0),
            "updated_at": int(record.get("updated_at") or time.time()),
            "access_token": mask_secret(str(record.get("access_token") or "")),
        }
        if record.get("refresh_token"):
            stored["refresh_token"] = mask_secret(str(record["refresh_token"]))
        if record.get("client_secret"):
            stored["client_secret"] = mask_secret(str(record["client_secret"]))
        with self.lock:
            tokens = dict(self._load())
            tokens[server_name] = stored
            self._save(tokens)

    def get_record(self, server_name: str) -> dict[str, Any] | None:
        with self.lock:
            row = self._load().get(server_name)
        if not isinstance(row, dict):
            return None
        out = dict(row)
        for key in ("access_token", "refresh_token", "client_secret"):
            if out.get(key):
                out[key] = unmask_secret(str(out[key]))
        return out

    def delete(self, server_name: str) -> bool:
        with self.lock:
            tokens = dict(self._load())
            if server_name not in tokens:
                return False
            tokens.pop(server_name, None)
            self._save(tokens)
            return True

    def status(self, server_name: str, *, now: float | None = None) -> dict[str, Any]:
        with self.lock:
            row = self._load().get(server_name)
        if not isinstance(row, dict) or not row.get("access_token"):
            return {"authorized": False, "expired": False, "hasRefresh": False, "expiresAt": 0, "issuer": "", "scope": ""}
        ts = time.time() if now is None else now
        exp = int(row.get("expires_at") or 0)
        expired = bool(exp and exp <= ts)
        return {
            "authorized": True,
            "expired": expired,
            "hasRefresh": bool(row.get("refresh_token")),
            "expiresAt": exp,
            "issuer": str(row.get("issuer") or ""),
            "scope": str(row.get("scope") or ""),
        }

    def all_statuses(self) -> dict[str, dict[str, Any]]:
        with self.lock:
            names = list(self._load().keys())
        return {name: self.status(name) for name in names}

    def collect_secrets(self) -> list[str]:
        """Return plaintext OAuth secrets for centralized redaction (never exposed to UI/logs)."""
        out: list[str] = []
        with self.lock:
            try:
                rows = self._load().values()
            except (OSError, ValueError, MCPOAuthError):
                return []
        for row in rows:
            if not isinstance(row, dict):
                continue
            for key in ("access_token", "refresh_token", "client_secret"):
                raw = unmask_secret(str(row.get(key) or ""))
                if raw and len(raw) >= 6:
                    out.append(raw)
        return out

    def _refresh_record(self, server_name: str, rec: dict[str, Any], mcp_url: str, timeout: float) -> str:
        _, mcp_parts = validate_oauth_url(mcp_url)
        allow_loopback = _is_loopback_host(mcp_parts.hostname or "")
        refresh_tok = str(rec.get("refresh_token") or "").strip()
        token_ep = str(rec.get("token_endpoint") or "").strip()
        client_id = str(rec.get("client_id") or "").strip()
        if not refresh_tok or not token_ep or not client_id:
            raise MCPOAuthExpiredError("Η συνεδρία OAuth έληξε — πάτησε «🔐 Σύνδεση OAuth» για νέα σύνδεση.")
        validate_oauth_url(token_ep, allow_loopback=allow_loopback)
        form = {
            "grant_type": "refresh_token",
            "refresh_token": refresh_tok,
            "client_id": client_id,
            "resource": str(rec.get("resource") or mcp_url),
        }
        if rec.get("client_secret"):
            form["client_secret"] = str(rec["client_secret"])
        try:
            data = _exchange_token(token_ep, form, timeout=timeout, allow_loopback=allow_loopback)
        except MCPOAuthError as exc:
            raise MCPOAuthExpiredError("Η ανανέωση OAuth απέτυχε — πάτησε «🔐 Σύνδεση OAuth» για νέα σύνδεση.") from exc
        updated = dict(rec)
        updated["access_token"] = str(data["access_token"]).strip()
        new_rt = str(data.get("refresh_token") or "").strip()
        if new_rt:
            updated["refresh_token"] = new_rt
        new_scope = _sanitize_scope_str(str(data.get("scope") or ""))
        if new_scope:
            updated["scope"] = new_scope
        updated["expires_at"] = _compute_expires_at(data, time.time())
        updated["updated_at"] = int(time.time())
        self.save_record(server_name, updated)
        return updated["access_token"]

    def get_valid_access_token(
        self,
        server_name: str,
        mcp_url: str,
        *,
        force_refresh: bool = False,
        timeout: float = 15.0,
    ) -> tuple[str, bool]:
        """Return (access_token, was_refreshed); enforces resource-to-URL binding before use."""
        rec = self.get_record(server_name)
        if not rec or not rec.get("access_token"):
            raise MCPOAuthExpiredError("Δεν υπάρχει ενεργή σύνδεση OAuth — πάτησε «🔐 Σύνδεση OAuth».")
        bound_res = str(rec.get("resource") or "").strip()
        if not bound_res or not _resource_matches_url(bound_res, mcp_url):
            raise MCPOAuthExpiredError("Η διεύθυνση του MCP server άλλαξε — απαιτείται νέα σύνδεση OAuth.")
        exp = int(rec.get("expires_at") or 0)
        if not force_refresh and (exp == 0 or exp > time.time() + TOKEN_REFRESH_SKEW_SECONDS):
            return _validate_token_string(rec["access_token"], "access_token"), False
        return self._refresh_record(server_name, rec, mcp_url, timeout), True


def authorize_server(
    server_name: str,
    mcp_url: str,
    *,
    oauth_cfg: dict[str, Any] | None,
    vault: MCPOAuthVault,
    approve: Callable[[dict[str, Any]], bool],
    open_browser: Callable[[str], Any] | None = None,
    stopped: Callable[[], bool] = lambda: False,
    timeout: float = DEFAULT_OAUTH_TIMEOUT,
) -> dict[str, Any]:
    """Run full OAuth 2.1 PKCE S256 browser login with owner approval and DPAPI storage."""
    _, mcp_parts = validate_oauth_url(mcp_url)
    allow_loopback = _is_loopback_host(mcp_parts.hostname or "")
    cfg = validate_oauth_config(oauth_cfg)
    meta = discover_oauth(mcp_url)
    scope = cfg.get("scopes") or meta.suggested_scope
    auth_host = urlsplit(meta.authorization_endpoint).hostname or ""
    details = {
        "server": server_name,
        "mode": "oauth_login",
        "url": mcp_url,
        "issuer": meta.issuer,
        "authorization_host": auth_host,
        "scopes": scope or "(προεπιλογή server)",
    }
    if not approve(details):
        raise PermissionError("Ο χρήστης δεν ενέκρινε τη σύνδεση OAuth MCP.")

    state = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii").rstrip("=")
    verifier, challenge = pkce_pair()
    callback = _LoopbackCallback(state)
    try:
        redirect_uri = callback.start()
        client_id = cfg.get("clientId", "")
        client_secret = ""
        if not client_id:
            reg = register_client(meta, redirect_uri, allow_loopback=allow_loopback)
            client_id = reg["client_id"]
            client_secret = reg.get("client_secret", "")

        params = {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": state,
            "resource": meta.resource,
        }
        if scope:
            params["scope"] = scope
        sep = "&" if "?" in meta.authorization_endpoint else "?"
        auth_url = f"{meta.authorization_endpoint}{sep}{urlencode(params)}"
        launcher = open_browser or (lambda u: webbrowser.open(u, new=2))
        launcher(auth_url)

        code = callback.wait(timeout=timeout, stopped=stopped)
        form = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "client_id": client_id,
            "code_verifier": verifier,
            "resource": meta.resource,
        }
        if client_secret:
            form["client_secret"] = client_secret
        token_data = _exchange_token(meta.token_endpoint, form, allow_loopback=allow_loopback)
        now = time.time()
        record = {
            "issuer": meta.issuer,
            "resource": meta.resource,
            "token_endpoint": meta.token_endpoint,
            "client_id": client_id,
            "client_secret": client_secret,
            "scope": _sanitize_scope_str(str(token_data.get("scope") or scope)),
            "access_token": str(token_data["access_token"]).strip(),
            "refresh_token": str(token_data.get("refresh_token") or "").strip(),
            "expires_at": _compute_expires_at(token_data, now),
            "updated_at": int(now),
        }
        vault.save_record(server_name, record)
        return vault.status(server_name)
    finally:
        callback.close()
