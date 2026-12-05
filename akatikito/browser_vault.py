"""Model-blind DPAPI-encrypted credential vault for safe browser_session autofill.

Secrets stored here are encrypted via `settings.mask_secret` (Windows DPAPI) and are
NEVER returned to the agent, logs, or transcripts. Domain pinning prevents filling
credentials on an unrelated or redirected origin.
"""
from __future__ import annotations

import json
import logging
import os
import re
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from .settings import DEFAULT_PATH, mask_secret, short_key, unmask_secret

_LOG = logging.getLogger(__name__)

BROWSER_VAULT_SPEC = {
    "type": "function",
    "function": {
        "name": "browser_vault",
        "description": (
            "Manage domain-pinned credentials safely (list/save/delete) without exposing secrets "
            "in chat output. Use browser_session(action='fill_secret', vault_id=...) to type "
            "a stored secret into the active page on the matching domain."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "save", "delete"]},
                "entry_id": {"type": "string", "description": "Vault entry ID (for delete or update)."},
                "domain": {"type": "string", "description": "Target hostname (e.g. github.com)."},
                "label": {"type": "string", "description": "Friendly name for the credential."},
                "username": {"type": "string", "description": "Account username or email."},
                "secret": {"type": "string", "description": "Password/token (stored DPAPI-encrypted, never echoed)."},
            },
            "required": ["action"],
            "additionalProperties": False,
        },
    },
}


def vault_path() -> Path:
    override = os.environ.get("AKATIKITO_VAULT_FILE", "").strip()
    return Path(override) if override else (DEFAULT_PATH.parent / "vault" / "browser_vault.json")


def _normalize_domain(domain_or_url: str) -> str:
    raw = str(domain_or_url or "").strip().lower()
    if "://" in raw:
        raw = (urlsplit(raw).hostname or "").lower()
    return raw.strip(".")


def domain_matches(pin: str, page_url: str) -> bool:
    """True only when `page_url` HTTPS host matches `pin` exactly or as a proper subdomain."""
    parts = urlsplit(str(page_url or ""))
    host = (parts.hostname or "").lower().rstrip(".")
    clean_pin = _normalize_domain(pin)
    if parts.scheme.lower() != "https" or not host or not clean_pin:
        return False
    return host == clean_pin or host.endswith("." + clean_pin)


def _load_entries() -> list[dict[str, str]]:
    path = vault_path()
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8") or "{}")
    except (OSError, json.JSONDecodeError):
        return []
    rows = data.get("entries") if isinstance(data, dict) else None
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def _save_entries(entries: list[dict[str, str]]) -> None:
    path = vault_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"version": 1, "entries": entries}, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError as exc:
        _LOG.debug("vault chmod skipped: %s", exc)


def resolve_secret_for_url(entry_id: str, page_url: str) -> str:
    """Decrypt a stored secret ONLY if `page_url` matches the pinned HTTPS domain."""
    clean_id = str(entry_id or "").strip()
    if not clean_id:
        raise ValueError("Λείπει το vault_id.")
    for row in _load_entries():
        if row.get("id") == clean_id:
            if not domain_matches(row.get("domain", ""), page_url):
                raise PermissionError(
                    f"ΑΠΟΡΡΙΨΗ: Το credential '{clean_id}' είναι κλειδωμένο στο domain {row.get('domain')} (όχι {page_url})."
                )
            plain = unmask_secret(row.get("secret", ""))
            if not plain:
                raise ValueError("Δεν αποκρυπτογραφήθηκε το αποθηκευμένο credential.")
            return plain
    raise ValueError(f"Δεν βρέθηκε vault entry με ID '{clean_id}'.")


def browser_vault_tool(
    ws,
    action: str,
    entry_id: str = "",
    domain: str = "",
    label: str = "",
    username: str = "",
    secret: str = "",
) -> str:
    act = str(action or "").strip().lower()
    entries = _load_entries()
    if act == "list":
        if not entries:
            return "Το Browser Vault είναι κενό."
        lines = ["Browser Vault (κρυπτογραφημένα credentials — οι κωδικοί δεν εμφανίζονται ποτέ):"]
        for row in entries:
            lines.append(
                f"- id={row.get('id')} · domain={row.get('domain')} · label={row.get('label', '')} · user={short_key(row.get('username', ''))}"
            )
        return "\n".join(lines)
    if act == "delete":
        kept = [r for r in entries if r.get("id") != entry_id]
        if len(kept) == len(entries):
            return f"ΣΦΑΛΜΑ: Δεν βρέθηκε credential '{entry_id}'."
        _save_entries(kept)
        return f"ΕΓΙΝΕ: Διαγράφηκε το credential '{entry_id}' από το Browser Vault."
    if act == "save":
        clean_dom = _normalize_domain(domain)
        if not clean_dom or not re.fullmatch(r"[a-z0-9.-]{3,120}", clean_dom) or not str(secret or "").strip():
            return "ΣΦΑΛΜΑ: Δώσε έγκυρο domain (π.χ. github.com) και μη κενό secret."
        eid = str(entry_id or "").strip() or uuid.uuid4().hex[:10]
        rec = {
            "id": eid,
            "domain": clean_dom,
            "label": str(label or clean_dom)[:80],
            "username": str(username or "")[:160],
            "secret": mask_secret(str(secret)),
        }
        _save_entries([r for r in entries if r.get("id") != eid] + [rec])
        return f"ΕΓΙΝΕ: Αποθηκεύτηκε κρυπτογραφημένα το credential id={eid} για HTTPS domain {clean_dom}."
    return f"ΣΦΑΛΜΑ: Άγνωστη ενέργεια vault '{action}'."
