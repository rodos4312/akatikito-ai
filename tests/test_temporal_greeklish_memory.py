"""Tests for Temporal Fact History (active/superseded/expired timeline) & Greeklish Recall."""
from __future__ import annotations

from akatikito.memory_recall import recall
from akatikito.memory_store import MemoryStore


def test_temporal_fact_lifecycle_tracks_active_superseded_and_expired(tmp_path):
    store = MemoryStore(tmp_path / "memory.db")
    try:
        id1 = store.add("Χρησιμοποιούμε θύρα 8000 για το dev server", topic="dev_port", scope="proj:demo")
        id2 = store.update(id1, text="Χρησιμοποιούμε θύρα 9090 για το dev server")
        id3 = store.add("Παλιό API endpoint /v1", topic="dev_port", scope="proj:demo")
        store.forget(id3)

        timeline = store.topic_timeline("dev_port", scope="proj:demo")
        assert [r["id"] for r in timeline] == [id1, id2, id3]
        assert timeline[0]["state"] == "superseded" and timeline[0]["superseded_by"] == id2
        assert timeline[1]["state"] == "active"
        assert timeline[2]["state"] == "expired"

        rendered = store.format_topic_timeline("dev_port", scope="proj:demo")
        assert "[ΑΛΛΑΞΕ →" in rendered
        assert "[ΕΝΕΡΓΟ]" in rendered
        assert "[ΕΠΑΨΕ ΝΑ ΙΣΧΥΕΙ]" in rendered

        # Active recall surfaces ONLY the latest valid fact (9090), never superseded (8000) or forgotten (/v1)
        res = recall(store, "poia thira xrisimopoioume gia dev server?", project_scope="proj:demo")
        texts = [item.row["text"] for item in res.items]
        assert any("9090" in t for t in texts)
        assert not any("8000" in t for t in texts)
        assert not any("/v1" in t for t in texts)
    finally:
        store.close()


def test_greeklish_query_recalls_greek_memory_and_vice_versa(tmp_path):
    store = MemoryStore(tmp_path / "memory.db")
    try:
        store.add("Ο χρήστης προτιμά σκούρο θέμα και ελληνικές απαντήσεις", topic="ui_prefs", scope="global")
        store.add("To backup ginetai kathe Kyriaki sto disko D", topic="backup_plan", scope="global")

        # Greeklish query -> finds Greek memory
        res_gr = recall(store, "protimisi skouro thema ellinikes")
        assert any("σκούρο θέμα" in item.row["text"] for item in res_gr.items)

        # Greek query -> finds Greeklish memory
        res_lat = recall(store, "πότε γίνεται το backup στον δίσκο")
        assert any("Kyriaki" in item.row["text"] for item in res_lat.items)
    finally:
        store.close()
