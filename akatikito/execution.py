"""Read-only tool scheduling. All policy and bookkeeping stay on the caller thread."""
from __future__ import annotations
import json
from .tool_meta import PARALLEL_READ_TOOLS

# Μία δήλωση στο `tool_meta.PARALLEL_READ_TOOLS`· εδώ κρατάμε το παλιό όνομα για τους καλούντες.
PARALLEL_READS = PARALLEL_READ_TOOLS


def mutation_paths(name, args, result):
    """One mutation protocol for tools, repair, task state, UI and context."""
    if name not in ('edit_file','replace_symbol','write_file','execute_code','preview_page','generate_image','skills_hub','create_word_document','create_excel_sheet','create_pdf_document','convert_data_file','pdf_toolkit','image_tools','zip_manager','apply_file_operations','undo_file_operations'):
        return ()
    reported=getattr(result,'changed_paths',None)
    if reported is not None:
        return tuple(dict.fromkeys(p for p in reported if isinstance(p,str) and p))
    if not str(result).startswith('ΕΓΙΝΕ'):
        return ()
    if name in ('convert_data_file', 'pdf_toolkit', 'image_tools'):
        paths=[args.get('output_path') or args.get('source_path')]
    elif name == 'zip_manager':
        act = str(args.get('action') or '').strip().lower()
        paths=[args.get('archive_path') if act == 'create' else args.get('destination')]
    elif isinstance(args.get('files'),list):
        paths=[item.get('path') for item in args['files'] if isinstance(item,dict)]
    else:
        paths=[args.get('path')]
    return tuple(dict.fromkeys(p for p in paths if isinstance(p,str) and p))


def arguments(call):
    raw = call.get('arguments')
    args = json.loads(raw or '{}') if isinstance(raw, str) else raw or {}
    if not isinstance(args, dict):
        raise ValueError('Τα ορίσματα εργαλείου πρέπει να είναι JSON object.')
    return args


def _peel_call(call) -> tuple[str, dict]:
    from .tool_search import resolve_tool_alias

    name = str(call.get('name') or '')
    args = arguments(call)
    if name == 'tool_search' and str(args.get('call') or '').strip():
        inner = args.get('arguments')
        inner_args = json.loads(inner) if isinstance(inner, str) else dict(inner or {})
        return resolve_tool_alias(str(args['call']).strip(), inner_args)
    return resolve_tool_alias(name, args)


def read_resource(ws, call):
    try:
        name, args = _peel_call(call)
        if name not in PARALLEL_READS:
            return None
        if name in ('list_files', 'read_file', 'read_symbol', 'search_in_file'):
            # Aliases and overlapping reads of the same file stay sequential.
            return ('local', str(ws.resolve(args.get('path') or '.')).casefold())
        if name == 'github_read':
            return json.dumps((name, args.get('owner'), args.get('repo'), args.get('path', ''), args.get('ref', '')), sort_keys=True)
        if name == 'web_fetch':
            return json.dumps((name, args.get('url')))
        return (name, json.dumps(args, ensure_ascii=False, sort_keys=True))
    except (ValueError, TypeError, PermissionError):
        return None


def write_resources(ws, call) -> tuple[str, ...] | None:
    """Return canonical file key for single-file non-overlapping parallel writes/edits, or None if barrier."""
    wg = getattr(ws, 'write_guard', None)
    is_ui_guard = wg is not None and getattr(getattr(wg, '__self__', None), '__class__', None).__name__ != 'RepairState'
    if is_ui_guard or getattr(ws, 'review_write', None) is not None or getattr(ws, 'edit_reviewer', None) is not None:
        return None
    try:
        from .v4a_patch import is_v4a_patch

        name, args = _peel_call(call)
        if name not in ('write_file', 'edit_file', 'replace_symbol'):
            return None
        if isinstance(args.get('files'), list) or is_v4a_patch(args.get('diff_text')):
            return None
        raw_path = str(args.get('path') or '').strip()
        return (str(ws.resolve(raw_path)).casefold(),) if raw_path else None
    except (ValueError, TypeError, PermissionError, OSError):
        return None
