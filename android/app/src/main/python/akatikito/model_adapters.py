"""Native protocol adapters for Anthropic Messages, Gemini GenerateContent, and OpenAI Responses/Codex."""
from __future__ import annotations

import json
import re
from types import SimpleNamespace
from typing import Any, Callable

import httpx

_ANTHROPIC_VERSION = "2023-06-01"
_THINKING_BUDGETS = {"low": 2048, "medium": 8192, "high": 16384}


class AdapterHTTPError(RuntimeError):
    """HTTP error carrying `status_code` and `.response.headers` for `model_retry` + `credential_pool`."""

    def __init__(self, message: str, *, status_code: int, headers: dict[str, str] | None = None, body: Any = None) -> None:
        super().__init__(message)
        self.status_code = int(status_code)
        self.body = body
        self.response = SimpleNamespace(status_code=self.status_code, headers=dict(headers or {}))


def detect_protocol(config: Any) -> str:
    """Return 'anthropic' | 'gemini' | 'codex' | 'openai' from explicit protocol or base_url."""
    explicit = str(getattr(config, "protocol", "") or "").strip().casefold()
    if explicit in ("anthropic", "gemini", "codex", "openai"):
        return explicit
    base = str(getattr(config, "base_url", "") or "").strip().casefold()
    if "/openai" in base:
        return "openai"
    if "anthropic.com" in base or base.endswith("/messages"):
        return "anthropic"
    if "generativelanguage.googleapis.com" in base:
        return "gemini"
    if base.endswith("/responses") or "/codex/responses" in base:
        return "codex"
    return "openai"


def _post_adapter_json(url: str, headers: dict[str, str], payload: dict[str, Any], timeout: float) -> dict[str, Any]:
    with httpx.Client(timeout=max(5.0, float(timeout or 60.0))) as client:
        resp = client.post(url, headers=headers, json=payload)
    if resp.status_code >= 400:
        try:
            body = resp.json()
        except ValueError:
            body = resp.text[:400]
        raise AdapterHTTPError(
            f"HTTP {resp.status_code}: {str(body)[:300]}",
            status_code=resp.status_code,
            headers=dict(resp.headers),
            body=body,
        )
    return resp.json()


def _parse_data_uri(url: str) -> tuple[str, str] | None:
    m = re.match(r"^data:([^;]+);base64,(.+)$", str(url or ""), re.S)
    return (m.group(1), m.group(2)) if m else None


def _text_of_content(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(b.get("text") or "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return str(content or "")


def _parse_args_dict(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, str):
        return raw if isinstance(raw, dict) else {}
    try:
        parsed = json.loads(raw or "{}")
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def _emit_chunks(text_parts: list[str], think_parts: list[str], on_delta, on_reasoning) -> None:
    if on_reasoning:
        for chunk in think_parts:
            on_reasoning(chunk)
    if on_delta:
        for chunk in text_parts:
            on_delta(chunk)


# --------------------------------------------------------------------------- Anthropic Messages

def _to_anthropic_blocks(content: Any) -> list[dict[str, Any]]:
    if isinstance(content, str):
        return [{"type": "text", "text": content}] if content else []
    blocks: list[dict[str, Any]] = []
    for item in (content if isinstance(content, list) else []):
        if not isinstance(item, dict):
            continue
        btype = item.get("type")
        if btype == "text" and item.get("text"):
            blocks.append({"type": "text", "text": str(item["text"])})
        elif btype == "image_url":
            parsed = _parse_data_uri((item.get("image_url") or {}).get("url", ""))
            if parsed:
                blocks.append({"type": "image", "source": {"type": "base64", "media_type": parsed[0], "data": parsed[1]}})
    return blocks


def _anthropic_assistant_blocks(msg: dict[str, Any]) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    sig = msg.get("thinking_signature")
    if sig and msg.get("reasoning_content"):
        blocks.append({"type": "thinking", "thinking": str(msg["reasoning_content"]), "signature": str(sig)})
    blocks.extend(_to_anthropic_blocks(msg.get("content")))
    for tc in msg.get("tool_calls") or []:
        fn = tc.get("function") or {}
        blocks.append({
            "type": "tool_use",
            "id": str(tc.get("id") or ""),
            "name": str(fn.get("name") or ""),
            "input": _parse_args_dict(fn.get("arguments")),
        })
    return blocks


def _append_anthropic_tool(out: list[dict[str, Any]], msg: dict[str, Any]) -> None:
    block = {
        "type": "tool_result",
        "tool_use_id": str(msg.get("tool_call_id") or ""),
        "content": _text_of_content(msg.get("content")),
    }
    if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list):
        out[-1]["content"].append(block)
    else:
        out.append({"role": "user", "content": [block]})


def _to_anthropic_messages(messages: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    systems: list[str] = []
    out: list[dict[str, Any]] = []
    for msg in messages:
        role = msg.get("role")
        if role == "system":
            txt = _text_of_content(msg.get("content")).strip()
            if txt:
                systems.append(txt)
        elif role == "tool":
            _append_anthropic_tool(out, msg)
        elif role == "assistant":
            blocks = _anthropic_assistant_blocks(msg)
            if blocks:
                out.append({"role": "assistant", "content": blocks})
        else:
            blocks = _to_anthropic_blocks(msg.get("content"))
            if blocks:
                out.append({"role": "user", "content": blocks})
    return "\n\n".join(systems), out


def _build_anthropic_payload(config: Any, messages: list[dict], tools: list[dict] | None) -> dict[str, Any]:
    sys_text, ant_msgs = _to_anthropic_messages(messages)
    payload: dict[str, Any] = {"model": config.model, "max_tokens": 8192, "messages": ant_msgs}
    if sys_text:
        payload["system"] = sys_text
    if tools:
        payload["tools"] = [
            {
                "name": t["function"]["name"],
                "description": t["function"].get("description", ""),
                "input_schema": t["function"].get("parameters", {"type": "object", "properties": {}}),
            }
            for t in tools
            if isinstance(t, dict) and isinstance(t.get("function"), dict)
        ]
    effort = str(getattr(config, "reasoning_effort", "") or "").strip().casefold()
    if effort in _THINKING_BUDGETS:
        payload["thinking"] = {"type": "enabled", "budget_tokens": _THINKING_BUDGETS[effort]}
    else:
        payload["temperature"] = float(getattr(config, "temperature", 0.0) or 0.0)
    return payload


def _parse_anthropic_response(data: dict[str, Any], on_delta, on_reasoning) -> tuple[dict, dict]:
    text_parts, think_parts, calls, sig = [], [], [], ""
    for block in data.get("content") or []:
        if not isinstance(block, dict):
            continue
        bt = block.get("type")
        if bt == "text" and block.get("text"):
            text_parts.append(str(block["text"]))
        elif bt == "thinking":
            if block.get("thinking"):
                think_parts.append(str(block["thinking"]))
            sig = str(block.get("signature") or sig)
        elif bt == "tool_use":
            calls.append({
                "id": str(block.get("id") or ""),
                "name": str(block.get("name") or ""),
                "arguments": json.dumps(block.get("input") or {}, ensure_ascii=False),
            })
    _emit_chunks(text_parts, think_parts, on_delta, on_reasoning)
    raw_u = data.get("usage") or {}
    reply: dict[str, Any] = {"content": "".join(text_parts), "tool_calls": calls, "reasoning": "\n".join(think_parts)}
    if think_parts:
        reply["reasoning_content"] = "\n".join(think_parts)
    if sig:
        reply["thinking_signature"] = sig
    usage = {
        "prompt_tokens": int(raw_u.get("input_tokens") or 0),
        "completion_tokens": int(raw_u.get("output_tokens") or 0),
        "cache_hit_tokens": int(raw_u.get("cache_read_input_tokens") or 0),
        "cache_miss_tokens": int(raw_u.get("cache_creation_input_tokens") or 0),
    }
    return reply, usage


def _call_anthropic(
    config: Any,
    api_key: str,
    messages: list[dict],
    tools: list[dict] | None,
    *,
    on_delta: Callable[[str], None] | None = None,
    on_reasoning: Callable[[str], None] | None = None,
) -> tuple[dict, dict]:
    base = str(config.base_url or "https://api.anthropic.com/v1").rstrip("/")
    url = base if base.endswith("/messages") else f"{base}/messages"
    payload = _build_anthropic_payload(config, messages, tools)
    headers = {"x-api-key": api_key, "anthropic-version": _ANTHROPIC_VERSION, "content-type": "application/json"}
    timeout = float(getattr(config, "model_stream_timeout", 90.0) or 90.0)
    data = _post_adapter_json(url, headers, payload, timeout)
    return _parse_anthropic_response(data, on_delta, on_reasoning)


# --------------------------------------------------------------------------- Gemini GenerateContent

def _to_gemini_parts(content: Any) -> list[dict[str, Any]]:
    if isinstance(content, str):
        return [{"text": content}] if content else []
    parts: list[dict[str, Any]] = []
    for item in (content if isinstance(content, list) else []):
        if not isinstance(item, dict):
            continue
        if item.get("type") == "text" and item.get("text"):
            parts.append({"text": str(item["text"])})
        elif item.get("type") == "image_url":
            parsed = _parse_data_uri((item.get("image_url") or {}).get("url", ""))
            if parsed:
                parts.append({"inlineData": {"mimeType": parsed[0], "data": parsed[1]}})
    return parts


def _gemini_assistant_parts(msg: dict[str, Any], call_names: dict[str, str]) -> list[dict[str, Any]]:
    parts: list[dict[str, Any]] = []
    sigs = msg.get("thought_signatures") if isinstance(msg.get("thought_signatures"), dict) else {}
    rc = msg.get("reasoning_content")
    if isinstance(rc, str) and rc.strip():
        t_part: dict[str, Any] = {"thought": True, "text": rc}
        if sigs.get("thought"):
            t_part["thoughtSignature"] = str(sigs["thought"])
        parts.append(t_part)
    parts.extend(_to_gemini_parts(msg.get("content")))
    for idx, tc in enumerate(msg.get("tool_calls") or []):
        fn = tc.get("function") or {}
        name = str(fn.get("name") or "")
        call_names[str(tc.get("id") or "")] = name
        fc_part: dict[str, Any] = {"functionCall": {"name": name, "args": _parse_args_dict(fn.get("arguments"))}}
        call_sig = sigs.get(str(idx))
        if call_sig:
            fc_part["thoughtSignature"] = str(call_sig)
        parts.append(fc_part)
    return parts


def _to_gemini_contents(messages: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    sys_parts: list[str] = []
    contents: list[dict[str, Any]] = []
    call_names: dict[str, str] = {}
    for msg in messages:
        role = msg.get("role")
        if role == "system":
            txt = _text_of_content(msg.get("content")).strip()
            if txt:
                sys_parts.append(txt)
        elif role == "assistant":
            parts = _gemini_assistant_parts(msg, call_names)
            if parts:
                contents.append({"role": "model", "parts": parts})
        elif role == "tool":
            tid = str(msg.get("tool_call_id") or "")
            contents.append({
                "role": "user",
                "parts": [{"functionResponse": {"name": call_names.get(tid, "tool"), "response": {"output": _text_of_content(msg.get("content"))}}}],
            })
        else:
            parts = _to_gemini_parts(msg.get("content"))
            if parts:
                contents.append({"role": "user", "parts": parts})
    return "\n\n".join(sys_parts), contents


def _collect_gemini_part(
    idx: int,
    part: dict[str, Any],
    text_parts: list[str],
    think_parts: list[str],
    calls: list[dict[str, Any]],
    sigs: dict[str, str],
) -> None:
    psig = str(part.get("thoughtSignature") or "")
    if part.get("thought") and part.get("text"):
        think_parts.append(str(part["text"]))
        if psig:
            sigs["thought"] = psig
    elif part.get("text"):
        text_parts.append(str(part["text"]))
    elif isinstance(part.get("functionCall"), dict):
        fc = part["functionCall"]
        if psig:
            sigs[str(len(calls))] = psig
        calls.append({
            "id": f"gem_{idx}",
            "name": str(fc.get("name") or ""),
            "arguments": json.dumps(fc.get("args") or {}, ensure_ascii=False),
        })


def _parse_gemini_response(data: dict[str, Any], on_delta, on_reasoning) -> tuple[dict, dict]:
    cand = (data.get("candidates") or [{}])[0]
    text_parts, think_parts, calls = [], [], []
    sigs: dict[str, str] = {}
    for idx, part in enumerate((cand.get("content") or {}).get("parts") or []):
        if isinstance(part, dict):
            _collect_gemini_part(idx, part, text_parts, think_parts, calls, sigs)
    _emit_chunks(text_parts, think_parts, on_delta, on_reasoning)
    meta = data.get("usageMetadata") or {}
    reply: dict[str, Any] = {"content": "".join(text_parts), "tool_calls": calls, "reasoning": "\n".join(think_parts)}
    if think_parts:
        reply["reasoning_content"] = "\n".join(think_parts)
    if sigs:
        reply["thought_signatures"] = sigs
    return reply, {
        "prompt_tokens": int(meta.get("promptTokenCount") or 0),
        "completion_tokens": int(meta.get("candidatesTokenCount") or 0),
        "cache_hit_tokens": int(meta.get("cachedContentTokenCount") or 0),
        "cache_miss_tokens": 0,
    }


def _call_gemini(
    config: Any,
    api_key: str,
    messages: list[dict],
    tools: list[dict] | None,
    *,
    on_delta: Callable[[str], None] | None = None,
    on_reasoning: Callable[[str], None] | None = None,
) -> tuple[dict, dict]:
    base = str(config.base_url or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
    url = f"{base}/models/{config.model}:generateContent"
    sys_text, contents = _to_gemini_contents(messages)
    temp = float(getattr(config, "temperature", 0.0) or 0.0)
    payload: dict[str, Any] = {"contents": contents, "generationConfig": {"temperature": temp}}
    if sys_text:
        payload["systemInstruction"] = {"parts": [{"text": sys_text}]}
    if tools:
        payload["tools"] = [{"functionDeclarations": [
            {
                "name": t["function"]["name"],
                "description": t["function"].get("description", ""),
                "parameters": t["function"].get("parameters", {"type": "object", "properties": {}}),
            }
            for t in tools
            if isinstance(t, dict) and isinstance(t.get("function"), dict)
        ]}]
    headers = {"x-goog-api-key": api_key, "content-type": "application/json"}
    timeout = float(getattr(config, "model_stream_timeout", 90.0) or 90.0)
    data = _post_adapter_json(url, headers, payload, timeout)
    return _parse_gemini_response(data, on_delta, on_reasoning)


# --------------------------------------------------------------------------- OpenAI Responses / Codex

def _to_codex_input(messages: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    instructions: list[str] = []
    items: list[dict[str, Any]] = []
    for msg in messages:
        role = msg.get("role")
        if role == "system":
            txt = _text_of_content(msg.get("content")).strip()
            if txt:
                instructions.append(txt)
        elif role == "tool":
            items.append({
                "type": "function_call_output",
                "call_id": str(msg.get("tool_call_id") or ""),
                "output": _text_of_content(msg.get("content")),
            })
        elif role == "assistant":
            txt = _text_of_content(msg.get("content"))
            if txt:
                items.append({"role": "assistant", "content": txt})
            for tc in msg.get("tool_calls") or []:
                fn = tc.get("function") or {}
                items.append({
                    "type": "function_call",
                    "call_id": str(tc.get("id") or ""),
                    "name": str(fn.get("name") or ""),
                    "arguments": str(fn.get("arguments") or "{}"),
                })
        else:
            items.append({"role": "user", "content": _text_of_content(msg.get("content"))})
    return "\n\n".join(instructions), items


def _collect_codex_item(item: dict[str, Any], text_parts: list[str], think_parts: list[str], calls: list[dict]) -> None:
    it = item.get("type")
    if it == "message":
        text_parts.extend(
            str(blk["text"])
            for blk in (item.get("content") or [])
            if isinstance(blk, dict) and blk.get("type") in ("output_text", "text") and blk.get("text")
        )
    elif it == "reasoning":
        think_parts.extend(
            str(blk["text"])
            for blk in (item.get("summary") or [])
            if isinstance(blk, dict) and blk.get("text")
        )
    elif it == "function_call":
        calls.append({
            "id": str(item.get("call_id") or item.get("id") or ""),
            "name": str(item.get("name") or ""),
            "arguments": str(item.get("arguments") or "{}"),
        })


def _parse_codex_response(data: dict[str, Any], on_delta, on_reasoning) -> tuple[dict, dict]:
    text_parts, think_parts, calls = [], [], []
    for item in data.get("output") or []:
        if isinstance(item, dict):
            _collect_codex_item(item, text_parts, think_parts, calls)
    _emit_chunks(text_parts, think_parts, on_delta, on_reasoning)
    raw_u = data.get("usage") or {}
    return {"content": "".join(text_parts), "tool_calls": calls, "reasoning": "\n".join(think_parts)}, {
        "prompt_tokens": int(raw_u.get("input_tokens") or 0),
        "completion_tokens": int(raw_u.get("output_tokens") or 0),
        "cache_hit_tokens": int((raw_u.get("input_tokens_details") or {}).get("cached_tokens") or 0),
        "cache_miss_tokens": 0,
    }


def _call_codex_responses(
    config: Any,
    api_key: str,
    messages: list[dict],
    tools: list[dict] | None,
    *,
    on_delta: Callable[[str], None] | None = None,
    on_reasoning: Callable[[str], None] | None = None,
) -> tuple[dict, dict]:
    base = str(config.base_url or "https://api.openai.com/v1").rstrip("/")
    url = base if base.endswith("/responses") else f"{base}/responses"
    instructions, items = _to_codex_input(messages)
    payload: dict[str, Any] = {"model": config.model, "input": items}
    if instructions:
        payload["instructions"] = instructions
    if tools:
        payload["tools"] = [
            {
                "type": "function",
                "name": t["function"]["name"],
                "description": t["function"].get("description", ""),
                "parameters": t["function"].get("parameters", {"type": "object", "properties": {}}),
            }
            for t in tools
            if isinstance(t, dict) and isinstance(t.get("function"), dict)
        ]
    headers = {"Authorization": f"Bearer {api_key}", "content-type": "application/json"}
    timeout = float(getattr(config, "model_stream_timeout", 90.0) or 90.0)
    data = _post_adapter_json(url, headers, payload, timeout)
    return _parse_codex_response(data, on_delta, on_reasoning)


_ADAPTERS = {
    "anthropic": _call_anthropic,
    "gemini": _call_gemini,
    "codex": _call_codex_responses,
}


def dispatch_native_adapter(
    protocol: str,
    config: Any,
    api_key: str,
    messages: list[dict],
    tools: list[dict] | None,
    *,
    on_delta: Callable[[str], None] | None = None,
    on_reasoning: Callable[[str], None] | None = None,
) -> tuple[dict, dict]:
    """Invoke native Anthropic/Gemini/Codex adapter and return `(reply, usage)`."""
    return _ADAPTERS[protocol](config, api_key, messages, tools, on_delta=on_delta, on_reasoning=on_reasoning)
