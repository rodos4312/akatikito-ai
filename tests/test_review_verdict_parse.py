"""The reviewer's verdict is read from its own words, not from the JSON bookkeeping row.

``run_subtask`` returns ``json.dumps(row)``; the reply lives in ``row["summary"]``. Parsing the
envelope made an ``APPROVE`` answer read as ``changes_required`` (first line ``{"id": ...``),
which blocked work that had passed review.
"""
from __future__ import annotations

import json

from akatikito.code_engine_orchestrator import parse_review_verdict, review_answer_text


def test_json_envelope_with_approve_summary_is_approved():
    raw = json.dumps({"id": "abc", "status": "complete", "summary": "APPROVE\n\nΤι διάβασα\n- ok"}, ensure_ascii=False)
    verdict = parse_review_verdict(review_answer_text(raw))
    assert verdict["approved"] is True
    assert verdict["verdict"] == "approve"
    assert verdict["issues"] == []


def test_json_envelope_with_changes_required_is_rejected():
    raw = json.dumps({"id": "abc", "summary": "CHANGES_REQUIRED:\n- λείπει έλεγχος"}, ensure_ascii=False)
    verdict = parse_review_verdict(review_answer_text(raw))
    assert verdict["approved"] is False
    assert verdict["verdict"] == "changes_required"
    assert any("λείπει έλεγχος" in issue for issue in verdict["issues"])


def test_plain_answer_still_parses():
    assert parse_review_verdict(review_answer_text("APPROVE"))["approved"] is True
    assert parse_review_verdict(review_answer_text("Απάντηση:\nAPPROVE\n- καθαρό"))["approved"] is True


def test_worker_prefix_does_not_hide_the_verdict():
    assert parse_review_verdict("[particle-ai/particle-1]\nAPPROVE\n- ok")["approved"] is True
    assert parse_review_verdict("Απάντηση:\nCHANGES_REQUIRED:\n- x")["approved"] is False


def test_a_later_mention_never_flips_an_approve():
    text = "APPROVE\n- δεν υπάρχει CHANGES_REQUIRED εδώ, μόνο αναφορά"
    assert parse_review_verdict(text)["approved"] is True
