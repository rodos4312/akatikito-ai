"""Αναφορά benchmark ανά φάση για τις συνεδρίες που δουλεύουν στο bench-tenda.

Φάσεις ενός turn δουλειάς: ψάξιμο (πριν την πρώτη αλλαγή αρχείου) → δουλειά (ως το τελευταίο πράσινο test) →
μετά τα tests. Το /review τρέχει σε υποεργασία· μετριέται ολόκληρο.
Τα πραγματικά tokens ανά turn βγαίνουν από στιγμιότυπα (bench/runs/snapshots.json) που κρατά κάθε κλήση του
script· η κατανομή ανά φάση είναι εκτίμηση με βάση το μέγεθος ιστορικού κάθε κλήσης, κλιμακωμένη στο πραγματικό.
Χρήση: python bench/report.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from akatikito.repair import is_test_command

SESSIONS = Path(r"D:\AKATIKITO FAKELOS ERGON2\.agent\sessions")
SNAPSHOTS = Path(__file__).resolve().parent / "runs" / "snapshots.json"
MARKER = "bench-tenda"
WRITES = {"edit_file", "write_file", "replace_symbol"}
TOOL_SPECS_CHARS = 18500  # σταθερό βάρος περιγραφών εργαλείων σε κάθε κλήση


def _owner_turns(messages: list[dict]) -> list[tuple[int, int]]:
    starts = [i for i, m in enumerate(messages) if m.get("role") == "user" and m.get("_origin") == "owner"]
    return [(s, (starts[k + 1] if k + 1 < len(starts) else len(messages))) for k, s in enumerate(starts)]


def _parse_tc_args(raw: object) -> dict:
    if isinstance(raw, dict):
        return raw
    try:
        parsed = json.loads(str(raw or "{}"))
        return parsed if isinstance(parsed, dict) else {}
    except (ValueError, TypeError):
        return {}


def _turn_calls(messages: list[dict], start: int, end: int) -> list[dict]:
    """Κάθε κλήση μοντέλου του turn: βάρος (χαρακτήρες ιστορικού) και τα εργαλεία της με το αποτέλεσμά τους."""
    results = {m.get("tool_call_id"): str(m.get("content") or "") for m in messages if m.get("role") == "tool"}
    history = sum(len(json.dumps(m, ensure_ascii=False)) for m in messages[:start])
    calls = []
    for m in messages[start:end]:
        if m.get("role") == "assistant":
            tools = [(tc["function"]["name"], _parse_tc_args(tc["function"].get("arguments")), results.get(tc["id"], ""))
                     for tc in m.get("tool_calls") or []]
            calls.append({"weight": history + TOOL_SPECS_CHARS, "tools": tools})
        history += len(json.dumps(m, ensure_ascii=False))
    return calls


def _phases(calls: list[dict]) -> list[str]:
    first_write = next((i for i, c in enumerate(calls) if any(t[0] in WRITES for t in c["tools"])), None)
    last_green = max((i for i, c in enumerate(calls) for name, args, out in c["tools"]
                      if name in ("run_command", "run_tests") and out.startswith("returncode=0")
                      and (name == "run_tests" or is_test_command(str(args.get("command") or "")))), default=None)
    phases = []
    for i, _ in enumerate(calls):
        if first_write is None or i < first_write:
            phases.append("ψάξιμο")
        elif last_green is not None and i > last_green:
            phases.append("μετά τα tests")
        else:
            phases.append("δουλειά")
    return phases


def _edit_stats(calls: list[dict]) -> tuple[int, int, int]:
    """Μετρά (σύνολο edit_file, NO-OP, αποτυχημένα edit_file) στο turn."""
    total = noop = failed = 0
    for c in calls:
        for name, _args, out in c["tools"]:
            if name != "edit_file":
                continue
            total += 1
            if "NO-OP" in out:
                noop += 1
            elif out.startswith(("ΣΦΑΛΜΑ", "ΑΠΟΡΡΙΨΗ")):
                failed += 1
    return total, noop, failed


def _snapshot(data: dict) -> dict:
    tokens = data.get("tokens") or {}
    return {"turns": len(_owner_turns(data.get("messages") or [])), "prompt": int(tokens.get("prompt_tokens", 0)),
            "out": int(tokens.get("completion_tokens", 0)), "cost": float(tokens.get("provider_cost", 0) or 0)}


def _turn_usage(history: list[dict], turn: int) -> dict | None:
    """Πραγματική κατανάλωση ενός turn από τα στιγμιότυπα (μετά το turn − μετά το προηγούμενο)."""
    after = next((s for s in history if s["turns"] == turn + 1), None)
    before = {"prompt": 0, "out": 0, "cost": 0.0} if turn == 0 else next((s for s in history if s["turns"] == turn), None)
    if after is None or before is None:
        return None
    return {k: after[k] - before[k] for k in ("prompt", "out", "cost")}


def generate_report(sessions_dir: Path = SESSIONS, snapshots_path: Path = SNAPSHOTS) -> str:
    snaps = json.loads(snapshots_path.read_text(encoding="utf-8")) if snapshots_path.exists() else {}
    lines: list[str] = []
    if not sessions_dir.is_dir():
        return ""
    for path in sorted(sessions_dir.glob("*.json"), key=lambda p: p.stat().st_mtime):
        data = json.loads(path.read_text(encoding="utf-8"))
        messages = data.get("messages") or []
        turns = _owner_turns(messages)
        if not turns or MARKER not in str(messages[turns[0][0]].get("content") or ""):
            continue
        history = snaps.setdefault(path.stem, [])
        snap = _snapshot(data)
        if not history or history[-1]["turns"] != snap["turns"]:
            history.append(snap)
        else:
            history[-1] = snap
        lines.append(f"\n=== {path.stem} ===")
        for k, (start, end) in enumerate(turns):
            ask = str(messages[start].get("content") or "")[:70].replace("\n", " ")
            calls = _turn_calls(messages, start, end)
            usage = _turn_usage(history, k)
            real = f"{usage['prompt']:,} tok · ${usage['cost']:.3f}" if usage else "χωρίς στιγμιότυπο"
            lines.append(f"\nTurn {k + 1}: {ask}")
            if not calls or ask.startswith("[ΕΝΤΟΛΗ CODE REVIEW"):
                lines.append(f"  υποεργασία (/review) — {real}")
                continue
            phases = _phases(calls)
            total_w = sum(c["weight"] for c in calls) or 1
            e_tot, e_noop, e_fail = _edit_stats(calls)
            e_note = f" · edit_file {e_tot} (noop {e_noop}, fail {e_fail})" if e_tot else ""
            lines.append(f"  κλήσεις {len(calls)} · εργαλεία {sum(len(c['tools']) for c in calls)} · {real}{e_note}")
            for phase in ("ψάξιμο", "δουλειά", "μετά τα tests"):
                idx = [i for i, p in enumerate(phases) if p == phase]
                if not idx:
                    continue
                share = sum(calls[i]["weight"] for i in idx) / total_w
                tools = sum(len(calls[i]["tools"]) for i in idx)
                est = f" ≈ {int(share * usage['prompt']):,} tok" if usage else ""
                lines.append(f"  {phase:<14} κλήσεις {len(idx):>2} · εργαλεία {tools:>2} · {share:4.0%}{est}")
    snapshots_path.parent.mkdir(parents=True, exist_ok=True)
    snapshots_path.write_text(json.dumps(snaps, ensure_ascii=False, indent=1), encoding="utf-8")
    return "\n".join(lines)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    out = generate_report()
    if out:
        print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
