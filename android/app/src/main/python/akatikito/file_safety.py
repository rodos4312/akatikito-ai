"""Sensitive-path safety guards (Hermes-style: allow normal user folders, never system/secrets)."""
from __future__ import annotations

from pathlib import Path
import os

_LIVE_APP_ROOT = Path(__file__).resolve().parents[1]
_SENSITIVE_FILENAMES = frozenset({
    ".env", "id_rsa", "id_ed25519", "id_dsa", "id_ecdsa",
    "credentials.json", ".npmrc", ".pypirc", ".netrc",
})
_SENSITIVE_PREFIXES = (".env.", "credentials.", "secrets.")
_SENSITIVE_EXTS = frozenset({".pem", ".key", ".p12", ".pfx", ".kdbx", ".jks"})
_SENSITIVE_PARTS = frozenset({".ssh", ".gnupg", ".aws", ".azure", ".kube", "1password"})


def _system_prefixes() -> tuple[Path, ...]:
    if os.name == "nt":
        win_dir = Path(os.environ.get("WINDIR") or r"C:\Windows")
        prog_files = Path(os.environ.get("ProgramFiles") or r"C:\Program Files")
        prog_x86 = Path(os.environ.get("ProgramFiles(x86)") or r"C:\Program Files (x86)")
        prog_data = Path(os.environ.get("ProgramData") or r"C:\ProgramData") / "Microsoft"
        return tuple(p.resolve() for p in (win_dir, prog_files, prog_x86, prog_data))
    return tuple(Path(p).resolve() for p in ("/etc", "/usr", "/bin", "/sbin", "/boot", "/dev", "/proc", "/sys", "/System"))


def requires_owner_confirmation(path: str | Path) -> str | None:
    """Return a prompt reason if *path* is `.ssh/config` (non-secret but sensitive); else None."""
    try:
        resolved = Path(path).expanduser().resolve()
    except (OSError, ValueError):
        return None
    parts = [p.casefold() for p in resolved.parts]
    if resolved.name.casefold() == "config" and ".ssh" in parts[:-1]:
        return "Ρυθμίσεις SSH (~/.ssh/config)"
    return None


def is_sensitive_path(path: str | Path) -> str | None:
    """Return a Greek refusal message if *path* hits live app source, OS dirs, or credentials; else None."""
    try:
        resolved = Path(path).expanduser().resolve()
    except (OSError, ValueError):
        return "ΑΠΟΡΡΙΨΗ: μη έγκυρη διαδρομή αρχείου."
    if resolved == _LIVE_APP_ROOT or _LIVE_APP_ROOT in resolved.parents:
        return "Η εφαρμογή αλλάζει μόνο μέσω Αυτοαναβάθμισης, σε ελεγμένο αντίγραφο."
    for sys_dir in _system_prefixes():
        if resolved == sys_dir or sys_dir in resolved.parents:
            return f"ΑΠΟΡΡΙΨΗ: προστατευμένος φάκελος συστήματος ({sys_dir})."
    name = resolved.name.casefold()
    if name in _SENSITIVE_FILENAMES or name.startswith(_SENSITIVE_PREFIXES) or resolved.suffix.casefold() in _SENSITIVE_EXTS:
        return f"ΑΠΟΡΡΙΨΗ: προστατευμένο αρχείο κλειδιών/μυστικών ({resolved.name})."
    if requires_owner_confirmation(resolved) is not None:
        return None
    for part in resolved.parts:
        if part.casefold() in _SENSITIVE_PARTS:
            return f"ΑΠΟΡΡΙΨΗ: προστατευμένος φάκελος διαπιστευτηρίων ({part})."
    return None
