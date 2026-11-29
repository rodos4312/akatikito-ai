"""Turn pacing: keep a working turn from polishing itself into a token bill.

Steps are a poor budget — with a 400-step ceiling the loop's own pacing hint only fires at
260 — so the real signals are effort: the same file rewritten again and again, more test
files than the task needs, or a check that already passed twice. Each trigger speaks once,
through a note attached to the trailing tool result (cache-friendly).
"""

from __future__ import annotations

REWRITE_LIMIT = 3
NEW_TEST_LIMIT = 2
GREEN_LIMIT = 2


def append_note(agent, note: str) -> None:
    """Attach a pacing note to the latest trailing tool result when possible (cache-friendly)."""
    if agent.messages and agent.messages[-1].get("role") == "tool" and isinstance(agent.messages[-1].get("content"), str):
        agent.messages[-1]["content"] = agent.messages[-1]["content"].rstrip() + "\n\n" + note
        return
    agent.messages.append({"role": "user", "content": note, "_origin": "internal"})


def is_test_file(path: str) -> bool:
    low = str(path or "").lower()
    name = low.rsplit("/", 1)[-1]
    return low.startswith("tests/") or "/tests/" in low or name.startswith("test_") or name.endswith("_test.py")


def maybe_effort_nudge(agent) -> None:
    """Fire each over-polishing trigger once."""
    if getattr(agent, "mode", "") not in ("code", "debug"):
        return
    nudged = getattr(agent, "_effort_nudged", None)
    if nudged is None:
        return
    counts = getattr(agent, "_rewrite_counts", {}) or {}
    heavy = sorted(p for p, n in counts.items() if n >= REWRITE_LIMIT)
    if heavy and "rewrite" not in nudged:
        nudged.add("rewrite")
        append_note(
            agent,
            f"[ΥΠΕΡΒΟΛΙΚΟ REWRITE] Ξαναέγραψες ολόκληρο το {', '.join(heavy[:3])} "
            f"{REWRITE_LIMIT}+ φορές. Κάνε μικρές αλλαγές (edit/replace) ή ολοκλήρωσε με complete_task.",
        )
    tests = getattr(agent, "_new_tests", set()) or set()
    if len(tests) > NEW_TEST_LIMIT and "tests" not in nudged:
        nudged.add("tests")
        append_note(
            agent,
            f"[ΠΟΛΛΑ ΤΕΣΤ] Δημιούργησες {len(tests)} αρχεία τεστ. Ένα αρκεί — μην προσθέσεις άλλο, "
            "κανε έναν τελικό έλεγχο και ολοκλήρωσε.",
        )
    if int(getattr(agent, "_green_checks", 0) or 0) >= GREEN_LIMIT and "green" not in nudged:
        nudged.add("green")
        append_note(
            agent,
            "[Ο ΕΛΕΓΧΟΣ ΠΕΡΑΣΕ ΗΔΗ] Μην προσθέσεις άλλες αλλαγές ή tests· κλείσε με complete_task "
            "και σύντομη αναφορά του τι δοκιμάστηκε.",
        )


def note_green_check(agent) -> None:
    """Count a passing verify run; two of them mean the turn is done."""
    agent._green_checks = int(getattr(agent, "_green_checks", 0) or 0) + 1
    maybe_effort_nudge(agent)


def maybe_step_budget_nudge(agent, step: int, nudged: set[str], limit: int) -> None:
    """Hints at 65%% and 85%% of the effective step limit so turns finish cleanly."""
    if limit < 10 or getattr(agent, "mode", "") not in ("code", "debug"):
        return
    warn_at = max(6, int(limit * 0.65))
    wrap_at = max(warn_at + 2, int(limit * 0.85))
    if step >= wrap_at and "wrap" not in nudged:
        nudged.add("wrap")
        append_note(
            agent,
            f"[ΤΕΛΙΚΗ ΕΥΘΕΙΑ: βήμα {step}/{limit}] Ολοκλήρωσε τώρα: κάνε μόνο την απαραίτητη "
            "τελική αλλαγή, τρέξε 1 τελικό έλεγχο και δώσε καθαρή απάντηση στον χρήστη. "
            "Μην ξεκινάς νέο fine-tuning.",
        )
    elif step >= warn_at and "pace" not in nudged:
        nudged.add("pace")
        append_note(
            agent,
            f"[ΡΥΘΜΟΣ ΒΗΜΑΤΩΝ: βήμα {step}/{limit}] Ομαδοποίησε τις υπόλοιπες αλλαγές "
            "σε 1-2 edits και απέφυγε επαναληπτικά micro-edits ή πολλαπλά run_command — "
            "μόλις περάσει ο έλεγχος, κλείσε με την τελική απάντηση.",
        )
