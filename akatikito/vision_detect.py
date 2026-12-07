"""Automatic multimodal / vision capability detection for LLM endpoints.

Determines whether a `(base_url, model_id)` supports image inputs using:
1. Explicit user overrides in `settings.vision_models` (`endpoint|model` or `!endpoint|model`).
2. Provider `/models` catalogue metadata (`architecture.input_modalities`, `modality`,
   `capabilities.vision`, `supports_vision`) cached in `data/cache/models.json`.
3. Built-in multimodal model-family table (`glm-5.3*`, `deepseek-flash`/`v4`, `gemini-*`,
   `claude-3/4`, `gpt-4o/4.1/5`, `qwen*-vl`/`omni`, `kimi-k2.5`, `pixtral`, `grok-4`, `llama-4`, etc.).
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from .api_security import endpoint_identity

_TEXT_ONLY_EXCLUSIONS = (
    "o1-mini",
    "o1-preview",
    "o3-mini",
    "gemma-3-1b",
    "gemma3-1b",
    "gpt-4-0613",
    "gpt-4-0314",
    "gpt-4-32k",
    "claude-2",
    "claude-instant",
    "deepseek-chat",
    "deepseek-reasoner",
    "deepseek-r1",
    "deepseek-coder",
    "deepseek-v2",
    "deepseek-v3",
)

_KNOWN_VISION_SUBSTRINGS = (
    "glm-5.3",
    "glm-5v",
    "glm-4v",
    "glm-4.1v",
    "glm-4.5v",
    "glm-4.6v",
    "cogvlm",
    "deepseek-flash",
    "deepseek-v4",
    "deepseek-vl",
    "janus",
    "gemini-1.5",
    "gemini-2.0",
    "gemini-2.5",
    "gemini-3",
    "gemini-exp",
    "gemini-flash",
    "gemini-pro",
    "gemma-3",
    "gemma3",
    "paligemma",
    "claude-3",
    "claude-4",
    "claude-sonnet-4",
    "claude-opus-4",
    "claude-haiku-4",
    "gpt-4o",
    "chatgpt-4o",
    "gpt-4.1",
    "gpt-4.5",
    "gpt-5",
    "gpt-4-turbo",
    "gpt-4-vision",
    "o4-mini",
    "codex-mini",
    "qwen-vl",
    "qwen2-vl",
    "qwen2.5-vl",
    "qwen3-vl",
    "qwen-omni",
    "qwen2.5-omni",
    "qwen3-omni",
    "qvq",
    "kimi-k2.5",
    "kimi-vl",
    "kimi-latest",
    "pixtral",
    "mistral-small-3.1",
    "mistral-small-3.2",
    "mistral-medium-3",
    "grok-4",
    "grok-2-vision",
    "llama-4",
    "llama4",
    "minimax-01",
    "step-1v",
    "step-1o",
    "internvl",
    "llava",
    "molmo",
    "phi-3.5-vision",
    "phi-4-multimodal",
    "idefics",
    "moondream",
    "-vision",
    "_vision",
    ":vision",
    "/vision",
)

_O1_O3_VISION_RE = re.compile(r"(?:^|/)(?:o1|o3)(?:$|[-_:])")
_VL_TAG_RE = re.compile(r"(?:[-_:/]vl(?:$|[-_:/0-9]))")


def _as_item_dict(item: Any) -> dict[str, Any]:
    if isinstance(item, dict):
        return item
    extra = getattr(item, "model_extra", None)
    data = dict(extra) if isinstance(extra, dict) else {}
    for attr in ("architecture", "input_modalities", "modalities", "capabilities", "supports_vision", "vision"):
        if attr not in data and hasattr(item, attr):
            data[attr] = getattr(item, attr)
    return data


def _check_modality_list(values: Any) -> bool | None:
    if not isinstance(values, list) or not values:
        return None
    lowered = {str(v).strip().casefold() for v in values if v is not None}
    if not lowered:
        return None
    return bool(lowered & {"image", "images", "vision", "video", "multimodal"})


def _check_architecture_block(arch: Any) -> bool | None:
    if not isinstance(arch, dict):
        return None
    from_list = _check_modality_list(arch.get("input_modalities"))
    if from_list is not None:
        return from_list
    modality = str(arch.get("modality") or "").strip().casefold()
    if not modality:
        return None
    input_side = modality.split("->", 1)[0]
    if "image" in input_side or "multimodal" in input_side:
        return True
    return False if "->" in modality else None


def extract_item_vision(item: Any) -> bool | None:
    """Extract explicit vision capability (`True` / `False`) from a `/models` item, or `None` if unreported."""
    data = _as_item_dict(item)
    for flag_key in ("supports_vision", "vision"):
        if isinstance(data.get(flag_key), bool):
            return data[flag_key]
    arch_res = _check_architecture_block(data.get("architecture"))
    if arch_res is not None:
        return arch_res
    for list_key in ("input_modalities", "modalities"):
        list_res = _check_modality_list(data.get(list_key))
        if list_res is not None:
            return list_res
    caps = data.get("capabilities")
    if isinstance(caps, dict):
        for cap_key in ("vision", "image", "images", "multimodal"):
            if isinstance(caps.get(cap_key), bool):
                return caps[cap_key]
    return None


def lookup_known_vision(model_id: str) -> bool:
    """Return True when `model_id` belongs to a known vision/multimodal LLM family."""
    low = str(model_id or "").strip().casefold()
    if not low:
        return False
    if any(excl in low for excl in _TEXT_ONLY_EXCLUSIONS):
        # Exception: explicit vision variants like deepseek-v3-vision still pass if tagged
        return any(vtag in low for vtag in ("-vision", "_vision", ":vision", "-vl"))
    if any(marker in low for marker in _KNOWN_VISION_SUBSTRINGS):
        return True
    if _O1_O3_VISION_RE.search(low) or _VL_TAG_RE.search(low):
        return True
    return False


def _load_default_models_cache() -> dict[str, Any]:
    cache_path = Path(__file__).resolve().parents[1] / "data" / "cache" / "models.json"
    if not cache_path.is_file():
        return {}
    try:
        parsed = json.loads(cache_path.read_text(encoding="utf-8") or "{}")
        return parsed if isinstance(parsed, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _lookup_cached_vision(base_url: str, model_id: str, cache: dict[str, Any] | None) -> bool | None:
    if not base_url or not model_id:
        return None
    data = cache if isinstance(cache, dict) else _load_default_models_cache()
    if not data:
        return None
    key = hashlib.sha1(base_url.encode("utf-8")).hexdigest()[:12]
    models = (data.get(key) or {}).get("models")
    if not isinstance(models, list):
        return None
    item = next((m for m in models if isinstance(m, dict) and m.get("id") == model_id), None)
    if item is None:
        return None
    return extract_item_vision(item)


def update_vision_override(vision_models: list[str], base_url: str, model_id: str, enabled: bool) -> list[str]:
    """Return updated `vision_models` list recording an explicit user `True` or `!False` override."""
    ident = f"{endpoint_identity(base_url)}|{model_id}"
    neg = f"!{ident}"
    cleaned = [x for x in (vision_models or []) if x not in (ident, neg)]
    cleaned.append(ident if enabled else neg)
    return cleaned


def resolve_supports_vision(
    base_url: str,
    model_id: str,
    vision_models: list[str] | set[str] | None = None,
    *,
    cache: dict[str, Any] | None = None,
) -> bool:
    """Resolve whether `(base_url, model_id)` supports image inputs."""
    mod = str(model_id or "").strip()
    if not mod:
        return False
    saved = set(vision_models or ())
    if base_url:
        ident = f"{endpoint_identity(base_url)}|{mod}"
        if f"!{ident}" in saved:
            return False
        if ident in saved:
            return True
    cached = _lookup_cached_vision(str(base_url or ""), mod, cache)
    if cached is not None:
        return cached
    return lookup_known_vision(mod)
