"""«Σχέδιο πρώτα»: ο χρήστης βλέπει και εγκρίνει το σχέδιο πριν από οποιαδήποτε υλοποίηση.

Όταν ο χρήστης ζητά ρητά σχέδιο πριν φτιαχτεί κάτι, το turn περιορίζεται σε εργαλεία
ανάγνωσης χωρίς clarify_user: το σχέδιο είναι η τελική απάντηση και ο agent περιμένει.
Το επόμενο μήνυμα του χρήστη είναι έγκριση, ακύρωση ή αλλαγές (που ξαναγράφουν το σχέδιο).
Το system prompt δεν αλλάζει· η οδηγία μπαίνει μόνο στο μήνυμα του χρήστη αυτού του turn.
"""
from __future__ import annotations

import re

from . import modes
from .intent import normal

GATE_NOTE = (
    "[ΣΧΕΔΙΟ ΠΡΩΤΑ] Ο χρήστης θέλει να δει και να εγκρίνει το σχέδιο πριν από οποιαδήποτε υλοποίηση. "
    "Σε αυτό το βήμα μπορείς μόνο να διαβάσεις. Γράψε το σχέδιο ως τελική απάντηση και σταμάτα. "
    "Μη ρωτήσεις «να ξεκινήσω;» και μην προτείνεις λειτουργίες που δεν ζήτησε· "
    "η εφαρμογή του δείχνει κουμπιά έγκρισης/αλλαγών."
)
APPROVED_NOTE = (
    "[ΣΧΕΔΙΟ ΕΓΚΡΙΘΗΚΕ] Πριν γράψεις κώδικα, κάλεσε update_todos με τα βήματα του εγκεκριμένου σχεδίου "
    "(σύντομοι τίτλοι, έως 8). Καθώς προχωράς, ενημέρωνε το checklist: in_progress στο τρέχον βήμα, "
    "done μόνο με απόδειξη. Ο χρήστης βλέπει αυτή τη λίστα ως πρόοδο του σχεδίου. "
    "Αν η δουλειά έχει αριθμούς που πρέπει να ισορροπούν (οικονομία παιχνιδιού, τιμές, κόστη, χρόνοι), "
    "πριν γράψεις τη λογική κάνε τον λογαριασμό: έσοδα ανά μονάδα, έξοδα ανά ημέρα, αρχικά κεφάλαια, "
    "και πόσα βγάζει ο παίκτης την 1η ημέρα / σε πόσες ημέρες φτάνει το πρώτο ορόσημο (ένα node -e ή python -c). "
    "Βάλε αυτά τα νούμερα στον κώδικα και επιβεβαίωσέ τα με έναν έλεγχο· μην τα ψάχνεις με διαδοχικές προσομοιώσεις."
)
APPROVE_TEXT ="Εγκρίνω το σχέδιο. Προχώρα στην υλοποίηση όπως το περιέγραψες."

_PLAN_NOUN = r"(?:σχεδι[οα]|πλανο|sxedi[oa]|plano|plan)"
_BEFORE = r"(?:πρωτα|πριν|prota|prin|first|before)"
_PLAN_FIRST = (
    re.compile(rf"\b{_PLAN_NOUN}\b(?:\W+\w+){{0,6}}?\W+{_BEFORE}\b"),
    re.compile(rf"\b{_BEFORE}\b(?:\W+\w+){{0,6}}?\W+{_PLAN_NOUN}\b"),
    re.compile(r"\b(?:να|na)\s+(?:το\s+|to\s+)?(?:εγκρινω|egkrino|egrino)\b"),
    re.compile(r"\blet me (?:approve|review)\b|\bfor my approval\b"),
    # «φτιάξε ένα σχέδιο να δω αν θέλω αλλαγές» (και ορθογραφικές παραλλαγές όπως «alages»)
    re.compile(rf"\b{_PLAN_NOUN}\b(?:\W+\w+){{0,8}}?\W+(?:να δω|να δουμε|na do|na dw|na doume|to see|to review|αλλαγ\w*|al+ag\w*)"),
)
_APPROVE = re.compile(
    r"^(?:ναι|nai|ok|οκ|οκει|okay|yes|εγκρινω|egkrino|egrino|συμφωνω|symfono|προχωρα|proxora|ξεκινα|ksekina|"
    r"go|go ahead|τελεια|teleia|καλο|kalo|μια χαρα|mia xara)\b"
)
_CANCEL = re.compile(r"^(?:ακυρ\w*|akyr\w*|cancel\w*|ασ το|ας το|ase to|σταματα|stamata|stop|οχι|oxi|no)\b")
_HAS_CHANGES = re.compile(r"\b(?:αλλα|alla|but|αλλαγ\w*|allag\w*|αλλαξ\w*|allaks\w*|allax\w*|προσθεσ\w*|prosthes\w*|βγαλ\w*|vgal\w*|χωρισ|xoris|without)\b")


def wants_plan_first(text: str) -> bool:
    """Ο χρήστης ζήτησε ρητά να δει σχέδιο πριν από την υλοποίηση."""
    value = normal(text)
    return any(p.search(value) for p in _PLAN_FIRST)


def plan_reply_kind(text: str) -> str:
    """Απάντηση στο σχέδιο: 'approve', 'cancel' ή 'changes'."""
    value = re.sub(r"^[^\w]+", "", normal(text)).strip()
    if value.startswith(normal(APPROVE_TEXT)[:20]):
        return "approve"
    if _HAS_CHANGES.search(value):
        return "changes"
    if _CANCEL.match(value) and len(value.split()) <= 4:
        return "cancel"
    if _APPROVE.match(value) and len(value.split()) <= 8:
        return "approve"
    return "changes"


def resolve_turn(agent, text: str, internal: bool) -> tuple[bool, str]:
    """Επιστρέφει (κλείδωμα σε σχέδιο, στόχος της εργασίας· το ίδιο το κείμενο όταν δεν αλλάζει)."""
    if internal:
        return False, text
    goal = getattr(agent, "_plan_gate_goal", "")
    if getattr(agent, "_awaiting_plan_approval", False) and goal:
        agent._awaiting_plan_approval = False
        kind = plan_reply_kind(text)
        if kind == "approve":
            agent._plan_gate_goal = ""
            agent._plan_just_approved = True
            return False, goal
        if kind == "cancel":
            agent._plan_gate_goal = ""
            return False, text
        return True, f"{goal}\n\nΑλλαγές στο σχέδιο από τον χρήστη: {text}"
    agent._awaiting_plan_approval = False
    agent._plan_gate_goal = ""
    return wants_plan_first(text), text


def apply(agent, locked: bool, goal: str, text: str, can_repair: bool) -> tuple[str, bool]:
    if locked:
        return lock_turn(agent, goal, text)
    if getattr(agent, "_plan_just_approved", False):
        # Μετά την έγκριση ο χρήστης βλέπει την πρόοδο πάνω στα βήματα του σχεδίου (λίστα εργασιών στο UI).
        agent._plan_just_approved = False
        return f"{text}\n\n{APPROVED_NOTE}", can_repair
    if has_numbered_items(text) and not text.startswith("[ΕΝΤΟΛΗ"):  # όχι στις οδηγίες εντολών όπως /review
        return f"{text}\n\n{NUMBERED_NOTE}", can_repair
    return text, can_repair


NUMBERED_NOTE = ("[ΛΙΣΤΑ] Το αίτημα έχει αριθμημένα σημεία: κάλεσε πρώτα update_todos με ένα βήμα για ΚΑΘΕ σημείο "
                 "και ενημέρωνέ το καθώς προχωράς.")


def has_numbered_items(text: str) -> bool:
    """«1) … 2) … 3) …» ή «1. … 2. …»: τουλάχιστον δύο αριθμημένα σημεία στο μήνυμα του χρήστη."""
    return len(re.findall(r"(?:^|\s)\d{1,2}[).]\s", str(text or ""))) >= 2


def pending(agent) -> bool:
    return bool(agent and getattr(agent, "_awaiting_plan_approval", False))


def lock_turn(agent, goal: str, text: str) -> tuple[str, bool]:
    """Μόνο ανάγνωση, χωρίς clarify_user, αναμονή έγκρισης· επιστρέφει (μήνυμα με την οδηγία, can_repair=False)."""
    agent._turn_tools &= set(modes.allowed_tools("ask"))
    agent._turn_tools.discard("clarify_user")
    agent.ws.turn_allowed_tools = agent._turn_tools
    agent._turn_requires_completion = False
    agent._awaiting_plan_approval = True
    agent._plan_gate_goal = goal[:4000]
    return f"{text}\n\n{GATE_NOTE}", False


def record_interim(state, data: dict) -> None:
    """Κείμενο που έγραψε ο agent πριν από εργαλεία (π.χ. ένα σχέδιο) μένει στο ιστορικό της συνομιλίας."""
    text = str(data.get("text") or "").strip()
    if text:
        agent = getattr(state, "agent", None)
        state.transcript.append({"role": "assistant", "text": text, "interim": True,
                                 "model": agent.config.model if agent else "", "provider": state.settings.provider})
