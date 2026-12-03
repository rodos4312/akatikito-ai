"""Scripts μέσα σε συνταγή: η γνώση δεν μένει περιγραφή, γίνεται εκτελέσιμο εργαλείο.

Δομή (δίπλα στο υπάρχον `<όνομα>.md`, χωρίς να το αγγίζει):

    <project>/.akatikito/skills/
    ├─ kantina-setup.md
    └─ kantina-setup/
       └─ scripts/
          └─ balance_check.py

Κανόνες ασφάλειας:
- Το όνομα συνταγής και το όνομα script περνούν από αυστηρό έλεγχο· καμία διαδρομή.
- Το script εκτελείται **μόνο** μέσω `tools.run_command`, άρα περνούν οι ίδιοι έλεγχοι
  κινδύνου και έγκρισης με κάθε άλλη εντολή. Δεν υπάρχει δεύτερος δρόμος εκτέλεσης.
- Εκτελείται με τον ίδιο Python/Node που τρέχει και τις κανονικές εντολές του project.
"""
from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,63}$")
SCRIPT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
RUNNERS = {".py": "python", ".js": "node", ".mjs": "node", ".sh": "sh", ".ps1": "powershell"}


def scripts_dir(project_root, name: str) -> Path:
    if not NAME_RE.match(str(name or "")):
        raise ValueError("Μη έγκυρο όνομα συνταγής.")
    return Path(project_root) / ".akatikito" / "skills" / str(name) / "scripts"


def list_scripts(project_root, name: str) -> list[str]:
    """Ονόματα script που υπάρχουν για τη συνταγή (ταξινομημένα, χωρίς διαδρομές)."""
    try:
        folder = scripts_dir(project_root, name)
    except ValueError:
        return []
    if not folder.is_dir():
        return []
    out = []
    for path in sorted(folder.iterdir())[:20]:
        if path.is_file() and path.suffix.lower() in RUNNERS and SCRIPT_RE.match(path.name):
            out.append(path.name)
    return out


def resolve(project_root, name: str, script: str) -> Path:
    folder = scripts_dir(project_root, name)
    if not SCRIPT_RE.match(str(script or "")):
        raise ValueError("Μη έγκυρο όνομα script.")
    target = (folder / script).resolve()
    if folder.resolve() not in target.parents:
        raise ValueError("Το script πρέπει να είναι μέσα στον φάκελο scripts της συνταγής.")
    if not target.is_file():
        raise ValueError(f"Δεν βρήκα το script '{script}' στη συνταγή '{name}'.")
    if target.suffix.lower() not in RUNNERS:
        raise ValueError("Επιτρέπονται μόνο .py, .js, .mjs, .sh, .ps1.")
    return target


def command_for(project_root, name: str, script: str, args: str = "") -> str:
    """Η εντολή που θα περάσει από τον κανονικό έλεγχο του `run_command`."""
    target = resolve(project_root, name, script)
    runner = RUNNERS[target.suffix.lower()]
    if runner == "python":
        exe = sys.executable or "python"
        base = f'"{exe}" "{target}"'
    elif runner == "node":
        base = f'node "{target}"'
    elif runner == "sh":
        base = f'sh "{target}"'
    else:
        base = f'powershell -NoProfile -File "{target}"'
    extra = str(args or "").strip()
    if extra:
        if len(extra) > 500 or "\n" in extra or "\r" in extra:
            raise ValueError("Τα ορίσματα script είναι έως 500 χαρακτήρες, μία γραμμή.")
        base += " " + extra
    return base


def save_script(project_root, name: str, source: Path, *, keep_name: bool = True) -> Path:
    """Αντιγράφει ένα script που δούλεψε μέσα στη συνταγή (χωρίς να σβήσει το αρχικό)."""
    if not NAME_RE.match(str(name or "")):
        raise ValueError("Μη έγκυρο όνομα συνταγής.")
    src = Path(source)
    if not src.is_file() or src.suffix.lower() not in RUNNERS:
        raise ValueError("Μόνο υπαρκτό .py/.js/.mjs/.sh/.ps1.")
    if src.stat().st_size > 512 * 1024:
        raise ValueError("Script έως 512 KiB.")
    target_dir = scripts_dir(project_root, name)
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / (src.name if keep_name else "script" + src.suffix)
    if not SCRIPT_RE.match(target.name):
        raise ValueError("Μη έγκυρο όνομα αρχείου script.")
    shutil.copyfile(src, target)
    return target
