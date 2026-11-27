"""Every asset referenced by ui.html must be served by the local API (regression: mcp_oauth.js was never served)."""
from __future__ import annotations

import re

from akatikito.app_api_server import UI_ASSETS, UI_DIR, UI_FILE


def test_every_ui_html_asset_is_routed_and_exists():
    html = UI_FILE.read_text(encoding="utf-8")
    refs = set(re.findall(r'(?:src|href)="(/ui/[^"?#]+)"', html))
    assert refs, "ui.html must reference /ui/ assets"
    assert not [r for r in sorted(refs) if r not in UI_ASSETS], "ui.html references assets without a route"
    for route, (fname, ctype) in UI_ASSETS.items():
        assert route == "/ui/" + fname
        assert (UI_DIR / fname).is_file(), fname
        assert ctype.startswith(("text/css", "text/javascript"))


def test_every_ui_file_has_a_route_and_is_loaded_by_ui_html():
    served = {fname for fname, _ in UI_ASSETS.values()}
    on_disk = {p.name for p in UI_DIR.iterdir() if p.suffix in (".js", ".css")}
    assert on_disk <= served, sorted(on_disk - served)
    html = UI_FILE.read_text(encoding="utf-8")
    assert not [f for f in sorted(served) if "/ui/" + f not in html], "routed asset never loaded by ui.html"
