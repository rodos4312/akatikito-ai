"""Cross-Provider Session-Sticky Smart Model Routing extracted from agent.py."""
from __future__ import annotations

from dataclasses import replace as _dc_replace

_COMPLEX_HINTS = (
    "debug", "refactor", "αρχιτεκτον", "έρευνα", "ερευνα", "research", "ανάλυσ", "αναλυσ",
    "σύγκριν", "συγκριν", "τιμολόγ", "τιμολογ", "excel", "security", "audit", "κώδικ", "κωδικ",
    "φτιάξε", "φτιαξε", "υλοποίη", "υλοποιη", "διόρθωσ", "διορθωσ", "script", "python",
)


def _select_route_tier(agent, effective: str, *, fresh: bool, is_direct_skill: bool) -> tuple[str, bool]:
    sticky_tier = getattr(agent, "_session_route_tier", "")
    if sticky_tier in ("fast", "smart") and not fresh:
        return sticky_tier, sticky_tier == "smart"
    from .code_engine_orchestrator import is_advanced_engine

    low_eff = effective.casefold()
    is_complex = (
        agent.mode in ("code", "debug", "architect")
        or (is_advanced_engine(agent.config) and agent.mode != "ask")
        or is_direct_skill
        or len(effective) > 320
        or any(k in low_eff for k in _COMPLEX_HINTS)
    )
    tier = "smart" if is_complex else "fast"
    agent._session_route_tier = tier
    return tier, is_complex


def _restore_default_model(agent, base_client, base_m: str, base_url: str) -> None:
    agent.model = base_client
    agent.config.model = base_m
    agent.config.base_url = base_url
    if hasattr(agent.model, "model"):
        agent.model.model = base_m


def _apply_endpoint_route(agent, tier: str, routed_m: str, routed_url: str, routed_key: str, base_client, base_m: str, base_url: str) -> None:
    from . import agent as agent_mod

    is_diff_endpoint = bool(routed_url and routed_url != base_url)
    is_local_ep = ("127.0.0.1" in routed_url) or ("localhost" in routed_url)
    if is_diff_endpoint and not routed_key and not is_local_ep:
        # Never send the primary provider's API key to a different provider endpoint!
        agent.model = base_client
        agent.config.model = base_m
        agent.config.base_url = base_url
        return
    if is_diff_endpoint and routed_m:
        cache = getattr(agent, "_routed_models", None)
        if cache is None:
            cache = {}
            agent._routed_models = cache
        ck = (routed_url, routed_m)
        if ck not in cache:
            routed_cfg = _dc_replace(agent.config, model=routed_m, base_url=routed_url, api_key=routed_key)
            cache[ck] = agent_mod.OpenAIModel(routed_cfg)
        agent.model = cache[ck]
        agent.config.model = routed_m
        agent.config.base_url = routed_url
        agent.events.emit("model_routed", model=routed_m, tier=tier)
        return
    agent.model = base_client
    agent.config.base_url = base_url
    target_m = routed_m or base_m
    agent.config.model = target_m
    if hasattr(agent.model, "model"):
        agent.model.model = target_m
    if target_m != base_m:
        agent.events.emit("model_routed", model=target_m, tier=tier)


def _has_image_attachments(agent) -> bool:
    return any(
        isinstance(b, dict) and b.get("type") == "image_url"
        for b in (getattr(agent, "_attachment_blocks", None) or [])
    )


def apply_model_routing(agent, effective: str, *, fresh: bool, is_direct_skill: bool) -> None:
    """Select fast/smart model once per fresh session in Advanced mode; Classic always uses primary model."""
    from .code_engine_orchestrator import is_advanced_engine

    fast_m = str(getattr(agent.config, "fast_model", "") or "").strip()
    smart_m = str(getattr(agent.config, "smart_model", "") or "").strip()
    if not is_advanced_engine(agent.config):
        if getattr(agent, "_session_route_tier", "") and hasattr(agent, "_default_model_client"):
            agent._session_route_tier = ""
            _restore_default_model(agent, agent._default_model_client, agent._default_model_name, agent._default_base_url)
        return
    if agent.config.auto_mode and (fast_m or smart_m) and not _has_image_attachments(agent):
        base_m = getattr(agent, "_default_model_name", agent.config.model)
        base_url = getattr(agent, "_default_base_url", agent.config.base_url)
        base_client = getattr(agent, "_default_model_client", agent.model)
        tier, is_complex = _select_route_tier(agent, effective, fresh=fresh, is_direct_skill=is_direct_skill)
        routed_m = (smart_m or base_m) if is_complex else (fast_m or base_m)
        routed_url = str(getattr(agent.config, f"{tier}_base_url", "") or "").strip()
        routed_key = str(getattr(agent.config, f"{tier}_api_key", "") or "").strip()
        _apply_endpoint_route(agent, tier, routed_m, routed_url, routed_key, base_client, base_m, base_url)
    elif (fast_m or smart_m) and hasattr(agent, "_default_model_client"):
        # Routing was configured, but this turn is manual or has images -> restore default model
        _restore_default_model(agent, agent._default_model_client, agent._default_model_name, agent._default_base_url)
