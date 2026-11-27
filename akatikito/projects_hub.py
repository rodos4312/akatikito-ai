"""Projects Hub: clean 1-project-per-folder management without loose files in a shared workspace.

Safety invariants:
- Project names are strictly sanitized (no path traversal, control chars, or Windows reserved names).
- New projects are always created as direct children of the configured Projects Hub folder.
- Never creates projects inside Akatikito's own install directory (APP_ROOT guard).
- Hiding a project from the sidebar NEVER deletes any files on disk.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

_BAD_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]+')
_SPACES_RE = re.compile(r"\s+")
_WINDOWS_RESERVED = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)
_IGNORED_DIRS = frozenset({
    ".agent", ".agent_backups", ".akatikito", ".git", ".venv", "venv",
    "__pycache__", "node_modules", ".pytest_cache",
})
MAX_PROJECT_NAME_LEN = 60
MAX_LISTED_PROJECTS = 60


def default_projects_root() -> Path:
    """Return the default user Projects Hub directory (~/Documents/Akatikito Projects)."""
    docs = Path.home() / "Documents"
    base = docs if docs.is_dir() else Path.home()
    return (base / "Akatikito Projects").resolve()


def resolve_projects_root(settings=None) -> Path:
    """Return configured settings.projects_root if set, otherwise the default Projects Hub."""
    raw = str(getattr(settings, "projects_root", "") or "").strip() if settings is not None else ""
    if raw:
        return Path(raw).expanduser().resolve()
    return default_projects_root()


def is_app_install_path(path: Path, app_root: Path | None) -> bool:
    """True when `path` is equal to or inside Akatikito's own application install directory."""
    if app_root is None:
        return False
    try:
        resolved = Path(path).expanduser().resolve()
        root = Path(app_root).expanduser().resolve()
        return resolved == root or root in resolved.parents
    except OSError:
        return False


def normalize_project_name(raw_name: str) -> str:
    """Validate and normalize a human project name into a safe single folder name."""
    if not isinstance(raw_name, str):
        raise ValueError("Δώσε έγκυρο όνομα έργου.")
    text = raw_name.strip()
    if not text:
        raise ValueError("Γράψε ένα όνομα για το νέο έργο (π.χ. invoice-app).")
    if ".." in text or "/" in text or "\\" in text:
        raise ValueError("Το όνομα έργου δεν επιτρέπεται να περιέχει διαδρομές (/, \\, ..).")
    cleaned = _BAD_CHARS_RE.sub("", text)
    cleaned = _SPACES_RE.sub(" ", cleaned).strip(" .")
    if not cleaned:
        raise ValueError("Το όνομα έργου περιέχει μόνο μη επιτρεπτούς χαρακτήρες.")
    if len(cleaned) > MAX_PROJECT_NAME_LEN:
        cleaned = cleaned[:MAX_PROJECT_NAME_LEN].rstrip(" .")
    stem = cleaned.split(".", 1)[0].upper()
    if stem in _WINDOWS_RESERVED:
        raise ValueError(f"Το όνομα «{cleaned}» είναι δεσμευμένο από τα Windows. Διάλεξε άλλο όνομα.")
    return cleaned


def create_project(root: Path | str, name: str, *, app_root: Path | None = None) -> Path:
    """Create a brand-new isolated project subfolder inside `root`."""
    safe_name = normalize_project_name(name)
    base = Path(root).expanduser().resolve()
    if is_app_install_path(base, app_root):
        raise ValueError("Δεν επιτρέπεται η δημιουργία έργων μέσα στον φάκελο εγκατάστασης του Akatikito.")
    target = (base / safe_name).resolve()
    if target.parent != base:
        raise ValueError("Μη έγκυρη διαδρομή νέου έργου.")
    if is_app_install_path(target, app_root):
        raise ValueError("Δεν επιτρέπεται η δημιουργία έργου μέσα στον φάκελο εγκατάστασης του Akatikito.")
    if target.exists():
        raise ValueError(f"Υπάρχει ήδη φάκελος έργου «{safe_name}» σε αυτή τη θέση.")
    base.mkdir(parents=True, exist_ok=True)
    target.mkdir(parents=False, exist_ok=False)
    return target


def _count_sessions(proj_dir: Path) -> int:
    sdir = proj_dir / ".agent" / "sessions"
    if not sdir.is_dir():
        return 0
    try:
        return sum(1 for p in sdir.iterdir() if p.is_file() and p.suffix == ".json")
    except OSError:
        return 0


def _project_row(proj_dir: Path, *, active_key: str, in_hub: bool) -> dict[str, Any]:
    resolved = proj_dir.resolve()
    key = str(resolved).casefold()
    try:
        mtime = float(resolved.stat().st_mtime)
    except OSError:
        mtime = 0.0
    return {
        "path": str(resolved),
        "name": resolved.name or str(resolved),
        "active": key == active_key,
        "in_hub": in_hub,
        "sessions_count": _count_sessions(resolved),
        "updated_at": mtime,
    }


def _iter_hub_dirs(hub_root: Path) -> list[Path]:
    if not hub_root.is_dir():
        return []
    out: list[Path] = []
    try:
        for entry in sorted(hub_root.iterdir(), key=lambda p: p.name.casefold()):
            if entry.is_symlink() or not entry.is_dir():
                continue
            if entry.name.startswith(".") or entry.name.casefold() in _IGNORED_DIRS:
                continue
            out.append(entry)
    except OSError:
        return []
    return out


def list_projects(settings=None, active_project: str = "") -> dict[str, Any]:
    """Return deduplicated Projects Hub + recent projects list with session counts."""
    hub_root = resolve_projects_root(settings)
    active_key = ""
    active_path: Path | None = None
    if active_project:
        try:
            active_path = Path(active_project).expanduser().resolve()
            active_key = str(active_path).casefold()
        except OSError:
            active_path = None

    seen: set[str] = set()
    hub_key = str(hub_root).casefold()
    rows: list[dict[str, Any]] = []

    def _add(p: Path, in_hub: bool) -> None:
        if len(rows) >= MAX_LISTED_PROJECTS:
            return
        try:
            res = p.expanduser().resolve()
        except OSError:
            return
        if not res.is_dir():
            return
        k = str(res).casefold()
        # The Projects Home root itself is NEVER listed as an individual project item.
        if k == hub_key or k in seen:
            return
        seen.add(k)
        rows.append(_project_row(res, active_key=active_key, in_hub=in_hub))

    hub_children = _iter_hub_dirs(hub_root)
    hub_keys = {str(p.resolve()).casefold() for p in hub_children}
    if active_path is not None and active_path.is_dir():
        _add(active_path, active_key in hub_keys)
    for raw in list(getattr(settings, "recent_projects", []) or []):
        if isinstance(raw, str) and raw.strip():
            cand = Path(raw.strip())
            if cand.exists():
                ck = str(cand.expanduser().resolve()).casefold()
                _add(cand, ck in hub_keys)
    for child in hub_children:
        _add(child, True)

    return {
        "projects_root": str(hub_root),
        "root_exists": hub_root.is_dir(),
        "is_hub_active": bool(active_key and active_key == str(hub_root).casefold()),
        "projects": rows,
    }


def hide_recent_project(settings, target: str) -> bool:
    """Remove `target` from settings.recent_projects without touching any files on disk."""
    clean = str(target or "").strip()
    if not clean or settings is None:
        return False
    key = str(Path(clean).expanduser().resolve()).casefold() if os.path.exists(clean) else clean.casefold()
    before = list(getattr(settings, "recent_projects", []) or [])
    after = [p for p in before if str(p).strip().casefold() != key and str(Path(p).expanduser()).casefold() != key]
    if len(after) == len(before):
        return False
    settings.recent_projects = after
    return True


_HUB_ROOT_ALLOWED_FILES = frozenset({"AGENTS.md", "RULES.md", "MEMORY.md", "PLAN.md", ".gitignore"})


def check_hub_root_new_file(ws, target: Path, original: bytes | None) -> None:
    """Reject creating brand-new loose files directly in the Projects Hub root."""
    if original is not None:
        return
    settings = getattr(ws, "advanced_settings", None)
    if settings is None or not is_projects_hub_root(ws.root, settings):
        return
    try:
        resolved = target.resolve()
        root = Path(ws.root).resolve()
    except OSError:
        return
    if resolved.parent != root:
        return
    if resolved.name in _HUB_ROOT_ALLOWED_FILES:
        return
    raise ValueError(
        "Βρίσκεσαι στον κοινό φάκελο έργων (Projects Hub). "
        f"Δημιούργησε ξεχωριστό υποφάκελο `<όνομα-έργου>/{resolved.name}`, ποτέ χύμα στο root."
    )


def is_projects_hub_root(project_path: Path | str, settings=None) -> bool:
    """Return True if `project_path` is the shared Projects Hub folder (not an individual project)."""
    try:
        current = Path(project_path).expanduser().resolve()
        hub = resolve_projects_root(settings)
        return str(current).casefold() == str(hub).casefold()
    except OSError:
        return False
