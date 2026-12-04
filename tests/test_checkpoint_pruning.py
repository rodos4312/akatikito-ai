"""Tests for checkpoint ref pinning, snapshot/byte pruning, and post-GC undo safety."""
from __future__ import annotations

import json
from pathlib import Path

from akatikito.checkpoints import Checkpoints


def _set_created_at(cp: Checkpoints, cid: str, ts: float) -> None:
    p = cp.folder / f"{cid}.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    data["created_at"] = ts
    p.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True), encoding="utf-8")


def test_checkpoints_pinned_to_git_refs_survive_gc_and_undo(tmp_path: Path):
    f = tmp_path / "app.py"
    f.write_text("v = 1\n", encoding="utf-8")

    cp = Checkpoints(tmp_path, max_snapshots=5)
    cid = cp.begin()
    f.write_text("v = 2\n", encoding="utf-8")
    cp.finish(cid)

    # Force aggressive git gc — pinned ref MUST keep both before & after blobs alive!
    assert cp._maybe_run_gc(force=True) is True
    diffs = cp.diff(cid)
    assert len(diffs) == 1
    assert "-v = 1" in diffs[0]["diff"] and "+v = 2" in diffs[0]["diff"]

    restored = cp.undo(cid)
    assert restored == ["app.py"]
    assert f.read_text(encoding="utf-8") == "v = 1\n"


def test_checkpoints_prune_enforces_max_snapshots_limit(tmp_path: Path):
    f = tmp_path / "data.txt"
    cp = Checkpoints(tmp_path, max_snapshots=3, gc_interval_seconds=0)
    ids = []
    for i in range(6):
        f.write_text(f"step {i}\n", encoding="utf-8")
        cid = cp.begin()
        _set_created_at(cp, cid, 1000.0 + i)
        f.write_text(f"step {i} done\n", encoding="utf-8")
        cp.finish(cid)
        ids.append(cid)

    remaining_files = sorted(p.stem for p in cp.folder.glob("*.json"))
    assert len(remaining_files) == 3
    assert set(remaining_files) == set(ids[-3:])

    # Latest checkpoint still undoes cleanly after pruning + gc.
    assert cp.undo(ids[-1]) == ["data.txt"]
    assert f.read_text(encoding="utf-8") == "step 5\n"


def test_legacy_unpinned_checkpoint_is_migrated_before_gc(tmp_path: Path):
    f = tmp_path / "legacy.txt"
    f.write_text("before\n", encoding="utf-8")
    cp = Checkpoints(tmp_path, max_snapshots=5)
    cid = cp.begin()
    f.write_text("after\n", encoding="utf-8")
    cp.finish(cid)

    # Simulate legacy checkpoint by deleting its git ref manually.
    cp._git("update-ref", "-d", cp._ref_name(cid))
    # Ensure GC migrates/re-pins it before pruning unreachable objects!
    assert cp._maybe_run_gc(force=True) is True
    assert cp.undo(cid) == ["legacy.txt"]
    assert f.read_text(encoding="utf-8") == "before\n"


def test_prune_enforces_byte_budget_keeping_newest(tmp_path: Path):
    f = tmp_path / "blob.bin"
    cp = Checkpoints(tmp_path, max_snapshots=10, gc_interval_seconds=0)
    ids = []
    for i in range(3):
        f.write_bytes(bytes([(i * 37 + j) % 251 for j in range(16000)]))
        cid = cp.begin()
        _set_created_at(cp, cid, 2000.0 + i)
        f.write_bytes(bytes([(i * 53 + j) % 251 for j in range(16000)]))
        cp.finish(cid)
        ids.append(cid)

    # Force a tiny byte budget (1 byte) — must prune oldest until only newest remains.
    removed = cp.prune(max_snapshots=10, max_bytes=1, force_gc=True)
    assert len(removed) == 2
    remaining = [p.stem for p in cp.folder.glob("*.json")]
    assert remaining == [ids[-1]]
    assert json.loads((cp.folder / f"{ids[-1]}.json").read_text(encoding="utf-8"))["id"] == ids[-1]
