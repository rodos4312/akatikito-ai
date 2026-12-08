"""Μηνύματα για αλλαγές αρχείων που δεν εφαρμόστηκαν & έλεγχος ορισμάτων JSON schema."""
from __future__ import annotations

import json
import math
import re


SAFER_ROUTE = (
    " Αντί για ξανά edit_file με search/replace: για αλλαγή μέσα σε συνάρτηση χρησιμοποίησε "
    "replace_symbol(path, symbol, new_code) με ολόκληρη τη ΝΕΑ συνάρτηση· αλλιώς edit_file με diff_text "
    "(<<<<<<< SEARCH, το παλιό, =======, το νέο, >>>>>>> REPLACE), ώστε να γράφεις πρώτα το παλιό και μετά το νέο."
)


def noop_hint(edits) -> str:
    """Στη δοκιμή 2026-12-01 το 54% των εγγραφών απέτυχε έτσι: το μοντέλο έγραφε το παλιό κείμενο και στα δύο πεδία."""
    same=[i for i,e in enumerate(edits or [],1) if isinstance(e,dict) and e.get("search") is not None and e.get("search")==e.get("replace")]
    if same and len(same)==len(edits or []):
        return " Όλα τα «replace» είναι αντίγραφα του «search»: έγραψες το παλιό κείμενο και στα δύο."+SAFER_ROUTE
    if same:return f" Στις αλλαγές {same} το «replace» είναι ίδιο με το «search»· γράψε στο «replace» το νέο κείμενο."
    return " Το αρχείο έχει ήδη αυτό το περιεχόμενο· μην το ξαναστείλεις, προχώρα στον έλεγχο."


def _noop_context_snippet(target, edits) -> str:
    """Όταν search == replace υπάρχει αυτούσιο στο αρχείο, δείξε 5 γραμμές γύρω από το σημείο."""
    needle = next(
        (str(e.get("search") or "") for e in (edits or []) if isinstance(e, dict) and e.get("search") and e.get("search") == e.get("replace")),
        "",
    )
    if not needle or not target or not hasattr(target, "read_text"):
        return ""
    try:
        text = target.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    pos = text.find(needle)
    if pos < 0:
        return ""
    lines = text.splitlines()
    hit_line = text[:pos].count("\n")
    lo = max(0, hit_line - 2)
    hi = min(len(lines), lo + 5)
    lo = max(0, hi - 5)
    body = "\n".join(f"  {i + 1}: {lines[i]}" for i in range(lo, hi))
    return f"\nΤρέχον περιβάλλον ({target.name}:{lo + 1}-{hi}):\n{body}"


def noop_message(ws, target, edits) -> str:
    """Η 2η συνεχόμενη αλλαγή χωρίς αποτέλεσμα στο ίδιο αρχείο γίνεται ΑΠΟΡΡΙΨΗ, ώστε να μετρά ως επανάληψη."""
    streak=ws.__dict__.setdefault("_noop_streak",{})
    streak[str(target)]=streak.get(str(target),0)+1
    ctx = _noop_context_snippet(target, edits)
    if streak[str(target)]>=2:
        return (f"ΑΠΟΡΡΙΨΗ [ΕΠΑΝΑΛΗΨΗ NO-OP ×{streak[str(target)]}]: καμία αλλαγή ξανά στο {target.name}. Μην ξαναστείλεις "
                "την ίδια αλλαγή με search/replace· προχώρα αν η αλλαγή υπάρχει ήδη."+SAFER_ROUTE+ctx)
    return "ΠΡΟΕΙΔΟΠΟΙΗΣΗ [NO-OP]: καμία αλλαγή (changed_lines=0) — το κείμενο ήταν ήδη ίδιο."+noop_hint(edits)+ctx


def bracket_hint(edits) -> str:
    """Δείχνει ποια αλλαγή χάλασε τις αγκύλες, το πιο συχνό αίτιο «Unexpected end of input»."""
    notes=[]
    for i,e in enumerate(edits or [],1):
        if not isinstance(e,dict) or not isinstance(e.get("search"),str) or not isinstance(e.get("replace"),str):continue
        for ch in "{}()[]":
            a,b=e["search"].count(ch),e["replace"].count(ch)
            if a!=b:notes.append(f"αλλαγή {i}: «{ch}» {a} στο search αλλά {b} στο replace")
    if not notes:return ""
    return " Πιθανή αιτία — "+"; ".join(notes[:4])+". Μάλλον έκοψες κλείσιμο όπως «});» από το replace."


def _drop_nones(args: dict, keys: tuple[str, ...]) -> None:
    for key in keys:
        if key in args and args[key] is None:
            args.pop(key, None)


def _is_blank_str(val) -> bool:
    return isinstance(val, str) and not val.strip()


def _drop_duplicate_outer_write(args: dict, files: list, path: str, content) -> None:
    if not all(isinstance(f, dict) for f in files):
        return
    same = [f for f in files if f.get("path") == path]
    if same and (content is None or content == "" or any(f.get("content") == content for f in same)):
        args.pop("path", None)
        args.pop("content", None)


def normalize_write_args(args: dict) -> None:
    """Clean unambiguous empty/duplicate LLM JSON placeholders on `write_file`."""
    if not isinstance(args, dict):
        return
    _drop_nones(args, ("path", "content", "files"))
    files, path, content = args.get("files"), args.get("path"), args.get("content")
    if files == []:
        if not _is_blank_str(path) and isinstance(path, str) and isinstance(content, str):
            args.pop("files", None)
        return
    if not isinstance(files, list) or not files:
        return
    if _is_blank_str(path):
        args.pop("path", None)
        path = None
    if path is None and content == "":
        args.pop("content", None)
        content = None
    if isinstance(path, str):
        _drop_duplicate_outer_write(args, files, path, content)


def _drop_single_edit_empties(args: dict) -> None:
    if args.get("edits") == [] and isinstance(args.get("diff_text"), str) and args["diff_text"].strip():
        args.pop("edits", None)
    if args.get("diff_text") == "" and isinstance(args.get("edits"), list) and args["edits"]:
        args.pop("diff_text", None)


def _clean_edit_placeholders(args: dict) -> bool:
    _drop_nones(args, ("path", "files", "edits", "diff_text"))
    _drop_single_edit_empties(args)
    files, path = args.get("files"), args.get("path")
    if files == []:
        if isinstance(path, str) and path.strip() and (args.get("edits") or args.get("diff_text")):
            args.pop("files", None)
        return False
    if not isinstance(files, list) or not files or not all(isinstance(f, dict) for f in files):
        return False
    if _is_blank_str(path):
        args.pop("path", None)
    for empty_key, empty_val in (("diff_text", ""), ("edits", [])):
        if args.get(empty_key) == empty_val:
            args.pop(empty_key, None)
    return True


def fold_top_level_edits(args) -> None:
    """edit_file με files ΚΑΙ edits/diff_text/path έξω από αυτά: διορθώνουμε ό,τι είναι μονοσήμαντο."""
    if not isinstance(args, dict) or not _clean_edit_placeholders(args):
        return
    files = args["files"]
    for key in ("edits", "diff_text"):
        if key not in args:
            continue
        outer = args[key]
        if any(f.get(key) == outer for f in files):
            args.pop(key)  # διπλότυπο αυτού που ήδη υπάρχει μέσα σε ένα αρχείο
            continue
        empty = [f for f in files if "edits" not in f and "diff_text" not in f]
        if len(empty) == 1:
            empty[0][key] = args.pop(key)  # το μοναδικό αρχείο χωρίς αλλαγές τις παίρνει
    if "path" in args and "edits" not in args and "diff_text" not in args:
        if any(f.get("path") == args["path"] for f in files):
            args.pop("path", None)


def _validate_object_val(value, schema: dict, path: str) -> str | None:
    if not isinstance(value, dict):
        return f"{path}: περίμενε object."
    props = schema.get("properties", {})
    for key in schema.get("required", []):
        if key not in value:
            return f"{path}: λείπει {key}."
    for key, item in value.items():
        if key not in props and schema.get("additionalProperties") is False:
            return f"{path}: άγνωστο όρισμα {key}."
        error = validate_schema_value(item, props.get(key, {}), f"{path}.{key}")
        if error:
            return error
    return None


def _validate_array_val(value, schema: dict, path: str) -> str | None:
    if not isinstance(value, list):
        return f"{path}: περίμενε array, πήρε {type(value).__name__}."
    if "minItems" in schema and len(value) < schema["minItems"]:
        return f"{path}: χρειάζονται τουλάχιστον {schema['minItems']} στοιχεία."
    if "maxItems" in schema and len(value) > schema["maxItems"]:
        return f"{path}: το πολύ {schema['maxItems']} στοιχεία."
    items = schema.get("items") or {}
    for idx, item in enumerate(value):
        err = validate_schema_value(item, items, f"{path}[{idx}]")
        if err:
            return err
    return None


def validate_schema_value(value, schema: dict, path: str) -> str | None:
    if "enum" in schema and value not in schema["enum"]:
        return f"{path}: μη έγκυρη τιμή «{value}». Επιτρεπτές: {', '.join(map(str, schema['enum']))}."
    t = schema.get("type")
    if t == "integer" and (isinstance(value, bool) or not isinstance(value, int)):
        return f"{path}: περίμενε ακέραιο, πήρε {type(value).__name__}."
    if t == "string" and not isinstance(value, str):
        return f"{path}: περίμενε string, πήρε {type(value).__name__}."
    if t == "boolean" and not isinstance(value, bool):
        return f"{path}: περίμενε boolean, πήρε {type(value).__name__}."
    if t == "object":
        return _validate_object_val(value, schema, path)
    if t == "array":
        return _validate_array_val(value, schema, path)
    return None


def coerce_json_strings(args: dict, props: dict) -> None:
    for key, prop in props.items():
        value = args.get(key)
        want = {"array": list, "object": dict}.get((prop or {}).get("type"))
        if want and isinstance(value, str) and value.lstrip().startswith(("[", "{")):
            try:
                parsed = json.loads(value)
            except ValueError:
                continue
            if isinstance(parsed, want):
                args[key] = parsed


def _coerce_scalar_str(raw: str, target_type: str):
    s = raw.strip()
    if target_type == "boolean":
        low = s.casefold()
        if low in ("true", "false"):
            return low == "true"
        return raw
    if target_type == "integer":
        if re.fullmatch(r"[+-]?\d+", s):
            return int(s)
        return raw
    if target_type == "number":
        try:
            num = float(s)
        except ValueError:
            return raw
        return num if math.isfinite(num) else raw
    return raw


def _normalize_enum_arg(key: str, prop: dict, args: dict, is_req: bool) -> bool:
    allowed = prop.get("enum")
    if not isinstance(allowed, list):
        return False
    val = args.get(key)
    if isinstance(val, str) and not val.strip() and val not in allowed and not is_req:
        args.pop(key, None)
        return True
    if isinstance(val, str) and val not in allowed:
        folded = val.strip().casefold()
        match = next((item for item in allowed if isinstance(item, str) and item.casefold() == folded), None)
        if match is not None:
            args[key] = match
    return False


def _normalize_one_prop(key: str, prop: dict, args: dict, is_req: bool) -> None:
    val = args.get(key)
    t = prop.get("type")
    if val is None or (isinstance(val, str) and val.strip().casefold() == "null" and t != "string"):
        if not is_req:
            args.pop(key, None)
        return
    if _normalize_enum_arg(key, prop, args, is_req):
        return
    val = args.get(key)
    if not isinstance(val, str):
        return
    if not val.strip() and not is_req and t in ("integer", "number", "boolean", "array", "object"):
        args.pop(key, None)
        return
    if t in ("integer", "number", "boolean"):
        args[key] = _coerce_scalar_str(val, t)
    elif t == "array":
        items_t = (prop.get("items") or {}).get("type") if isinstance(prop.get("items"), dict) else None
        if items_t == "string" and val.strip() and not val.lstrip().startswith("["):
            args[key] = [val]


def coerce_universal_tool_args(args: dict, props: dict, required: set[str]) -> None:
    """Clean-room schema-guided coercion for all 88 tools (optional nulls/empty enums, quoted scalars, 1-item string lists)."""
    for key in list(args.keys()):
        prop = props.get(key)
        if isinstance(prop, dict):
            _normalize_one_prop(key, prop, args, key in required)
        elif args.get(key) is None and key not in required:
            args.pop(key, None)


def validate_schema_arguments(name: str, args, spec_by_name: dict) -> str | None:
    from .v4a_patch import is_v4a_patch

    schema = spec_by_name.get(name or "")
    if schema is None:
        return None
    if not isinstance(args, dict):
        return "Τα ορίσματα εργαλείου πρέπει να είναι JSON object."
    props = schema.get("properties") or {}
    req_set = set(schema.get("required") or [])
    coerce_json_strings(args, props)
    if name == "write_file":
        normalize_write_args(args)
    if name == "edit_file":
        fold_top_level_edits(args)
        v4a_mode = is_v4a_patch(args.get("diff_text")) and "files" not in args
        if not v4a_mode and ("path" in args) == ("files" in args):
            return "Δώσε path ή files, αποκλειστικά ένα από τα δύο."
        if "files" in args and any(key in args for key in ("edits", "diff_text")):
            return "Τα edits/diff_text πρέπει να βρίσκονται μέσα σε κάθε στοιχείο files."
    coerce_universal_tool_args(args, props, req_set)
    for key in schema.get("required") or []:
        if key not in args:
            return f"Λείπει υποχρεωτικό όρισμα «{key}» για το {name}."
    for key, value in args.items():
        prop = props.get(key)
        if prop is not None:
            err = validate_schema_value(value, prop, key)
            if err:
                return err
    return None
