"""Doctor check #24: MCP servers, OAuth vault consistency and safe orphan-token cleanup (read-only diagnosis)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_TITLE = "Εξωτερικοί MCP servers & OAuth"


def _read_servers(doc) -> dict[str, Any] | None:
    path = doc.data_dir / "mcp.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, UnicodeError):
        return None  # json_integrity already reports the corrupt file
    servers = data.get("servers", {}) if isinstance(data, dict) else {}
    return servers if isinstance(servers, dict) else {}


def _vault_statuses(doc) -> dict[str, dict[str, Any]]:
    from .mcp_oauth import MCPOAuthError, MCPOAuthVault

    try:
        return MCPOAuthVault(doc.data_dir / "mcp_oauth.json").all_statuses()
    except (OSError, ValueError, MCPOAuthError):
        return {}


def _findings(servers: dict[str, Any], vault: dict[str, dict[str, Any]]) -> dict[str, list[str]]:
    from .mcp_client import _config_digest

    out: dict[str, list[str]] = {"unapproved_auto": [], "login_needed": [], "expired": [], "orphans": []}
    for name, cfg in servers.items():
        if not isinstance(cfg, dict):
            continue
        if cfg.get("autoConnect") and cfg.get("approvedHash") != _config_digest(cfg):
            out["unapproved_auto"].append(name)
        if cfg.get("authMode") == "oauth":
            st = vault.get(name) or {}
            if not st.get("authorized"):
                out["login_needed"].append(name)
            elif st.get("expired") and not st.get("hasRefresh"):
                out["expired"].append(name)
    out["orphans"] = sorted(n for n in vault if n not in servers)
    return out


def check_mcp_servers(doc, make_item) -> dict[str, Any]:
    servers = _read_servers(doc)
    if servers is None:
        return make_item("mcp_servers", _TITLE, "warn", "Το mcp.json δεν διαβάζεται (δες τον έλεγχο JSON).")
    vault = _vault_statuses(doc)
    found = _findings(servers, vault)
    meta = {"servers": len(servers), "oauth_tokens": len(vault), **{k: v for k, v in found.items()}}
    notes: list[str] = []
    if found["unapproved_auto"]:
        notes.append("αυτόματη σύνδεση χωρίς έγκριση (άλλαξαν ρυθμίσεις): " + ", ".join(found["unapproved_auto"][:5]))
    if found["login_needed"]:
        notes.append("χρειάζονται σύνδεση OAuth: " + ", ".join(found["login_needed"][:5]))
    if found["expired"]:
        notes.append("ληγμένο OAuth token χωρίς refresh: " + ", ".join(found["expired"][:5]))
    if found["orphans"]:
        notes.append("ορφανά OAuth tokens χωρίς server: " + ", ".join(found["orphans"][:5]))
    if not notes:
        msg = (
            f"{len(servers)} MCP server(s) ρυθμισμένοι · {len(vault)} OAuth token(s) κρυπτογραφημένα (DPAPI)."
            if servers else "Δεν έχουν οριστεί εξωτερικοί MCP servers."
        )
        return make_item("mcp_servers", _TITLE, "ok", msg, meta=meta)
    fixable = bool(found["orphans"])
    return make_item(
        "mcp_servers", _TITLE, "warn", "Προσοχή — " + " · ".join(notes) + ".",
        fixable=fixable, fix_label="Καθαρισμός ορφανών OAuth tokens",
        fix_preview="Θα διαγράψει ΜΟΝΟ OAuth tokens από το mcp_oauth.json που δεν ανήκουν σε κανέναν ρυθμισμένο MCP server (με backup).",
        meta=meta,
    )


def fix_mcp_servers(doc, backup_fn) -> tuple[list[str], str]:
    """Remove ONLY orphan OAuth tokens (servers no longer configured); never touches configured servers."""
    from .mcp_oauth import MCPOAuthVault

    servers = _read_servers(doc) or {}
    path: Path = doc.data_dir / "mcp_oauth.json"
    vault = MCPOAuthVault(path)
    orphans = _findings(servers, _vault_statuses(doc))["orphans"]
    if orphans and path.is_file():
        backup_fn(path, "bak")
    removed = [name for name in orphans if vault.delete(name)]
    return ([str(path)] if removed else []), f"Διαγράφηκαν {len(removed)} ορφανά OAuth token(s) από το mcp_oauth.json."
