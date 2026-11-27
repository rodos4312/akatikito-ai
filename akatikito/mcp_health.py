"""MCP server health checks, telemetry tracking, and safe approved-only auto-reconnect.

Safety invariants:
- Reconnect happens ONLY when the stored config still matches its owner-approved hash.
- A mutating (non read-only) tool call is never replayed after a lost connection or expired session.
- A user Stop never triggers a reconnect; JSON-RPC application errors from a live server never trigger one.
- Every error surfaced to state/UI is redacted from API keys and OAuth tokens.
"""
from __future__ import annotations

import time
from typing import Any

from .redact import collect_user_secrets, redact_all


def sanitize_health_error(hub, exc: BaseException | str) -> str:
    """Redact API keys and OAuth tokens before surfacing any MCP error into state/UI."""
    extra = list(collect_user_secrets())
    vault = getattr(hub, "oauth", None)
    if vault is not None:
        extra.extend(vault.collect_secrets())
    cleaned = redact_all(str(exc or ""), extra_secrets=extra)
    return " ".join(cleaned.split())[:220]


def set_health(hub, name: str, state: str, *, latency_ms: int | None = None, error: str = "") -> dict[str, Any]:
    row = {
        "state": state,
        "latencyMs": latency_ms,
        "checkedAt": round(time.time(), 2),
        "lastError": str(error or "")[:220],
    }
    hub.health_state[name] = row
    return dict(row)


def is_config_approved(cfg: Any, digest_fn) -> bool:
    return bool(isinstance(cfg, dict) and cfg.get("approvedHash") and cfg.get("approvedHash") == digest_fn(cfg))


def safe_auto_reconnect(hub, server_name: str, *, is_auth_error: bool, stopped, digest_fn, manual: bool = False) -> bool:
    """Reconnect ONLY when the stored config exactly matches approvedHash (tampered configs are never trusted)."""
    cfg = hub.configured().get(server_name)
    if not is_config_approved(cfg, digest_fn):
        set_health(hub, server_name, "needs_reapproval", error="Οι ρυθμίσεις άλλαξαν — απαιτείται νέα έγκριση.")
        return False
    if is_auth_error:
        if cfg.get("authMode") != "oauth":
            return False
        hub.oauth.get_valid_access_token(server_name, str(cfg.get("url") or ""), force_refresh=True)
    elif not (manual or cfg.get("autoConnect")):
        return False
    hub.connect(server_name, lambda _d: True, stopped=stopped)
    return True


def _non_retry_write_notice(is_auth_error: bool) -> str:
    cause = "Η συνεδρία OAuth του MCP έληξε και ανανεώθηκε αυτόματα" if is_auth_error else (
        "Η σύνδεση με τον MCP server χάθηκε και αποκαταστάθηκε αυτόματα"
    )
    return f"ΣΦΑΛΜΑ: {cause}, αλλά η ενέργεια εγγραφής δεν επαναλήφθηκε για ασφάλεια. Ξαναδοκίμασε αν χρειάζεται."


def _recover_call(hub, server_name: str, request_fn, *, is_mutating: bool, is_auth_error: bool, stopped, digest_fn):
    """Reconnect (approved only) after a failed call; replay is allowed for read-only requests alone."""
    from .mcp_oauth import MCPOAuthExpiredError

    try:
        reconnected = safe_auto_reconnect(hub, server_name, is_auth_error=is_auth_error, stopped=stopped, digest_fn=digest_fn)
    except MCPOAuthExpiredError as exc:
        msg = sanitize_health_error(hub, exc)
        hub.auto_warnings[server_name] = [msg]
        set_health(hub, server_name, "auth_expired", error=msg)
        raise
    if not reconnected:
        return None
    if is_mutating:
        return _non_retry_write_notice(is_auth_error)
    return request_fn(hub.servers[server_name])


def execute_with_reconnect(hub, server_name: str, request_fn, *, is_mutating: bool, stopped, digest_fn):
    """Run an MCP request with pre-flight approved reconnect and safe in-flight recovery."""
    from .mcp_client import MCPError, RPCError
    from .mcp_http import AuthExpiredError, SessionExpiredError

    cfg = hub.configured().get(server_name)
    client = hub.servers.get(server_name)
    if (client is None or not client.is_alive()) and is_config_approved(cfg, digest_fn) and cfg.get("autoConnect"):
        # Pre-flight: nothing was sent yet, so reconnecting is safe even before an approved write tool.
        safe_auto_reconnect(hub, server_name, is_auth_error=False, stopped=stopped, digest_fn=digest_fn)

    try:
        return request_fn(hub.servers[server_name])
    except RPCError:
        raise  # Application errors from a live server never trigger a reconnect.
    except AuthExpiredError:
        recovered = _recover_call(
            hub, server_name, request_fn, is_mutating=is_mutating, is_auth_error=True, stopped=stopped, digest_fn=digest_fn
        )
        if recovered is None:
            raise
        return recovered
    except (SessionExpiredError, TimeoutError, MCPError) as exc:
        if stopped() or isinstance(exc, TimeoutError):
            set_health(hub, server_name, "degraded", error=sanitize_health_error(hub, exc))
            raise
        cur = hub.servers.get(server_name)
        if not (isinstance(exc, SessionExpiredError) or cur is None or not cur.is_alive()):
            set_health(hub, server_name, "degraded", error=sanitize_health_error(hub, exc))
            raise
        recovered = _recover_call(
            hub, server_name, request_fn, is_mutating=is_mutating, is_auth_error=False, stopped=stopped, digest_fn=digest_fn
        )
        if recovered is None:
            if hub.health_state.get(server_name, {}).get("state") != "needs_reapproval":
                set_health(hub, server_name, "disconnected", error=sanitize_health_error(hub, exc))
            raise
        return recovered


def _recover_and_ping(hub, name: str, *, is_auth: bool, stopped, digest_fn, manual: bool) -> dict[str, Any] | None:
    if not safe_auto_reconnect(hub, name, is_auth_error=is_auth, stopped=stopped, digest_fn=digest_fn, manual=manual):
        return None
    latency = hub.servers[name].ping(timeout=4.0)
    hub.auto_warnings.pop(name, None)
    return set_health(hub, name, "healthy", latency_ms=latency)


def _probe_live(hub, name: str, client, *, can_recover: bool, stopped, digest_fn, manual: bool) -> dict[str, Any]:
    from .mcp_client import MCPError
    from .mcp_http import AuthExpiredError, SessionExpiredError

    try:
        latency = client.ping(timeout=4.0)
    except AuthExpiredError:
        row = _recover_and_ping(hub, name, is_auth=True, stopped=stopped, digest_fn=digest_fn, manual=manual)
        return row or set_health(hub, name, "auth_expired", error="Απαιτείται νέα πιστοποίηση (401).")
    except (SessionExpiredError, TimeoutError, MCPError, OSError):
        row = _recover_and_ping(hub, name, is_auth=False, stopped=stopped, digest_fn=digest_fn, manual=manual) if can_recover else None
        if row is not None:
            return row
        raise
    hub.auto_warnings.pop(name, None)
    return set_health(hub, name, "healthy", latency_ms=latency)


def probe_server(hub, name: str, *, auto_reconnect: bool, stopped, digest_fn, manual: bool = False) -> dict[str, Any]:
    """Ping one MCP server; optionally recover approved dead/expired sessions (manual = owner clicked reconnect)."""
    from .mcp_client import MCPError
    from .mcp_oauth import MCPOAuthExpiredError

    cfg = hub.configured().get(name)
    if not isinstance(cfg, dict):
        raise ValueError("Άγνωστος MCP server.")
    if not is_config_approved(cfg, digest_fn):
        msg = "Οι ρυθμίσεις του MCP άλλαξαν — χρειάζεται νέα έγκριση από εσένα."
        hub.auto_warnings[name] = [msg]
        return set_health(hub, name, "needs_reapproval", error=msg)

    can_recover = bool(auto_reconnect and (manual or cfg.get("autoConnect")))
    client = hub.servers.get(name)
    try:
        if client is None or not client.is_alive():
            row = _recover_and_ping(hub, name, is_auth=False, stopped=stopped, digest_fn=digest_fn, manual=manual) if can_recover else None
            return row or set_health(hub, name, "disconnected", error="Ο MCP server είναι αποσυνδεδεμένος.")
        return _probe_live(hub, name, client, can_recover=can_recover, stopped=stopped, digest_fn=digest_fn, manual=manual)
    except MCPOAuthExpiredError as exc:
        msg = sanitize_health_error(hub, exc)
        hub.auto_warnings[name] = [msg]
        return set_health(hub, name, "auth_expired", error=msg)
    except (MCPError, TimeoutError, OSError, ValueError) as exc:
        msg = sanitize_health_error(hub, exc)
        hub.auto_warnings[name] = [msg]
        return set_health(hub, name, "disconnected", error=msg)
