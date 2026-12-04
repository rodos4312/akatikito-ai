"""Approval classification for complete commands, not a shell sandbox."""
from __future__ import annotations

import re
import shlex
from pathlib import Path, PureWindowsPath

DANGEROUS_PROGRAMS = {
    "del", "erase", "rd", "rmdir", "rm", "ri", "remove-item", "format",
    "format-volume", "clear-disk", "diskpart", "mkfs", "dd", "reg", "regedit",
    "shutdown", "restart-computer", "stop-computer", "taskkill", "stop-process",
    "bcdedit", "cipher", "takeown", "icacls", "cacls", "setx", "runas", "sudo",
    "schtasks", "sc", "net", "netsh", "wmic", "vssadmin", "chmod", "chown",
    "set-executionpolicy", "mklink", "iex", "invoke-expression",
}
SHELLS = {"cmd", "powershell", "pwsh", "bash", "sh", "wsl"}
DESTRUCTIVE_GIT = {"clean", "reset", "push", "rebase", "restore", "prune", "rm",
                   "filter-branch", "filter-repo", "update-ref"}
SAFE_READONLY_PROGRAMS = {
    "dir", "ls", "pwd", "type", "findstr", "where",
    "get-childitem", "get-content", "select-string", "test-path", "get-item", "measure-object",
}


def _program(token):
    name = token.strip("\"'").replace("\\", "/").rsplit("/", 1)[-1].casefold()
    for suffix in (".exe", ".cmd", ".bat", ".ps1"):
        if name.endswith(suffix):
            return name[:-len(suffix)]
    return name


def _check_resolved_outside(value: str, root, allow_external: bool, allow_env_read: bool) -> bool:
    from .command_danger import _is_env_target, resolve_command_path
    from .file_safety import is_sensitive_path

    try:
        resolved = resolve_command_path(value, root)
    except (OSError, ValueError):
        return True
    if root is not None and resolved.is_relative_to(Path(root).resolve()):
        return allow_external and _is_env_target(value) and not allow_env_read
    if not allow_external:
        return True
    if allow_env_read and _is_env_target(value):
        return False
    return is_sensitive_path(resolved) is not None


def _outside(argument, root, *, allow_external: bool = False, allow_env_read: bool = False):
    value = argument.strip("\"'")
    if "=" in value and value.startswith("-"):
        value = value.split("=", 1)[1].strip("\"'")
    has_dotdot = ".." in value.replace("\\", "/").split("/")
    if has_dotdot and not allow_external:
        return True
    path, win = Path(value), PureWindowsPath(value)
    if value.startswith("\\") or (win.drive and not win.is_absolute()):
        return True
    is_abs = value.startswith("/") or path.is_absolute() or win.is_absolute()
    if not is_abs and not has_dotdot:
        from .command_danger import _is_env_target
        return allow_external and _is_env_target(value) and not allow_env_read
    if root is None and not allow_external:
        return value.startswith("/")
    return _check_resolved_outside(value, root, allow_external, allow_env_read)


_DANGEROUS_GIT_FLAGS: dict[str, set[str]] = {
    "checkout": {".", "--", "-f", "--force", "-b"},
    "stash": {"drop", "clear", "pop"},
    "switch": {"-c", "-f", "--force", "--discard-changes"},
    "branch": {"-d", "-f", "-m", "--delete", "--force", "--move"},
    "worktree": {"remove"},
    "reflog": {"expire", "delete"},
}


def _checkout_targets_existing_path(raw_args: list[str], root) -> bool:
    if root is None:
        return False
    base = Path(root)
    for arg in raw_args:
        if not arg or arg.startswith("-"):
            continue
        try:
            if (base / arg).exists():
                return True
        except OSError:
            continue
    return False


def _git_is_dangerous_verb(verb: str, flags: list[str], raw_args: list[str] | None = None, root=None) -> bool:
    if verb in DESTRUCTIVE_GIT:
        return True
    flagged = _DANGEROUS_GIT_FLAGS.get(verb)
    if flagged and any(a in flagged for a in flags):
        return True
    if verb == "checkout" and _checkout_targets_existing_path(raw_args or [], root):
        return True
    return verb == "gc" and any(a.startswith("--prune") for a in flags)


def _git_risk(arguments, root=None):
    # -C changes directory, whereas -c can execute configured helpers/aliases.
    if any(a == "-c" or (a.startswith("-c") and len(a) > 2) or a in ("--config-env", "--exec-path")
           or a.startswith(("--config-env=", "--exec-path=")) for a in arguments):
        return "dangerous"
    rest = list(arguments)
    unknown = False
    while rest and rest[0].startswith("-"):
        option = rest.pop(0)
        if option in ("-C", "--git-dir", "--work-tree", "--namespace") and rest:
            rest.pop(0)
        elif option.startswith(("--git-dir=", "--work-tree=", "--namespace=")) or option in ("--no-pager", "--no-optional-locks"):
            continue
        else:
            unknown = True
    if not rest:
        return "normal"
    verb, raw_rest = rest[0].casefold(), rest[1:]
    flags = [a.casefold() for a in raw_rest]
    if _git_is_dangerous_verb(verb, flags, raw_rest, root):
        return "dangerous"
    if not unknown and verb in ("status", "log", "ls-files", "show", "diff") and not any(
            a.startswith(("--output", "--exec", "--ext-diff", "--textconv")) for a in flags):
        return "safe"
    return "normal"


def _split_command_groups(canonical: str) -> list[list[str]] | None:
    try:
        lexer = shlex.shlex(canonical, posix=False, punctuation_chars="&|;<>")
        lexer.whitespace_split = True
        lexer.commenters = ""
        tokens = [p.strip("\"'") for p in lexer]
    except ValueError:
        return None
    groups, group = [], []
    for token in tokens:
        if token and set(token) <= set("&|;<>"):
            if group:
                groups.append(group)
            group = []
        else:
            group.append(token)
    if group:
        groups.append(group)
    return groups


def _group_is_dangerous(words: list[str], root, *, allow_external: bool = False, raw_command: str = "") -> bool:
    from .command_danger import is_env_read_only_group

    program, args = _program(words[0]), [p.casefold() for p in words[1:]]
    if program in DANGEROUS_PROGRAMS or (program in SHELLS and args):
        return True
    env_read_ok = allow_external and is_env_read_only_group(words, raw_command)
    if any(_outside(p, root, allow_external=allow_external, allow_env_read=env_read_ok) for p in words[1:]):
        return True
    if program == "git" and _git_risk(words[1:], root) == "dangerous":
        return True
    if program in ("pip", "pip3", "npm", "pnpm", "yarn") and any(a in ("uninstall", "remove", "rm", "publish") for a in args):
        return True
    if program in ("python", "python3", "py") and args[:2] == ["-m", "pip"] and args[2:3] in (["uninstall"], ["remove"]):
        return True
    return program == "robocopy" and "/mir" in args


def _single_command_risk(words: list[str]) -> str:
    literal = words[0].replace("\\", "/").rsplit("/", 1)[-1].casefold()
    program, args = _program(words[0]), [p.casefold() for p in words[1:]]
    if literal.endswith((".cmd", ".bat", ".ps1")):
        return "normal"
    if program == "git":
        return _git_risk(words[1:])
    if program in ("python", "python3", "py"):
        if args[:1] == ["-b"]:
            args = args[1:]
        if args == ["--version"] or args[:2] in (["-m", "pytest"], ["-m", "unittest"]) or args[:3] == ["-m", "pip", "list"]:
            return "safe"
    if program == "node" and (args == ["--version"] or (len(args) == 2 and args[0] == "--check")):
        return "safe"
    if program in ("pip", "pip3") and args and args[0] in ("list", "show", "check"):
        return "safe"
    if program in SAFE_READONLY_PROGRAMS and not any(a.startswith(("-exec", "--exec")) for a in args):
        return "safe"
    return "normal"


def command_risk(command, root=None, *, allow_external: bool = False):
    """Destructive commands never inherit autonomous or permanent permission."""
    text = str(command or "").strip()
    if not text or len(text) > 8192:
        return "dangerous"
    canonical = text.replace("^", "")
    from .command_danger import is_hardline_dangerous, matches_meu_danger, touches_env_unsafely

    if is_hardline_dangerous(canonical) or matches_meu_danger(canonical):
        return "dangerous"
    if re.search(r"(?:^|[\s;&|])(?:del|erase|rd|rmdir|rm|ri|remove-item|format|reg|shutdown)(?:\s|/|$)", canonical, re.I):
        return "dangerous"
    if re.search(r"(?:curl|wget|iwr|irm|invoke-webrequest|invoke-restmethod).*\|.*(?:sh|bash|powershell|pwsh|iex|python|node)", canonical, re.I):
        return "dangerous"
    groups = _split_command_groups(canonical)
    if groups is None:
        return "dangerous"
    if touches_env_unsafely(groups, text):
        return "dangerous"
    if any(_group_is_dangerous(words, root, allow_external=allow_external, raw_command=text) for words in groups):
        return "dangerous"
    if len(groups) != 1 or any(c in text for c in "&|;<>\r\n$%^" + chr(96)):
        return "normal"
    return _single_command_risk(groups[0])
