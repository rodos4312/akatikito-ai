"""Image & Game-Asset Generation Tool (`generate_image`) for Akatikito.

Generates PNG/SVG sprites, icons, backgrounds, and UI illustrations directly inside the
workspace:
  1. OpenAI `/v1/images/generations` when `OPENAI_API_KEY` (or active OpenAI key) is set.
  2. Google Gemini Imagen (`imagen-3.0-generate-002`) when `GEMINI_API_KEY` is set.
  3. Clean procedural SVG vector artwork fallback (`style='icon'|'sprite'|'banner'`) so
     games and apps ALWAYS receive crisp, immediately usable visual assets even offline
     or with zero image-provider keys.
"""
from __future__ import annotations

import base64
import hashlib
import html
import json
import os
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import urlsplit

from .editing import EditResult
from .file_policy import protect_live_source
from .workspace import Workspace

GENERATE_IMAGE_SPEC = {
    "type": "function",
    "function": {
        "name": "generate_image",
        "description": (
            "Generate an image, game sprite, app icon, or banner into the workspace (.png or .svg). "
            "Uses configured OpenAI/Gemini image APIs when available, with an instant crisp SVG vector fallback."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "Visual description of the image/sprite/icon to generate."},
                "output_path": {"type": "string", "description": "Workspace output path (e.g. 'assets/hero.png' or 'assets/logo.svg')."},
                "size": {"type": "string", "enum": ["256x256", "512x512", "1024x1024", "1536x1024"], "description": "Target dimensions."},
                "style": {"type": "string", "enum": ["auto", "sprite", "icon", "banner", "svg"], "description": "Asset style hint."},
            },
            "required": ["prompt"],
            "additionalProperties": False,
        },
    },
}


def _resolve_image_provider(ws: Workspace) -> tuple[str, str] | None:
    oai = os.getenv("OPENAI_API_KEY", "").strip()
    if oai:
        return "openai", oai
    gem = (os.getenv("GEMINI_API_KEY", "") or os.getenv("GOOGLE_API_KEY", "")).strip()
    if gem:
        return "gemini", gem
    cfg = getattr(ws, "config", None)
    base = str(getattr(cfg, "base_url", "") or "").strip()
    key = str(getattr(cfg, "api_key", "") or "").strip()
    host = (urlsplit(base).hostname or "").casefold()
    if key and host == "api.openai.com":
        return "openai", key
    if key and "generativelanguage.googleapis.com" in host:
        return "gemini", key
    return None


def _post_json(url: str, headers: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
    )
    try:
        with urllib.request.urlopen(req, timeout=60.0) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:240]
        raise RuntimeError(f"HTTP {exc.code}: {detail}") from exc


def _call_openai_image(api_key: str, prompt: str, size: str) -> bytes:
    valid_size = size if size in ("1024x1024", "1536x1024") else "1024x1024"
    res = _post_json(
        "https://api.openai.com/v1/images/generations",
        {"Authorization": f"Bearer {api_key}"},
        {"model": "gpt-image-1", "prompt": prompt[:2000], "n": 1, "size": valid_size},
    )
    item = (res.get("data") or [{}])[0]
    if item.get("b64_json"):
        return base64.b64decode(item["b64_json"])
    if item.get("url"):
        with urllib.request.urlopen(str(item["url"]), timeout=45.0) as r:
            return r.read()
    raise RuntimeError("OpenAI image response missing image bytes.")


def _call_gemini_image(api_key: str, prompt: str) -> bytes:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/imagen-3.0-generate-002:predict?key={api_key}"
    res = _post_json(
        url,
        {},
        {"instances": [{"prompt": prompt[:2000]}], "parameters": {"sampleCount": 1}},
    )
    preds = res.get("predictions") or []
    if preds and preds[0].get("bytesBase64Encoded"):
        return base64.b64decode(preds[0]["bytesBase64Encoded"])
    raise RuntimeError("Gemini Imagen response missing image bytes.")


def _parse_wh(size: str) -> tuple[int, int]:
    if "x" in str(size or ""):
        parts = str(size).split("x", 1)
        if parts[0].isdigit() and parts[1].isdigit():
            return max(64, min(2048, int(parts[0]))), max(64, min(2048, int(parts[1])))
    return 512, 512


def _render_procedural_svg(prompt: str, size: str, style: str) -> bytes:
    w, h = _parse_wh(size)
    digest = hashlib.sha256(prompt.encode("utf-8")).digest()
    h1 = (digest[0] * 360) // 256
    h2 = (h1 + 48 + (digest[1] % 90)) % 360
    accent = (h1 + 180) % 360
    label = html.escape(" ".join(prompt.strip().split()[:4])[:28])
    cx, cy = w // 2, h // 2
    r_main = min(w, h) // 3
    if style == "sprite":
        motif = (
            f'<polygon points="{cx},{cy - r_main} {cx + r_main},{cy} {cx},{cy + r_main} {cx - r_main},{cy}" '
            f'fill="hsl({accent},85%,60%)" stroke="#ffffff" stroke-width="4"/>'
            f'<circle cx="{cx}" cy="{cy}" r="{r_main // 2}" fill="hsl({h1},75%,22%)"/>'
        )
    else:
        motif = (
            f'<circle cx="{cx}" cy="{cy - h // 14}" r="{r_main}" fill="url(#glow)" opacity="0.9"/>'
            f'<rect x="{cx - r_main // 2}" y="{cy - r_main // 2 - h // 14}" width="{r_main}" height="{r_main}" rx="{r_main // 5}" '
            f'fill="none" stroke="hsl({accent},90%,72%)" stroke-width="4"/>'
        )
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">\n'
        f'  <defs>\n'
        f'    <linearGradient id="bg" x1="0%" y1="0%" x2="100%" y2="100%">\n'
        f'      <stop offset="0%" stop-color="hsl({h1},58%,16%)"/>\n'
        f'      <stop offset="100%" stop-color="hsl({h2},64%,28%)"/>\n'
        f'    </linearGradient>\n'
        f'    <radialGradient id="glow" cx="50%" cy="50%" r="50%">\n'
        f'      <stop offset="0%" stop-color="hsl({accent},90%,68%)"/>\n'
        f'      <stop offset="100%" stop-color="hsl({h2},70%,32%)"/>\n'
        f'    </radialGradient>\n'
        f'  </defs>\n'
        f'  <rect width="{w}" height="{h}" rx="{min(w, h) // 16}" fill="url(#bg)"/>\n'
        f'  {motif}\n'
        f'  <text x="{cx}" y="{h - max(20, h // 10)}" text-anchor="middle" fill="#f1f5f9" '
        f'font-family="system-ui,Segoe UI,sans-serif" font-weight="700" font-size="{max(14, min(w, h) // 18)}">{label}</text>\n'
        f'</svg>\n'
    )
    return svg.encode("utf-8")


def _default_asset_rel(clean_prompt: str, output_path: str, style_val: str, has_prov: bool) -> str:
    if output_path:
        return output_path
    digest = hashlib.sha256(clean_prompt.encode("utf-8")).hexdigest()[:10]
    ext = ".svg" if (style_val == "svg" or not has_prov) else ".png"
    return f"assets/img-{digest}{ext}"


def _synthesize_asset(
    prov: tuple[str, str] | None,
    clean_prompt: str,
    size: str,
    style_val: str,
    force_svg: bool,
) -> tuple[bytes, str, bool]:
    if prov is not None and not force_svg:
        kind, api_key = prov
        try:
            raw = _call_openai_image(api_key, clean_prompt, size) if kind == "openai" else _call_gemini_image(api_key, clean_prompt)
            return raw, f"{kind}-image-api", False
        except (OSError, ValueError, KeyError, IndexError):
            return _render_procedural_svg(clean_prompt, size, style_val), "procedural-svg-offline", True
    return _render_procedural_svg(clean_prompt, size, style_val), "procedural-svg-offline", True


def generate_image_tool(
    ws: Workspace,
    prompt: str,
    output_path: str = "",
    size: str = "512x512",
    style: str = "auto",
) -> str:
    """Generate an image or crisp vector game asset into the workspace."""
    clean_prompt = " ".join((prompt or "").split())[:2000]
    if not clean_prompt:
        return "ΣΦΑΛΜΑ: Δώσε περιγραφή (prompt) για τη δημιουργία εικόνας."
    style_val = (style or "auto").strip().lower()
    out_clean = (output_path or "").strip()
    prov = None if style_val == "svg" else _resolve_image_provider(ws)
    rel_raw = _default_asset_rel(clean_prompt, out_clean, style_val, prov is not None)

    try:
        dest = ws.resolve(rel_raw)
        if not getattr(ws, "update_validator", None):
            protect_live_source(dest)
    except (PermissionError, ValueError) as exc:
        return f"ΑΠΟΡΡΙΨΗ: {exc}"

    raw_bytes, backend_used, is_svg = _synthesize_asset(
        prov, clean_prompt, size, style_val, out_clean.lower().endswith(".svg"),
    )
    if is_svg and dest.suffix.lower() != ".svg":
        dest = dest.with_suffix(".svg")
    elif not is_svg and dest.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
        dest = dest.with_suffix(".png")

    dest.parent.mkdir(parents=True, exist_ok=True)
    ws.backup(dest)
    dest.write_bytes(raw_bytes)
    rel = ws.relative(dest)
    return EditResult(
        f"ΕΓΙΝΕ: δημιουργήθηκε εικόνα/asset στο {rel} ({len(raw_bytes)} bytes, backend={backend_used}).",
        (rel,),
    )
