"""/review σε καθαρή υποεργασία: μόνο η εντολή και το diff, όχι όλη η συνεδρία.

Δοκιμή 2026-12-01: το /review μέσα στη συνεδρία κουβαλούσε ~55k tokens ιστορικού σε κάθε βήμα και έφτασε
τα ~604k για 11 αναγνώσεις. Όπως ο reviewer του Claude Code/Meu, ο έλεγχος τρέχει σε φρέσκο πλαίσιο με όριο
βημάτων· η αναφορά επιστρέφει ως απάντηση του turn και μένει στο ιστορικό για την επόμενη διόρθωση.
"""
from __future__ import annotations

import re

PREFIX = "[ΕΝΤΟΛΗ CODE REVIEW /review]"
REVIEW_COMMAND_STEPS = 6
BRIEF_LIMIT = 26000
_TOOL_MARKUP = re.compile(r"｜DSML｜|<\s*(?:tool_call|function_calls|invoke)\b", re.I)
NO_REPORT = ("Ο ελεγκτής εξάντλησε τον προϋπολογισμό του χωρίς να γράψει αναφορά. Ξανατρέξε /review "
             "ή στένεψε τον έλεγχο, π.χ. «/review ui.js».")


def _review_brief(agent) -> str:
    """Η αναπτυγμένη εντολή /review του τρέχοντος turn (τελευταίο μήνυμα χρήστη), αλλιώς ''."""
    for msg in reversed(agent.messages):
        if msg.get("role") == "user" and msg.get("_origin") != "internal":
            content = msg.get("content")
            return content if isinstance(content, str) and content.startswith(PREFIX) else ""
    return ""


def run_isolated(agent) -> str | None:
    """Τρέχει το /review ως υποεργασία· None αν δεν είναι /review ή αν η υποεργασία δεν επιτρέπεται
    (τότε συνεχίζει η κανονική ροή μέσα στη συνεδρία)."""
    brief = _review_brief(agent)
    if not brief or getattr(agent, "_child_depth", 0) or getattr(agent.repair, "pending", False):
        return None
    from .code_engine_orchestrator import review_answer_text

    raw = str(agent._run_subtask(brief, "ask", max_steps=REVIEW_COMMAND_STEPS, brief_limit=BRIEF_LIMIT) or "")
    if raw.startswith(("ΑΠΟΡΡΙΨΗ", "ΣΦΑΛΜΑ")):
        return None
    answer = review_answer_text(raw).strip()
    if not answer:
        return None
    if _TOOL_MARKUP.search(answer):  # κλήση εργαλείου γραμμένη ως κείμενο (π.χ. DSML) δεν είναι αναφορά
        answer = NO_REPORT
    agent.messages.append({"role": "assistant", "content": answer})
    agent.task.status = "complete"
    agent.events.emit("answer", text=answer, steps=1, tokens=dict(agent.tokens))
    return answer
