"""Μέτρηση μεγέθους αιτήματος: πού πάνε τα tokens κάθε κλήσης.

Γιατί: σε μετρημένη συνεδρία, prompt/γύρο ήταν 88.227 tokens ενώ ολόκληρη η
συνομιλία ήταν 13.102. Κάτι ταξιδεύει που δεν φαίνεται στο αρχείο συνεδρίας.
Μία γραμμή ανά κλήση δείχνει ποιο κομμάτι (system / tools / history) το τρώει.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

MAX_LOG_BYTES = 1_000_000


def _chars(value) -> int:
    try:
        return len(json.dumps(value, ensure_ascii=False))
    except (TypeError, ValueError):
        return len(str(value))


def measure(messages, tools) -> dict:
    """Χωρίζει το αίτημα σε system / history / tools και υπολογίζει tokens (~4 χαρ/τοκένιο)."""
    system = sum(_chars(m) for m in messages if m.get("role") == "system")
    history = sum(_chars(m) for m in messages if m.get("role") != "system")
    tools_chars = _chars(tools or [])
    total = system + history + tools_chars
    return {
        "messages": len(messages),
        "system_chars": system,
        "history_chars": history,
        "tools_chars": tools_chars,
        "total_chars": total,
        "est_tokens": total // 4,
    }


def log_path() -> Path:
    from . import memory

    return Path(memory.DIR).parent / "request_sizes.log"


def record(messages, tools, path: Path | None = None) -> dict:
    """Γράφει μία γραμμή JSON. Δεν σπάει ποτέ την κλήση του μοντέλου."""
    data = measure(messages, tools)
    if path is None and os.environ.get("PYTEST_CURRENT_TEST") and not os.environ.get("AKATIKITO_REQUEST_LOG"):
        return data  # τα tests δεν γράφουν στο data/ της εφαρμογής
    try:
        target = path or log_path()
        if target.is_file() and target.stat().st_size > MAX_LOG_BYTES:
            target.unlink()
        line = json.dumps({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), **data}, ensure_ascii=False)
        with target.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    except OSError:
        return data
    return data
