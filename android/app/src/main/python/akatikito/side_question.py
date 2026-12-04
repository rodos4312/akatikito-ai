"""MEU-style `/btw` Side Questions: answer a quick question ABOUT the conversation
while the main task continues running — without mutating main history, tools, or prompt cache.
"""
from __future__ import annotations

import copy
from typing import Any

_MAX_MSG_CHARS = 1800
_MAX_TRANSCRIPT_CHARS = 18_000
_FORK_ALLOWED_KEYS = ("role", "content", "tool_calls", "tool_call_id", "name")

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


def _detached_side_client(agent: Any) -> Any:
    """Return a detached client when using OpenAIModel so active streams stay untouched."""
    from .model import OpenAIModel

    if isinstance(agent.model, OpenAIModel):
        from dataclasses import replace

        return OpenAIModel(replace(agent.config, stream_responses=False))
    return agent.model


def _clean_fork_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cleaned: list[dict[str, Any]] = []
    for msg in messages:
        if not isinstance(msg, dict):
            continue
        item = {k: copy.deepcopy(msg[k]) for k in _FORK_ALLOWED_KEYS if k in msg}
        if "role" in item and "content" in item:
            cleaned.append(item)
    return cleaned


def answer_via_fork(agent: Any, question: str, max_steps: int = 3) -> dict[str, Any] | None:
    """Fork active conversation with warm system prompt & frozen tools[]; never mutates agent.messages."""
    raw_msgs = getattr(agent, "messages", None)
    if not isinstance(raw_msgs, list) or not raw_msgs or raw_msgs[0].get("role") != "system":
        return None
    fork_msgs = _clean_fork_messages(raw_msgs)
    if not fork_msgs or fork_msgs[0].get("role") != "system":
        return None

    fork_msgs.append({
        "role": "user",
        "content": (
            "[ΠΛΑΪΝΗ ΕΡΩΤΗΣΗ /btw — ΜΟΝΟ ΓΡΑΠΤΗ ΑΠΑΝΤΗΣΗ]\n"
            "Απάντησε σύντομα και άμεσα μόνο σε αυτή την ερώτηση χρησιμοποιώντας το υπάρχον πλαίσιο. "
            "Μην καλείς εργαλεία και μην συνεχίζεις την κύρια εργασία.\n\n"
            f"Ερώτηση: {question}"
        ),
    })
    tools = getattr(agent, "_last_advertised_tools", None)
    cache_key = getattr(agent, "_cache_key", None)
    try:
        client = _detached_side_client(agent)
        for _ in range(max(1, int(max_steps))):
            reply, _usage = client.chat(fork_msgs, tools=tools, cache_key=cache_key)
            calls = (reply or {}).get("tool_calls") or []
            if not calls:
                answer = str((reply or {}).get("content") or "").strip() or "(χωρίς απάντηση)"
                return {
                    "ok": True,
                    "question": question,
                    "answer": answer,
                    "model": str(getattr(agent.config, "model", "")),
                    "via": "fork",
                }
            fork_msgs.append({
                "role": "assistant",
                "content": (reply or {}).get("content") or "",
                "tool_calls": [
                    {
                        "id": c["id"],
                        "type": "function",
                        "function": {"name": c["name"], "arguments": c["arguments"]},
                    }
                    for c in calls
                ],
            })
            for c in calls:
                fork_msgs.append({
                    "role": "tool",
                    "tool_call_id": c["id"],
                    "content": "ΑΠΟΡΡΙΨΗ: τα εργαλεία είναι απενεργοποιημένα στο /btw. Απάντησε απευθείας με βάση όσα ήδη γνωρίζεις.",
                })
    except Exception:  # quality: allow BLE001 — fallback cleanly to one-shot when fork fails
        return None
    return None


def answer_side_question(state: Any, question: str) -> dict[str, Any]:
    """Answer `/btw <question>` via cache-warm fork when available, falling back to detached one-shot."""
    clean = str(question or "").strip()
    if clean.lower().startswith("/btw"):
        clean = clean[4:].strip()
    if not clean:
        return {"error": "Γράψε μια ερώτηση μετά το /btw (π.χ. /btw τι κάνει αυτό το αρχείο;)."}
    agent = getattr(state, "agent", None)
    if agent is None or getattr(agent, "model", None) is None:
        return {"error": "Συνδέσου πρώτα με ένα μοντέλο."}

    forked = answer_via_fork(agent, clean)
    if forked is not None:
        return forked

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
        client = _detached_side_client(agent)
        reply, _usage = client.chat(messages, tools=None, cache_key=None)
        answer = str((reply or {}).get("content") or "").strip() or "(χωρίς απάντηση)"
        return {"ok": True, "question": clean, "answer": answer, "model": str(getattr(agent.config, "model", ""))}
    except Exception as exc:  # quality: allow BLE001 — side question must never crash or affect main turn
        return {"error": f"Αποτυχία /btw: {type(exc).__name__}: {exc}"}
