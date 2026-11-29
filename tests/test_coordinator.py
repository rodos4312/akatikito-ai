"""Tests for Persistent Checkpointed Project Coordinator (akatikito/coordinator.py)."""
from __future__ import annotations

import pytest

from akatikito.coordinator import ProjectCoordinator
from akatikito.workspace import Workspace


def test_coordinator_auto_two_stage_reviews_and_sha256_invalidation(tmp_path):
    ws = Workspace(str(tmp_path))
    coord = ProjectCoordinator(ws)

    st = coord.create("demo", [
        {
            "id": "normalize",
            "goal": "Καθάρισε το payments.csv",
            "workload": "routine",
            "write_paths": ["clean.csv"],
            "acceptance": ["Αφαίρεσε διπλότυπα"],
        },
        {
            "id": "report",
            "goal": "Φτιάξε report.md από το clean.csv",
            "workload": "complex",
            "write_paths": ["report.md"],
            "depends_on": ["normalize"],
            "acceptance": ["Σωστό σύνολο πληρωμών"],
        },
        {
            "id": "summary",
            "goal": "Σύνοψη για τον χρήστη",
            "workload": "routine",
            "write_paths": ["summary.txt"],
            "depends_on": ["report"],
        },
    ])
    # Routine task does NOT get extra reviews; complex writing task 'report' gets ordered req -> qual reviews!
    assert "normalize__req_review" not in st["tasks"]
    assert "report__req_review" in st["tasks"]
    assert "report__qual_review" in st["tasks"]
    # Downstream 'summary' is automatically wired after 'report__qual_review'!
    assert st["tasks"]["summary"]["depends_on"] == ["report__qual_review"]
    assert st["ready_ids"] == ["normalize"]

    # Claim & complete 'normalize'
    batch = coord.claim_ready_batch("demo", max_workers=2)
    assert [b["id"] for b in batch] == ["normalize"]
    (tmp_path / "clean.csv").write_text("id,amount\n1,100\n", encoding="utf-8")
    coord.record_result("demo", "normalize", summary="Έτοιμο clean.csv", files=["clean.csv"])
    # Completion alone does NOT unlock 'report' until verified!
    assert coord.status("demo")["ready_ids"] == []

    # Verify with artifact outside declared write_paths -> rejected!
    (tmp_path / "other.txt").write_text("x", encoding="utf-8")
    with pytest.raises(ValueError, match="εκτός δηλωμένου write_paths"):
        coord.verify("demo", "normalize", attempt=1, evidence="ok", artifact_files=["other.txt"])

    # Valid verify binds SHA-256 fingerprint and unlocks 'report'
    st2 = coord.verify("demo", "normalize", attempt=1, evidence="clean.csv checked", artifact_files=["clean.csv"])
    assert st2["ready_ids"] == ["report"]

    # Tampering with clean.csv invalidates 'normalize' automatically!
    (tmp_path / "clean.csv").write_text("id,amount\n1,999\n", encoding="utf-8")
    st_tampered = coord.status("demo")
    assert "normalize" in st_tampered["invalidated"]
    assert st_tampered["tasks"]["normalize"]["status"] == "needs_review"
    assert st_tampered["ready_ids"] == []


def test_coordinator_crash_recovery_and_bounded_request_fix(tmp_path):
    ws = Workspace(str(tmp_path))
    coord = ProjectCoordinator(ws)

    coord.create("crash-demo", [
        {"id": "step1", "goal": "Write a.txt", "workload": "routine", "write_paths": ["a.txt"]},
        {"id": "step2", "goal": "Write b.txt", "workload": "routine", "write_paths": ["b.txt"], "depends_on": ["step1"]},
    ], review_policy="none")

    # Step 1 completes and is verified
    coord.claim_ready_batch("crash-demo")
    (tmp_path / "a.txt").write_text("ok", encoding="utf-8")
    coord.record_result("crash-demo", "step1", summary="done", files=["a.txt"])
    coord.verify("crash-demo", "step1", attempt=1, evidence="verified", artifact_files=["a.txt"])

    # Step 2 starts running, then process dies (simulated via pid_check returning False)
    coord.claim_ready_batch("crash-demo")
    recovered = coord.status("crash-demo", pid_check=lambda _pid: False)
    assert recovered["tasks"]["step1"]["status"] == "verified"  # Preserved!
    assert recovered["tasks"]["step2"]["status"] == "interrupted"
    assert "step2" in recovered["interrupted"]

    # Bounded request_fix reopens step2 on 'complex' workload without touching step1
    fixed = coord.request_fix("crash-demo", "step2", reason="Κόπηκε η διεργασία", evidence="missing b.txt")
    assert fixed["tasks"]["step2"]["status"] == "pending"
    assert fixed["tasks"]["step2"]["workload"] == "complex"
    assert fixed["tasks"]["step1"]["status"] == "verified"

    # Attempt cap (max 3 attempts total) cannot be bypassed by repeated request_fix
    coord.claim_ready_batch("crash-demo")  # attempt 2
    coord.record_result("crash-demo", "step2", summary="err", files=[], ok=False)
    coord.request_fix("crash-demo", "step2", reason="retry 3")
    coord.claim_ready_batch("crash-demo")  # attempt 3
    coord.record_result("crash-demo", "step2", summary="err", files=[], ok=False)
    with pytest.raises(ValueError, match="όριο"):
        coord.request_fix("crash-demo", "step2", reason="retry 4")


def test_coordinator_rejects_cycles_and_overlapping_parallel_claims(tmp_path):
    ws = Workspace(str(tmp_path))
    coord = ProjectCoordinator(ws)

    with pytest.raises(ValueError, match="κύκλος"):
        coord.create("bad-cycle", [
            {"id": "a", "goal": "A", "depends_on": ["b"]},
            {"id": "b", "goal": "B", "depends_on": ["a"]},
        ], review_policy="none")

    coord.create("overlap", [
        {"id": "t1", "goal": "Edit shared.py", "workload": "routine", "write_paths": ["shared.py"]},
        {"id": "t2", "goal": "Also edit shared.py", "workload": "routine", "write_paths": ["shared.py"]},
        {"id": "t3", "goal": "Edit other.py", "workload": "routine", "write_paths": ["other.py"]},
    ], review_policy="none")
    # Claims t1 + t3 in parallel, skipping t2 because shared.py is already claimed by t1!
    batch = coord.claim_ready_batch("overlap", max_workers=2)
    assert {b["id"] for b in batch} == {"t1", "t3"}
