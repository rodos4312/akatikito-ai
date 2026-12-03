"""Πολιτική εγγραφής αρχείων: μία πηγή αλήθειας για τις δύο φραγές.

Χωρισμένο από το tools.py ώστε να μένει κάθε αρχείο κάτω από 800 γραμμές.
"""
from __future__ import annotations

from pathlib import Path

LOOSE_ROOT_DENIAL = (
    "ΑΠΟΡΡΙΨΗ: βρίσκεσαι στη ρίζα του Χώρου Έργων. Μην γράφεις χύμα αρχεία εδώ — "
    "δημιούργησε πρώτα φάκελο έργου με το όνομα της δουλειάς και γράψε μέσα, "
    "π.χ. `kantina-tycoon/index.html`, `kantina-tycoon/style.css`."
)

def protect_live_source(target: Path) -> None:
    live = Path(__file__).resolve().parents[1]
    if target == live or live in target.parents:
        raise PermissionError("Η εφαρμογή αλλάζει μόνο μέσω Αυτοαναβάθμιση, σε ελεγμένο αντίγραφο.")


def loose_in_projects_root(ws, target: Path) -> bool:
    """True όταν ο στόχος είναι χύμα αρχείο στη ρίζα του Χώρου Έργων (root έργων).

    Σε root έργων κάθε εργασία ζει σε δικό της υποφάκελο. Χύμα αρχεία στη ρίζα
    είναι το πιο συχνό λάθος («έγραψε 9 αρχεία στο root αντί σε φάκελο έργου»).
    """
    from .projects_hub import is_projects_container

    root = Path(ws.root)
    # Αποθετήριο εφαρμογής δεν είναι «χώρος έργων»: έχει δικό του κώδικα στη ρίζα
    # (π.χ. ο υποψήφιος φάκελος της Αυτοαναβάθμισης). Αλλιώς το PLAN.md και τα
    # αρχεία του έργου θα απορρίπτονταν ως «χύμα στη ρίζα».
    if (root / "akatikito").is_dir() or (root / "pyproject.toml").is_file() or (root / ".github").is_dir():
        return False
    if not is_projects_container(root, getattr(ws, "advanced_settings", None)):
        return False
    try:
        rel = target.resolve().relative_to(Path(ws.root).resolve())
    except (OSError, ValueError):
        return False
    return len(rel.parts) == 1


_LOOSE_ROOT_DENIAL = (
    "ΑΠΟΡΡΙΨΗ: βρίσκεσαι στη ρίζα του Χώρου Έργων. Μην γράφεις χύμα αρχεία εδώ — "
    "δημιούργησε πρώτα φάκελο έργου με το όνομα της δουλειάς και γράψε μέσα, "
    "π.χ. `kantina-tycoon/index.html`, `kantina-tycoon/style.css`."
)




