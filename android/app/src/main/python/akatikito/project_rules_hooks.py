"""Workspace-scoped Project Rules (`.agent/rules/*.md`) & Zero-Token Hooks (`.agent/hooks.json`).

1. Scoped Project Rules:
   - Discovers `.agent/rules/*.md` and `.akatikito/rules/*.md`.
   - Optional frontmatter `globs: *.py, src/**/*.ts` restricts a rule to turns mentioning or touching matching files;
     rules without `globs:` apply project-wide.
   - Framed strictly as project conventions (never overriding security/approval boundaries) and attached as
     turn metadata so `SYSTEM_PROMPT` KV-cache prefix stays byte-identical.
2. Zero-Token Post-Write Hooks:
   - Reads `.agent/hooks.json` (`{"post_write": [{"glob": "*.py", "command": "..."}]}`).
   - Enforces `authorize_shell_command` before running any hook command (5s timeout, `{file}` substitution).
   - Only injects output when a hook fails (0 extra tokens when clean).
"""
from __future__ import annotations

import fnmatch
import json
import shlex
import subprocess
from pathlib import Path
from typing import Any, Iterable

from .skills_guard import scan_skill_text
from .workspace import Workspace

MAX_RULES_CHARS = 3200
HOOK_TIMEOUT_SECONDS = 5.0


def _rule_dirs(root: Path) -> list[Path]:
    base = Path(root).resolve()
    return [d for d in (base / ".agent" / "rules", base / ".akatikito" / "rules") if d.is_dir()]


def _parse_rule_frontmatter(raw: str) -> tuple[list[str], str]:
    text = raw.lstrip("\ufeff")
    if not text.startswith("---\n"):
        return [], text.strip()
    end = text.find("\n---", 4)
    if end < 0:
        return [], text.strip()
    header = text[4:end]
    body = text[end + 4 :].lstrip("\r\n").strip()
    globs: list[str] = []
    for line in header.splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        if k.strip().casefold() in ("glob", "globs", "paths"):
            cleaned = v.strip().strip("[]")
            globs.extend(p.strip().strip("\"'") for p in cleaned.split(",") if p.strip())
    return globs, body


def _globs_match(globs: list[str], candidate_paths: list[str], prompt_text: str) -> bool:
    if not globs:
        return True
    low_prompt = prompt_text.casefold()
    for pat in globs:
        pat_low = pat.casefold()
        for rel in candidate_paths:
            rel_norm = rel.replace("\\", "/")
            if fnmatch.fnmatch(rel_norm.casefold(), pat_low) or fnmatch.fnmatch(Path(rel_norm).name.casefold(), pat_low):
                return True
        ext = pat_low.lstrip("*")
        if ext.startswith(".") and ext in low_prompt:
            return True
    return False


def list_project_rules_and_hooks(root: Path) -> dict[str, Any]:
    """Return summary metadata of active `.agent/rules/*.md` and `.agent/hooks.json` for the UI."""
    rules: list[dict[str, Any]] = []
    for rdir in _rule_dirs(root):
        for p in sorted(rdir.glob("*.md"))[:20]:
            try:
                globs, _ = _parse_rule_frontmatter(p.read_text(encoding="utf-8", errors="replace"))
                rules.append({"name": p.stem, "path": p.relative_to(Path(root).resolve()).as_posix(), "globs": globs})
            except OSError:
                continue
    hooks_path = Path(root).resolve() / ".agent" / "hooks.json"
    hooks: list[dict[str, str]] = []
    if hooks_path.is_file():
        try:
            data = json.loads(hooks_path.read_text(encoding="utf-8"))
            for item in (data.get("post_write") or []) if isinstance(data, dict) else []:
                if isinstance(item, dict) and item.get("command"):
                    hooks.append({"glob": str(item.get("glob") or "*"), "command": str(item["command"])[:120]})
        except (OSError, ValueError):
            hooks = []
    return {"rules": rules, "hooks": hooks}


def load_matching_project_rules(
    root: Path, prompt_text: str = "", active_paths: Iterable[str] = ()
) -> str:
    """Load safe, glob-matched `.agent/rules/*.md` blocks bounded to MAX_RULES_CHARS."""
    rdirs = _rule_dirs(root)
    if not rdirs:
        return ""
    cands = [str(p) for p in active_paths if str(p).strip()]
    selected: list[str] = []
    used = 0
    for rdir in rdirs:
        for p in sorted(rdir.glob("*.md"))[:16]:
            try:
                raw = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if scan_skill_text(p.stem, raw).verdict == "dangerous":
                continue
            globs, body = _parse_rule_frontmatter(raw)
            if not body or not _globs_match(globs, cands, prompt_text):
                continue
            budget = MAX_RULES_CHARS - used
            if budget <= 120:
                break
            chunk = body[:budget]
            used += len(chunk)
            scope = f" ({', '.join(globs)})" if globs else ""
            selected.append(f"### Rule: {p.stem}{scope}\n{chunk}")
    if not selected:
        return ""
    return "[ΚΑΝΟΝΕΣ PROJECT (.agent/rules)]\n" + "\n\n".join(selected)


def _substitute_hook_cmd(template: str, rel_path: str) -> str:
    quoted = shlex.quote(rel_path) if hasattr(shlex, "quote") else f'"{rel_path}"'
    return template.replace("{file}", quoted) if "{file}" in template else template


def _run_hook_command(ws: Workspace, pat: str, rel: str, cmd: str, env: dict[str, str]) -> str:
    from .command_danger import authorize_shell_command

    if authorize_shell_command(ws, cmd):
        return ""
    try:
        proc = subprocess.run(  # noqa: S602 — authorized via authorize_shell_command
            cmd,
            shell=True,
            cwd=str(ws.root),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=HOOK_TIMEOUT_SECONDS,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return f"Hook `{pat}` ({rel}): {exc}"
    if proc.returncode != 0:
        detail = ((proc.stderr or "") + "\n" + (proc.stdout or "")).strip()[:260]
        return f"Hook `{pat}` απέτυχε στο {rel} (rc={proc.returncode}): {detail}"
    return ""


def _match_hook_paths(paths: list[str], pat: str) -> list[str]:
    pat_low = pat.casefold()
    return [
        rel for rel in paths
        if fnmatch.fnmatch(rel.casefold(), pat_low) or fnmatch.fnmatch(Path(rel).name.casefold(), pat_low)
    ]


def run_post_write_hooks(ws: Workspace, rel_paths: Iterable[str]) -> list[str]:
    """Run owner-configured `.agent/hooks.json` post_write checks; return failure lines only (0 tokens when clean)."""
    hooks_file = Path(ws.root).resolve() / ".agent" / "hooks.json"
    if not hooks_file.is_file():
        return []
    try:
        cfg = json.loads(hooks_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    entries = (cfg.get("post_write") or []) if isinstance(cfg, dict) else []
    if not isinstance(entries, list) or not entries:
        return []

    from .toolchain_env import build_command_env

    env = build_command_env()
    issues: list[str] = []
    paths = [str(p).replace("\\", "/") for p in dict.fromkeys(rel_paths) if str(p).strip()][:6]
    for hook in entries[:6]:
        if not isinstance(hook, dict):
            continue
        pat = str(hook.get("glob") or "*").strip()
        tmpl = str(hook.get("command") or "").strip()
        matched = _match_hook_paths(paths, pat) if tmpl else []
        if not matched:
            continue
        targets = matched if "{file}" in tmpl else [matched[0]]
        for rel in targets[:3]:
            msg = _run_hook_command(ws, pat, rel, _substitute_hook_cmd(tmpl, rel), env)
            if msg:
                issues.append(msg)
    return issues
