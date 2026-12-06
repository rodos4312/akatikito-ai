"""DeepSeek DSML tool-call shield & conservative quote/newline escape-drift recovery.

1. `sanitize_or_rescue_dsml_reply(reply, tools)`:
   - When DeepSeek models emit raw `<｜DSML｜function_calls>` / `<|DSML|calls>` XML-like blocks
     in `content` instead of structured `tool_calls`:
     * If `tools` are active and `reply['tool_calls']` is empty, rescues valid `<invoke>` blocks
       into structured `tool_calls` so the agent loop executes them seamlessly.
     * If `tools` are empty (tool-free summary/ask), strips the raw DSML markup cleanly so ugly
       protocol tags never leak into the user's chat.
2. `find_quote_escape_drift_matches(normalized, search, replacement)`:
   - Complements `editing._find_escape_drift_matches` by recovering when an LLM over-escapes
     quotes (`\\"` or `\\'`) in `search` while the file contains unescaped quotes verbatim,
     refusing ambiguous replacements that also carry escaped quotes.
"""
from __future__ import annotations

import json
import re
import uuid
from typing import Any

from .editing import EditError

_DSML_SEP = r"[ \t]*(?:[|｜][ \t]*){1,2}DSML[ \t]*(?:[|｜][ \t]*){1,2}"
_DSML_BLOCK_RE = re.compile(
    rf"<{_DSML_SEP}(?P<tag>function_calls|calls)[ \t]*>(?P<body>.*?)(?:</{_DSML_SEP}(?P=tag)[ \t]*>|\Z)",
    re.DOTALL,
)
_DSML_INVOKE_RE = re.compile(
    rf"<{_DSML_SEP}invoke[ \t]+name=[\"'](?P<name>[^\"']+)[\"'][ \t]*>(?P<params>.*?)</{_DSML_SEP}invoke[ \t]*>",
    re.DOTALL,
)
_DSML_PARAM_RE = re.compile(
    rf"<{_DSML_SEP}parameter[ \t]+name=[\"'](?P<key>[^\"']+)[\"'][^>]*>(?P<val>.*?)</{_DSML_SEP}parameter[ \t]*>",
    re.DOTALL,
)


def _coerce_param_val(raw: str) -> Any:
    stripped = raw.strip()
    if stripped in ("true", "false"):
        return stripped == "true"
    if stripped.startswith(("{", "[")):
        try:
            return json.loads(stripped)
        except ValueError:
            return raw
    if re.fullmatch(r"-?\d+", stripped):
        try:
            return int(stripped)
        except ValueError:
            return raw
    return raw


def _parse_dsml_invokes(body: str, allowed_names: set[str]) -> list[dict[str, str]]:
    calls: list[dict[str, str]] = []
    for inv in _DSML_INVOKE_RE.finditer(body):
        name = inv.group("name").strip()
        if allowed_names and name not in allowed_names:
            continue
        params_body = inv.group("params")
        args: dict[str, Any] = {}
        for pm in _DSML_PARAM_RE.finditer(params_body):
            args[pm.group("key").strip()] = _coerce_param_val(pm.group("val"))
        if not args and params_body.strip().startswith("{"):
            try:
                parsed = json.loads(params_body.strip())
                if isinstance(parsed, dict):
                    args = parsed
            except ValueError:
                args = {}
        calls.append({
            "id": f"dsml_{uuid.uuid4().hex[:10]}",
            "name": name,
            "arguments": json.dumps(args, ensure_ascii=False),
        })
    return calls


def sanitize_or_rescue_dsml_reply(reply: dict[str, Any], tools: list[dict] | None) -> dict[str, Any]:
    """Rescue leaked DeepSeek DSML tool blocks when tools are active, or scrub them when tool-free."""
    content = str(reply.get("content") or "")
    if "DSML" not in content:
        return reply
    matches = list(_DSML_BLOCK_RE.finditer(content))
    if not matches:
        return reply

    cleaned_text = _DSML_BLOCK_RE.sub("", content).strip()
    existing_calls = list(reply.get("tool_calls") or [])
    tool_list = list(tools or [])
    if not tool_list:
        return {**reply, "content": cleaned_text or "Δεν υπάρχουν διαθέσιμα εργαλεία σε αυτή την απάντηση."}

    if not existing_calls:
        allowed = {
            str((t.get("function") or {}).get("name") or "")
            for t in tool_list
            if isinstance(t, dict)
        } - {""}
        rescued: list[dict[str, str]] = []
        for m in matches:
            rescued.extend(_parse_dsml_invokes(m.group("body"), allowed))
        if rescued:
            return {**reply, "content": cleaned_text, "tool_calls": rescued}
    return {**reply, "content": cleaned_text}


def find_quote_escape_drift_matches(normalized: str, search: str, replacement: str) -> list[tuple[int, int, int]]:
    """Recover uniquely when `search` over-escaped quotes (`\\\"` or `\\'`) compared to `normalized`."""
    if ('\\"' not in search and "\\'" not in search) or search in normalized:
        return []
    unescaped = search.replace('\\"', '"').replace("\\'", "'")
    if unescaped == search:
        return []
    starts = [m.start() for m in re.finditer("(?=" + re.escape(unescaped) + ")", normalized)]
    if not starts:
        return []
    if '\\"' in replacement or "\\'" in replacement:
        raise EditError(
            "Εντοπίστηκε διπλό escaping εισαγωγικών (\\\" / \\') στο search, αλλά και το replace περιέχει escaped εισαγωγικά — "
            "στείλε τα ακριβή εισαγωγικά χωρίς περιττά backslashes."
        )
    return [(s, s + len(unescaped), 0) for s in starts]
