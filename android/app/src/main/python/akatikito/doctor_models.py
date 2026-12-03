"""Doctor check N5: verify configured primary/fallback models exist & flag :batch models."""
from __future__ import annotations

import json
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable

OPENROUTER_MODELS_URL = "https://openrouter.ai/api/v1/models"
CACHE_TTL_SECONDS = 24 * 3600


def _load_cached_models(cache_path: Path, now: float) -> set[str] | None:
    if not cache_path.is_file():
        return None
    try:
        raw = json.loads(cache_path.read_text(encoding="utf-8"))
        if now - float(raw.get("fetched_at") or 0) > CACHE_TTL_SECONDS:
            return None
        ids = raw.get("ids")
        if isinstance(ids, list) and ids:
            return {str(x) for x in ids}
    except (OSError, ValueError, TypeError):
        return None
    return None


def _save_cached_models(cache_path: Path, ids: set[str], now: float) -> None:
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(
            json.dumps({"fetched_at": now, "ids": sorted(ids)}, ensure_ascii=False),
            encoding="utf-8",
        )
    except OSError:
        return


def _default_fetch_openrouter_models(timeout: float = 6.0) -> set[str]:
    req = urllib.request.Request(OPENROUTER_MODELS_URL, headers={"User-Agent": "Akatikito-Doctor/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 — fixed HTTPS OpenRouter catalog URL
        payload = json.loads(resp.read().decode("utf-8", errors="replace"))
    return {str(row.get("id") or "") for row in (payload.get("data") or []) if isinstance(row, dict) and row.get("id")}


def _configured_model_pairs(data: dict[str, Any]) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for label, key in (
        ("κύριο", "model"),
        ("εφεδρικό", "fallback_model"),
        ("γρήγορο", "fast_model"),
        ("ισχυρό", "smart_model"),
    ):
        val = str(data.get(key) or "").strip()
        if val:
            pairs.append((label, val))
    return pairs


def _resolve_model_catalog(
    cache_path: Path,
    *,
    fetcher: Callable[[], set[str]] | None,
    run_live: bool,
    now: float,
) -> set[str] | None:
    cached = _load_cached_models(cache_path, now)
    if cached is not None:
        return cached
    if fetcher is None and not run_live:
        return None
    fn = fetcher or _default_fetch_openrouter_models
    try:
        ids = set(fn())
    except Exception:  # quality: allow BLE001 — offline / network errors must degrade gracefully
        return None
    if ids:
        _save_cached_models(cache_path, ids, now)
        return ids
    return None


def check_configured_models(
    doc,
    make_item,
    *,
    fetcher: Callable[[], set[str]] | None = None,
    run_live: bool = False,
) -> dict[str, Any]:
    """Verify configured model IDs exist in provider catalog (24h cache) and flag :batch IDs."""
    from .doctor_checks import _read_settings_readonly

    data = _read_settings_readonly(doc)
    pairs = _configured_model_pairs(data)
    if not pairs:
        return make_item("configured_models", "Μοντέλα ρυθμίσεων", "ok", "Δεν έχει οριστεί μοντέλο ακόμη.")

    batch_bad = [f"{lbl} ({mid})" for lbl, mid in pairs if mid.lower().endswith(":batch")]
    cache_path = Path(doc.data_dir) / "models_catalog_cache.json"
    catalog = _resolve_model_catalog(cache_path, fetcher=fetcher, run_live=run_live, now=time.time())

    if catalog is None:
        if batch_bad:
            return make_item(
                "configured_models",
                "Μοντέλα ρυθμίσεων",
                "warn",
                f"Ακατάλληλα μοντέλα :batch για διαδραστική χρήση: {', '.join(batch_bad)} (δεν ελέγχθηκε online).",
            )
        return make_item("configured_models", "Μοντέλα ρυθμίσεων", "ok", "Δεν ελέγχθηκε (χωρίς δίκτυο / cache).")

    missing = [f"{lbl} ({mid})" for lbl, mid in pairs if mid not in catalog]
    notes: list[str] = []
    if missing:
        notes.append("Άγνωστα/ανύπαρκτα μοντέλα: " + ", ".join(missing))
    if batch_bad:
        notes.append("Ακατάλληλα :batch για διαδραστική χρήση: " + ", ".join(batch_bad))
    if notes:
        return make_item("configured_models", "Μοντέλα ρυθμίσεων", "warn", " · ".join(notes))
    return make_item("configured_models", "Μοντέλα ρυθμίσεων", "ok", f"Όλα τα {len(pairs)} μοντέλα υπάρχουν στον κατάλογο.")
