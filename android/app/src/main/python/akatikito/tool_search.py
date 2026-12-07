"""MEU-style Slim Core Tool Selection & On-Demand `tool_search` for Akatikito.

Reduces per-request tool schema overhead in code/debug/architect/assistant modes from
~74 tools (~11-15k tokens) down to ~24 core tools (~4k tokens) while preserving 100%
reachability via:
  1. Automatic topic-group unlock from the user's message (0 extra round-trips), AND
  2. Explicit `tool_search(query)` which lists, searches, and unlocks deferred tools
     for the rest of the session (cache-sticky).
"""
from __future__ import annotations

import json
import re
from typing import Any

# Always-loaded core tools in coding modes (clarify_user kept ambient per MEU A/B!).
# Benchmark 2026-12-01: οι περιγραφές εργαλείων ήταν ~18.5k χαρακτήρες σε ΚΑΘΕ κλήση. Όσα δεν χρησιμοποιήθηκαν
# ποτέ (ή σχεδόν) σε δουλειά κώδικα πήγαν στα «κατά ζήτηση» παρακάτω: ξεκλειδώνουν από το θέμα του μηνύματος
# ή με tool_search, και η εκτέλεσή τους μένει επιτρεπτή.
CORE_CODE_TOOLS: frozenset[str] = frozenset({
    "list_files", "read_file", "search_in_file", "search_project",
    "edit_file", "write_file", "read_symbol", "replace_symbol", "execute_code", "run_command",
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
         "browser", "chromium", "screenshot", "σελίδ", "σελιδ", "selid", "login", "vault", "φόρμ", "φορμ"),
        ("github_search", "github_read", "github_issues", "github_clone", "web_news", "youtube_transcript", "browser_fetch", "browser_session", "browser_vault"),
    ),
    (
        ("tts", "speech", "audio", "φωνή", "φωνη", "foni", "ομιλ", "εκφών", "ηχητ"),
        ("text_to_speech",),
    ),
    (
        ("preview", "προεπισκ", "index.html", "canvas", "sprite", "icon", "logo", "banner", "asset", "ζωγράφ", "φτιάξε εικόνα", "skills hub", "skills_hub"),
        ("preview_page", "generate_image", "skills_hub"),
    ),
    (
        ("commit", "pr ", "pull request", "git", "ιστορικ"),
        ("git_prepare_commit", "git_commit", "prepare_draft_pr", "file_operation_history"),
    ),
    (
        ("ασφάλει", "ασφαλει", "asfalei", "security", "audit", "cve", "πόρτ", "πορτ", "δίσκ", "δισκ", "disk", "clean", "zip",
         "εικόν", "εικον", "eikon", "image", "screenshot", "vision", "όρασ", "ορασ", "υπολογ", "calc", "οργάνωσ", "οργανωσ", "ταξινόμ", "ταξινομ", "μετακίν", "μετακιν"),
        ("security_audit", "disk_cleanup", "zip_manager", "image_tools", "vision_analyze", "calculator", "system_info",
         "plan_file_operations", "apply_file_operations", "plan_file_undo", "undo_file_operations"),
    ),
    (
        ("μάθε", "μαθε", "learn", "skill", "συνταγ", "syntag", "μνήμ", "μνημ", "mnim", "συνεδρ", "παλι", "pin"),
        ("list_memory", "propose_memory", "propose_skill", "patch_skill", "search_past_sessions", "pin_context_file"),
    ),
    (
        ("coordinator", "συντονισ", "παράλληλ", "παραλληλ", "parallil", "βοηθ", "boith", "subtask", "pipeline", "πολλαπλ",
         "refactor", "αναδόμησ", "αναδομησ", "worktree", "coding_task"),
        ("coordinate_project", "coding_task", "run_subtasks", "run_subtask"),
    ),
    (
        ("web", "google", "internet", "ίντερνετ", "ιντερνετ", "site", "url", "http", "ψάξε στο", "ψαξε στο", "psakse sto",
         "τεκμηρίωσ", "τεκμηριωσ", "documentation", "docs"),
        ("web_search", "web_fetch"),
    ),
    (
        ("server", "localhost", "dev ", "background", "παρασκήν", "παρασκην", "paraskin", "watch", "npm start", "npm run", "stdin", "interactive"),
        ("start_background_process", "read_background_process", "stop_background_process", "send_background_input"),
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
                "3-in-1 deferred tool bridge: (1) query='kw1, kw2' searches & unlocks tools; "
                "(2) describe='tool_name' inspects full JSON schema without changing tools[]; "
                "(3) call='tool_name', arguments={...} (or calls=[{call, arguments}, ...] up to 10 in parallel) "
                "runs allowed deferred tools directly without mutating tools[] (keeps prompt cache warm)." + extra
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Comma/space-separated keywords or exact tool names to search/unlock"},
                    "limit": {"type": "integer", "description": "Max tools to unlock in this batch (default 10, max 12)"},
                    "describe": {"type": "string", "description": "Exact tool name to inspect parameters & description"},
                    "call": {"type": "string", "description": "Exact allowed deferred tool name to execute via the bridge"},
                    "arguments": {"type": "object", "description": "JSON arguments object passed to `call`"},
                    "calls": {
                        "type": "array",
                        "description": "Batch up to 10 deferred calls [{call: 'name', arguments: {...}}] in one round",
                        "items": {"type": "object"},
                    },
                },
                "required": [],
            },
        },
    }


_UNIFIED_ALIAS_DOCS: dict[str, tuple[str, dict[str, Any]]] = {
    "search_files": (
        "Ενοποιημένη αναζήτηση (mode='auto'|'files'|'glob'|'references'|'symbols', query, path).",
        {"type": "object", "properties": {"query": {"type": "string"}, "mode": {"type": "string"}, "path": {"type": "string"}}},
    ),
    "process_manage": (
        "Διαχείριση διεργασιών παρασκηνίου (action='start'|'read'|'log'|'list'|'stop'|'kill').",
        {"type": "object", "properties": {"action": {"type": "string"}, "command": {"type": "string"}, "process_id": {"type": "string"}}},
    ),
    "reminders": (
        "Διαχείριση υπενθυμίσεων (action='list'|'add'|'done').",
        {"type": "object", "properties": {"action": {"type": "string"}, "title": {"type": "string"}, "reminder_id": {"type": "string"}}},
    ),
    "memory": (
        "Διαχείριση μνήμης (target='project'|'memory'|'user', operations=[{action:'add'|'patch'|'remove', content?, old_text?}], ή action='list'|'add'|'propose').",
        {
            "type": "object",
            "properties": {
                "target": {"type": "string", "enum": ["project", "memory", "user"]},
                "operations": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "action": {"type": "string", "enum": ["add", "patch", "remove"]},
                            "content": {"type": "string"},
                            "old_text": {"type": "string"},
                            "topic": {"type": "string"},
                        },
                        "required": ["action"],
                    },
                },
                "action": {"type": "string"},
                "note": {"type": "string"},
                "query": {"type": "string"},
            },
        },
    ),
    "skills_list": ("Λίστα διαθέσιμων skills.", {"type": "object", "properties": {"query": {"type": "string"}}}),
    "skill_view": ("Ανάγνωση πλήρους περιεχομένου skill.", {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}),
    "skill_manage": (
        "Δημιουργία ή επιδιόρθωση skill (action='propose'|'patch').",
        {"type": "object", "properties": {"action": {"type": "string"}, "name": {"type": "string"}}},
    ),
    "patch": (
        "MEU find-and-replace ή multi-file V4A patch (mode='replace'|'patch').",
        {
            "type": "object",
            "properties": {
                "mode": {"type": "string", "enum": ["replace", "patch"]},
                "path": {"type": "string"},
                "old_string": {"type": "string"},
                "new_string": {"type": "string"},
                "replace_all": {"type": "boolean"},
                "patch": {"type": "string"},
            },
        },
    ),
    "delegate_task": (
        "Ενοποιημένη ανάθεση Meu (single goal/workload/write_paths, tasks=[...], ή project_id/action για coordinate_project).",
        {
            "type": "object",
            "properties": {
                "goal": {"type": "string"},
                "task": {"type": "string"},
                "tasks": {"type": "array"},
                "workload": {"type": "string", "enum": ["routine", "web", "standard", "complex", "vision"]},
                "write_paths": {"type": "array", "items": {"type": "string"}},
                "acceptance": {"type": "string"},
                "tool_access": {"type": "string", "enum": ["inherit", "files_only", "full", "readonly"]},
                "action": {"type": "string"},
                "project_id": {"type": "string"},
            },
        },
    ),
}


def tool_describe(ws, name: str = "") -> str:
    """Return description and JSON parameter schema for an allowed deferred/catalog tool."""
    target = str(name or "").strip()
    if not target:
        return "ΣΦΑΛΜΑ: δώσε όνομα εργαλείου (π.χ. 'create_pdf_document')."
    if target in _UNIFIED_ALIAS_DOCS:
        desc, params = _UNIFIED_ALIAS_DOCS[target]
        return (
            f"Ενοποιημένο εργαλείο `{target}` (καλείται με `tool_search(call='{target}', arguments=...)`):\n"
            f"Περιγραφή: {desc}\n"
            f"Παράμετροι (JSON schema): {json.dumps(params, ensure_ascii=False)}"
        )
    spec = _all_catalog_specs().get(target)
    if spec is None:
        return f"ΣΦΑΛΜΑ: άγνωστο εργαλείο «{target}»."
    allowed = set(getattr(ws, "turn_allowed_tools", None) or ())
    if allowed and target not in allowed:
        return f"ΑΠΟΡΡΙΨΗ: το εργαλείο «{target}» δεν επιτρέπεται σε αυτή τη λειτουργία/εργασία."
    fn = spec.get("function") or {}
    desc = str(fn.get("description") or "").strip()
    params = fn.get("parameters") or {"type": "object", "properties": {}}
    return (
        f"Εργαλείο `{target}`:\n"
        f"Περιγραφή: {desc}\n"
        f"Παράμετροι (JSON schema): {json.dumps(params, ensure_ascii=False)}"
    )


def _score_catalog_matches(
    tokens: list[str],
    allowed: set[str],
    cap: int,
) -> list[tuple[int, str, str]]:
    catalog = _all_catalog_specs()
    scored: list[tuple[int, str, str]] = []
    for name, spec in catalog.items():
        if (allowed and name not in allowed) or name == "tool_search":
            continue
        desc = str((spec.get("function") or {}).get("description") or "")
        hay = f"{name} {desc}".casefold()
        score = sum(3 if tok in name.casefold() else (1 if tok in hay else 0) for tok in tokens)
        if score > 0:
            scored.append((score, name, desc[:180]))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return scored[:cap]


def _ensure_unlocked_set(ws) -> set[str]:
    unlocked = getattr(ws, "_unlocked_tools", None)
    if unlocked is None:
        unlocked = set()
        ws._unlocked_tools = unlocked
    return unlocked


def _format_tool_search_hits(query: str, hits: list[tuple[int, str, str]], alias_hits: list[tuple[str, str]], unlocked: set[str]) -> str:
    if not hits and not alias_hits:
        return f"Δεν βρέθηκαν εργαλεία για «{query}»."
    lines: list[str] = []
    if hits:
        lines.append(f"Ξεκλειδώθηκαν {len(hits)} εργαλεία (διαθέσιμα από το επόμενο βήμα):")
        for _, name, desc in hits:
            unlocked.add(name)
            lines.append(f"- `{name}`: {desc}")
    if alias_hits:
        lines.append("Ενοποιημένα MEU εργαλεία (κλήση με `tool_search(call=..., arguments=...)`):")
        for name, desc in alias_hits[:5]:
            lines.append(f"- `{name}`: {desc}")
    return "\n".join(lines)


def tool_search(
    ws,
    query: str = "",
    limit: int = 10,
    describe: str = "",
    call: str = "",
    arguments: dict[str, Any] | None = None,
    calls: list[dict[str, Any]] | None = None,
) -> str:
    """3-in-1 bridge: search/unlock deferred tools, describe schema, or execute via execute_call."""
    if str(describe or "").strip():
        return tool_describe(ws, describe)
    if str(call or "").strip() or calls:
        return "ΣΦΑΛΜΑ: η κλήση tool_search(call=...) εκτελείται μέσω του κεντρικού dispatcher."
    raw = str(query or "").strip().casefold()
    if not raw:
        return "ΣΦΑΛΜΑ: δώσε λέξη-κλειδί ή όνομα εργαλείου (π.χ. 'apk', 'pdf', 'email', 'github')."
    tokens = [tok for tok in re.split(r"[\s,;]+", raw) if tok]
    cap = max(1, min(12, int(limit or 10)))
    allowed = set(getattr(ws, "turn_allowed_tools", None) or ())
    hits = _score_catalog_matches(tokens, allowed, cap)
    alias_hits = [
        (name, desc)
        for name, (desc, _) in sorted(_UNIFIED_ALIAS_DOCS.items())
        if any(tok in name.casefold() or tok in desc.casefold() for tok in tokens)
    ]
    return _format_tool_search_hits(query, hits, alias_hits, _ensure_unlocked_set(ws))


_ACTION_ALIAS_TABLE: dict[str, tuple[str, dict[str, str]]] = {
    "process_manage": (
        "read_background_process",
        {
            "start": "start_background_process",
            "read": "read_background_process",
            "log": "read_background_process",
            "poll": "read_background_process",
            "list": "read_background_process",
            "stop": "stop_background_process",
            "kill": "stop_background_process",
        },
    ),
    "reminders": (
        "list_reminders",
        {
            "list": "list_reminders",
            "add": "add_reminder",
            "create": "add_reminder",
            "done": "done_reminder",
            "complete": "done_reminder",
        },
    ),
    "memory": (
        "list_memory",
        {
            "list": "list_memory",
            "search": "list_memory",
            "add": "remember",
            "remember": "remember",
            "save": "remember",
            "propose": "propose_memory",
        },
    ),
    "skill_manage": (
        "propose_skill",
        {
            "patch": "patch_skill",
            "edit": "patch_skill",
            "propose": "propose_skill",
            "create": "propose_skill",
        },
    ),
}
_DIRECT_ALIAS_TABLE: dict[str, str] = {
    "skills_list": "list_skills",
    "skill_view": "use_skill",
}


def _first_str(data: dict[str, Any], *keys: str) -> str:
    for key in keys:
        val = data.get(key)
        if val is not None and str(val).strip():
            return str(val).strip()
    return ""


def _resolve_search_files_alias(forwarded: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    mode = _first_str(forwarded, "mode").casefold() or "auto"
    query = _first_str(forwarded, "query", "pattern", "keyword")
    path = _first_str(forwarded, "path")
    symbol = _first_str(forwarded, "symbol") or query
    limit = forwarded.get("max_results") or forwarded.get("max_files") or 12
    if mode in ("files", "glob"):
        return "find_relevant_files", {"query": query or path, "max_results": limit}
    if mode in ("references", "refs"):
        out: dict[str, Any] = {"symbol": symbol, "max_results": limit}
        return "find_references", ({**out, "path": path} if path else out)
    if mode in ("symbols", "outline") and path:
        return "read_symbol", {"path": path, "symbol": symbol}
    if path and path != "." and mode in ("file", "in_file") and not forwarded.get("regex"):
        return "search_in_file", {"path": path, "keyword": query}
    out = {"keyword": query or symbol, "max_files": limit}
    if "regex" in forwarded:
        out["regex"] = bool(forwarded["regex"])
    return "search_project", ({**out, "path": path} if path else out)


def _resolve_memory_alias(forwarded: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    action = str(forwarded.get("action") or "").strip().casefold()
    if "operations" in forwarded or action in ("patch", "remove"):
        target = _first_str(forwarded, "target", "scope") or "project"
        if "operations" in forwarded:
            ops = forwarded.get("operations")
        else:
            ops = [{
                "action": action,
                "old_text": _first_str(forwarded, "old_text", "old"),
                "content": _first_str(forwarded, "content", "note", "text"),
            }]
        return "remember", {"note": "__memory_batch__", "_memory_batch": {"target": target, "operations": ops}}
    _, actions = _ACTION_ALIAS_TABLE["memory"]
    forwarded.pop("action", None)
    return actions.get(action, "list_memory"), forwarded


def _resolve_delegate_alias(forwarded: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    if "action" in forwarded or "project_id" in forwarded:
        return "coordinate_project", forwarded
    if isinstance(forwarded.get("tasks"), list):
        norm_tasks = []
        for item in forwarded["tasks"]:
            if not isinstance(item, dict):
                norm_tasks.append(item)
                continue
            row = dict(item)
            if "goal" in row and "task" not in row:
                row["task"] = row.pop("goal")
            if "write_paths" in row and "files" not in row:
                row["files"] = row.pop("write_paths")
            norm_tasks.append(row)
        return "run_subtasks", {"tasks": norm_tasks}
    task = _first_str(forwarded, "task", "goal")
    files = forwarded.get("files") if "files" in forwarded else forwarded.get("write_paths")
    mode = _first_str(forwarded, "mode") or ("code" if files else "ask")
    out: dict[str, Any] = {"task": task, "mode": mode}
    if files is not None:
        out["declared_files"] = files
    for opt in ("workload", "tool_access", "acceptance", "context", "max_steps"):
        if opt in forwarded and forwarded[opt] is not None:
            out[opt] = forwarded[opt]
    return "run_subtask", out


def _resolve_patch_alias(forwarded: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    mode = _first_str(forwarded, "mode").casefold()
    raw_patch = str(forwarded.get("patch") or "")
    if mode == "patch" or ("***" in raw_patch):
        return "edit_file", {"diff_text": raw_patch}
    out: dict[str, Any] = {
        "path": _first_str(forwarded, "path"),
        "edits": [{"search": str(forwarded.get("old_string") or ""), "replace": str(forwarded.get("new_string") or "")}],
    }
    if forwarded.get("replace_all"):
        out["replace_all"] = True
    return "edit_file", out


def resolve_tool_alias(name: str, args: dict[str, Any] | None = None) -> tuple[str, dict[str, Any]]:
    """Map unified MEU-style tool aliases (+ action) to canonical registered tool names."""
    clean_name = str(name or "").strip()
    forwarded = dict(args or {})
    if clean_name == "patch":
        return _resolve_patch_alias(forwarded)
    if clean_name == "search_files":
        return _resolve_search_files_alias(forwarded)
    if clean_name == "memory":
        return _resolve_memory_alias(forwarded)
    if clean_name == "delegate_task":
        return _resolve_delegate_alias(forwarded)
    if clean_name in _DIRECT_ALIAS_TABLE:
        return _DIRECT_ALIAS_TABLE[clean_name], forwarded
    entry = _ACTION_ALIAS_TABLE.get(clean_name)
    if entry is None:
        return clean_name, forwarded
    default_target, actions = entry
    action = str(forwarded.pop("action", "") or "").strip().casefold()
    return actions.get(action, default_target), forwarded


TOOL_SEARCH_SPECS: list[dict[str, Any]] = [build_tool_search_spec(set(), set())]
TOOL_SEARCH_HANDLERS = {"tool_search": tool_search}
