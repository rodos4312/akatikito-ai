"""Pin project-scope isolation and global recall behaviour in MemoryStore + recall."""
from __future__ import annotations

from akatikito.memory_recall import recall
from akatikito.memory_store import MemoryStore


def test_project_facts_do_not_leak_between_projects(tmp_path):
    with MemoryStore(tmp_path / "memory.db") as store:
        id_a = store.add("Το project A χρησιμοποιεί SQLite για την αποθήκευση.", scope="project:aaa", kind="fact")
        id_b = store.add("Το project B χρησιμοποιεί Redis για την αποθήκευση.", scope="project:bbb", kind="fact")

        res_a = recall(store, "αποθήκευση", project_scope="project:aaa")
        ids_a = [item.id for item in res_a.items]
        assert ids_a == [id_a]
        assert "SQLite" in res_a.text and "Redis" not in res_a.text

        res_b = recall(store, "αποθήκευση", project_scope="project:bbb")
        ids_b = [item.id for item in res_b.items]
        assert ids_b == [id_b]
        assert "Redis" in res_b.text and "SQLite" not in res_b.text


def test_global_facts_surface_inside_a_project(tmp_path):
    with MemoryStore(tmp_path / "memory.db") as store:
        id_global = store.add("Η βάση δεδομένων του χρήστη είναι PostgreSQL στο σπίτι.", scope="global", kind="fact")
        id_proj = store.add("Η βάση δεδομένων του project A τρέχει τοπικά.", scope="project:aaa", kind="fact")

        res = recall(store, "βάση δεδομένων", project_scope="project:aaa")
        ids = {item.id for item in res.items}
        assert id_global in ids
        assert id_proj in ids
        assert "PostgreSQL" in res.text


def test_recall_without_scope_returns_no_project_facts(tmp_path):
    with MemoryStore(tmp_path / "memory.db") as store:
        store.add("Το project A χρησιμοποιεί SQLite για την αποθήκευση.", scope="project:aaa", kind="fact")
        store.add("Το project B χρησιμοποιεί Redis για την αποθήκευση.", scope="project:bbb", kind="fact")

        res = recall(store, "αποθήκευση")
        assert all(not item.row["scope"].startswith("project:") for item in res.items)
        assert res.items == []
