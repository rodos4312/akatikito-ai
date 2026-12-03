"""Στη ρίζα με πολλά έργα, η αναζήτηση μένει στο έργο της δουλειάς.

Δοκιμή 2026-12-01: «στο game TENDA COURIER» → όλες οι αναγνώσεις στο dada/, αλλά το search_project έψαξε σε 9
έργα· το μοντέλο είδε το courier/ui.js (άλλο παιχνίδι, παρόμοιο όνομα) και πήγε να το διαβάσει. Όπως Claude Code /
Meu: η δουλειά ανήκει στον φάκελο του έργου· άλλο έργο μόνο ρητά (path=".").
"""
from __future__ import annotations

from .projects_hub import is_projects_container
from .task_scope import task_scope, top_subfolder

FOCUS_NOTE = ("\n[Σημείωση: η αναζήτηση έγινε μόνο στο έργο «{project}/» της δουλειάς. "
              "Για όλα τα έργα: search_project με path=\".\".]")


def _single_read_project(agent) -> str | None:
    """Το έργο, αν όλα όσα διάβασε ο agent σε αυτή τη δουλειά είναι στον ίδιο φάκελο έργου."""
    tops = {top_subfolder(str(p)) for p in getattr(agent, "_task_reads", ()) or () if p}
    tops.discard(None)
    return next(iter(tops)) if len(tops) == 1 else None


def focus_search(agent, name: str, args: dict) -> str:
    """Περιορίζει το search_project χωρίς path στο έργο της δουλειάς· επιστρέφει σημείωση ή ''."""
    if name != "search_project" or str(args.get("path") or "").strip():
        return ""
    root = agent.ws.root
    if not is_projects_container(root):
        return ""
    project = task_scope(agent) or _single_read_project(agent)
    if not project or not (root / project).is_dir():
        return ""
    args["path"] = project
    return FOCUS_NOTE.format(project=project)
