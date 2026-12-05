"""Multi-credential rotation pool and post-exhaustion auto-recovery wait ladder."""
from __future__ import annotations

import hashlib
import os
import re
import threading
import time
from typing import Any, Callable


def parse_key_list(raw: str | list[str] | tuple[str, ...] | None) -> list[str]:
    """Parse one or more API keys from comma/semicolon/newline-delimited string or sequence."""
    if raw is None:
        return []
    parts = list(raw) if isinstance(raw, (list, tuple)) else re.split(r"[,;\r\n]+", str(raw))
    seen: set[str] = set()
    out: list[str] = []
    for item in parts:
        clean = str(item or "").strip()
        if clean and clean not in seen:
            seen.add(clean)
            out.append(clean)
    return out


def _key_id(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()[:16]


class CredentialPool:
    """Thread-safe key/token rotation with cooldown/dead quarantine per provider endpoint."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._states: dict[tuple[str, str], tuple[str, float]] = {}

    def _status_locked(self, scope: str, secret: str, now: float) -> tuple[str, float]:
        row = self._states.get((scope, _key_id(secret)))
        if row is None:
            return "ok", 0.0
        state, until = row
        if now >= until:
            self._states.pop((scope, _key_id(secret)), None)
            return "ok", 0.0
        return state, until - now

    def pick(self, keys: list[str], scope: str, *, current: str = "", now: float | None = None) -> str | None:
        """Select a healthy key for `scope`, keeping `current` sticky when healthy for prompt caching."""
        clean = parse_key_list(keys)
        if not clean:
            return None
        clock = time.monotonic() if now is None else float(now)
        with self._lock:
            if current and current in clean and self._status_locked(scope, current, clock)[0] == "ok":
                return current
            for k in clean:
                if self._status_locked(scope, k, clock)[0] == "ok":
                    return k
        return None

    def mark_failure(
        self,
        keys: list[str],
        failed_key: str,
        scope: str,
        *,
        status: int | None = None,
        hard_quota: bool = False,
        retry_after: float | None = None,
        now: float | None = None,
    ) -> str | None:
        """Quarantine `failed_key` and return the next healthy replacement key, or None."""
        clean = parse_key_list(keys)
        if not failed_key or len(clean) <= 1:
            return None
        clock = time.monotonic() if now is None else float(now)
        if status in (401, 402, 403) or hard_quota:
            state, ttl = "dead", 3600.0
        else:
            state, ttl = "cooldown", min(180.0, max(15.0, float(retry_after or 60.0)))
        with self._lock:
            self._states[(scope, _key_id(failed_key))] = (state, clock + ttl)
            for k in clean:
                if k != failed_key and self._status_locked(scope, k, clock)[0] == "ok":
                    return k
        return None

    def summary(self, keys: list[str], scope: str, *, now: float | None = None) -> list[dict[str, Any]]:
        """Return safe masked status rows for UI/diagnostics (never exposes raw secrets)."""
        from .settings import short_key

        clean = parse_key_list(keys)
        clock = time.monotonic() if now is None else float(now)
        rows: list[dict[str, Any]] = []
        with self._lock:
            for k in clean:
                st, rem = self._status_locked(scope, k, clock)
                rows.append({"masked": short_key(k), "status": st, "remaining_s": round(rem, 1)})
        return rows

    def clear(self) -> None:
        with self._lock:
            self._states.clear()


CREDENTIAL_POOL = CredentialPool()

DEFAULT_AUTO_RECOVER_DELAYS: tuple[float, ...] = (15.0, 30.0)


def resolve_pool_keys(config: Any, base_key: str) -> list[str]:
    """Collect distinct API keys from `config.api_keys`, `config.api_key`, and `AKATIKITO_API_KEYS`."""
    raw: list[str] = []
    extra = getattr(config, "api_keys", None)
    if extra:
        raw.extend(parse_key_list(extra))
    raw.extend(parse_key_list(base_key))
    env_pool = os.getenv("AKATIKITO_API_KEYS", "").strip()
    if env_pool and getattr(config, "base_url", "") == os.getenv("AKATIKITO_BASE_URL", getattr(config, "base_url", "")):
        raw.extend(parse_key_list(env_pool))
    return parse_key_list(raw)


def auto_recover_schedule(config: Any, max_attempts: int) -> tuple[float, ...]:
    """Return post-exhaustion wait delays (disabled for 1-attempt unit tests unless explicitly set)."""
    explicit = getattr(config, "auto_recover_delays", None)
    if explicit is not None:
        return tuple(max(0.0, float(x)) for x in explicit if float(x) >= 0.0)[:4]
    if max_attempts < 2:
        return ()
    return DEFAULT_AUTO_RECOVER_DELAYS


def is_auto_recover_eligible(exc: Exception | None) -> bool:
    """True when all retries/fallbacks failed due to transient 429/5xx/529/timeout before output."""
    from .model_retry import extract_status, is_hard_quota

    if exc is None or is_hard_quota(exc):
        return False
    status = extract_status(exc)
    if status in (408, 409, 429, 500, 502, 503, 504, 529):
        return True
    name = type(exc).__name__
    return any(tok in name for tok in ("Timeout", "Connection", "ServiceUnavailable", "InternalServer", "RateLimit"))


def sleep_auto_recover(
    wait_fn: Callable[[float, Any], None],
    delay: float,
    should_stop: Any,
) -> None:
    if delay > 0:
        wait_fn(delay, should_stop)
