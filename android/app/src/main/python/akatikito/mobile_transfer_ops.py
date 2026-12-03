"""Safe folder-ZIP export and SHA-256 helpers for Mobile File Manager Pro."""
from __future__ import annotations

import hashlib
import os
import tempfile
import zipfile
from pathlib import Path

MAX_ZIP_FILES = 1500
MAX_ZIP_BYTES = 150 * 1024 * 1024  # 150 MiB uncompressed cap
_ZIP_SKIP_DIRS = frozenset({".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache", ".mypy_cache"})


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _collect_zip_entries(target: Path) -> list[tuple[Path, str]]:
    entries: list[tuple[Path, str]] = []
    total_bytes = 0
    for dirpath, dirnames, filenames in os.walk(target, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d not in _ZIP_SKIP_DIRS)
        cur = Path(dirpath)
        for fname in sorted(filenames):
            fpath = cur / fname
            if fpath.is_symlink() or not fpath.is_file():
                continue
            try:
                sz = fpath.stat().st_size
            except OSError:
                continue
            total_bytes += sz
            if len(entries) >= MAX_ZIP_FILES or total_bytes > MAX_ZIP_BYTES:
                raise ValueError("Ο φάκελος ξεπερνά το όριο λήψης (150 MB / 1500 αρχεία).")
            entries.append((fpath, fpath.relative_to(target).as_posix()))
    return entries


def build_safe_folder_zip(root: Path, rel_dir: str) -> tuple[Path, str, str]:
    """Create a temporary ZIP of *rel_dir* strictly inside *root*.

    Returns ``(temp_zip_path, download_filename, sha256_hex)``. Caller must unlink ``temp_zip_path``.
    """
    from .tools import Workspace

    ws = Workspace(root)
    clean = str(rel_dir or ".").strip().replace("\\", "/")
    target = ws.root if clean in ("", ".") else ws.resolve(clean)
    if not target.exists() or not target.is_dir() or target.is_symlink():
        raise ValueError("Ο φάκελος δεν βρέθηκε.")

    base_name = (target.name or "project").strip() or "project"
    safe_zip_name = "".join(c if c.isalnum() or c in "._- " else "_" for c in base_name).strip() or "folder"
    entries = _collect_zip_entries(target)
    fd, tmp_name = tempfile.mkstemp(prefix="akatikito-mob-", suffix=".zip")
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for fpath, arc in entries:
                zf.write(fpath, arcname=arc)
        return tmp_path, f"{safe_zip_name}.zip", file_sha256(tmp_path)
    except BaseException:  # quality: allow BLE001 — cleanup temp zip before re-raising
        tmp_path.unlink(missing_ok=True)
        raise
