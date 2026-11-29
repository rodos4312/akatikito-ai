"""MEU-style `/btw` Side Questions: answer a quick question ABOUT the conversation
while the main task continues running — without mutating main history, tools, or prompt cache.
"""
from __future__ import annotations

from typing import Any

_MAX_MSG_CHARS = 1800
_MAX_TRANSCRIPT_CHARS = 18_000

_SIDE_SYSTEM_PROMPT = (
    "Είσαι ο Akatikito. Ο χρήστης έκανε μια γρήγορη πλαϊνή ερώτηση (/btw) ενώ η κύρια εργασία "
    "συνεχίζεται στο παρασκήνιο.\n"
    "Κανόνες:\n"
    "- Απάντησε ΜΟΝΟ στην πλαϊνή ερώτηση, χρησιμοποιώντας τη συνομιλία ως πλαίσιο.\n"
    "- ΜΗΝ καλείς εργαλεία (είναι απενεργοποιημένα) και ΜΗΝ συνεχίζεις/διορθώνεις το κύριο task.\n"
    "- Να είσαι σύντομος, καθαρός και άμεσος."
)


def render_context_snapshot(transcript: list[dict[str, Any]], char_budget: int = _MAX_TRANSCRIPT_CHARS) -> str:
    """Build a newest-biased plain-text snapshot of the active conversation."""
    chunks: list[str] = []
    used = 0
    for row in reversed(list(transcript or [])):
        if not isinstance(row, dict):
            continue
        role = str(row.get("role") or "user").upper()
        text = str(row.get("text") or "").strip()
        if not text:
            continue
        piece = f"{role}: {text[:_MAX_MSG_CHARS]}"
        if used + len(piece) > char_budget and chunks:
            break
        chunks.append(piece)
        used += len(piece) + 2
    chunks.reverse()
    return "\n\n".join(chunks)


def answer_side_question(state: Any, question: str) -> dict[str, Any]:
    """Run a detached, tool-free one-shot LLM call for `/btw <question>` without touching main state."""
    clean = str(question or "").strip()
    if clean.lower().startswith("/btw"):
        clean = clean[4:].strip()
    if not clean:
        return {"error": "Γράψε μια ερώτηση μετά το /btw (π.χ. /btw τι κάνει αυτό το αρχείο;)."}
    agent = getattr(state, "agent", None)
    if agent is None or getattr(agent, "model", None) is None:
        return {"error": "Συνδέσου πρώτα με ένα μοντέλο."}

    snapshot = render_context_snapshot(list(getattr(state, "transcript", None) or []))
    user_block = (
        f"Πρόσφατη συνομιλία (μόνο για πλαίσιο):\n{snapshot}\n\nΠλαϊνή ερώτηση (/btw): {clean}"
        if snapshot
        else f"Πλαϊνή ερώτηση (/btw): {clean}"
    )
    messages = [
        {"role": "system", "content": _SIDE_SYSTEM_PROMPT},
        {"role": "user", "content": user_block},
    ]
    try:
        from .model import OpenAIModel

        # Use a detached client so we never interfere with an active stream on the main agent!
        if isinstance(agent.model, OpenAIModel):
            from dataclasses import replace

            side_cfg = replace(agent.config, stream_responses=False)
            client = OpenAIModel(side_cfg)
        else:
            client = agent.model
        reply, _usage = client.chat(messages, tools=None, cache_key=None)
        answer = str((reply or {}).get("content") or "").strip() or "(χωρίς απάντηση)"
        return {"ok": True, "question": clean, "answer": answer, "model": str(getattr(agent.config, "model", ""))}
    except Exception as exc:  # quality: allow BLE001 — side question must never crash or affect main turn
        return {"error": f"Αποτυχία /btw: {type(exc).__name__}: {exc}"}
