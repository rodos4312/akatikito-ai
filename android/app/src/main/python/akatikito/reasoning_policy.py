"""Universal provider-aware reasoning continuity & wire-sanitization policy.

Prevents multi-step tool 'reasoning amnesia' across DeepSeek, GLM, Qwen3/QwQ,
Kimi/Moonshot, MiniMax, MiMo, Grok, Claude, Gemini, and Codex/o-series models,
while keeping strict OpenAI-compatible schemas (Groq, Mistral, Cerebras,
SambaNova, OpenAI chat/completions) free of rejected extra fields.
"""
from __future__ import annotations

import copy
import re
import threading
from typing import Any

from .model_adapters import detect_protocol

_VALID_TOOL_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_REASONING_KEYS = (
    "reasoning_content",
    "reasoning",
    "reasoning_details",
    "thinking_signature",
    "thought_signatures",
)
_STRICT_NO_REASONING_HOSTS = (
    "mistral.ai",
    "groq.com",
    "cerebras.ai",
    "sambanova.ai",
    "hunyuan.cloud.tencent.com",
)
_SINGLE_CARRIER_HOSTS = (
    "api.deepseek.com",
    "api.kimi.com",
    "moonshot.ai",
    "moonshot.cn",
    "xiaomimimo.com",
    "fireworks.ai",
    "together.xyz",
)
_DETAILS_CAPABLE_HOSTS = (
    "openrouter.ai",
    "nano-gpt.com",
    "kilo.ai",
    "ai-gateway.vercel.sh",
    "novita.ai",
    "minimax.io",
    "minimaxi.com",
)
_REASONING_MODEL_MARKERS = (
    "deepseek",
    "glm",
    "qwen3",
    "qwq",
    "qvq",
    "kimi",
    "moonshot",
    "minimax",
    "mimo",
    "grok-3-mini",
    "grok-4",
    "claude-3.7",
    "claude-3-7",
    "claude-4",
    "claude-sonnet-4",
    "claude-opus-4",
    "gemini-2.5",
    "gemini-3",
    "gpt-5",
    "nemotron",
    "cogito",
    "deephermes",
    "hunyuan-t1",
    ":thinking",
    "-thinking",
    "_thinking",
    "reasoner",
    "-r1",
    "_r1",
    "/r1",
)
_O_SERIES_RE = re.compile(r"(?:^|/)(?:o1|o3|o4)(?:$|[-_:])")
_DEEPSEEK_HYBRID_THINKING = ("deepseek-flash", "deepseek-v4", "deepseek-v3.2", ":thinking", "-thinking")

_REJECTED_LOCK = threading.Lock()
_REJECTED_FIELDS: dict[tuple[str, str], set[str]] = {}


def _identity(config: Any) -> tuple[str, str]:
    base = str(getattr(config, "base_url", "") or "").strip().casefold()
    model = str(getattr(config, "model", "") or "").strip().casefold()
    return base, model


def rejected_fields_for(config: Any) -> set[str]:
    with _REJECTED_LOCK:
        return set(_REJECTED_FIELDS.get(_identity(config), ()))


def record_rejected_field(config: Any, field: str) -> None:
    with _REJECTED_LOCK:
        _REJECTED_FIELDS.setdefault(_identity(config), set()).add(field)


def clear_rejected_fields() -> None:
    with _REJECTED_LOCK:
        _REJECTED_FIELDS.clear()


def _is_strict_no_reasoning_route(config: Any, proto: str) -> bool:
    base, _ = _identity(config)
    if any(h in base for h in _STRICT_NO_REASONING_HOSTS):
        return True
    return proto == "openai" and "api.openai.com" in base


def _effort_value(config: Any) -> str:
    return str(getattr(config, "reasoning_effort", "") or "").strip().casefold()


def is_glm_route(config: Any) -> bool:
    base, model = _identity(config)
    return "glm" in model or "api.z.ai" in base or "bigmodel.cn" in base


def is_deepseek_route(config: Any) -> bool:
    base, model = _identity(config)
    return "deepseek" in model or "api.deepseek.com" in base


def deepseek_wants_thinking_toggle(config: Any) -> bool:
    """True when a hybrid DeepSeek model (e.g. deepseek-flash, V3.2, V4) should enable thinking."""
    if not is_deepseek_route(config):
        return False
    _, model = _identity(config)
    effort = _effort_value(config)
    if effort in ("none", "off", "disabled"):
        return False
    if "reasoner" in model or "-r1" in model or "/r1" in model:
        return False
    if any(tag in model for tag in _DEEPSEEK_HYBRID_THINKING):
        return True
    return effort in ("low", "medium", "high")


def supports_interleaved_reasoning(config: Any) -> bool:
    """True when assistant tool-step reasoning should be preserved across steps."""
    proto = detect_protocol(config)
    if proto in ("anthropic", "gemini", "codex"):
        return True
    if _is_strict_no_reasoning_route(config, proto):
        return False
    if "reasoning_content" in rejected_fields_for(config):
        return False
    base, model = _identity(config)
    if _effort_value(config) in ("none", "off", "disabled"):
        return False
    if any(h in base for h in ("api.deepseek.com", "api.z.ai", "bigmodel.cn", "api.kimi.com", "moonshot.ai", "moonshot.cn", "xiaomimimo.com")):
        return True
    if any(marker in model for marker in _REASONING_MODEL_MARKERS) or bool(_O_SERIES_RE.search(model)):
        return True
    return _effort_value(config) in ("low", "medium", "high")


def _route_accepts_details(config: Any) -> bool:
    base, model = _identity(config)
    if "reasoning_details" in rejected_fields_for(config):
        return False
    if any(h in base for h in _SINGLE_CARRIER_HOSTS):
        return False
    if any(h in base for h in _DETAILS_CAPABLE_HOSTS):
        return True
    return "glm" in model or "minimax" in model


def _needs_must_echo_pad(config: Any, messages: list[dict[str, Any]]) -> bool:
    """True when the provider 400s if an assistant tool-call turn omits reasoning_content."""
    if not supports_interleaved_reasoning(config):
        return False
    base, model = _identity(config)
    if "kimi" in model or "moonshot" in model or any(h in base for h in ("api.kimi.com", "moonshot.ai", "moonshot.cn")):
        return True
    if "mimo" in model or "xiaomimimo.com" in base:
        return True
    if not is_deepseek_route(config):
        return False
    if "reasoner" in model or "-r1" in model or "/r1" in model or deepseek_wants_thinking_toggle(config):
        return True
    return any(isinstance(m, dict) and m.get("role") == "assistant" and bool(m.get("reasoning_content")) for m in messages)


def coerce_replayed_tool_name(name: Any) -> str:
    if not isinstance(name, str):
        return "invalid_tool_call"
    if _VALID_TOOL_NAME_RE.fullmatch(name):
        return name
    cleaned = re.sub(r"_+", "_", re.sub(r"[^A-Za-z0-9_-]", "_", name.strip())).strip("_")
    return cleaned[:64] or "invalid_tool_call"


def _sanitize_assistant_tool_calls(message: dict[str, Any]) -> None:
    if "tool_calls" not in message:
        return
    calls = message.get("tool_calls")
    if not isinstance(calls, list) or not calls:
        message.pop("tool_calls", None)
        return
    for tc in calls:
        if isinstance(tc, dict) and isinstance(tc.get("function"), dict):
            tc["function"]["name"] = coerce_replayed_tool_name(tc["function"].get("name"))


def _strip_all_reasoning_keys(message: dict[str, Any]) -> None:
    for key in _REASONING_KEYS:
        message.pop(key, None)


def shape_wire_messages(config: Any, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return a wire-safe deep copy of messages for OpenAI-compatible chat.completions."""
    projected = copy.deepcopy(messages)
    keep_reasoning = supports_interleaved_reasoning(config)
    keep_details = keep_reasoning and _route_accepts_details(config)
    must_pad = keep_reasoning and _needs_must_echo_pad(config, projected)

    for msg in projected:
        if not isinstance(msg, dict):
            continue
        if msg.get("role") != "assistant":
            _strip_all_reasoning_keys(msg)
            continue
        _sanitize_assistant_tool_calls(msg)
        if not keep_reasoning:
            _strip_all_reasoning_keys(msg)
            continue
        # Native adapter signatures never ride on OpenAI chat.completions wire messages.
        msg.pop("thinking_signature", None)
        msg.pop("thought_signatures", None)
        rc = msg.get("reasoning_content")
        alt = msg.get("reasoning")
        text = rc if isinstance(rc, str) and rc != "" else (alt if isinstance(alt, str) and alt.strip() else None)
        msg.pop("reasoning", None)
        if text is not None:
            msg["reasoning_content"] = text
        elif must_pad:
            # DeepSeek V3.2/V4 & Kimi reject empty string ""; single space satisfies must-echo.
            msg["reasoning_content"] = " "
        else:
            msg.pop("reasoning_content", None)
        if not keep_details:
            msg.pop("reasoning_details", None)
    return projected


def apply_reasoning_kwargs(config: Any, kwargs: dict[str, Any]) -> None:
    """Attach provider-appropriate thinking/reasoning parameters without cross-provider leaks."""
    base, model = _identity(config)
    rejected = rejected_fields_for(config)
    effort = _effort_value(config)

    if is_glm_route(config) and supports_interleaved_reasoning(config) and "thinking" not in rejected:
        body = kwargs.setdefault("extra_body", {})
        body["thinking"] = {"type": "enabled", "clear_thinking": False}
        if "nano-gpt.com" in base:
            body["reasoning_content_compat"] = True
    elif deepseek_wants_thinking_toggle(config):
        if "openrouter.ai" in base and "reasoning" not in rejected:
            body = kwargs.setdefault("extra_body", {})
            body["reasoning"] = {"effort": effort} if effort in ("low", "medium", "high") else {"enabled": True}
        elif "thinking" not in rejected:
            body = kwargs.setdefault("extra_body", {})
            body["thinking"] = {"type": "enabled"}
            if "nano-gpt.com" in base:
                body["reasoning_content_compat"] = True

    if is_deepseek_route(config) and ("reasoner" in model or "-r1" in model) and "temperature" in rejected:
        kwargs.pop("temperature", None)

    if effort in ("low", "medium", "high") and "reasoning_effort" not in rejected:
        kwargs["reasoning_effort"] = effort


def _drop_field_from_kwargs(config: Any, field: str, kwargs: dict[str, Any]) -> bool:
    record_rejected_field(config, field)
    changed = False
    if field in ("thinking", "reasoning"):
        eb = kwargs.get("extra_body")
        if isinstance(eb, dict) and field in eb:
            new_eb = {k: v for k, v in eb.items() if k != field}
            if new_eb:
                kwargs["extra_body"] = new_eb
            else:
                kwargs.pop("extra_body", None)
            changed = True
    elif field in ("reasoning_effort", "temperature") and field in kwargs:
        kwargs.pop(field, None)
        changed = True
    elif field in ("reasoning_content", "reasoning_details"):
        for msg in kwargs.get("messages") or ():
            if isinstance(msg, dict) and field in msg:
                msg.pop(field, None)
                changed = True
    return changed


def recover_rejected_reasoning_kwargs(
    config: Any, detail: str, status_code: int | None, received: bool, attempt: int, attempts: int, kwargs: dict[str, Any]
) -> bool:
    """Self-heal on HTTP 400/422 when a gateway rejects a reasoning/thinking field before streaming."""
    if received or attempt + 1 >= attempts or status_code not in (400, 422):
        return False
    low = (detail or "").casefold()
    markers = ("unsupported", "not supported", "unknown", "unrecognized", "not permitted", "extra inputs", "invalid")
    if not any(m in low for m in markers):
        return False
    for field in ("reasoning_details", "reasoning_content", "reasoning_effort", "thinking", "reasoning", "temperature"):
        if re.search(rf"(?<![a-z0-9_]){re.escape(field)}(?![a-z0-9_])", low):
            if _drop_field_from_kwargs(config, field, kwargs):
                return True
    return False
