"""Security and functional tests for jailed workspace live preview serving."""
from __future__ import annotations

from akatikito.preview_server import resolve_preview_file


def test_resolve_preview_file_serves_html_and_assets(tmp_path):
    game = tmp_path / "souvlatzidiko"
    game.mkdir()
    (game / "index.html").write_text("<h1>Souvlaki</h1>", encoding="utf-8")
    (game / "shot.png").write_bytes(b"\x89PNG\r\n\x1a\nfake")

    body, ctype, code = resolve_preview_file(tmp_path, "souvlatzidiko/index.html")
    assert code == 200 and ctype.startswith("text/html") and b"Souvlaki" in body

    img_body, img_type, img_code = resolve_preview_file(tmp_path, "souvlatzidiko/shot.png")
    assert img_code == 200 and img_type == "image/png" and img_body.startswith(b"\x89PNG")


def test_resolve_preview_file_blocks_traversal_and_secrets(tmp_path):
    (tmp_path / ".env").write_text("SECRET=1", encoding="utf-8")
    (tmp_path / "private.key").write_text("KEY", encoding="utf-8")
    git_dir = tmp_path / ".git"
    git_dir.mkdir()
    (git_dir / "config").write_text("[core]", encoding="utf-8")

    assert resolve_preview_file(tmp_path, "../outside.txt")[2] == 403
    assert resolve_preview_file(tmp_path, ".env")[2] == 403
    assert resolve_preview_file(tmp_path, "private.key")[2] == 403
    assert resolve_preview_file(tmp_path, ".git/config")[2] == 403
    assert resolve_preview_file(tmp_path, "missing.html")[2] == 404
