"""Thread-safe FIFO chat message queue so users can queue follow-up messages while the agent is busy."""
from __future__ import annotations

import threading
import time
import uuid
from typing import Any

MAX_QUEUED_MESSAGES = 20
MAX_TRACKED_SUBMISSIONS = 128


class SubmissionTracker:
    """Idempotent submission_id tracker so reconnect retries never duplicate a user prompt."""

    def __init__(self, max_size: int = MAX_TRACKED_SUBMISSIONS) -> None:
        self._lock = threading.RLock()
        self._seen: dict[str, dict[str, Any]] = {}
        self._order: list[str] = []
        self._max_size = max(16, int(max_size))

    def get(self, submission_id: str) -> dict[str, Any] | None:
        key = str(submission_id or "").strip()
        if not key:
            return None
        with self._lock:
            row = self._seen.get(key)
            return dict(row) if row is not None else None

    def record(self, submission_id: str, receipt: dict[str, Any]) -> None:
        key = str(submission_id or "").strip()
        if not key:
            return
        with self._lock:
            if key not in self._seen:
                self._order.append(key)
            self._seen[key] = dict(receipt)
            while len(self._order) > self._max_size:
                old = self._order.pop(0)
                self._seen.pop(old, None)


class ChatMessageQueue:
    """In-memory FIFO queue for follow-up user messages, scoped per session_key."""

    def __init__(self, max_size: int = MAX_QUEUED_MESSAGES) -> None:
        self._lock = threading.RLock()
        self._items: list[dict[str, Any]] = []
        self._max_size = max(1, int(max_size))

    @staticmethod
    def _norm_key(session_key: str | None) -> str:
        return str(session_key or "").strip()

    def enqueue(self, text: str, attachments: list | None = None, session_key: str = "") -> dict[str, Any]:
        clean = str(text or "").strip()
        if not clean:
            raise ValueError("Κενό μήνυμα.")
        skey = self._norm_key(session_key)
        with self._lock:
            scoped = [it for it in self._items if it.get("session_key", "") == skey]
            if len(scoped) >= self._max_size:
                raise ValueError(f"Η ουρά είναι γεμάτη (μέγιστο {self._max_size} μηνύματα).")
            item = {
                "id": uuid.uuid4().hex[:10],
                "text": clean,
                "attachments": list(attachments or []),
                "queued_at": time.time(),
                "session_key": skey,
            }
            self._items.append(item)
            return dict(item)

    def pop_next(self, session_key: str = "") -> dict[str, Any] | None:
        skey = self._norm_key(session_key)
        with self._lock:
            for idx, it in enumerate(self._items):
                if not skey or it.get("session_key", "") == skey:
                    return self._items.pop(idx)
            return None

    def remove(self, item_id: str, session_key: str = "") -> bool:
        target = str(item_id or "").strip()
        if not target:
            return False
        skey = self._norm_key(session_key)
        with self._lock:
            before = len(self._items)
            self._items = [
                it for it in self._items
                if not (it["id"] == target and (not skey or it.get("session_key", "") == skey))
            ]
            return len(self._items) < before

    def clear(self, session_key: str = "") -> int:
        skey = self._norm_key(session_key)
        with self._lock:
            if not skey:
                n = len(self._items)
                self._items.clear()
                return n
            before = len(self._items)
            self._items = [it for it in self._items if it.get("session_key", "") != skey]
            return before - len(self._items)

    def list_items(self, session_key: str = "") -> list[dict[str, Any]]:
        skey = self._norm_key(session_key)
        with self._lock:
            return [
                {
                    "id": it["id"],
                    "text": it["text"],
                    "attachments_count": len(it.get("attachments") or []),
                    "queued_at": it["queued_at"],
                }
                for it in self._items
                if not skey or it.get("session_key", "") == skey
            ]

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)


def active_queue_key(state) -> str:
    """Stable per-session key so queued prompts never bleed across tabs."""
    sid = str(getattr(state, "session_id", "") or "").strip()
    agent = getattr(state, "agent", None)
    root = str(getattr(getattr(agent, "ws", None), "root", "") or "").strip().casefold()
    if not sid:
        return root
    return f"{root}::{sid}"


def enqueue_if_busy(state, text: str, attachments=None) -> dict[str, Any]:
    """Queue a follow-up message while *state* is busy and notify connected clients."""
    skey = active_queue_key(state)
    try:
        item = state.msg_queue.enqueue(text, attachments, session_key=skey)
    except ValueError as exc:
        return {"error": str(exc)}
    items = state.msg_queue.list_items(session_key=skey)
    state.push("queue_changed", items=items)
    return {"ok": True, "queued": True, "item": item, "queued_messages": items}


def drain_message_queue(state) -> bool:
    """Pop and dispatch the next queued user message for the active session if idle."""
    if not state.agent or state.busy or state.stop_flag or state.restart_required:
        return False
    skey = active_queue_key(state)
    nxt = state.msg_queue.pop_next(session_key=skey)
    if nxt is None:
        return False
    state.push("queue_changed", items=state.msg_queue.list_items(session_key=skey))
    res = state.send(nxt["text"], nxt.get("attachments"))
    return bool(isinstance(res, dict) and res.get("ok"))

