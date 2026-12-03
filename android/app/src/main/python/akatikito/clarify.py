"""MEU-style Interactive Clarify tool & per-session broker for Akatikito.

Lets the agent ask 1-5 structured multiple-choice (A/B/C/D + Other) or open-ended
questions via a clickable inline card, pausing only the requesting session's turn.
"""
from __future__ import annotations

import json
import threading
import time
import uuid
from typing import Any

MAX_CHOICES = 4
MAX_QUESTIONS = 5
MAX_CHOICE_CHARS = 4000
RECOMMENDED_LABEL = "(Recommended)"


def strip_recommended(text: str) -> str:
    stripped = str(text or "").strip()
    if stripped.casefold().endswith(RECOMMENDED_LABEL.casefold()):
        return stripped[: -len(RECOMMENDED_LABEL)].strip()
    return stripped


def mark_recommended(choices: list[str]) -> list[str]:
    if len(choices) < 2:
        return list(choices)
    first = str(choices[0]).strip()
    if first != strip_recommended(first):
        return list(choices)
    return [f"{first} {RECOMMENDED_LABEL}", *choices[1:]]


def _clean_answer(raw: Any, multi: bool) -> Any:
    if not multi:
        return strip_recommended(str(raw or ""))
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except ValueError:
            parsed = None
        raw = parsed if isinstance(parsed, list) else [raw]
    if not isinstance(raw, list):
        return []
    return [strip_recommended(str(item)) for item in raw if str(item or "").strip()]


def _normalize_single_question(index: int, item: Any) -> tuple[dict | None, str | None]:
    if not isinstance(item, dict):
        return None, f"questions[{index}] must be an object."
    text = str(item.get("question") or "").strip()
    if not text:
        return None, f"questions[{index}].question must be non-empty."
    raw_choices = item.get("choices")
    choices: list[str] | None = None
    if raw_choices is not None:
        if not isinstance(raw_choices, list) or not all(isinstance(c, str) for c in raw_choices):
            return None, f"questions[{index}].choices must be a list of strings."
        cleaned = [c.strip()[:MAX_CHOICE_CHARS] for c in raw_choices if c.strip()][:MAX_CHOICES]
        if raw_choices and not cleaned:
            return None, f"questions[{index}].choices entries are all blank."
        choices = cleaned or None
    return {
        "qid": f"q{index}",
        "question": text,
        "choices": mark_recommended(choices) if choices else None,
        "choices_offered": list(choices) if choices else None,
        "multi_select": bool(item.get("multi_select")) and bool(choices),
    }, None


def normalize_questions(questions: Any) -> tuple[list[dict] | None, str | None]:
    if not isinstance(questions, list) or not questions:
        return None, "questions must be a non-empty array of {question, choices?, multi_select?}."
    if len(questions) > MAX_QUESTIONS:
        return None, f"questions supports at most {MAX_QUESTIONS} items."
    out: list[dict] = []
    for idx, item in enumerate(questions):
        norm, err = _normalize_single_question(idx, item)
        if err or norm is None:
            return None, err
        out.append(norm)
    return out, None


def format_clarify_result(normalized: list[dict], reply: dict) -> str:
    answers = reply.get("answers") or {}
    responses = []
    for entry in normalized:
        qid = entry["qid"]
        raw = answers.get(qid)
        cleaned = _clean_answer(raw, entry["multi_select"]) if raw not in (None, "") else None
        if cleaned:
            status, val = "answered", cleaned
        else:
            status, val = ("skipped" if qid in answers else "unanswered"), None
        responses.append({
            "question": entry["question"],
            "choices_offered": entry["choices_offered"],
            "status": status,
            "user_response": val,
        })
    return json.dumps(
        {"responses": responses, "outcome": str(reply.get("outcome") or "submitted")},
        ensure_ascii=False,
    )


class ClarifyBroker:
    """Thread-safe per-session pending clarify request broker (mirrors ApprovalBroker)."""

    def __init__(self, notify=lambda: None, timeout: float = 600.0) -> None:
        self.notify = notify
        self.timeout = float(timeout)
        self._pending: dict[str, dict[str, Any]] = {}
        self._lock = threading.RLock()

    def pending_for(self, session_id: str | None) -> list[dict[str, Any]]:
        return self.pending(str(session_id or ""))

    def pending(self, session_id: str | None = None) -> list[dict[str, Any]]:
        sid = str(session_id or "").strip() if session_id is not None else None
        with self._lock:
            rows = []
            for item in self._pending.values():
                if item["event"].is_set():
                    continue
                if sid is not None and item["view"].get("session_id", "") != sid:
                    continue
                rows.append(dict(item["view"]))
            return rows

    def request(self, questions: list[dict], session_id: str = "", stopped=lambda: False) -> dict[str, Any]:
        if stopped():
            return {"answers": {}, "outcome": "cancelled"}
        req_id = "clr-" + uuid.uuid4().hex[:10]
        view = {
            "id": req_id,
            "session_id": str(session_id or ""),
            "questions": questions,
            "created_at": time.time(),
        }
        item: dict[str, Any] = {
            "event": threading.Event(),
            "reply": {"answers": {}, "outcome": "cancelled"},
            "view": view,
        }
        with self._lock:
            self._pending[req_id] = item
        self.notify()
        deadline = time.monotonic() + self.timeout
        try:
            while not item["event"].wait(0.05):
                if stopped():
                    return {"answers": {}, "outcome": "cancelled"}
                if time.monotonic() >= deadline:
                    return {"answers": {}, "outcome": "timed_out"}
            return dict(item["reply"])
        finally:
            with self._lock:
                self._pending.pop(req_id, None)
            self.notify()

    def respond(self, request_id: str, answers: dict | None = None, outcome: str = "submitted") -> bool:
        key = str(request_id or "").strip()
        with self._lock:
            item = self._pending.get(key)
            if item is None or item["event"].is_set():
                return False
            out = outcome if outcome in ("submitted", "cancelled") else "submitted"
            item["reply"] = {"answers": dict(answers or {}), "outcome": out}
            item["event"].set()
        return True

    def cancel(self, session_id: str | None = None) -> None:
        sid = str(session_id or "").strip() if session_id is not None else ""
        with self._lock:
            for item in self._pending.values():
                if sid and item["view"].get("session_id") != sid:
                    continue
                item["reply"] = {"answers": {}, "outcome": "cancelled"}
                item["event"].set()


def clarify_user(ws, questions: list[dict]) -> str:
    """Ask the user 1-5 structured multiple-choice or open-ended questions via an interactive UI card."""
    normalized, err = normalize_questions(questions)
    if err or normalized is None:
        return f"ΣΦΑΛΜΑ: {err}"
    cb = getattr(ws, "clarify_callback", None)
    if not callable(cb):
        return json.dumps(
            {"responses": [], "outcome": "unavailable", "notice": "Δεν υπάρχει ενεργό παράθυρο για διαδραστική ερώτηση."},
            ensure_ascii=False,
        )
    reply = cb(normalized)
    return format_clarify_result(normalized, reply if isinstance(reply, dict) else {"answers": {}, "outcome": "cancelled"})


CLARIFY_SPECS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "clarify_user",
            "description": (
                "Ask the user 1-5 structured multiple-choice (A/B/C/D + auto 'Other' input) or open-ended "
                "questions via a clickable UI card when a creative/design/scope decision is needed. "
                "Put your recommended choice FIRST (the UI marks it '(Recommended)'). "
                "Do NOT use for simple greetings, trivial choices you can decide yourself, or dangerous-command approvals. "
                "Never use it to ask approval for a plan you just wrote: end your turn with the plan instead. "
                "Ask only about what the user asked for; do not offer extra features."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "questions": {
                        "type": "array",
                        "minItems": 1,
                        "maxItems": MAX_QUESTIONS,
                        "items": {
                            "type": "object",
                            "properties": {
                                "question": {"type": "string", "description": "Short clear question (do not repeat choices inside text)"},
                                "choices": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                    "maxItems": MAX_CHOICES,
                                    "description": "Up to 4 clickable choices, recommended first. Omit for free-text.",
                                },
                                "multi_select": {"type": "boolean", "description": "Allow selecting multiple choices (default false)"},
                            },
                            "required": ["question"],
                        },
                    }
                },
                "required": ["questions"],
            },
        },
    }
]

CLARIFY_HANDLERS = {"clarify_user": clarify_user}
