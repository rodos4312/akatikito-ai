"""OpenAI-compatible local `/v1/*` API endpoints and HMAC-verified `/api/webhook` bridge."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
import time
import uuid
from typing import Any

_WEBHOOK_LOCK = threading.Lock()
_SEEN_DELIVERIES: dict[str, float] = {}
_DELIVERY_TTL_SECONDS = 600.0


def verify_webhook_hmac(headers: Any, raw_body: bytes, secret: str) -> tuple[bool, str]:
    """Validate HMAC-SHA256 signature and anti-replay delivery ID."""
    if not secret:
        return False, "Δεν έχει ρυθμιστεί μυστικό webhook (AKATIKITO_WEBHOOK_SECRET)."
    sig = str(headers.get("X-Akatikito-Signature") or headers.get("X-Hub-Signature-256") or "").strip()
    if not sig.lower().startswith("sha256="):
        return False, "Λείπει έγκυρη υπογραφή sha256 webhook."
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig.lower(), expected.lower()):
        return False, "Μη έγκυρη υπογραφή HMAC webhook."

    delivery_id = str(headers.get("X-Akatikito-Delivery") or headers.get("X-GitHub-Delivery") or "").strip()
    if not delivery_id:
        delivery_id = hashlib.sha256(raw_body).hexdigest()
    now = time.monotonic()
    with _WEBHOOK_LOCK:
        expired = [k for k, exp in _SEEN_DELIVERIES.items() if now >= exp]
        for k in expired:
            _SEEN_DELIVERIES.pop(k, None)
        if delivery_id in _SEEN_DELIVERIES:
            return False, "Διπλό webhook delivery (replay απορρίφθηκε)."
        if len(_SEEN_DELIVERIES) >= 256:
            oldest = min(_SEEN_DELIVERIES.items(), key=lambda kv: kv[1])[0]
            _SEEN_DELIVERIES.pop(oldest, None)
        _SEEN_DELIVERIES[delivery_id] = now + _DELIVERY_TTL_SECONDS
    return True, delivery_id


def handle_webhook_payload(state: Any, data: dict[str, Any], delivery_id: str) -> dict[str, Any]:
    """Record and enqueue an authenticated webhook event cleanly without bypassing approvals."""
    source = str(data.get("source") or "webhook").strip()[:60]
    event = str(data.get("event") or "event").strip()[:80]
    summary = " ".join(str(data.get("message") or data.get("summary") or json.dumps(data, ensure_ascii=False)[:400]).split())[:600]
    notice_text = f"🔔 Webhook [{source}/{event}]: {summary[:140]}"
    state.notice = notice_text
    state.push("notice", text=notice_text)
    return {"ok": True, "delivery_id": delivery_id, "source": source, "event": event}


def handle_v1_models(state: Any) -> dict[str, Any]:
    model_id = (state.agent.config.model if state.agent is not None else state.settings.model) or "akatikito"
    return {
        "object": "list",
        "data": [{"id": model_id, "object": "model", "created": int(time.time()), "owned_by": "akatikito"}],
    }


def handle_v1_chat_completions(state: Any, data: dict[str, Any]) -> tuple[dict[str, Any], int]:
    """Handle OpenAI-compatible `POST /v1/chat/completions` against the connected Akatikito model."""
    messages = data.get("messages")
    if not isinstance(messages, list) or not messages:
        return {"error": {"message": "messages must be a non-empty list", "type": "invalid_request_error"}}, 400
    if state.agent is None:
        return {"error": {"message": "Akatikito is not connected to a provider yet.", "type": "service_unavailable"}}, 503

    reply, usage = state.agent.model.chat(messages, tools=data.get("tools") or None)
    model_id = str(data.get("model") or state.agent.config.model or "akatikito")
    msg_out: dict[str, Any] = {"role": "assistant", "content": reply.get("content") or ""}
    if reply.get("tool_calls"):
        msg_out["tool_calls"] = [
            {
                "id": str(tc.get("id") or f"call_{i}"),
                "type": "function",
                "function": {"name": tc.get("name", ""), "arguments": tc.get("arguments", "{}")},
            }
            for i, tc in enumerate(reply["tool_calls"])
        ]
    prompt_t = int(usage.get("prompt_tokens") or 0)
    comp_t = int(usage.get("completion_tokens") or 0)
    return {
        "id": "chatcmpl-" + uuid.uuid4().hex[:16],
        "object": "chat.completion",
        "created": int(time.time()),
        "model": model_id,
        "choices": [{"index": 0, "message": msg_out, "finish_reason": "tool_calls" if reply.get("tool_calls") else "stop"}],
        "usage": {"prompt_tokens": prompt_t, "completion_tokens": comp_t, "total_tokens": prompt_t + comp_t},
    }, 200


def handle_post_goal(state: Any, data: dict[str, Any]) -> dict[str, Any]:
    from .goal_runner import run_goal_loop

    raw = str(data.get("text") or "").strip()
    if not raw.lower().startswith("/goal"):
        raw = f"/goal {raw}"
    with state._lock:
        if state.busy or state.agent is None:
            return {"error": "Συνδέσου και περίμενε να ολοκληρωθεί η τρέχουσα εργασία."}
        state.busy = True
    try:
        return run_goal_loop(state.agent, raw)
    finally:
        with state._lock:
            state.busy = False


def webhook_secret(state: Any) -> str:
    env_sec = os.getenv("AKATIKITO_WEBHOOK_SECRET", "").strip()
    if env_sec:
        return env_sec
    return state.settings.key_for("webhook")
