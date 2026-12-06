"""Conversation Branching (`/branch`) & Standalone HTML/Markdown Export (`/export`).

1. `branch_session(store, messages, transcript, tokens, title_hint)`:
   - Clones the current session history into a brand-new session ID so the user can
     explore an alternative idea/direction without mutating the original conversation.
2. `export_session_file(ws_root, record, fmt='html'|'md', output_path='')`:
   - Exports a session into a zero-dependency, dark-themed standalone `.html` (with
     client-side search filter, role badges, and secret redaction) or `.md` document.
"""
from __future__ import annotations

import copy
import datetime as dt
import html
import re
from pathlib import Path
from typing import Any

from .redact import collect_user_secrets, redact_obj
from .sessions import SessionStore

_HTML_SHELL = """<!DOCTYPE html>
<html lang="el">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} — Akatikito Export</title>
<style>
  :root {{ color-scheme: dark; --bg:#0d1117; --card:#161b22; --bd:#30363d; --fg:#e6edf3; --muted:#8b949e; --acc:#58a6ff; }}
  body {{ margin:0; font-family:system-ui,-apple-system,Segoe UI,sans-serif; background:var(--bg); color:var(--fg); line-height:1.55; }}
  header {{ max-width:900px; margin:24px auto 12px; padding:0 16px; display:flex; justify-content:space-between; align-items:center; gap:12px; flex-wrap:wrap; }}
  h1 {{ font-size:1.25rem; margin:0; }}
  .meta {{ color:var(--muted); font-size:0.85rem; }}
  #q {{ background:var(--card); border:1px solid var(--bd); color:var(--fg); border-radius:8px; padding:7px 12px; min-width:220px; }}
  main {{ max-width:900px; margin:0 auto 48px; padding:0 16px; display:flex; flex-direction:column; gap:14px; }}
  .msg {{ background:var(--card); border:1px solid var(--bd); border-radius:12px; padding:14px 18px; }}
  .msg.user {{ border-left:4px solid var(--acc); }}
  .msg.assistant {{ border-left:4px solid #3fb950; }}
  .role {{ font-size:0.78rem; font-weight:700; text-transform:uppercase; color:var(--muted); margin-bottom:6px; letter-spacing:0.04em; }}
  pre {{ background:#090c10; border:1px solid var(--bd); border-radius:8px; padding:10px 12px; overflow-x:auto; white-space:pre-wrap; word-break:break-word; margin:6px 0 0; font-family:inherit; }}
</style>
</head>
<body>
<header>
  <div>
    <h1>{title}</h1>
    <div class="meta">Project: {project} · Εξαγωγή: {exported_at} · Μηνύματα: {count}</div>
  </div>
  <input id="q" type="search" placeholder="Αναζήτηση στη συνομιλία..." oninput="filterMsgs(this.value)">
</header>
<main id="chat">
{items}
</main>
<script>
function filterMsgs(q) {{
  var needle = (q || '').toLowerCase();
  document.querySelectorAll('.msg').forEach(function(el) {{
    el.style.display = (!needle || el.textContent.toLowerCase().indexOf(needle) !== -1) ? '' : 'none';
  }});
}}
</script>
</body>
</html>
"""


def branch_session_data(
    store: SessionStore,
    messages: list[dict],
    transcript: list[dict],
    tokens: dict[str, int] | None = None,
    title_hint: str = "",
) -> dict[str, Any]:
    """Create an independent branched copy of `(messages, transcript)` in `store`."""
    new_id = store.create()
    cloned_msgs = copy.deepcopy(list(messages or []))
    cloned_tr = copy.deepcopy(list(transcript or []))
    store.save(
        new_id,
        messages=cloned_msgs,
        transcript=cloned_tr,
        tokens=dict(tokens or {}),
    )
    clean_hint = " ".join(str(title_hint or "").split())[:52]
    if clean_hint:
        store.rename(new_id, f"🌿 {clean_hint}")
    else:
        loaded = store.load(new_id) or {}
        cur_title = str(loaded.get("title") or "Συνομιλία").strip()
        store.rename(new_id, f"🌿 {cur_title}"[:60])
    rec = store.load(new_id) or {"id": new_id, "title": "🌿 Branch"}
    return {"ok": True, "id": new_id, "title": rec.get("title", ""), "messages_count": len(cloned_msgs)}


def _extract_entries(messages: list[dict], transcript: list[dict]) -> list[tuple[str, str]]:
    known = collect_user_secrets()
    safe_tr, _ = redact_obj(list(transcript or []), known)
    if safe_tr:
        out = []
        for row in safe_tr:
            if isinstance(row, dict) and str(row.get("text") or "").strip():
                role = str(row.get("role") or "assistant")
                model_tag = f" ({row['model']})" if row.get("model") else ""
                out.append((role + model_tag, str(row["text"])))
        if out:
            return out
    safe_msgs, _ = redact_obj(list(messages or []), known)
    rows: list[tuple[str, str]] = []
    for m in safe_msgs:
        if not isinstance(m, dict):
            continue
        r = str(m.get("role") or "")
        if r in ("user", "assistant") and str(m.get("content") or "").strip() and m.get("_origin") != "internal":
            rows.append((r, str(m["content"])))
    return rows


def render_session_export(
    title: str,
    project_name: str,
    messages: list[dict],
    transcript: list[dict],
    fmt: str = "html",
) -> str:
    entries = _extract_entries(messages, transcript)
    stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    clean_title = str(title or "Συνομιλία Akatikito").strip()
    if str(fmt or "html").lower() in ("md", "markdown"):
        md_lines = [f"# {clean_title}", f"*Project: `{project_name}` · Εξαγωγή: {stamp}*", ""]
        for role_lbl, body in entries:
            icon = "👤 **Χρήστης**" if role_lbl.startswith("user") else f"🤖 **Akatikito**{role_lbl[9:]}"
            md_lines.append(f"### {icon}\n\n{body}\n")
        return "\n".join(md_lines).rstrip() + "\n"

    cards: list[str] = []
    for role_lbl, body in entries:
        css_cls = "user" if role_lbl.startswith("user") else "assistant"
        badge = "Χρήστης" if css_cls == "user" else f"Akatikito{role_lbl[9:]}"
        cards.append(
            f'<article class="msg {css_cls}">'
            f'<div class="role">{html.escape(badge)}</div>'
            f'<pre>{html.escape(body)}</pre>'
            f'</article>'
        )
    return _HTML_SHELL.format(
        title=html.escape(clean_title),
        project=html.escape(project_name),
        exported_at=html.escape(stamp),
        count=len(entries),
        items="\n".join(cards) or '<article class="msg"><pre>(Κενή συνομιλία)</pre></article>',
    )


def export_session_to_disk(
    ws_root: Path,
    title: str,
    messages: list[dict],
    transcript: list[dict],
    fmt: str = "html",
    custom_name: str = "",
) -> Path:
    root = Path(ws_root).resolve()
    ext = ".md" if str(fmt or "html").lower() in ("md", "markdown") else ".html"
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", str(custom_name or title or "session").strip()).strip("-")[:40] or "session"
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = root / "exports"
    out_dir.mkdir(parents=True, exist_ok=True)
    dest = out_dir / f"chat-{slug}-{stamp}{ext}"
    rendered = render_session_export(title, root.name, messages, transcript, fmt=fmt)
    dest.write_text(rendered, encoding="utf-8")
    return dest


def handle_post_branch(state: Any, data: dict[str, Any]) -> dict[str, Any]:
    proj = state.agent.ws.root if getattr(state, "agent", None) is not None else Path(state.settings.project or ".").resolve()
    store = getattr(state, "store", None) or SessionStore(proj)
    msgs = list(getattr(getattr(state, "agent", None), "messages", []) or [])
    tr = list(getattr(state, "transcript", []) or [])
    toks = dict(getattr(getattr(state, "agent", None), "tokens", {}) or {})
    res = branch_session_data(store, msgs, tr, toks, title_hint=str(data.get("title") or ""))
    state.session_id = res["id"]
    return {**res, "sessions": state.sessions()}


def handle_post_export(state: Any, data: dict[str, Any]) -> dict[str, Any]:
    proj = state.agent.ws.root if getattr(state, "agent", None) is not None else Path(state.settings.project or ".").resolve()
    fmt = str(data.get("format") or "html").strip().lower()
    msgs = list(getattr(getattr(state, "agent", None), "messages", []) or [])
    tr = list(getattr(state, "transcript", []) or [])
    title = str(data.get("title") or "Συνομιλία Akatikito")
    dest = export_session_to_disk(proj, title, msgs, tr, fmt=fmt)
    return {"ok": True, "path": str(dest), "format": "md" if dest.suffix == ".md" else "html"}
