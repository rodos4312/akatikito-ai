"""Thread-safe single-flight TTL cache (in-memory + bounded disk) for web_search and web_fetch.

Only successful responses are cached. Concurrent identical calls (e.g. from parallel subtasks)
share a single per-key lock so only one HTTP request executes and waiters reuse the result.
When a `disk_key` is provided (and disk caching is enabled), entries also persist atomically
under the app cache directory so restarts reuse recent results within TTL.
"""
from __future__ import annotations

import copy
import hashlib
import json
import logging
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable, TypeVar

T = TypeVar("T")
_LOG = logging.getLogger(__name__)

DEFAULT_TTL_SECONDS = 900.0  # 15 minutes
DEFAULT_MAX_ENTRIES = 128
DEFAULT_MAX_DISK_ENTRIES = 256


def normalize_cache_text(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "").strip().lower())


def _default_disk_dir(namespace: str) -> Path | None:
    if not namespace:
        return None
    override = os.environ.get("AKATIKITO_WEB_CACHE_DIR", "").strip()
    if override:
        return Path(override) / namespace
    # Keep unit tests strictly isolated unless AKATIKITO_WEB_CACHE_DIR is configured.
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return None
    try:
        from .settings import DEFAULT_PATH

        return DEFAULT_PATH.parent / "cache" / "web" / namespace
    except (ImportError, AttributeError, OSError):
        return None


class SingleFlightTTLCache:
    """In-memory bounded TTL cache with per-key single-flight locking and optional disk persistence."""

    def __init__(
        self,
        *,
        ttl_seconds: float = DEFAULT_TTL_SECONDS,
        max_entries: int = DEFAULT_MAX_ENTRIES,
        max_disk_entries: int = DEFAULT_MAX_DISK_ENTRIES,
        namespace: str = "",
        disk_dir: Path | str | None = None,
    ) -> None:
        self._ttl = max(1.0, float(ttl_seconds))
        self._max = max(8, int(max_entries))
        self._max_disk = max(8, int(max_disk_entries))
        self._namespace = str(namespace or "").strip()
        self._disk_dir = Path(disk_dir) if disk_dir is not None else None
        self._lock = threading.Lock()
        self._entries: dict[tuple, tuple[float, Any]] = {}
        self._key_locks: dict[tuple, threading.Lock] = {}
        self.hits = 0
        self.misses = 0

    def _active_disk_dir(self) -> Path | None:
        if self._disk_dir is not None:
            return self._disk_dir
        return _default_disk_dir(self._namespace)

    def _disk_path(self, base: Path, disk_key: str) -> Path:
        digest = hashlib.sha256(disk_key.encode("utf-8")).hexdigest()
        return base / f"{digest}.json"

    def _sweep_locked(self, now: float) -> None:
        expired = [k for k, (exp, _) in self._entries.items() if now >= exp]
        for k in expired:
            self._entries.pop(k, None)
        while len(self._entries) > self._max:
            oldest_key = min(self._entries.items(), key=lambda kv: kv[1][0])[0]
            self._entries.pop(oldest_key, None)

    def _prune_disk(self, base: Path) -> None:
        try:
            files = [p for p in base.iterdir() if p.is_file() and p.suffix == ".json"]
            if len(files) <= self._max_disk:
                return
            files.sort(key=lambda p: p.stat().st_mtime)
            for victim in files[: len(files) - self._max_disk]:
                victim.unlink(missing_ok=True)
        except OSError as exc:
            _LOG.debug("web cache prune skipped: %s", exc)

    def _read_disk(self, disk_key: str) -> tuple[bool, Any]:
        base = self._active_disk_dir()
        if base is None or not disk_key:
            return False, None
        path = self._disk_path(base, disk_key)
        try:
            if not path.is_file():
                return False, None
            payload = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(payload, dict) or time.time() >= float(payload.get("expires_at", 0.0)):
                path.unlink(missing_ok=True)
                return False, None
            if payload.get("key") != disk_key or "value" not in payload:
                return False, None
            return True, payload["value"]
        except (OSError, ValueError, TypeError):
            return False, None

    def _write_disk(self, disk_key: str, value: Any) -> None:
        base = self._active_disk_dir()
        if base is None or not disk_key:
            return
        now_wall = time.time()
        try:
            serialized = json.dumps(
                {"key": disk_key, "expires_at": now_wall + self._ttl, "value": value},
                ensure_ascii=False,
            )
            base.mkdir(parents=True, exist_ok=True)
            target = self._disk_path(base, disk_key)
            tmp = target.with_name(f"{target.stem}.{os.getpid()}.{threading.get_ident()}.tmp")
            tmp.write_text(serialized, encoding="utf-8")
            os.replace(tmp, target)
            self._prune_disk(base)
        except (OSError, TypeError, ValueError) as exc:
            _LOG.debug("web cache disk write skipped: %s", exc)

    def _flight_lock(self, key: tuple) -> threading.Lock:
        with self._lock:
            kl = self._key_locks.get(key)
            if kl is None:
                if len(self._key_locks) > self._max * 2:
                    self._key_locks = {k: v for k, v in self._key_locks.items() if v.locked()}
                kl = self._key_locks[key] = threading.Lock()
            return kl

    def get(self, key: tuple, *, now: float | None = None) -> tuple[bool, Any]:
        clock = time.monotonic() if now is None else float(now)
        with self._lock:
            row = self._entries.get(key)
            if row is None or clock >= row[0]:
                self._entries.pop(key, None)
                return False, None
            self.hits += 1
            return True, copy.deepcopy(row[1])

    def put(self, key: tuple, value: Any, *, now: float | None = None) -> None:
        clock = time.monotonic() if now is None else float(now)
        with self._lock:
            self._entries[key] = (clock + self._ttl, copy.deepcopy(value))
            self._sweep_locked(clock)

    def get_or_fetch(
        self,
        key: tuple,
        fetcher: Callable[[], T],
        *,
        should_cache: Callable[[T], bool] | None = None,
        disk_key: str | None = None,
    ) -> tuple[T, bool]:
        """Return (value, from_cache). Only caches when fetcher succeeds and should_cache(val) is True."""
        found, cached = self.get(key)
        if found:
            return cached, True
        with self._flight_lock(key):
            found, cached = self.get(key)
            if found:
                return cached, True
            if disk_key:
                disk_found, disk_val = self._read_disk(disk_key)
                if disk_found and (should_cache is None or should_cache(disk_val)):
                    with self._lock:
                        self.hits += 1
                    self.put(key, disk_val)
                    return copy.deepcopy(disk_val), True
            with self._lock:
                self.misses += 1
            value = fetcher()
            if should_cache is None or should_cache(value):
                self.put(key, value)
                if disk_key:
                    self._write_disk(disk_key, value)
            return value, False

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
            self._key_locks.clear()
            self.hits = 0
            self.misses = 0
        base = self._active_disk_dir()
        if base is not None and base.is_dir():
            try:
                for item in base.iterdir():
                    if item.is_file() and item.suffix in (".json", ".tmp"):
                        item.unlink(missing_ok=True)
            except OSError as exc:
                _LOG.debug("web cache disk clear skipped: %s", exc)


WEB_FETCH_CACHE = SingleFlightTTLCache(
    ttl_seconds=DEFAULT_TTL_SECONDS,
    max_entries=DEFAULT_MAX_ENTRIES,
    namespace="fetch",
)
WEB_SEARCH_CACHE = SingleFlightTTLCache(
    ttl_seconds=DEFAULT_TTL_SECONDS,
    max_entries=DEFAULT_MAX_ENTRIES,
    namespace="search",
)


def clear_web_cache() -> None:
    WEB_FETCH_CACHE.clear()
    WEB_SEARCH_CACHE.clear()
    try:
        from .web_search_keyless import reset_provider_state

        reset_provider_state()
    except ImportError as exc:
        _LOG.debug("web search provider reset skipped: %s", exc)
