"""Απάντηση που τελειώνει με πρόθεση («Let me run tests.», «Θα τρέξω τα tests», «Τώρα το UI:») χωρίς κλήση
εργαλείου δεν είναι τελική απάντηση: το μοντέλο σταμάτησε στη μέση.

Δοκιμή 2026-12-01: το /review «τελείωσε» με τη σκέψη του (8.769 χαρακτήρες) που κατέληγε «Let me run tests.»·
η αναφορά δεν γράφτηκε ποτέ και ο χρήστης είδε έναν agent που «δεν κάνει τίποτα». Μία υπενθύμιση ανά turn.
"""
from __future__ import annotations

import re

from .intent import normal

_INTENT_EN = re.compile(r"^(?:ok[,.]?\s+)?(?:now\s+|next[,]?\s+|then\s+)?(?:let me|let's|i'll|i will|i am going to|i'm going to)\b")
_INTENT_EL = re.compile(r"^(?:ok[,.]?\s+|τωρα\s+|μετα\s+|επομενωσ\s+)?(?:θα\s+\w+|ασ\s+\w+|παμε να)\b")
NUDGE = ("[ΗΜΙΤΕΛΗΣ ΑΠΑΝΤΗΣΗ] Η απάντησή σου τελειώνει με κάτι που είπες ότι θα κάνεις, χωρίς να το κάνεις. "
         "Κάνε το τώρα με το κατάλληλο εργαλείο, ή γράψε την ΤΕΛΙΚΗ αναφορά σου στον χρήστη (όχι τις σκέψεις σου).")


def ends_on_intention(text: str) -> bool:
    """Η τελευταία πρόταση είναι πρόθεση («Let me …», «Θα …») ή τελειώνει με «:» (προαναγγελία)."""
    stripped = str(text or "").strip()
    if not stripped:
        return False
    if stripped.endswith(":"):
        return True
    last = re.split(r"(?<=[.!?…])\s+|\n+", stripped)[-1].strip()
    low = normal(last)
    return bool(_INTENT_EN.search(low) or _INTENT_EL.search(low))


def _turn_used_tools(messages) -> bool:
    """Έτρεξε εργαλείο μετά το τελευταίο μήνυμα του χρήστη; Χωρίς δουλειά, το «Θα απαντώ πιο σύντομα.» είναι
    δέσμευση συζήτησης, όχι ημιτελές βήμα."""
    for msg in reversed(messages):
        if msg.get("role") == "tool":
            return True
        if msg.get("role") == "user" and msg.get("_origin") != "internal":
            return False
    return False


def nudge_if_unfinished(agent, content: str) -> bool:
    """Αν υπάρχει εκκρεμές steer ή η απάντηση είναι ημιτελής, συνέχισε για ένα ακόμη βήμα."""
    if callable(getattr(agent, "_has_pending_steer", None)) and agent._has_pending_steer():
        return True
    if getattr(agent, "_awaiting_plan_approval", False) or not ends_on_intention(content):
        return False
    if not _turn_used_tools(agent.messages):
        return False
    turn = getattr(agent, "_turn_id", None)
    if getattr(agent, "_intent_nudged_turn", object()) == turn:
        return False
    agent._intent_nudged_turn = turn
    agent.messages.append({"role": "user", "content": NUDGE, "_origin": "internal"})
    return True


def nudge_verify_on_stop(agent, can_repair: bool) -> tuple[bool, bool]:
    """Meu-style bounded verify-on-stop gate (max 2 nudges). Returns (nudged, verified)."""
    verify_cmd = str(getattr(agent.config, "verify_command", "") or "").strip()
    verified = not verify_cmd or agent._verified_generation == agent._mutation_generation
    if verified or not getattr(agent, "_task_writes", None) or not can_repair:
        return False, verified
    count = int(getattr(agent, "_verify_stop_nudges", 0) or 0)
    if count >= 2:
        return False, verified
    agent._verify_stop_nudges = count + 1
    agent.messages.append({
        "role": "user",
        "content": (
            f"[VERIFY ON STOP ({agent._verify_stop_nudges}/2)] Έγιναν αλλαγές αρχείων χωρίς έλεγχο "
            f"μετά την τελευταία τροποποίηση. Τρέξε `{verify_cmd}` και δώσε την τελική απάντηση."
        ),
        "_origin": "internal",
    })
    return True, False
