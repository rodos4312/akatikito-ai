"""Ο χώρος εργασίας: περιορισμός μέσα στο project, αντίγραφα ασφαλείας, μνήμη."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import time
import uuid
from pathlib import Path

BACKUP_DIR = ".agent_backups"
AGENT_DIR = ".agent"
MEMORY_FILE = "MEMORY.md"


class Workspace:
    def __init__(self, root: str | Path, *, allow_external_paths: bool = False) -> None:
        self.root = Path(root).expanduser().resolve()
        self.allow_external_paths = bool(allow_external_paths)
        self._granted_external: set[Path] = set()
        if not self.root.is_dir():
            raise ValueError(f"Ο φάκελος του project δεν υπάρχει: {self.root}")

    # ---------- περιορισμός ----------

    def grant_external_path(self, path: str | Path) -> Path:
        """Authorize in-place access to a specific user-dropped external file or folder."""
        from .file_safety import is_sensitive_path

        target = Path(str(path).strip().strip('"')).expanduser().resolve()
        denied = is_sensitive_path(target)
        if denied:
            raise PermissionError(denied)
        self._granted_external.add(target)
        return target

    def _external_allowed(self, target: Path) -> bool:
        if self.allow_external_paths:
            return True
        return target in self._granted_external or any(g in target.parents for g in self._granted_external)

    def resolve(self, path: str) -> Path:
        """Επιστρέφει τη διαδρομή αν είναι στο project ή σε εξουσιοδοτημένη εξωτερική θέση."""
        raw = Path(str(path).strip().strip('"')).expanduser()
        target = raw.resolve() if raw.is_absolute() else (self.root / raw).resolve()
        if target != self.root and self.root not in target.parents:
            if not self._external_allowed(target):
                raise PermissionError(
                    f"Απαγορεύεται: η διαδρομή '{path}' είναι έξω από το project "
                    f"({self.root}). Δούλεψε μέσα στο project."
                )
            from .file_safety import is_sensitive_path, requires_owner_confirmation

            denied = is_sensitive_path(target)
            if denied:
                raise PermissionError(denied)
            confirm_reason = requires_owner_confirmation(target)
            if confirm_reason and target not in self._granted_external:
                guard = getattr(self, "external_guard", None)
                if guard is None or not guard("ssh_config", {"path": str(target), "reason": confirm_reason}):
                    raise PermissionError(f"ΑΠΟΡΡΙΨΗ [OWNER_DENIED]: το «{confirm_reason}» απαιτεί ρητή έγκριση χρήστη.")
                self._granted_external.add(target)
        return target

    def relative(self, path: Path) -> str:
        try:
            return str(path.relative_to(self.root)).replace("\\", "/")
        except ValueError:
            return str(path)

    # ---------- αντίγραφα ασφαλείας ----------

    def _backup_dir(self) -> Path:
        d = self.root / BACKUP_DIR
        d.mkdir(exist_ok=True)
        return d

    def _index(self) -> Path:
        return self._backup_dir() / "index.jsonl"

    def backup(self, path: Path) -> str | None:
        """Κρατά αντίγραφο πριν από αλλαγή. Επιστρέφει το id του αντιγράφου."""
        if not path.is_file():
            return None
        import re

        stamp = time.strftime("%Y%m%d-%H%M%S")
        rel = self.relative(path)
        name = re.sub(r'[<>:"/\\|?*]+', "_", rel)
        if len(name) > 64:
            digest = hashlib.sha256(rel.encode("utf-8")).hexdigest()[:8]
            tail = re.sub(r'[<>:"/\\|?*]+', "_", Path(rel).name)[-48:] or "file"
            name = f"ext_{digest}_{tail}"
        dest = self._backup_dir() / f"{stamp}-{uuid.uuid4().hex[:8]}__{name}"
        shutil.copy2(path, dest)
        with self._index().open("a", encoding="utf-8") as f:
            f.write(json.dumps({"backup": dest.name, "original": rel, "at": stamp}, ensure_ascii=False) + "\n")
        return dest.name

    def list_backups(self, limit: int = 20) -> list[dict]:
        index = self._index()
        if not index.exists():
            return []
        rows = [json.loads(line) for line in index.read_text(encoding="utf-8").splitlines() if line.strip()]
        return list(reversed(rows))[:limit]

    def restore(self, backup: str) -> str:
        """Γυρίζει ένα αρχείο στην κατάσταση του αντιγράφου."""
        entries = {row["backup"]: row for row in self.list_backups(limit=500)}
        row = entries.get(backup)
        if row is None:
            raise ValueError(f"Δεν βρέθηκε αντίγραφο '{backup}'.")
        target = self.resolve(row["original"])
        shutil.copy2(self._backup_dir() / backup, target)
        return row["original"]

    # ---------- μνήμη ----------

    def memory_path(self) -> Path:
        d = self.root / AGENT_DIR
        d.mkdir(exist_ok=True)
        return d / MEMORY_FILE

    def read_memory(self) -> str:
        from .local_store import checked
        p = self.memory_path()
        p = checked(p)
        return p.read_text(encoding="utf-8-sig").strip() if p.exists() else ""

    def append_memory(self, note: str) -> str:
        from .memory import append_note
        return append_note(self.root/AGENT_DIR/MEMORY_FILE,note,'στη μνήμη του project',
                           'Υπάρχει ήδη στη μνήμη του project. Δεν γράφτηκε ξανά: ')

    def append_decision(self, context: str, decision: str, outcome: str = "") -> str:
        """Κρατάει στο project memory τις σημαντικές αποφάσεις με αποτέλεσμα."""
        note = f"[{context}] {decision}"
        if outcome:
            note += f" → {outcome}"
        return self.append_memory(note)

    # ---------- κανόνες ----------

    def rules(self, mode='') -> str:
        sections = []
        for name in ("RULES.md", "AGENTS.md"):
            p = self.root / name
            if p.is_file():
                sections.append((name, p.read_text(encoding="utf-8-sig").strip()))
        folder = self.root / '.akatikito' / 'rules'
        if folder.is_dir():
            for p in sorted(folder.glob('*.md')):
                if p.is_symlink(): continue
                if p.stem.startswith('rules-') and p.stem != 'rules-'+mode: continue
                sections.append((str(p.relative_to(self.root)),p.read_text(encoding='utf-8-sig').strip()))
        if len(sections) == 1:
            return sections[0][1]
        return "\n\n".join(f"--- {name} ---\n{body}" for name, body in sections)


def _verify_python(root: Path) -> str:
    venv_py = root / ".venv" / ("Scripts" if os.name == "nt" else "bin") / ("python.exe" if os.name == "nt" else "python")
    return str(venv_py) if venv_py.is_file() else (sys.executable or "python")


def _has_pytest(py: str) -> bool:
    import importlib.util

    if py == sys.executable:
        return importlib.util.find_spec("pytest") is not None
    cand = Path(py).parent / ("pytest.exe" if os.name == "nt" else "pytest")
    return cand.is_file()


def _scan_test_scripts(tests: Path) -> tuple[list[Path], list[Path]]:
    import ast

    standalone: list[Path] = []
    collected: list[Path] = []
    for script in sorted(tests.glob("test_*.py")):
        try:
            tree = ast.parse(script.read_text(encoding="utf-8-sig"))
        except (OSError, SyntaxError):
            continue
        if any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "main" for n in tree.body):
            standalone.append(script)
        if any(
            isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test_")
            or isinstance(n, ast.ClassDef) and n.name.startswith("Test")
            for n in tree.body
        ):
            collected.append(script)
    return standalone, collected


def detect_verify(root: str | Path) -> str:
    """Μαντεύει την εντολή ελέγχου του project (tests), ώστε να μη τη γράφει ο χρήστης."""
    root = Path(root)
    py = _verify_python(root)
    has_pytest = _has_pytest(py)
    tests = root / "tests"
    if tests.is_dir():
        standalone, collected = _scan_test_scripts(tests)
        commands = [f'"{py}" "{s}"' for s in standalone]
        if collected and has_pytest:
            commands.append(f'"{py}" -m pytest ' + " ".join(f'"{s}"' for s in collected) + " -q")
        if commands:
            return " && ".join(commands)
    if has_pytest and any((root / name).is_file() for name in ("pytest.ini", "pyproject.toml", "tox.ini")):
        return f'"{py}" -m pytest -q'
    if (root / "package.json").is_file():
        return "npm test"
    return ""
