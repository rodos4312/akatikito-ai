"""Phase 3 agent quality tests: N5 (Doctor model check), N6 (NO-OP context), N7 (green test dedup)."""
from __future__ import annotations

import json
from types import SimpleNamespace

from akatikito.doctor_models import check_configured_models


def _make_item(cid, title, status, summary, **_kw):
    return {"id": cid, "title": title, "status": status, "summary": summary}


def test_n5_doctor_models_flags_invalid_and_batch_and_survives_offline(tmp_path):
    doc = SimpleNamespace(data_dir=tmp_path)
    (tmp_path / "settings.json").write_text(
        json.dumps({"model": "openai/gpt-4o", "fallback_model": "bad/nonexistent-id"}),
        encoding="utf-8",
    )
    res_bad = check_configured_models(doc, _make_item, fetcher=lambda: {"openai/gpt-4o", "anthropic/claude-3.5"})
    assert res_bad["status"] == "warn"
    assert "bad/nonexistent-id" in res_bad["summary"]

    # Valid models pass (using the 24h cache written above!)
    (tmp_path / "settings.json").write_text(
        json.dumps({"model": "openai/gpt-4o", "fallback_model": "anthropic/claude-3.5"}),
        encoding="utf-8",
    )
    res_ok = check_configured_models(doc, _make_item, fetcher=lambda: (_ for _ in ()).throw(OSError("offline")))
    assert res_ok["status"] == "ok"

    # :batch model flagged as unsuitable even offline
    (tmp_path / "models_catalog_cache.json").unlink(missing_ok=True)
    (tmp_path / "settings.json").write_text(json.dumps({"model": "openai/gpt-4o:batch"}), encoding="utf-8")
    res_batch = check_configured_models(doc, _make_item, fetcher=lambda: (_ for _ in ()).throw(OSError("offline")))
    assert res_batch["status"] == "warn" and ":batch" in res_batch["summary"]

    # Offline with normal model returns ok ("δεν ελέγχθηκε"), not error
    (tmp_path / "settings.json").write_text(json.dumps({"model": "openai/gpt-4o"}), encoding="utf-8")
    res_off = check_configured_models(doc, _make_item, fetcher=lambda: (_ for _ in ()).throw(OSError("offline")))
    assert res_off["status"] == "ok" and "δεν ελέγχθηκε" in res_off["summary"].lower()


def test_n6_noop_message_includes_5_line_context_and_report_counts_edits(tmp_path):
    from akatikito.edit_hints import noop_message
    from bench.report import _edit_stats

    target = tmp_path / "ui.js"
    target.write_text("line1\nline2\nconst x = 1;\nline4\nline5\nline6\n", encoding="utf-8")
    ws = SimpleNamespace()
    msg = noop_message(ws, target, [{"search": "const x = 1;", "replace": "const x = 1;"}])
    assert "Τρέχον περιβάλλον (ui.js:1-5):" in msg
    assert "3: const x = 1;" in msg

    calls = [
        {"tools": [("edit_file", {}, "ΠΡΟΕΙΔΟΠΟΙΗΣΗ [NO-OP]: ..."), ("edit_file", {}, "ΣΦΑΛΜΑ: not found")]},
        {"tools": [("edit_file", {}, "ΕΓΙΝΕ: ok"), ("read_file", {}, "content")]},
    ]
    assert _edit_stats(calls) == (3, 1, 1)
