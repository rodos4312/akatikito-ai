"""Meu-style hardline and pattern-based terminal danger checks + safe .env read detection."""
from __future__ import annotations

import re
from pathlib import Path, PureWindowsPath

_HARDLINE_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Διαγραφή ρίζας συστήματος / home (rm -rf)", re.compile(
        r"(?:^|[\s;&|])rm\s+(?:-[a-z]*[rf][a-z]*\s+)+(?:~(?:/|\s|$)|/(?:\*|\s|$)|/\.\.)", re.I)),
    ("Μαζική αναδρομική διαγραφή ρίζας (del/rd/rmdir)", re.compile(
        r"(?:^|[\s;&|])(?:del|erase|rd|rmdir)\s+[^\n]*(?:/s\s+(?:[a-z]:\\(?:\s|$|\*)|\\(?:\s|$))|(?:[a-z]:\\(?:\s|$)|~)(?:\*|\s)*$)", re.I)),
    ("Αναδρομική διαγραφή home/δίσκου (Remove-Item)", re.compile(
        r"\b(?:remove-item|ri)\b[^\n]*(?:-recurse|-r\b)[^\n]*(?:~|[a-z]:\\(?:\s|\"|'|$))", re.I)),
    ("Διαμόρφωση δίσκου / συστήματος αρχείων (format/mkfs/diskpart)", re.compile(
        r"(?:^|[\s;&|])(?:mkfs(?:\.[a-z0-9]+)?|diskpart|clear-disk|format-volume|fdisk|parted)(?:\s|$)|(?:^|[\s;&|])format\s+[a-z]:", re.I)),
    ("Εγγραφή block device (dd of=/dev/...)", re.compile(
        r"\bdd\b[^\n]*\bof=/dev/(?:sd|hd|nvme|vd|mmcblk|disk)", re.I)),
    ("Fork bomb", re.compile(r":\(\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;?\s*:", re.I)),
    ("Τερματισμός / επανεκκίνηση συστήματος", re.compile(
        r"(?:^|[\s;&|])(?:shutdown|reboot|halt|poweroff|stop-computer|restart-computer)(?:\s|$)", re.I)),
)

_MEU_DANGER_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Κατέβασμα και άμεση εκτέλεση από subshell ($(curl/wget))", re.compile(
        r"(?:\$\(|`)[^)`]*(?:curl|wget|iwr|irm|invoke-webrequest|invoke-restmethod)", re.I)),
    ("Μετατροπή και διοχέτευση σε shell (| tr | sh)", re.compile(
        r"\|\s*(?:tr|base64|sed|awk)\b[^|]*\|\s*(?:sh|bash|zsh|pwsh|powershell|python|node)\b", re.I)),
    ("Αναβάθμιση σε root shell (sudo -s/-i/su)", re.compile(
        r"(?:^|[\s;&|])sudo\s+(?:-[a-z]*[si][a-z]*(?:\s|$)|su(?:\s|$))", re.I)),
    ("Διαγραφή μέσω find (-delete)", re.compile(r"\bfind\b[^\n]*\s-delete(?:\s|$)", re.I)),
    ("Αναδρομική χαλάρωση δικαιωμάτων (chmod -R 777)", re.compile(
        r"\bchmod\b[^\n]*(?:-R\b|--recursive\b)[^\n]*\b0?777\b", re.I)),
    ("Καταστροφική εντολή rd/rmdir χωρίς κενό (rd/s/q)", re.compile(
        r"(?:^|[\s;&|])(?:rd|rmdir)/(?:s|q)(?:/(?:s|q))?(?:\s|$)", re.I)),
    ("Εκτέλεση inline κώδικα shell (-c / -enc)", re.compile(
        r"(?:^|[\s;&|])(?:pwsh|powershell|bash|sh)\s+(?:-c|-enc|-encodedcommand)\s+", re.I)),
    ("Εγγραφή/εκτέλεση με git (clean/reset/push --force)", re.compile(
        r"(?:^|[\s;&|])(?:\"[^\"]*git(?:\.exe)?\"|git)(?:\s+(?:--no-pager|--bare|-C\s+\S+))*\s+"
        r"(?:reset\s+--hard|clean\s+-[a-z]*f|push\s+(?:[^\n]*\s)?(?:-f|--force)\b)", re.I)),
    ("Αλλαγή συστήματος / πακέτων σε προέκδοση (--pre / --break-system-packages)", re.compile(
        r"\bpip3?\b[^\n]*(?:--break-system-packages|--pre\b)", re.I)),
)

_ENV_READONLY_CMDS = frozenset({
    "type", "cat", "get-content", "gc", "head", "tail", "less", "more",
    "findstr", "select-string", "rg", "grep", "wc",
})


def is_hardline_dangerous(command: str) -> str | None:
    """Return Greek rejection reason if command is unrecoverable and must never run."""
    text = str(command or "").strip().replace("^", "")
    if not text:
        return None
    for reason, pat in _HARDLINE_RULES:
        if pat.search(text):
            return reason
    return None


def matches_meu_danger(canonical: str) -> str | None:
    """Return reason if canonical command matches Meu DANGEROUS pattern."""
    text = str(canonical or "").strip()
    if not text:
        return None
    for reason, pat in _MEU_DANGER_RULES:
        if pat.search(text):
            return reason
    return None


def _is_env_target(token: str) -> bool:
    clean = token.strip("\"'")
    if not clean or clean.startswith("-"):
        return False
    name = PureWindowsPath(clean.replace("\\", "/")).name.casefold()
    return name == ".env" or name.startswith(".env.")


def is_env_read_only_group(words: list[str], raw_command: str = "") -> bool:
    """Return True when a single command only reads .env without writes/pipes/subshells."""
    if not words or any(c in raw_command for c in ">|;&\r\n$`"):
        return False
    prog = words[0].strip("\"'").replace("\\", "/").rsplit("/", 1)[-1].casefold()
    for suf in (".exe", ".cmd", ".bat", ".ps1"):
        if prog.endswith(suf):
            prog = prog[:-len(suf)]
            break
    if prog not in _ENV_READONLY_CMDS:
        return False
    return any(_is_env_target(arg) for arg in words[1:])


def resolve_command_path(value: str, root) -> Path:
    """Resolve relative (including ..) or absolute argument paths consistently."""
    p = Path(value).expanduser()
    if root is not None and not (value.startswith("/") or p.is_absolute() or PureWindowsPath(value).is_absolute()):
        return (Path(root) / p).resolve()
    return p.resolve()


def touches_env_unsafely(groups: list[list[str]], raw_command: str) -> bool:
    """Return True if any group mentions .env outside a single plain read-only command."""
    if len(groups) == 1 and is_env_read_only_group(groups[0], raw_command):
        return False
    return any(_is_env_target(tok) for grp in groups for tok in grp)


def authorize_shell_command(ws, command: str) -> str | None:
    """Shared authorization gate for foreground run_command and background processes."""
    hardline = is_hardline_dangerous(command)
    if hardline:
        return f"ΑΠΟΡΡΙΨΗ [HARDLINE]: Ανεπανόρθωτη εντολή δεν εκτελείται ποτέ ({hardline})."
    allow_external = bool(getattr(ws, "allow_external_paths", False))
    if not allow_external and ".." in command.replace("\\", "/").split():
        return "ΑΠΟΡΡΙΨΗ: μην προσπαθείς να βγεις έξω από το project με '..'."
    from .approvals import DENIAL_BREAKER_ADDENDUM, command_risk

    guard = getattr(ws, "command_guard", None)
    risk = command_risk(command, ws.root, allow_external=allow_external)
    if guard is not None:
        if not guard(command, risk):
            msg = "ΑΠΟΡΡΙΨΗ [OWNER_DENIED]: Ο χρήστης δεν ενέκρινε την εντολή ή σταμάτησε την εργασία."
            if getattr(guard, "denial_breaker", lambda: False)():
                msg += "\n" + DENIAL_BREAKER_ADDENDUM
            return msg
    elif risk == "dangerous":
        return "ΑΠΟΡΡΙΨΗ [OWNER_DENIED]: Η επικίνδυνη εντολή χρειάζεται ρητή έγκριση στο παράθυρο."
    return None


