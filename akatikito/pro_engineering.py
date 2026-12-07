"""Professional Engineering Guardrails & Subproject Stack Intelligence for Akatikito.

1. Zero-token post-write/edit static & syntax sanity gate (`inspect_touched_files`):
   - Python (`.py`): `ast.parse` exact line/column syntax check.
   - JSON (`.json`): `json.loads` strict structural check.
   - JavaScript (`.js`/`.mjs`/`.cjs`): `node --check` fast syntax check when Node is installed.
   - HTML (`.html`/`.htm`): unclosed `<script>`/`<style>` check + missing local asset path check.
2. Subproject stack discovery (`detect_subprojects`) for Projects Hub folders.
"""
from __future__ import annotations

import ast
import json
import re
import shutil
import subprocess
from pathlib import Path

from .editing import EditResult
from .workspace import Workspace

_MAX_CHECK_BYTES = 512 * 1024
_SKIP_SUBDIRS = frozenset({
    ".git", ".github", ".venv", "venv", "node_modules", "__pycache__",
    ".pytest_cache", ".ruff_cache", ".agent", ".agent_backups", ".akatikito",
    "build", "dist", "data", "assets", "docs", "scripts", "tests", "akatikito", "packaging", "skills", "bench",
})
_LOCAL_REF_RE = re.compile(
    r"""<(?:script\b[^>]*?\bsrc|link\b[^>]*?\bhref)\s*=\s*["']([^"']+)["']""",
    re.IGNORECASE,
)


def _check_python(rel: str, text: str) -> str:
    try:
        ast.parse(text, filename=rel)
        return ""
    except SyntaxError as exc:
        return f"{rel}:{exc.lineno or 1}: Python SyntaxError: {exc.msg}"


def _check_json(rel: str, text: str) -> str:
    try:
        json.loads(text)
        return ""
    except json.JSONDecodeError as exc:
        return f"{rel}:{exc.lineno}:{exc.colno}: JSON σφάλμα: {exc.msg}"


def _check_js_syntax(rel: str, full_path: Path) -> str:
    node_bin = shutil.which("node")
    if not node_bin:
        return ""
    try:
        proc = subprocess.run(
            [node_bin, "--check", str(full_path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=1.8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode == 0:
            return ""
        err_lines = [ln.strip() for ln in (proc.stderr or "").splitlines() if ln.strip()]
        detail = " | ".join(err_lines[:3])[:240]
        return f"{rel}: JavaScript SyntaxError ({detail})"
    except (OSError, subprocess.SubprocessError):
        return ""


def _is_remote_or_dynamic_ref(ref: str) -> bool:
    clean = ref.strip()
    if not clean or clean.startswith(("#", "data:", "blob:", "javascript:", "mailto:", "//", "{", "$")):
        return True
    lower = clean.lower()
    return lower.startswith(("http://", "https://")) or "${" in clean or "{{" in clean


def _check_html(ws_root: Path, full_path: Path, rel: str, text: str) -> list[str]:
    issues: list[str] = []
    open_scripts = len(re.findall(r"<script\b[^>]*>", text, re.IGNORECASE))
    close_scripts = len(re.findall(r"</script\s*>", text, re.IGNORECASE))
    if open_scripts != close_scripts:
        issues.append(f"{rel}: ασύμμετρα tags <script> ({open_scripts} ανοίγματα vs {close_scripts} κλεισίματα)")

    missing_refs: list[str] = []
    base_dir = full_path.parent
    root_resolved = ws_root.resolve()
    for match in _LOCAL_REF_RE.finditer(text):
        raw_ref = match.group(1).split("?", 1)[0].split("#", 1)[0].strip()
        if _is_remote_or_dynamic_ref(raw_ref):
            continue
        candidate = (ws_root / raw_ref.lstrip("/")) if raw_ref.startswith("/") else (base_dir / raw_ref)
        try:
            resolved = candidate.resolve()
            resolved.relative_to(root_resolved)
            if not resolved.exists():
                missing_refs.append(raw_ref)
        except (OSError, ValueError):
            missing_refs.append(raw_ref)
    if missing_refs:
        uniq = list(dict.fromkeys(missing_refs))[:5]
        issues.append(f"{rel}: τοπικά αρχεία που δεν υπάρχουν ακόμη στον δίσκο: {', '.join(uniq)}")
    return issues


def inspect_touched_files(ws: Workspace, rel_paths: tuple[str, ...] | list[str]) -> str:
    """Run fast post-mutation checks on modified files; return warning block or empty string."""
    findings: list[str] = []
    for rel in list(dict.fromkeys(rel_paths))[:8]:
        try:
            target = ws.resolve(rel)
            if not target.is_file() or target.stat().st_size > _MAX_CHECK_BYTES:
                continue
            ext = target.suffix.lower()
            if ext not in (".py", ".json", ".js", ".mjs", ".cjs", ".html", ".htm"):
                continue
            text = target.read_text(encoding="utf-8-sig", errors="replace")
        except (OSError, ValueError, PermissionError):
            continue

        if ext == ".py":
            msg = _check_python(rel, text)
            if msg:
                findings.append(msg)
        elif ext == ".json":
            msg = _check_json(rel, text)
            if msg:
                findings.append(msg)
        elif ext in (".js", ".mjs", ".cjs"):
            msg = _check_js_syntax(rel, target)
            if msg:
                findings.append(msg)
        elif ext in (".html", ".htm"):
            findings.extend(_check_html(ws.root, target, rel, text))

    from .project_rules_hooks import run_post_write_hooks

    findings.extend(run_post_write_hooks(ws, rel_paths))
    if not findings:
        return ""
    bullets = "\n".join(f"  - {item}" for item in findings[:8])
    return f"\n[AUTO-CHECK ΠΡΟΣΟΧΗ — έλεγξε/διόρθωσε πριν ολοκληρώσεις]\n{bullets}"


def append_auto_check_result(result, note: str):
    """Preserve EditResult metadata when appending an auto-check diagnostic note."""
    if not note:
        return result
    if isinstance(result, EditResult):
        return EditResult(
            str(result) + note,
            result.changed_paths,
            result.recovery_required,
            result.recovery_paths,
        )
    return str(result) + note


def _classify_subdir_stack(sub: Path) -> str:
    if (sub / "pubspec.yaml").is_file():
        return "Flutter"
    if (sub / "package.json").is_file():
        return "Node/JS"
    if (sub / "pyproject.toml").is_file() or (sub / "requirements.txt").is_file():
        return "Python"
    if (sub / "index.html").is_file():
        return "HTML5/Web"
    try:
        exts = {p.suffix.lower() for p in list(sub.iterdir())[:40] if p.is_file()}
    except OSError:
        return ""
    if exts & {".mq5", ".mq4", ".mqh"}:
        return "MQL5/EA"
    if ".py" in exts:
        return "Python"
    if exts & {".html", ".js", ".ts"}:
        return "Web/JS"
    return ""


def detect_subprojects(root: Path, max_dirs: int = 12) -> list[str]:
    """Summarize immediate subproject folders and their tech stacks for workspace_snapshot."""
    out: list[str] = []
    try:
        children = sorted(root.iterdir(), key=lambda p: p.name.casefold())
    except OSError:
        return out
    for child in children:
        if len(out) >= max_dirs:
            break
        if not child.is_dir() or child.name.startswith(".") or child.name.casefold() in _SKIP_SUBDIRS:
            continue
        stack = _classify_subdir_stack(child)
        out.append(f"{child.name}/ [{stack}]" if stack else f"{child.name}/")
    return out
