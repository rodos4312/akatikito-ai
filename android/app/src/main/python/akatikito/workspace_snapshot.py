"""MEU-style Frozen Workspace Snapshot & Auto-Verify Command Detection.

Probed ONCE per coding session and cached on the agent so the system prompt stays
byte-stable for KV prefix caching while giving the model immediate stack/verify facts
at turn 0 (eliminating 1-2 wasted exploration turns).
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

_MANIFESTS = (
    "pyproject.toml", "requirements.txt", "package.json", "tsconfig.json",
    "Cargo.toml", "go.mod", "pubspec.yaml", "build.gradle", "build.gradle.kts",
    "pom.xml", "Makefile", "Dockerfile", "index.html",
)
_PY_LOCKS = (("uv.lock", "uv"), ("poetry.lock", "poetry"), ("Pipfile.lock", "pipenv"))
_JS_LOCKS = (
    ("pnpm-lock.yaml", "pnpm"), ("bun.lockb", "bun"), ("bun.lock", "bun"),
    ("yarn.lock", "yarn"), ("package-lock.json", "npm"),
)
_VERIFY_TARGETS = ("test", "tests", "lint", "typecheck", "check", "build")
_MAX_READ_BYTES = 128 * 1024
_MAX_VERIFY = 6
_CODE_LANG_MAP = {
    ".py": "Python", ".js": "JavaScript", ".mjs": "JavaScript", ".ts": "TypeScript", ".tsx": "TypeScript",
    ".jsx": "JavaScript", ".mq5": "MQL5", ".mq4": "MQL4", ".mqh": "MQL", ".dart": "Dart",
    ".rs": "Rust", ".go": "Go", ".java": "Java", ".kt": "Kotlin", ".cpp": "C++", ".c": "C", ".cs": "C#",
}


def _detect_code_languages(root: Path) -> list[str]:
    langs: list[str] = []
    try:
        entries = sorted(root.iterdir(), key=lambda p: p.name.casefold())
    except OSError:
        return langs
    for entry in entries[:200]:
        if entry.name.startswith(".") or not entry.is_file():
            continue
        lang = _CODE_LANG_MAP.get(entry.suffix.casefold())
        if lang and lang not in langs:
            langs.append(lang)
    return langs[:5]


def _read_small(path: Path) -> str:
    try:
        if not path.is_file() or path.stat().st_size > _MAX_READ_BYTES:
            return ""
        return path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return ""


def _git_branch(root: Path) -> str:
    if not (root / ".git").exists():
        return ""
    git_bin = shutil.which("git")
    if not git_bin:
        return ""
    try:
        proc = subprocess.run(
            [git_bin, "-C", str(root), "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True,
            text=True,
            timeout=1.5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return proc.stdout.strip() if proc.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _detect_js_verify(root: Path) -> list[str]:
    pkg = root / "package.json"
    if not pkg.is_file():
        return []
    try:
        scripts = json.loads(_read_small(pkg) or "{}").get("scripts") or {}
    except (ValueError, AttributeError):
        return []
    if not isinstance(scripts, dict):
        return []
    pm = next((name for lock, name in _JS_LOCKS if (root / lock).is_file()), "npm")
    return [f"{pm} run {t}" for t in _VERIFY_TARGETS if t in scripts]


def detect_project_facts(root: Path) -> dict[str, Any]:
    """Detect manifests, package managers, and ready-to-run verify commands (read-only)."""
    manifests = [m for m in _MANIFESTS if (root / m).is_file()]
    pms = list(dict.fromkeys(name for lock, name in (*_PY_LOCKS, *_JS_LOCKS) if (root / lock).is_file()))
    verify: list[str] = []
    if (root / "scripts" / "check.py").is_file():
        verify.append("python scripts/check.py --fast")
    verify.extend(_detect_js_verify(root))
    if (root / "pytest.ini").is_file() or "[tool.pytest" in _read_small(root / "pyproject.toml"):
        verify.append("pytest")
    if (root / "Cargo.toml").is_file():
        verify.append("cargo test")
    if (root / "go.mod").is_file():
        verify.append("go test ./...")
    if (root / "pubspec.yaml").is_file():
        verify.append("flutter test")
    makefile = _read_small(root / "Makefile")
    if makefile:
        verify.extend(
            f"make {t}" for t in _VERIFY_TARGETS
            if re.search(rf"^{re.escape(t)}\s*:", makefile, re.MULTILINE)
        )
    return {
        "manifests": manifests[:6],
        "package_managers": pms,
        "languages": _detect_code_languages(root),
        "verify_commands": list(dict.fromkeys(verify))[:_MAX_VERIFY],
    }


def build_workspace_snapshot(root: Path) -> str:
    """Return a compact, cache-safe workspace snapshot block (empty for blank folders)."""
    try:
        resolved = Path(root).resolve()
    except OSError:
        return ""
    if not resolved.is_dir():
        return ""
    facts = detect_project_facts(resolved)
    branch = _git_branch(resolved)
    if not branch and not facts["manifests"] and not facts["languages"] and not facts["verify_commands"]:
        return ""
    lines = ["Workspace snapshot (έναρξη session):"]
    if branch:
        lines.append(f"- Git branch: {branch}")
    if facts["manifests"]:
        pm_note = f" ({'/'.join(facts['package_managers'])})" if facts["package_managers"] else ""
        lines.append(f"- Stack: {', '.join(facts['manifests'])}{pm_note}")
    if facts["languages"]:
        lines.append(f"- Code: {', '.join(facts['languages'])}")
    if facts["verify_commands"]:
        lines.append(f"- Verify: {'; '.join(facts['verify_commands'])}")
    return "\n".join(lines)
