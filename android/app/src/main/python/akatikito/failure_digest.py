"""Σύμπτυξη μεγάλης εξόδου ελέγχου: κρατά τι απέτυχε, αρχειοθετεί τα υπόλοιπα.

Γιατί: η έξοδος των tests είναι το μεγαλύτερο κομμάτι του context σε μια κατασκευή
και ξαναστέλνεται σε κάθε γύρο. Ο agent χρειάζεται τα ονόματα των αποτυχιών και
την πρώτη γραμμή σφάλματος — όχι 300 γραμμές πράσινων τελειών.
"""
from __future__ import annotations

import re

DIGEST_AT = 6000
KEEP_FAILED = 40
KEEP_ERRORS = 6
KEEP_HEAD = 8

_FAILED_LINE = re.compile(r"(^FAILED\b|\bFAILED\b|✗|✖|\bnot ok\b|\bAssertionError\b)")
_ERROR_LINE = re.compile(r"^(\s*E\s+|Traceback|\w*Error:|npm ERR)")
_SUMMARY_LINE = re.compile(r"\b\d+\s+(passed|failed|error|errors)\b|\bTests?:\s")
_TEST_HINT = re.compile(r"\b(passed|failed|FAILED|AssertionError|Traceback|npm ERR|ok \d+)\b")


def looks_like_test_output(text: str) -> bool:
    return bool(_TEST_HINT.search(text or ""))


def _archive(ws, text: str) -> str:
    store = getattr(ws, "context_store", None)
    if store is None:
        from .context import ContextWindow

        store = ContextWindow(ws).store
    return store(text)


def _picked(lines: list[str]) -> list[str]:
    failed = [line.strip() for line in lines if _FAILED_LINE.search(line)][:KEEP_FAILED]
    errors = [line.rstrip() for line in lines if _ERROR_LINE.search(line)][:KEEP_ERRORS]
    summary = [line.strip() for line in lines if _SUMMARY_LINE.search(line)][-2:]
    return failed, errors, summary


def digest(ws, text: str, limit: int = DIGEST_AT) -> str:
    """Επιστρέφει σύνοψη μόνο όταν η έξοδος είναι μεγάλη και μοιάζει με έλεγχο."""
    if len(text or "") <= limit or not looks_like_test_output(text):
        return text
    lines = text.splitlines()
    failed, errors, summary = _picked(lines)
    key = _archive(ws, text)
    parts = [f"[σύνοψη εξόδου ελέγχου· πλήρης έξοδος: recall_context id={key}]", *lines[:KEEP_HEAD]]
    if summary:
        parts += ["", *summary]
    if failed:
        parts += ["", "ΑΠΟΤΥΧΙΕΣ:"] + failed
    if errors:
        parts += ["", "ΣΦΑΛΜΑΤΑ:"] + errors
    parts += ["", f"({len(lines)} γραμμές συνολικά· οι ενδιάμεσες κόπηκαν)"]
    return "\n".join(parts)
