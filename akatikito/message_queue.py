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
    """In-memory FIFO queue for follow-up user messages within an active session."""

    def __init__(self, max_size: int = MAX_QUEUED_MESSAGES) -> None:
        self._lock = threading.RLock()
        self._items: list[dict[str, Any]] = []
        self._max_size = max(1, int(max_size))

    def enqueue(self, text: str, attachments: list | None = None) -> dict[str, Any]:
        clean = str(text or "").strip()
        if not clean:
            raise ValueError("Κενό μήνυμα.")
        with self._lock:
            if len(self._items) >= self._max_size:
                raise ValueError(f"Η ουρά είναι γεμάτη (μέγιστο {self._max_size} μηνύματα).")
            item = {
                "id": uuid.uuid4().hex[:10],
                "text": clean,
                "attachments": list(attachments or []),
                "queued_at": time.time(),
            }
            self._items.append(item)
            return dict(item)

    def pop_next(self) -> dict[str, Any] | None:
        with self._lock:
            if not self._items:
                return None
            return self._items.pop(0)

    def remove(self, item_id: str) -> bool:
        target = str(item_id or "").strip()
        if not target:
            return False
        with self._lock:
            before = len(self._items)
            self._items = [it for it in self._items if it["id"] != target]
            return len(self._items) < before

    def clear(self) -> int:
        with self._lock:
            n = len(self._items)
            self._items.clear()
            return n

    def list_items(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                {
                    "id": it["id"],
                    "text": it["text"],
                    "attachments_count": len(it.get("attachments") or []),
                    "queued_at": it["queued_at"],
                }
                for it in self._items
            ]

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)


def enqueue_if_busy(state, text: str, attachments=None) -> dict[str, Any]:
    """Queue a follow-up message while *state* is busy and notify connected clients."""
    try:
        item = state.msg_queue.enqueue(text, attachments)
    except ValueError as exc:
        return {"error": str(exc)}
    items = state.msg_queue.list_items()
    state.push("queue_changed", items=items)
    return {"ok": True, "queued": True, "item": item, "queued_messages": items}


def drain_message_queue(state) -> bool:
    """Pop and dispatch the next queued user message if *state* is idle. Returns True if dispatched."""
    if not state.agent or state.busy or state.stop_flag or state.restart_required:
        return False
    nxt = state.msg_queue.pop_next()
    if nxt is None:
        return False
    state.push("queue_changed", items=state.msg_queue.list_items())
    res = state.send(nxt["text"], nxt.get("attachments"))
    return bool(isinstance(res, dict) and res.get("ok"))

