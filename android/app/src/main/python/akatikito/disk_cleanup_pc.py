"""Extended PC Disk Cleanup helpers: drive usage bars, extra safe Windows caches, history & Explorer reveal."""
from __future__ import annotations

import contextlib
import ctypes
import json
import os
import shutil
import string
import subprocess
from pathlib import Path
from typing import Any

OLD_INSTALLER_AGE_DAYS = 30
INSTALLER_SUFFIXES = (".exe", ".msi", ".msix")
THUMBNAIL_PREFIXES = ("thumbcache_", "iconcache_")
THUMBNAIL_SUFFIXES = (".db",)

EXTRA_PC_CATEGORY_META: dict[str, dict[str, Any]] = {
    "win_crash_dumps": {
        "id": "win_crash_dumps",
        "group": "pc",
        "title_el": "💥 Windows Crash Dumps & Error Reports",
        "title_en": "💥 Windows Crash Dumps & Error Reports",
        "desc_el": "Παλιά αρχεία σφαλμάτων (CrashDumps / WER) — 100% ασφαλή για διαγραφή.",
        "desc_en": "Old crash dumps and Windows Error Reports (CrashDumps / WER) — 100% safe to remove.",
        "cleanable": True,
    },
    "win_thumbnails": {
        "id": "win_thumbnails",
        "group": "pc",
        "title_el": "🖼️ Windows Thumbnail & Icon Cache",
        "title_en": "🖼️ Windows Thumbnail & Icon Cache",
        "desc_el": "Μόνο thumbcache_*.db / iconcache_*.db — ξαναφτιάχνονται αυτόματα από τα Windows.",
        "desc_en": "Only thumbcache_*.db / iconcache_*.db — automatically rebuilt by Windows.",
        "cleanable": True,
    },
    "gpu_shader_cache": {
        "id": "gpu_shader_cache",
        "group": "pc",
        "title_el": "🎮 GPU & DirectX Shader Cache",
        "title_en": "🎮 GPU & DirectX Shader Cache",
        "desc_el": "Προσωρινή shader cache (DirectX / NVIDIA / AMD) — ξαναφτιάχνεται αυτόματα.",
        "desc_en": "Temporary shader cache (DirectX / NVIDIA / AMD) — automatically regenerated.",
        "cleanable": True,
    },
    "old_installers": {
        "id": "old_installers",
        "group": "pc",
        "title_el": "💿 Παλιά Installers στα Downloads (>30 ημερών)",
        "title_en": "💿 Old Installers in Downloads (>30 days)",
        "desc_el": "Αρχεία .exe / .msi / .msix άνω των 30 ημερών στον φάκελο Downloads.",
        "desc_en": ".exe / .msi / .msix installers older than 30 days in your Downloads folder.",
        "cleanable": True,
        "confirm_extra": True,
    },
}


def fmt_bytes(num_bytes: float) -> str:
    n = max(0.0, float(num_bytes))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024.0:
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024.0
    return f"{n:.1f} PB"


def list_drive_usage() -> list[dict[str, Any]]:
    """Return fixed local disk usage bars (C:\\, D:\\, … on Windows; / on POSIX)."""
    roots: list[str] = []
    if os.name == "nt":
        with contextlib.suppress(OSError, AttributeError):
            mask = ctypes.windll.kernel32.GetLogicalDrives()
            for idx, letter in enumerate(string.ascii_uppercase):
                if not (mask & (1 << idx)):
                    continue
                drv = f"{letter}:\\"
                if ctypes.windll.kernel32.GetDriveTypeW(drv) == 3:  # DRIVE_FIXED
                    roots.append(drv)
    if not roots:
        roots = [str(Path.home().anchor or "/")]

    drives: list[dict[str, Any]] = []
    for drv in roots:
        with contextlib.suppress(OSError):
            usage = shutil.disk_usage(drv)
            if usage.total <= 0:
                continue
            used = usage.total - usage.free
            pct = round((used / usage.total) * 100.0, 1)
            drives.append({
                "drive": drv,
                "total_bytes": usage.total,
                "used_bytes": used,
                "free_bytes": usage.free,
                "pct": pct,
                "total_human": fmt_bytes(usage.total),
                "used_human": fmt_bytes(used),
                "free_human": fmt_bytes(usage.free),
            })
    return drives


def read_cleanup_history(data_dir: Path) -> dict[str, Any]:
    """Summarize total freed space and run count from ``disk_cleanup.log``."""
    log_path = data_dir / "disk_cleanup.log"
    runs = 0
    total_freed = 0
    last_ts = ""
    if log_path.is_file():
        with contextlib.suppress(OSError):
            for line in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.strip()
                if not line:
                    continue
                with contextlib.suppress(ValueError, KeyError, TypeError):
                    row = json.loads(line)
                    runs += 1
                    total_freed += max(0, int(row.get("freed_bytes", 0)))
                    last_ts = str(row.get("ts", last_ts))
    return {
        "runs": runs,
        "total_freed_bytes": total_freed,
        "total_freed_human": fmt_bytes(total_freed),
        "last_run": last_ts,
    }


def _local_app_dir(override_local: Path | None) -> Path | None:
    p = override_local if override_local is not None else Path(os.environ.get("LOCALAPPDATA", ""))
    return p if str(p) and p.exists() else None


_DEV_PRUNE_DIRS = frozenset({
    ".git", ".venv", "venv", "node_modules", "site-packages",
    "$recycle.bin", "system volume information", "windows", "program files", "program files (x86)",
})


def normalize_drive(drive: str | None) -> str:
    """Validate and normalize a fixed local drive root (e.g. 'D:\\') or return '' for all drives."""
    raw = str(drive or "").strip()
    if not raw:
        return ""
    if os.name == "nt":
        letter = raw[0].upper()
        if letter in string.ascii_uppercase and (len(raw) == 1 or raw[1] == ":"):
            cand = f"{letter}:\\"
            if any(d["drive"].upper() == cand for d in list_drive_usage()):
                return cand
        raise ValueError(f"Μη έγκυρος τοπικός δίσκος: '{raw}'.")
    if raw == "/":
        return "/"
    raise ValueError(f"Μη έγκυρος τοπικός δίσκος: '{raw}'.")


def is_system_drive(drive: str) -> bool:
    if not drive:
        return True
    if os.name == "nt":
        sys_drv = (os.environ.get("SystemDrive") or "C:").upper().rstrip("\\") + "\\"
        return drive.upper() == sys_drv
    return drive == "/"


def drive_dev_cache_roots(drive: str) -> list[Path]:
    """Find regenerable Python/test cache dirs on a specific drive (shallow, safe)."""
    root = Path(drive)
    if not root.is_dir() or _is_reparse(root):
        return []
    out: list[Path] = []
    _collect_project_pycache_dirs(root, out, max_depth=3)
    return out


def _is_reparse(path: Path) -> bool:
    try:
        st = os.lstat(path)
    except OSError:
        return True
    if path.is_symlink():
        return True
    return bool(getattr(st, "st_file_attributes", 0) & 0x0400)


def _chromium_cache_dirs(base: Path) -> list[Path]:
    if not base.exists() or _is_reparse(base):
        return []
    found: list[Path] = []
    with contextlib.suppress(OSError):
        for prof in base.iterdir():
            if not prof.is_dir() or _is_reparse(prof):
                continue
            if prof.name != "Default" and not prof.name.startswith("Profile "):
                continue
            for sub in ("Cache", "Code Cache", "GPUCache"):
                cand = prof / sub
                if cand.is_dir() and not _is_reparse(cand):
                    found.append(cand)
    return found


def _firefox_cache_dirs(local_app: Path) -> list[Path]:
    ff_base = local_app / "Mozilla" / "Firefox" / "Profiles"
    if not ff_base.is_dir() or _is_reparse(ff_base):
        return []
    found: list[Path] = []
    with contextlib.suppress(OSError):
        for prof in ff_base.iterdir():
            cand = prof / "cache2" / "entries"
            if cand.is_dir() and not _is_reparse(cand):
                found.append(cand)
    return found


def browser_cache_roots(override_local: Path | None = None) -> list[Path]:
    local_app = _local_app_dir(override_local)
    if local_app is None:
        return []
    bases = (
        local_app / "Google" / "Chrome" / "User Data",
        local_app / "Microsoft" / "Edge" / "User Data",
        local_app / "BraveSoftware" / "Brave-Browser" / "User Data",
    )
    roots: list[Path] = []
    for base in bases:
        roots.extend(_chromium_cache_dirs(base))
    roots.extend(_firefox_cache_dirs(local_app))
    return roots


def _collect_project_pycache_dirs(root: Path, out: list[Path], max_depth: int) -> None:
    target_names = {"__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache"}
    stack: list[tuple[Path, int]] = [(root, 0)]
    while stack:
        cur, depth = stack.pop()
        if depth > max_depth:
            continue
        with contextlib.suppress(OSError):
            for entry in cur.iterdir():
                if _is_reparse(entry) or not entry.is_dir() or entry.name.lower() in _DEV_PRUNE_DIRS:
                    continue
                if entry.name in target_names:
                    out.append(entry)
                elif depth < max_depth:
                    stack.append((entry, depth + 1))


def dev_cache_roots(project_root: Path | None = None, override_local: Path | None = None) -> list[Path]:
    roots: list[Path] = []
    local_app = _local_app_dir(override_local)
    if local_app is not None:
        for rel in (("pip", "Cache"), ("npm-cache",), ("uv", "cache")):
            cand = local_app.joinpath(*rel)
            if cand.is_dir() and not _is_reparse(cand):
                roots.append(cand)
    if project_root and project_root.is_dir() and not _is_reparse(project_root):
        _collect_project_pycache_dirs(project_root, roots, max_depth=4)
    return roots


def crash_dump_roots(override_local: Path | None = None) -> list[Path]:
    local = _local_app_dir(override_local)
    if local is None:
        return []
    cands = (local / "CrashDumps", local / "Microsoft" / "Windows" / "WER")
    return [p for p in cands if p.is_dir() and not p.is_symlink()]


def thumbnail_cache_roots(override_local: Path | None = None) -> list[Path]:
    local = _local_app_dir(override_local)
    if local is None:
        return []
    cand = local / "Microsoft" / "Windows" / "Explorer"
    return [cand] if cand.is_dir() and not cand.is_symlink() else []


def gpu_shader_cache_roots(override_local: Path | None = None) -> list[Path]:
    local = _local_app_dir(override_local)
    if local is None:
        return []
    cands = (
        local / "D3DSCache",
        local / "NVIDIA" / "DXCache",
        local / "NVIDIA" / "GLCache",
        local / "AMD" / "DxCache",
    )
    return [p for p in cands if p.is_dir() and not p.is_symlink()]


def old_installer_roots(override_downloads: Path | None = None) -> list[Path]:
    dl = override_downloads if override_downloads is not None else (Path.home() / "Downloads")
    return [dl] if dl.is_dir() and not dl.is_symlink() else []


def query_recycle_bin(drive: str = "") -> tuple[int, int]:
    """Return ``(file_count, total_bytes)`` in the Windows Recycle Bin (optionally scoped to *drive*)."""
    if os.name != "nt":
        return (0, 0)

    class _SHQUERYRBINFO(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_ulong), ("i64Size", ctypes.c_longlong), ("i64NumItems", ctypes.c_longlong)]

    info = _SHQUERYRBINFO()
    info.cbSize = ctypes.sizeof(info)
    target = drive or None
    with contextlib.suppress(OSError, AttributeError):
        if ctypes.windll.shell32.SHQueryRecycleBinW(target, ctypes.byref(info)) == 0:
            return (max(0, int(info.i64NumItems)), max(0, int(info.i64Size)))
    return (0, 0)


def empty_recycle_bin(drive: str = "") -> tuple[bool, str]:
    if os.name != "nt":
        return (False, "Recycle Bin cleanup is Windows-only.")
    flags = 0x0001 | 0x0002 | 0x0004  # NOCONFIRMATION | NOPROGRESSUI | NOSOUND
    target = drive or None
    try:
        res = ctypes.windll.shell32.SHEmptyRecycleBinW(None, target, flags)
        if res in (0, -2147418113):
            return (True, "")
        return (False, f"Windows Recycle Bin error code {res}")
    except (OSError, AttributeError) as exc:
        return (False, str(exc))


def reveal_large_file(
    target_path: str,
    *,
    project_root: Path | None = None,
    override_downloads: Path | None = None,
    drive: str = "",
) -> dict[str, Any]:
    """Safely open Windows Explorer highlighting a file strictly inside Downloads, active project, or selected drive."""
    raw = str(target_path or "").strip()
    if not raw:
        return {"error": "Κενή διαδρομή αρχείου."}
    try:
        resolved = Path(raw).expanduser().resolve()
    except (OSError, RuntimeError):
        return {"error": "Μη έγκυρη διαδρομή αρχείου."}
    if not resolved.is_file() or resolved.is_symlink():
        return {"error": "Το αρχείο δεν βρέθηκε."}

    allowed_roots: list[Path] = []
    dl = override_downloads if override_downloads is not None else (Path.home() / "Downloads")
    if dl.is_dir():
        allowed_roots.append(dl.resolve())
    if project_root and project_root.is_dir():
        allowed_roots.append(project_root.resolve())
    if drive:
        with contextlib.suppress(ValueError):
            norm = normalize_drive(drive)
            if norm and not is_system_drive(norm):
                allowed_roots.append(Path(norm).resolve())

    allowed = False
    for root in allowed_roots:
        with contextlib.suppress(ValueError):
            resolved.relative_to(root)
            allowed = True
            break
    if not allowed:
        return {"error": "Επιτρέπεται άνοιγμα μόνο αρχείων από Downloads, ενεργό project ή επιλεγμένο δίσκο."}

    if os.name == "nt":
        subprocess.Popen(["explorer.exe", f"/select,{resolved}"])  # quality: allow FG-DETACHED — launches Windows Explorer UI
    return {"ok": True, "path": str(resolved)}
