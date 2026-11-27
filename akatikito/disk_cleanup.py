"""Safe two-phase Disk Cleanup (PC + Akatikito Housekeeping) with strict allowlists and dry-run first.

Safety guarantees:
- Cleaning ONLY accepts fixed category IDs from ``CLEANABLE_CATEGORIES`` (never arbitrary paths).
- Never follows symlinks or Windows directory junctions during scan or deletion.
- Never deletes root target directories themselves, drive roots, Windows/Program Files,
  user Documents/Desktop/Pictures/Videos, browser cookies/passwords/history, or Git/Akatikito state.
- Skips files modified within the last 10 minutes (active downloads/installers) and locked files.
- Large files report (>= 100 MB) is strictly read-only (``cleanable=False``).
"""
from __future__ import annotations

import contextlib
import json
import os
import stat
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .disk_cleanup_pc import (
    EXTRA_PC_CATEGORY_META,
    INSTALLER_SUFFIXES,
    OLD_INSTALLER_AGE_DAYS,
    THUMBNAIL_PREFIXES,
    THUMBNAIL_SUFFIXES,
    browser_cache_roots as _pc_browser_cache_roots,
    crash_dump_roots,
    dev_cache_roots as _pc_dev_cache_roots,
    drive_dev_cache_roots,
    empty_recycle_bin as _empty_recycle_bin,
    fmt_bytes as fmt_size,
    gpu_shader_cache_roots,
    is_system_drive,
    list_drive_usage,
    normalize_drive,
    old_installer_roots,
    query_recycle_bin as _query_recycle_bin,
    read_cleanup_history,
    thumbnail_cache_roots,
)

ACTIVE_FILE_GRACE_SECONDS = 600  # 10 minutes: never touch recently modified temp files
AKATIKITO_TEMP_AGE_DAYS = 7
AKATIKITO_LOG_AGE_DAYS = 14
LARGE_FILE_MIN_BYTES = 100 * 1024 * 1024  # 100 MiB
MAX_PREVIEW_PATHS = 8
MAX_LARGE_FILES = 15
MAX_SCAN_ENTRIES = 25000

_FORBIDDEN_NAME_PARTS = frozenset({
    "cookies", "login data", "history", "bookmarks", "web data", "local state",
    "key4.db", "logins.json", "places.sqlite", "cert9.db", "formhistory.sqlite",
    ".git", ".ssh", ".gnupg", "credentials", "vault", "audit",
})

_PROTECTED_AKATIKITO_TOP = frozenset({
    "sessions", "memories", "memory", "skills", "plugins", "projects",
    "backups", "audit", "vault", "keys", "auth", "settings.json",
    "tool_plugins.json", "mcp.json", "reminders.json", "profiles",
})

_DEV_PRUNE_DIRS = frozenset({".git", ".venv", "venv", "node_modules", "site-packages"})

CATEGORY_META: dict[str, dict[str, Any]] = {
    "win_temp": {
        "id": "win_temp",
        "group": "pc",
        "title_el": "🗑️ Προσωρινά Windows (%TEMP%)",
        "title_en": "🗑️ Windows Temp (%TEMP%)",
        "desc_el": "Παλιά προσωρινά αρχεία στον φάκελο Temp του χρήστη (>10 λεπτών).",
        "desc_en": "Old temporary files in the user Temp folder (>10 min old).",
        "cleanable": True,
    },
    "browser_cache": {
        "id": "browser_cache",
        "group": "pc",
        "title_el": "🌐 Browser Cache (Chrome / Edge / Brave / Firefox)",
        "title_en": "🌐 Browser Cache (Chrome / Edge / Brave / Firefox)",
        "desc_el": "Μόνο προσωρινή cache εικόνων/κώδικα — ΠΟΤΕ cookies, κωδικούς ή ιστορικό.",
        "desc_en": "Cache files only — NEVER touches cookies, passwords, or history.",
        "cleanable": True,
    },
    "recycle_bin": {
        "id": "recycle_bin",
        "group": "pc",
        "title_el": "♻️ Κάδος Ανακύκλωσης (Recycle Bin)",
        "title_en": "♻️ Recycle Bin",
        "desc_el": "Άδειασμα του Κάδου Ανακύκλωσης των Windows (οριστική διαγραφή).",
        "desc_en": "Empty the Windows Recycle Bin (permanent deletion).",
        "cleanable": True,
        "confirm_extra": True,
    },
    "dev_caches": {
        "id": "dev_caches",
        "group": "pc",
        "title_el": "📦 Dev & Package Caches (pip / npm / uv / __pycache__)",
        "title_en": "📦 Dev & Package Caches (pip / npm / uv / __pycache__)",
        "desc_el": "Επαναδημιουργούμενες cache ανάπτυξης — ποτέ .venv, .git ή πηγαίος κώδικας.",
        "desc_en": "Regenerable dev caches — never touches .venv, .git, or source code.",
        "cleanable": True,
    },
    "large_files": {
        "id": "large_files",
        "group": "pc",
        "title_el": "🔎 Μεγάλα Αρχεία (≥100 MB, μόνο προβολή)",
        "title_en": "🔎 Large Files (≥100 MB, read-only report)",
        "desc_el": "Δείχνει τα μεγαλύτερα αρχεία σε Downloads & ενεργό project — ΔΕΝ διαγράφονται αυτόματα.",
        "desc_en": "Lists the largest files in Downloads & active project — NEVER auto-deleted.",
        "cleanable": False,
    },
    "akatikito_temp": {
        "id": "akatikito_temp",
        "group": "akatikito",
        "title_el": "🤖 Προσωρινά & Cache του Akatikito",
        "title_en": "🤖 Akatikito Temp & Cache",
        "desc_el": "Προσωρινά tmp_*/.tmp/cache (>7 ημερών) και μη-Git test_* μέσα στα δεδομένα του Akatikito.",
        "desc_en": "Stale tmp_*/.tmp/cache (>7 days) and non-Git test_* inside Akatikito data dir.",
        "cleanable": True,
    },
    "akatikito_old_logs": {
        "id": "akatikito_old_logs",
        "group": "akatikito",
        "title_el": "📜 Παλιά Logs του Akatikito (>14 ημερών)",
        "title_en": "📜 Old Akatikito Logs (>14 days)",
        "desc_el": "Παλιά διαγνωστικά .log/.txt αρχεία — ποτέ το ενεργό audit chain.",
        "desc_en": "Old diagnostic .log/.txt files — never touches the active audit chain.",
        "cleanable": True,
    },
    "akatikito_empty_dirs": {
        "id": "akatikito_empty_dirs",
        "group": "akatikito",
        "title_el": "📁 Άδειοι Φάκελοι στο Akatikito",
        "title_en": "📁 Empty Akatikito Scratch Folders",
        "desc_el": "Καθαρίζει άδειους προσωρινούς υποφακέλους (ποτέ projects/sessions/memories/skills).",
        "desc_en": "Removes empty scratch subfolders (never projects/sessions/memories/skills).",
        "cleanable": True,
    },
}
CATEGORY_META.update(EXTRA_PC_CATEGORY_META)

CLEANABLE_CATEGORIES: frozenset[str] = frozenset(
    cid for cid, meta in CATEGORY_META.items() if meta.get("cleanable")
)


def is_link_or_junction(path: Path) -> bool:
    """True for symlinks or Windows NTFS reparse points / junctions (never traverse)."""
    try:
        st = os.lstat(path)
    except OSError:
        return True
    if stat.S_ISLNK(st.st_mode):
        return True
    attrs = getattr(st, "st_file_attributes", 0)
    return bool(attrs & 0x0400)  # FILE_ATTRIBUTE_REPARSE_POINT


def is_forbidden_path(path: Path) -> bool:
    """Hard blocklist: drive roots, OS/system dirs, user personal roots, credentials, browser state."""
    try:
        resolved = path.resolve()
    except (OSError, RuntimeError):
        return True
    parts = [p.lower() for p in resolved.parts]
    if len(parts) <= 1:
        return True
    if os.name == "nt" and len(parts) >= 2 and parts[1] in {
        "windows", "program files", "program files (x86)", "programdata", "system volume information",
    }:
        return True
    if os.name != "nt" and parts[1] in {"etc", "usr", "bin", "sbin", "lib", "var", "boot", "dev", "proc", "sys"}:
        return True
    if any(p in _FORBIDDEN_NAME_PARTS for p in parts):
        return True
    home = Path.home().resolve()
    if resolved == home:
        return True
    for personal in ("Desktop", "Documents", "Pictures", "Videos", "Music", "Favorites", "OneDrive"):
        if resolved == (home / personal):
            return True
    return False


def _is_within(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except (OSError, ValueError):
        return False


def _is_git_tracked(path: Path) -> bool:
    """Return True if *path* lives inside a Git repo and is tracked by Git."""
    try:
        proc = subprocess.run(
            ["git", "-C", str(path.parent), "ls-files", "--error-unmatch", "--", path.name],
            capture_output=True,
            timeout=3,
            check=False,
        )
        return proc.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _default_akatikito_data_dir() -> Path:
    from . import memory

    return Path(memory.DIR).resolve()


def _pc_win_temp_roots(override_temp: Path | None = None) -> list[Path]:
    raw = override_temp if override_temp is not None else Path(tempfile.gettempdir())
    if not raw.exists() or is_link_or_junction(raw) or is_forbidden_path(raw):
        return []
    return [raw.resolve()]


def _scandir_is_reparse(de: os.DirEntry) -> bool:
    if de.is_symlink():
        return True
    try:
        st = de.stat(follow_symlinks=False)
    except OSError:
        return True
    return bool(getattr(st, "st_file_attributes", 0) & 0x0400)


def _check_scandir_file(
    de: os.DirEntry,
    *,
    min_age_seconds: float,
    now: float,
    allowed_suffixes: tuple[str, ...] | None,
    name_prefixes: tuple[str, ...] | None,
    skip_git_tracked: bool,
) -> tuple[str, int]:
    """Fast O(1)-syscall file check using ``os.DirEntry``."""
    low = de.name.lower()
    if low in _FORBIDDEN_NAME_PARTS:
        return "skip", 0
    if allowed_suffixes and not low.endswith(allowed_suffixes):
        return "skip", 0
    if name_prefixes and not low.startswith(name_prefixes):
        return "skip", 0
    try:
        st = de.stat(follow_symlinks=False)
    except OSError:
        return "skip", 0
    if (now - st.st_mtime) < min_age_seconds:
        return "recent", 0
    if skip_git_tracked and _is_git_tracked(Path(de.path)):
        return "skip", 0
    return "match", st.st_size


def _scan_dir_files(
    roots: list[Path],
    *,
    min_age_seconds: float,
    now: float,
    allowed_suffixes: tuple[str, ...] | None = None,
    name_prefixes: tuple[str, ...] | None = None,
    skip_git_tracked: bool = False,
) -> tuple[list[Path], int, int]:
    """Fast ``os.scandir`` walk without following symlinks/junctions."""
    matched: list[Path] = []
    total_bytes = skipped_recent = seen_entries = 0
    stack = [str(r) for r in roots if r.is_dir() and not is_link_or_junction(r) and not is_forbidden_path(r)]
    while stack and seen_entries < MAX_SCAN_ENTRIES:
        cur = stack.pop()
        with contextlib.suppress(OSError), os.scandir(cur) as it:
            for de in it:
                seen_entries += 1
                if seen_entries > MAX_SCAN_ENTRIES:
                    break
                if de.name.lower() in _FORBIDDEN_NAME_PARTS or _scandir_is_reparse(de):
                    continue
                if de.is_dir(follow_symlinks=False):
                    stack.append(de.path)
                    continue
                if not de.is_file(follow_symlinks=False):
                    continue
                status, sz = _check_scandir_file(
                    de,
                    min_age_seconds=min_age_seconds,
                    now=now,
                    allowed_suffixes=allowed_suffixes,
                    name_prefixes=name_prefixes,
                    skip_git_tracked=skip_git_tracked,
                )
                if status == "recent":
                    skipped_recent += 1
                elif status == "match":
                    matched.append(Path(de.path))
                    total_bytes += sz
    return matched, total_bytes, skipped_recent


def _scan_large_in_roots(roots: list[Path]) -> list[tuple[int, Path]]:
    found: list[tuple[int, Path]] = []
    seen = 0
    stack = [str(r) for r in roots]
    while stack and seen < MAX_SCAN_ENTRIES:
        cur = stack.pop()
        with contextlib.suppress(OSError), os.scandir(cur) as it:
            for de in it:
                seen += 1
                if seen > MAX_SCAN_ENTRIES or _scandir_is_reparse(de):
                    continue
                if de.is_dir(follow_symlinks=False):
                    if de.name not in _DEV_PRUNE_DIRS:
                        stack.append(de.path)
                    continue
                if not de.is_file(follow_symlinks=False):
                    continue
                with contextlib.suppress(OSError):
                    sz = de.stat(follow_symlinks=False).st_size
                    if sz >= LARGE_FILE_MIN_BYTES:
                        found.append((sz, Path(de.path)))
    return found


def _scan_large_files(
    project_root: Path | None,
    override_downloads: Path | None = None,
    *,
    drive: str = "",
) -> list[dict[str, Any]]:
    roots: list[Path] = []
    if drive and not is_system_drive(drive):
        drv_path = Path(drive)
        if drv_path.is_dir() and not is_link_or_junction(drv_path):
            roots.append(drv_path)
    else:
        dl = override_downloads if override_downloads is not None else (Path.home() / "Downloads")
        if dl.is_dir() and not is_link_or_junction(dl):
            roots.append(dl)
        if project_root and project_root.is_dir() and not is_link_or_junction(project_root):
            if not drive or str(project_root.resolve()).upper().startswith(drive.upper()):
                roots.append(project_root)
    found = _scan_large_in_roots(roots)
    found.sort(key=lambda x: x[0], reverse=True)
    return [
        {"path": str(p), "name": p.name, "bytes": sz, "size_human": fmt_size(sz)}
        for sz, p in found[:MAX_LARGE_FILES]
    ]


def _scan_akatikito_temp(data_dir: Path, now: float) -> tuple[list[Path], int]:
    if not data_dir.is_dir() or is_link_or_junction(data_dir):
        return [], 0
    matched: list[Path] = []
    total = 0
    age_sec = AKATIKITO_TEMP_AGE_DAYS * 86400
    with contextlib.suppress(OSError):
        for child in data_dir.iterdir():
            if is_link_or_junction(child) or child.name.lower() in _PROTECTED_AKATIKITO_TOP:
                continue
            if child.is_dir() and child.name.lower() in {"cache", "tmp", "temp", "scratch"}:
                files, sz, _ = _scan_dir_files([child], min_age_seconds=age_sec, now=now)
                matched.extend(files)
                total += sz
            elif child.is_file():
                low = child.name.lower()
                is_ephemeral = low.startswith(("tmp_", "test_")) or low.endswith((".tmp", ".bak.tmp"))
                if not is_ephemeral or is_forbidden_path(child):
                    continue
                with contextlib.suppress(OSError):
                    st = child.stat()
                    if (now - st.st_mtime) >= ACTIVE_FILE_GRACE_SECONDS and not _is_git_tracked(child):
                        matched.append(child)
                        total += st.st_size
    return matched, total


def _scan_akatikito_old_logs(data_dir: Path, now: float) -> tuple[list[Path], int]:
    log_dir = data_dir / "logs"
    if not log_dir.is_dir() or is_link_or_junction(log_dir):
        return [], 0
    files, sz, _ = _scan_dir_files(
        [log_dir],
        min_age_seconds=AKATIKITO_LOG_AGE_DAYS * 86400,
        now=now,
        allowed_suffixes=(".log", ".txt"),
    )
    safe = [f for f in files if "audit" not in f.name.lower()]
    safe_sz = sum(f.stat().st_size for f in safe if f.exists())
    return safe, safe_sz


def _scan_akatikito_empty_dirs(data_dir: Path) -> list[Path]:
    if not data_dir.is_dir() or is_link_or_junction(data_dir):
        return []
    empties: list[Path] = []
    with contextlib.suppress(OSError):
        for top in data_dir.iterdir():
            if not top.is_dir() or is_link_or_junction(top) or top.name.lower() in _PROTECTED_AKATIKITO_TOP:
                continue
            stack: list[tuple[Path, bool]] = [(top, False)]
            while stack:
                cur, visited = stack.pop()
                if visited:
                    with contextlib.suppress(OSError):
                        if not any(cur.iterdir()):
                            empties.append(cur)
                    continue
                stack.append((cur, True))
                with contextlib.suppress(OSError):
                    for sub in cur.iterdir():
                        if sub.is_dir() and not is_link_or_junction(sub) and sub.name not in _DEV_PRUNE_DIRS:
                            stack.append((sub, False))
    return empties


def _build_cat_row(cid: str, files: int, total_bytes: int, preview: list[str], extra: dict | None = None) -> dict:
    meta = dict(CATEGORY_META[cid])
    meta.update({
        "files": files,
        "bytes": total_bytes,
        "size_human": fmt_size(total_bytes),
        "preview": preview[:MAX_PREVIEW_PATHS],
    })
    if extra:
        meta.update(extra)
    return meta


def _scan_pc_rows(
    *,
    drive: str,
    project_root: Path | None,
    override_temp: Path | None,
    override_local: Path | None,
    override_downloads: Path | None,
    ts: float,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    rows: list[dict[str, Any]] = []
    if drive and not is_system_drive(drive):
        rb_cnt, rb_sz = _query_recycle_bin(drive)
        rows.append(_build_cat_row("recycle_bin", rb_cnt, rb_sz, []))
        dc_f, dc_sz, _ = _scan_dir_files(drive_dev_cache_roots(drive), min_age_seconds=ACTIVE_FILE_GRACE_SECONDS, now=ts)
        rows.append(_build_cat_row("dev_caches", len(dc_f), dc_sz, [str(p) for p in dc_f]))
        large_files = _scan_large_files(project_root, override_downloads, drive=drive)
        rows.append(_build_cat_row("large_files", len(large_files), sum(i["bytes"] for i in large_files), [i["path"] for i in large_files]))
        return rows, large_files

    wt_f, wt_sz, wt_rec = _scan_dir_files(_pc_win_temp_roots(override_temp), min_age_seconds=ACTIVE_FILE_GRACE_SECONDS, now=ts)
    rows.append(_build_cat_row("win_temp", len(wt_f), wt_sz, [str(p) for p in wt_f], {"skipped_recent": wt_rec}))
    bc_f, bc_sz, _ = _scan_dir_files(_pc_browser_cache_roots(override_local), min_age_seconds=ACTIVE_FILE_GRACE_SECONDS, now=ts)
    rows.append(_build_cat_row("browser_cache", len(bc_f), bc_sz, [str(p) for p in bc_f]))
    rb_cnt, rb_sz = _query_recycle_bin(drive)
    rows.append(_build_cat_row("recycle_bin", rb_cnt, rb_sz, []))
    dc_f, dc_sz, _ = _scan_dir_files(_pc_dev_cache_roots(project_root, override_local), min_age_seconds=ACTIVE_FILE_GRACE_SECONDS, now=ts)
    rows.append(_build_cat_row("dev_caches", len(dc_f), dc_sz, [str(p) for p in dc_f]))
    cd_f, cd_sz, _ = _scan_dir_files(crash_dump_roots(override_local), min_age_seconds=ACTIVE_FILE_GRACE_SECONDS, now=ts)
    rows.append(_build_cat_row("win_crash_dumps", len(cd_f), cd_sz, [str(p) for p in cd_f]))
    th_f, th_sz, _ = _scan_dir_files(
        thumbnail_cache_roots(override_local), min_age_seconds=ACTIVE_FILE_GRACE_SECONDS, now=ts,
        allowed_suffixes=THUMBNAIL_SUFFIXES, name_prefixes=THUMBNAIL_PREFIXES,
    )
    rows.append(_build_cat_row("win_thumbnails", len(th_f), th_sz, [str(p) for p in th_f]))
    gp_f, gp_sz, _ = _scan_dir_files(gpu_shader_cache_roots(override_local), min_age_seconds=ACTIVE_FILE_GRACE_SECONDS, now=ts)
    rows.append(_build_cat_row("gpu_shader_cache", len(gp_f), gp_sz, [str(p) for p in gp_f]))
    in_f, in_sz, _ = _scan_dir_files(
        old_installer_roots(override_downloads), min_age_seconds=OLD_INSTALLER_AGE_DAYS * 86400, now=ts,
        allowed_suffixes=INSTALLER_SUFFIXES,
    )
    rows.append(_build_cat_row("old_installers", len(in_f), in_sz, [str(p) for p in in_f]))
    large_files = _scan_large_files(project_root, override_downloads, drive=drive)
    rows.append(_build_cat_row("large_files", len(large_files), sum(i["bytes"] for i in large_files), [i["path"] for i in large_files]))
    return rows, large_files


def scan_disk_cleanup(
    *,
    scope: str = "all",
    drive: str = "",
    project_root: Path | None = None,
    data_dir: Path | None = None,
    override_temp: Path | None = None,
    override_local: Path | None = None,
    override_downloads: Path | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Read-only scan of PC and/or Akatikito cleanup categories. Never modifies any file."""
    ts = time.time() if now is None else now
    norm_drive = normalize_drive(drive) if drive else ""
    ddir = data_dir if data_dir is not None else _default_akatikito_data_dir()
    rows: list[dict[str, Any]] = []
    large_files: list[dict[str, Any]] = []

    if scope in ("all", "pc"):
        pc_rows, large_files = _scan_pc_rows(
            drive=norm_drive, project_root=project_root, override_temp=override_temp,
            override_local=override_local, override_downloads=override_downloads, ts=ts,
        )
        rows.extend(pc_rows)

    if scope in ("all", "akatikito"):
        at_files, at_sz = _scan_akatikito_temp(ddir, ts)
        rows.append(_build_cat_row("akatikito_temp", len(at_files), at_sz, [str(p) for p in at_files]))
        al_files, al_sz = _scan_akatikito_old_logs(ddir, ts)
        rows.append(_build_cat_row("akatikito_old_logs", len(al_files), al_sz, [str(p) for p in al_files]))
        ae_dirs = _scan_akatikito_empty_dirs(ddir)
        rows.append(_build_cat_row("akatikito_empty_dirs", len(ae_dirs), 0, [str(p) for p in ae_dirs]))

    cleanable_bytes = sum(r["bytes"] for r in rows if r.get("cleanable"))
    return {
        "ok": True,
        "scope": scope,
        "drive": norm_drive,
        "categories": rows,
        "large_files": large_files,
        "drives": list_drive_usage() if scope in ("all", "pc") else [],
        "history": read_cleanup_history(ddir),
        "total_cleanable_bytes": cleanable_bytes,
        "total_cleanable_human": fmt_size(cleanable_bytes),
        "scanned_at": datetime.now(timezone.utc).isoformat(),
    }


def _safe_delete_files(files: list[Path], allowed_roots: list[Path]) -> tuple[int, int, int]:
    """Delete files only if within *allowed_roots*, non-symlink, non-forbidden. Returns ``(deleted, freed, skipped)``."""
    deleted = freed = skipped = 0
    for f in files:
        if is_link_or_junction(f) or is_forbidden_path(f):
            skipped += 1
            continue
        if not any(_is_within(f, root) and f.resolve() != root.resolve() for root in allowed_roots):
            skipped += 1
            continue
        try:
            sz = f.stat().st_size
            f.unlink()
            deleted += 1
            freed += sz
        except OSError:
            skipped += 1
    return deleted, freed, skipped


def _prune_empty_children(roots: list[Path]) -> int:
    removed = 0
    for root in roots:
        if not root.is_dir() or is_link_or_junction(root):
            continue
        stack: list[tuple[Path, bool]] = []
        with contextlib.suppress(OSError):
            for c in root.iterdir():
                if c.is_dir() and not is_link_or_junction(c):
                    stack.append((c, False))
        while stack:
            cur, visited = stack.pop()
            if visited:
                with contextlib.suppress(OSError):
                    if not any(cur.iterdir()):
                        cur.rmdir()
                        removed += 1
                continue
            stack.append((cur, True))
            with contextlib.suppress(OSError):
                for sub in cur.iterdir():
                    if sub.is_dir() and not is_link_or_junction(sub):
                        stack.append((sub, False))
    return removed


def _clean_roots(
    cid: str,
    roots: list[Path],
    *,
    now: float,
    min_age: float = ACTIVE_FILE_GRACE_SECONDS,
    prune: bool = False,
    suffixes: tuple[str, ...] | None = None,
    prefixes: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    files, _, _ = _scan_dir_files(
        roots, min_age_seconds=min_age, now=now, allowed_suffixes=suffixes, name_prefixes=prefixes,
    )
    d, freed, skip = _safe_delete_files(files, roots)
    if prune:
        _prune_empty_children(roots)
    return {"id": cid, "deleted": d, "freed_bytes": freed, "skipped": skip}


def _clean_pc_category(
    cid: str,
    *,
    drive: str,
    project_root: Path | None,
    override_temp: Path | None,
    override_local: Path | None,
    override_downloads: Path | None,
    now: float,
) -> dict[str, Any] | None:
    if cid == "win_temp":
        return _clean_roots(cid, _pc_win_temp_roots(override_temp), now=now, prune=True)
    if cid == "browser_cache":
        return _clean_roots(cid, _pc_browser_cache_roots(override_local), now=now)
    if cid == "recycle_bin":
        cnt, sz = _query_recycle_bin(drive)
        ok, err = _empty_recycle_bin(drive)
        return {"id": cid, "deleted": cnt if ok else 0, "freed_bytes": sz if ok else 0, "skipped": 0, "error": err}
    if cid == "dev_caches":
        roots = drive_dev_cache_roots(drive) if (drive and not is_system_drive(drive)) else _pc_dev_cache_roots(project_root, override_local)
        return _clean_roots(cid, roots, now=now, prune=True)
    if cid == "win_crash_dumps":
        return _clean_roots(cid, crash_dump_roots(override_local), now=now, prune=True)
    if cid == "win_thumbnails":
        return _clean_roots(
            cid, thumbnail_cache_roots(override_local), now=now,
            suffixes=THUMBNAIL_SUFFIXES, prefixes=THUMBNAIL_PREFIXES,
        )
    if cid == "gpu_shader_cache":
        return _clean_roots(cid, gpu_shader_cache_roots(override_local), now=now)
    if cid == "old_installers":
        return _clean_roots(
            cid, old_installer_roots(override_downloads), now=now,
            min_age=OLD_INSTALLER_AGE_DAYS * 86400, suffixes=INSTALLER_SUFFIXES,
        )
    return None


def _clean_one_category(
    cid: str,
    *,
    drive: str,
    project_root: Path | None,
    data_dir: Path,
    override_temp: Path | None,
    override_local: Path | None,
    override_downloads: Path | None,
    now: float,
) -> dict[str, Any]:
    pc_res = _clean_pc_category(
        cid, drive=drive, project_root=project_root, override_temp=override_temp,
        override_local=override_local, override_downloads=override_downloads, now=now,
    )
    if pc_res is not None:
        return pc_res
    if cid == "akatikito_temp":
        files, _ = _scan_akatikito_temp(data_dir, now)
        d, freed, skip = _safe_delete_files(files, [data_dir])
        return {"id": cid, "deleted": d, "freed_bytes": freed, "skipped": skip}
    if cid == "akatikito_old_logs":
        files, _ = _scan_akatikito_old_logs(data_dir, now)
        d, freed, skip = _safe_delete_files(files, [data_dir / "logs"])
        return {"id": cid, "deleted": d, "freed_bytes": freed, "skipped": skip}
    if cid == "akatikito_empty_dirs":
        empties = _scan_akatikito_empty_dirs(data_dir)
        removed = 0
        for ep in empties:
            if not is_link_or_junction(ep) and _is_within(ep, data_dir) and ep.resolve() != data_dir.resolve():
                with contextlib.suppress(OSError):
                    ep.rmdir()
                    removed += 1
        return {"id": cid, "deleted": removed, "freed_bytes": 0, "skipped": len(empties) - removed}
    raise ValueError(f"Μη επιτρεπτή κατηγορία καθαρισμού: '{cid}'.")


def _append_cleanup_log(data_dir: Path, summary: dict[str, Any]) -> None:
    with contextlib.suppress(OSError):
        log_path = data_dir / "disk_cleanup.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "categories": [r["id"] for r in summary["results"]],
            "deleted": summary["deleted_total"],
            "freed_bytes": summary["freed_bytes"],
        }
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def run_disk_cleanup(
    categories: list[str],
    *,
    confirm: bool = False,
    drive: str = "",
    project_root: Path | None = None,
    data_dir: Path | None = None,
    override_temp: Path | None = None,
    override_local: Path | None = None,
    override_downloads: Path | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Execute cleanup for explicitly allowlisted categories. Requires ``confirm=True``."""
    if not confirm:
        raise ValueError("Απαιτείται ρητή επιβεβαίωση (confirm=True) πριν από κάθε καθαρισμό.")
    if not isinstance(categories, list) or not categories:
        raise ValueError("Επίλεξε τουλάχιστον μία κατηγορία για καθαρισμό.")
    norm_drive = normalize_drive(drive) if drive else ""
    clean_ids: list[str] = []
    for raw in categories:
        cid = str(raw).strip()
        if cid not in CLEANABLE_CATEGORIES:
            raise ValueError(f"Η κατηγορία '{cid}' δεν επιτρέπεται για αυτόματο καθαρισμό.")
        if cid not in clean_ids:
            clean_ids.append(cid)

    ddir = data_dir if data_dir is not None else _default_akatikito_data_dir()
    ts = time.time() if now is None else now
    results = [
        _clean_one_category(
            cid,
            drive=norm_drive,
            project_root=project_root,
            data_dir=ddir,
            override_temp=override_temp,
            override_local=override_local,
            override_downloads=override_downloads,
            now=ts,
        )
        for cid in clean_ids
    ]
    deleted_total = sum(r["deleted"] for r in results)
    freed_bytes = sum(r["freed_bytes"] for r in results)
    skipped_total = sum(r["skipped"] for r in results)
    summary = {
        "ok": True,
        "results": results,
        "deleted_total": deleted_total,
        "freed_bytes": freed_bytes,
        "freed_human": fmt_size(freed_bytes),
        "skipped_total": skipped_total,
    }
    _append_cleanup_log(ddir, summary)
    return summary


def _tool_disk_cleanup_scan(ws, scope: str) -> str:
    rep = scan_disk_cleanup(scope=scope if scope in ("all", "pc", "akatikito") else "all", project_root=ws.root)
    lines = [f"🧹 Σάρωση Δίσκου (ασφαλής προεπισκόπηση — δεν διαγράφηκε τίποτα): ~{rep['total_cleanable_human']}"]
    for r in rep["categories"]:
        tag = "καθαρίσιμο" if r["cleanable"] else "μόνο προβολή"
        lines.append(f"- [{r['id']}] {r['title_el']}: {r['files']} αρχεία ({r['size_human']}) [{tag}]")
    if rep["large_files"]:
        lines.append("Μεγαλύτερα αρχεία (μόνο προβολή):")
        for lf in rep["large_files"][:5]:
            lines.append(f"  • {lf['size_human']} — {lf['path']}")
    return "\n".join(lines)


def _tool_disk_cleanup_clean(ws, categories: list[str] | None) -> str:
    cats = [str(c).strip() for c in (categories or []) if str(c).strip()]
    invalid = [c for c in cats if c not in CLEANABLE_CATEGORIES]
    if not cats or invalid:
        return f"ΣΦΑΛΜΑ: Μη έγκυρες κατηγορίες ({invalid or 'κενό'}). Επιτρεπτές: {sorted(CLEANABLE_CATEGORIES)}."
    guard = getattr(ws, "command_guard", None)
    if guard is None:
        return "ΑΠΟΡΡΙΨΗ [OWNER_DENIED]: Ο καθαρισμός δίσκου χρειάζεται ρητή έγκριση του χρήστη."
    groups = {CATEGORY_META[c]["group"] for c in cats}
    scan_scope = next(iter(groups)) if len(groups) == 1 else "all"
    preview = scan_disk_cleanup(scope=scan_scope, project_root=ws.root)
    by_id = {r["id"]: r for r in preview["categories"]}
    est_bytes = sum(by_id[c]["bytes"] for c in cats if c in by_id)
    details = f"disk_cleanup clean categories={cats} (~{fmt_size(est_bytes)})"
    if not guard(details, "dangerous"):
        return "ΑΠΟΡΡΙΨΗ [OWNER_DENIED]: Ο καθαρισμός δίσκου χρειάζεται ρητή έγκριση του χρήστη."
    res = run_disk_cleanup(cats, confirm=True, project_root=ws.root)
    return (
        f"✅ Ο καθαρισμός ολοκληρώθηκε: διαγράφηκαν {res['deleted_total']} στοιχεία, "
        f"ελευθερώθηκαν {res['freed_human']} (παραλείφθηκαν {res['skipped_total']} σε χρήση/προστατευμένα)."
    )


def tool_disk_cleanup(ws, action: str = "scan", categories: list[str] | None = None, scope: str = "all") -> str:
    """Agent tool handler: ``scan`` is read-only; ``clean`` ALWAYS requires explicit owner approval."""
    act = str(action or "scan").strip().lower()
    if act == "scan":
        return _tool_disk_cleanup_scan(ws, scope)
    if act == "clean":
        return _tool_disk_cleanup_clean(ws, categories)
    return "ΣΦΑΛΜΑ: Άγνωστη ενέργεια. Χρησιμοποίησε action='scan' ή action='clean'."
