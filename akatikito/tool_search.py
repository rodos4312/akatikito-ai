"""MEU-style Slim Core Tool Selection & On-Demand `tool_search` for Akatikito.

Reduces per-request tool schema overhead in code/debug/architect/assistant modes from
~74 tools (~11-15k tokens) down to ~24 core tools (~4k tokens) while preserving 100%
reachability via:
  1. Automatic topic-group unlock from the user's message (0 extra round-trips), AND
  2. Explicit `tool_search(query)` which lists, searches, and unlocks deferred tools
     for the rest of the session (cache-sticky).
"""
from __future__ import annotations

import re
from typing import Any

# Always-loaded core tools in coding modes (clarify_user kept ambient per MEU A/B!).
# Benchmark 2026-12-01: οι περιγραφές εργαλείων ήταν ~18.5k χαρακτήρες σε ΚΑΘΕ κλήση. Όσα δεν χρησιμοποιήθηκαν
# ποτέ (ή σχεδόν) σε δουλειά κώδικα πήγαν στα «κατά ζήτηση» παρακάτω: ξεκλειδώνουν από το θέμα του μηνύματος
# ή με tool_search, και η εκτέλεσή τους μένει επιτρεπτή.
CORE_CODE_TOOLS: frozenset[str] = frozenset({
    "list_files", "read_file", "search_in_file", "search_project",
    "edit_file", "write_file", "read_symbol", "replace_symbol", "run_command",
    "clarify_user", "update_todos", "remember", "recall_context",
    "complete_task", "plan_task", "use_skill", "tool_search",
})

# Topic-gated deferred tool groups (auto-unlocked when user mentions matching keywords).
_DEFERRED_TOPIC_GROUPS: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (
        ("apk", "android", "flutter", "κινητ", "kinit", "εφαρμογ", "efarmog"),
        ("build_web_apk",),
    ),
    (
        ("word", "docx", "excel", "xlsx", "pdf", "csv", "έγγραφ", "εγγραφ", "eggr", "πίνακ", "πινακ", "pinak", "τιμολόγ", "τιμολογ", "timolog", "μετατροπ"),
        ("read_document", "search_documents", "create_word_document", "create_excel_sheet", "create_pdf_document", "convert_data_file", "pdf_toolkit"),
    ),
    (
        ("email", "mail", "μέιλ", "μειλ", "σημείωσ", "σημειωσ", "note", "υπενθύμ", "υπενθυμ", "reminder", "ανάρτησ", "αναρτησ", "post", "social"),
        ("email_summary", "email_draft_reply", "search_notes", "propose_note_edit", "list_reminders", "add_reminder", "done_reminder", "build_content_draft"),
    ),
    (
        ("github", "repo", "issue", "clone", "είδησ", "ειδησ", "news", "youtube", "βίντεο", "βιντεο",
         "browser", "chromium", "screenshot", "σελίδ", "σελιδ", "selid"),
        ("github_search", "github_read", "github_issues", "github_clone", "web_news", "youtube_transcript", "browser_fetch"),
    ),
    (
        ("commit", "pr ", "pull request", "git", "ιστορικ"),
        ("git_prepare_commit", "git_commit", "prepare_draft_pr", "file_operation_history"),
    ),
    (
        ("ασφάλει", "ασφαλει", "asfalei", "security", "audit", "cve", "πόρτ", "πορτ", "δίσκ", "δισκ", "disk", "clean", "zip",
         "εικόν", "εικον", "eikon", "image", "υπολογ", "calc", "οργάνωσ", "οργανωσ", "ταξινόμ", "ταξινομ", "μετακίν", "μετακιν"),
        ("security_audit", "disk_cleanup", "zip_manager", "image_tools", "calculator", "system_info",
         "plan_file_operations", "apply_file_operations", "plan_file_undo", "undo_file_operations"),
    ),
    (
        ("μάθε", "μαθε", "learn", "skill", "συνταγ", "syntag", "μνήμ", "μνημ", "mnim", "συνεδρ", "παλι", "pin"),
        ("list_memory", "propose_memory", "propose_skill", "patch_skill", "search_past_sessions", "pin_context_file"),
    ),
    (
        ("coordinator", "συντονισ", "παράλληλ", "παραλληλ", "parallil", "βοηθ", "boith", "subtask", "pipeline", "πολλαπλ"),
        ("coordinate_project", "run_subtasks", "run_subtask"),
    ),
    (
        ("web", "google", "internet", "ίντερνετ", "ιντερνετ", "site", "url", "http", "ψάξε στο", "ψαξε στο", "psakse sto",
         "τεκμηρίωσ", "τεκμηριωσ", "documentation", "docs"),
        ("web_search", "web_fetch"),
    ),
    (
        ("server", "localhost", "dev ", "background", "παρασκήν", "παρασκην", "paraskin", "watch", "npm start", "npm run"),
        ("start_background_process", "read_background_process", "stop_background_process"),
    ),
    (
        ("git", "diff", "αλλαγές μου", "αλλαγες μου", "allages mou"),
        ("git_status_diff",),
    ),
    (
        ("skill", "συνταγ", "syntag"),
        ("list_skills",),
    ),
)


def select_slim_tools(mode: str, task: str, allowed: set[str], sticky: set[str]) -> set[str]:
    """Return the slim advertised tool set for *mode* (Core + Topic-Unlocked + Sticky + MCP)."""
    if mode == "ask":
        from .modes import select_ask_tools

        return select_ask_tools(task, allowed, sticky)
    low = f" {str(task or '').casefold()} "
    for keywords, group in _DEFERRED_TOPIC_GROUPS:
        if any(k in low for k in keywords):
            sticky.update(t for t in group if t in allowed)
    mcp_tools = {t for t in allowed if t.startswith("mcp__")}
    return (allowed & CORE_CODE_TOOLS) | (allowed & sticky) | mcp_tools


def _all_catalog_specs() -> dict[str, dict[str, Any]]:
    from . import features, tools

    by_name: dict[str, dict[str, Any]] = {}
    for spec in tools.TOOL_SPECS + features.SPECS:
        fn = spec.get("function") or {}
        name = str(fn.get("name") or "")
        if name and name not in by_name:
            by_name[name] = spec
    return by_name


def deferred_names_summary(allowed: set[str], advertised: set[str]) -> str:
    """Compact listing of deferred tool names so the LLM knows what `tool_search` can unlock."""
    deferred = sorted(t for t in allowed if t not in advertised and t != "tool_search")
    if not deferred:
        return ""
    return ", ".join(deferred[:45]) + (f" (+{len(deferred) - 45} more)" if len(deferred) > 45 else "")


def build_tool_search_spec(allowed: set[str], advertised: set[str]) -> dict[str, Any]:
    """Return a dynamic `tool_search` schema embedding the compact deferred-tools catalog (MEU style)."""
    listing = deferred_names_summary(allowed, advertised)
    extra = (
        f" Deferred tools ready to unlock: {listing}."
        if listing
        else " All allowed tools are currently loaded."
    )
    return {
        "type": "function",
        "function": {
            "name": "tool_search",
            "description": (
                "Search and unlock ALL deferred tools needed for the project in ONE call using comma- or "
                "space-separated keywords/names (e.g. 'browser_fetch, build_web_apk, image_tools' instead of "
                "one tool at a time). Matched tools are unlocked immediately for the next step." + extra
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Comma/space-separated keywords or exact tool names to unlock together"},
                    "limit": {"type": "integer", "description": "Max tools to unlock in this batch (default 10, max 12)"},
                },
                "required": ["query"],
            },
        },
    }


def tool_search(ws, query: str = "", limit: int = 10) -> str:
    """Search allowed deferred tools by keyword/name and unlock matches into the active session."""
    raw = str(query or "").strip().casefold()
    if not raw:
        return "ΣΦΑΛΜΑ: δώσε λέξη-κλειδί ή όνομα εργαλείου (π.χ. 'apk', 'pdf', 'email', 'github')."
    tokens = [tok for tok in re.split(r"[\s,;]+", raw) if tok]
    cap = max(1, min(12, int(limit or 10)))
    allowed = set(getattr(ws, "turn_allowed_tools", None) or ())
    unlocked = getattr(ws, "_unlocked_tools", None)
    if unlocked is None:
        unlocked = set()
        ws._unlocked_tools = unlocked

    catalog = _all_catalog_specs()
    scored: list[tuple[int, str, str]] = []
    for name, spec in catalog.items():
        if allowed and name not in allowed:
            continue
        if name == "tool_search":
            continue
        desc = str((spec.get("function") or {}).get("description") or "")
        hay = f"{name} {desc}".casefold()
        score = sum(3 if tok in name.casefold() else (1 if tok in hay else 0) for tok in tokens)
        if score > 0:
            scored.append((score, name, desc[:180]))
    scored.sort(key=lambda item: (-item[0], item[1]))
    hits = scored[:cap]
    if not hits:
        return f"Δεν βρέθηκαν εργαλεία για «{query}»."
    lines = [f"Ξεκλειδώθηκαν {len(hits)} εργαλεία (διαθέσιμα από το επόμενο βήμα):"]
    for _, name, desc in hits:
        unlocked.add(name)
        lines.append(f"- `{name}`: {desc}")
    return "\n".join(lines)


TOOL_SEARCH_SPECS: list[dict[str, Any]] = [build_tool_search_spec(set(), set())]
TOOL_SEARCH_HANDLERS = {"tool_search": tool_search}
