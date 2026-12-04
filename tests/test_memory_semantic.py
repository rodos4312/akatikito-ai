"""Tests for MEMORY-PLAN M9 offline hybrid semantic memory search."""
from __future__ import annotations

from pathlib import Path

import pytest

from akatikito import advanced
from akatikito.memory_recall import recall
from akatikito.memory_store import MemoryStore
from akatikito.settings import Settings


@pytest.fixture(params=["fts", "plain"])
def store(request, tmp_path: Path):
    s = MemoryStore(tmp_path / "memory.db", force_plain=request.param == "plain")
    yield s
    s.close()


def test_semantic_memory_solves_compound_words_and_cross_lingual_concepts(store):
    id_holiday = store.add("Planung fuer den Familienurlaub im Juli.")
    id_trip = store.add("Κλείσαμε διακοπές το καλοκαίρι στη Ρόδο.")
    store.add("Η βάση SQLite τρέχει τοπικά.")

    # Compound word documented in MEMORY-PLAN §6 ("Urlaub" inside "Familienurlaub")
    res_compound = recall(store, "Urlaub", semantic=True, touch=False)
    ids = [item.id for item in res_compound.items]
    assert id_holiday in ids
    assert any("~νοηματικό" in item.why for item in res_compound.items if item.id == id_holiday)

    # Cross-lingual concept match (English "vacation" <-> Greek "διακοπές" / German "Familienurlaub")
    res_cross = recall(store, "vacation trip", semantic=True, touch=False)
    cross_ids = [item.id for item in res_cross.items]
    assert id_trip in cross_ids or id_holiday in cross_ids


def test_semantic_memory_keeps_unrelated_negative_guard(store):
    store.add("Ο σκύλος λέγεται Ρεξ.")
    res = recall(store, "Ποια είναι η πρωτεύουσα της Νορβηγίας;", semantic=True, touch=False)
    assert res.items == []


def test_semantic_memory_feature_is_opt_in_under_advanced():
    cfg = Settings()
    assert advanced.enabled(cfg, "semantic_memory") is False
    cfg.advanced_features = advanced.sanitize_feature_list(["semantic_memory"])
    assert advanced.enabled(cfg, "semantic_memory") is True
