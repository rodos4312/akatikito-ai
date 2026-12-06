"""MEU-grade Mixed Parallel Segment Planner, Bridge Batch Expander & PTC Step Refund.

Enables Akatikito to execute mixed read + search + write + multi-file V4A patch + asset
calls concurrently in a single LLM round whenever their canonical workspace paths do not
conflict (reader-reader overlap allowed; writer conflicts with any overlapping reader or
writer), while preserving exact call/result ordering and main-thread policy/audit safety.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
from typing import Any

from .execution import PARALLEL_READS, _peel_call
from .v4a_patch import extract_v4a_paths, is_v4a_patch

MAX_BRIDGE_BATCH = 10

_UNSCOPED_PARALLEL_SAFE = frozenset({
    "web_search", "web_fetch", "web_news", "youtube_transcript",
    "github_search", "github_read", "list_skills", "use_skill",
    "list_memory", "search_past_sessions", "system_info", "calculator",
    "vision_analyze",
})
_PATH_READERS = frozenset({
    "read_file", "list_files", "search_project", "search_in_file",
    "read_symbol", "find_references", "find_relevant_files",
    "read_document", "search_documents",
})
_PATH_WRITERS = frozenset({
    "write_file", "edit_file", "replace_symbol", "generate_image",
})


def _parse_bridge_batch(call: dict) -> list[tuple[str, dict[str, Any]]] | None:
    if str(call.get("name") or "") != "tool_search":
        return None
    raw_args = call.get("arguments")
    try:
        parsed = json.loads(raw_args or "{}") if isinstance(raw_args, str) else dict(raw_args or {})
    except (ValueError, TypeError):
        return None
    batch = parsed.get("calls") if isinstance(parsed, dict) else None
    if not isinstance(batch, list) or not (1 <= len(batch) <= MAX_BRIDGE_BATCH):
        return None
    out: list[tuple[str, dict[str, Any]]] = []
    for item in batch:
        if not isinstance(item, dict):
            return None
        target = str(item.get("call") or item.get("name") or "").strip()
        if not target:
            return None
        args_obj = item.get("arguments")
        out.append((target, args_obj if isinstance(args_obj, dict) else {}))
    return out


def expand_tool_search_batches(calls: list[dict]) -> list[dict]:
    """Expand `tool_search(calls=[{call, arguments}, ...])` (1..10 items) before persistence."""
    if not calls:
        return calls
    expanded: list[dict] = []
    for call in calls:
        items = _parse_bridge_batch(call)
        if items is None:
            expanded.append(call)
            continue
        base_id = str(call.get("id") or "call_ts")
        for idx, (target_name, target_args) in enumerate(items):
            single_payload = json.dumps({"call": target_name, "arguments": target_args}, ensure_ascii=False)
            cid = base_id if idx == 0 else f"{base_id}__b{idx}_{hashlib.sha1(single_payload.encode('utf-8')).hexdigest()[:6]}"
            expanded.append({"id": cid, "name": "tool_search", "arguments": single_payload})
    return expanded


def apply_ptc_step_refund(agent, calls: list[dict], effective_limit: int) -> int:
    """Refund 1 step budget when a round ran only `execute_code` cleanly (capped at +25)."""
    if not calls or getattr(agent, "_batch_failed", False):
        return effective_limit
    if not all(str(c.get("name") or "") == "execute_code" for c in calls):
        return effective_limit
    used = int(getattr(agent, "_ptc_refunds", 0) or 0)
    if used >= 25:
        return effective_limit
    agent._ptc_refunds = used + 1
    return effective_limit + 1


def _norm_parts(path: Path) -> tuple[str, ...]:
    normed = os.path.normcase(os.path.abspath(str(path)))
    return Path(normed).parts


def paths_overlap(left: Path, right: Path) -> bool:
    """Return True if *left* and *right* refer to the same file or an ancestor/descendant directory."""
    lp, rp = _norm_parts(left), _norm_parts(right)
    if not lp or not rp:
        return False
    n = min(len(lp), len(rp))
    return lp[:n] == rp[:n]


def _has_interactive_write_guard(ws) -> bool:
    wg = getattr(ws, "write_guard", None)
    is_ui_guard = wg is not None and getattr(getattr(wg, "__self__", None), "__class__", None).__name__ != "RepairState"
    return bool(is_ui_guard or getattr(ws, "review_write", None) is not None or getattr(ws, "edit_reviewer", None) is not None)


def _extract_writer_paths(ws, name: str, args: dict[str, Any]) -> list[Path] | None:
    if _has_interactive_write_guard(ws):
        return None
    raw_list: list[str] = []
    if isinstance(args.get("files"), list):
        return None
    if name == "generate_image":
        out = str(args.get("output_path") or "").strip()
        raw_list.append(out or "assets")
    elif is_v4a_patch(args.get("diff_text")):
        raw_list.extend(extract_v4a_paths(str(args.get("diff_text") or "")))
    elif str(args.get("path") or "").strip():
        raw_list.append(str(args["path"]).strip())
    if not raw_list:
        return None
    return [ws.resolve(p) for p in dict.fromkeys(raw_list)]


def _extract_reader_paths(ws, name: str, args: dict[str, Any]) -> list[Path]:
    raw = str(args.get("path") or "").strip()
    if not raw:
        return [ws.root.resolve()]
    return [ws.resolve(raw)]


def classify_call_for_wave(ws, call: dict) -> tuple[str, list[Path], bool] | None:
    """Return `(effective_name, reserved_paths, is_writer)` if parallelizable, else `None` (barrier)."""
    try:
        raw_name = str(call.get("name") or "")
        raw_args_obj = call.get("arguments")
        top_args = json.loads(raw_args_obj or "{}") if isinstance(raw_args_obj, str) else dict(raw_args_obj or {})
        if not isinstance(top_args, dict):
            return None
        if raw_name == "tool_search" and not str(top_args.get("call") or "").strip() and not top_args.get("calls"):
            # Pure catalog query/describe: fast, read-only, unscoped
            return ("tool_search", [], False) if not str(top_args.get("query") or "").strip() else None
        name, args = _peel_call(call)
        if name in _PATH_WRITERS:
            scoped = _extract_writer_paths(ws, name, args)
            return (name, scoped, True) if scoped else None
        if name in _PATH_READERS:
            return (name, _extract_reader_paths(ws, name, args), False)
        if name in _UNSCOPED_PARALLEL_SAFE or name in PARALLEL_READS:
            return (name, [], False)
    except (ValueError, TypeError, PermissionError, OSError):
        return None
    return None


def plan_mixed_segments(ws, calls: list[dict], max_workers: int) -> list[tuple[str, list[dict]]]:
    """Partition *calls* into ordered `('parallel' | 'sequential', group)` segments (MEU style)."""
    if max_workers <= 1 or len(calls) <= 1:
        return [("sequential", list(calls))] if calls else []
    segments: list[tuple[str, list[dict]]] = []
    current: list[dict] = []
    reserved: list[tuple[Path, bool]] = []
    reserved_kind: bool | None = None
    seen_unscoped: set[str] = set()

    def _flush_seq(items: list[dict]) -> None:
        if segments and segments[-1][0] == "sequential":
            segments[-1][1].extend(items)
        else:
            segments.append(("sequential", list(items)))

    def _close_par() -> None:
        nonlocal current, reserved, reserved_kind, seen_unscoped
        if len(current) >= 2:
            segments.append(("parallel", current))
        elif current:
            _flush_seq(current)
        current, reserved, reserved_kind, seen_unscoped = [], [], None, set()

    for call in calls:
        adm = classify_call_for_wave(ws, call)
        if adm is None:
            _close_par()
            _flush_seq([call])
            continue
        eff_name, paths, is_writer = adm
        if len(current) >= max_workers:
            _close_par()
        # Switch between reader wave and writer wave closes the current wave so
        # earlier reads finish before mutations (and stop() on read cancels later writes).
        kind_switch = bool(reserved_kind is not None and reserved_kind != is_writer)
        conflict = any(paths_overlap(p, prev_p) for p in paths for prev_p, _ in reserved)
        unscoped_sig = "" if paths else f"{eff_name}:{call.get('arguments')}"
        if kind_switch or conflict or (unscoped_sig and unscoped_sig in seen_unscoped):
            _close_par()
        reserved_kind = is_writer
        reserved.extend((p, is_writer) for p in paths)
        if unscoped_sig:
            seen_unscoped.add(unscoped_sig)
        current.append(call)

    _close_par()
    return segments


def _prepare_parallel_job(agent, call: dict, turn_tools: set[str], step: int, dispatch_fn):
    from . import agent_dispatch as _dispatch
    from .tools import validate_arguments

    agent.events.emit("tool_call", name=call["name"], arguments=call["arguments"], step=step)
    eff_name, eff_args, is_write = call["name"], {}, False
    try:
        adm = classify_call_for_wave(agent.ws, call)
        is_write = bool(adm and adm[2])
        eff_name, eff_args = _peel_call(call)
        if eff_name == "read_file" and not any(k in eff_args for k in ("start", "end", "anchor_line", "outline", "full")):
            eff_args["full"] = True
        error = agent._tool_guard_error(eff_name, turn_tools) or ""
        if not error and agent._stop:
            error = "ΑΠΟΡΡΙΨΗ: ο χρήστης σταμάτησε την εκτέλεση."
        if not error and is_write:
            error = _dispatch._check_mode_write_policy(agent, eff_name, eff_args) or ""
            if not error:
                inv = validate_arguments(eff_name, eff_args)
                if inv:
                    error = f"ΣΦΑΛΜΑ: {inv}"
        if not error:
            error = agent.activity.before(eff_name, eff_args) or ""
        if not error and is_write:
            _dispatch._maybe_checkpoint_outside(agent, eff_name, eff_args)
    except Exception as exc:  # quality: allow BLE001 — tool argument/guard failures return structured ΣΦΑΛΜΑ string
        error = f"ΣΦΑΛΜΑ: {type(exc).__name__}: {exc}"
    return eff_name, eff_args, is_write, error


def execute_mixed_parallel_wave(agent, group: list[dict], turn_tools: set[str], step: int, workers: int, dispatch_fn):
    """Execute a parallel wave (reads or non-overlapping writes/V4A patches) preserving call order."""
    from . import agent_dispatch as _dispatch

    with ThreadPoolExecutor(max_workers=min(workers, len(group)), thread_name_prefix="akatikito-wave") as pool:
        jobs = []
        for call in group:
            eff_name, eff_args, is_write, error = _prepare_parallel_job(agent, call, turn_tools, step, dispatch_fn)

            def _worker(name=eff_name, params=eff_args):
                if agent._stop:
                    return "ΑΠΟΡΡΙΨΗ: ο χρήστης σταμάτησε την εκτέλεση."
                return dispatch_fn(agent.ws, name, params)

            jobs.append((call, eff_name, eff_args, is_write, None if error else pool.submit(_worker), error))

        for call, eff_name, eff_args, is_write, future, error in jobs:
            try:
                raw_res = error or future.result()
            except Exception as exc:  # quality: allow BLE001 — worker failure converts to tool error string
                raw_res = f"ΣΦΑΛΜΑ: {type(exc).__name__}: {exc}"
            if is_write:
                final_res, _ = _dispatch._record_call_effects(agent, eff_name, eff_args, raw_res, False, "", None)
            else:
                if eff_name == "read_file" and not eff_args.get("outline") and not str(raw_res).startswith(("ΣΦΑΛΜΑ", "ΑΠΟΡΡΙΨΗ", "ΑΠΟΤΡΟΠΗ")):
                    agent.repair.note_read(eff_args["path"])
                final_res = raw_res
            yield call, final_res, False
