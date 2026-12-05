"""Red-Green tests for Phases B & C (BRIEF-BUGFIX-2026-11-30 / BRIEF-NEXT-2026-12-02)."""
from __future__ import annotations

from datetime import datetime, timedelta

from akatikito.agenda import Agenda
from akatikito.scheduler import ScheduledQueue


def test_b3_scheduler_skips_unauthorized_and_enqueues_valid_tasks(tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    agenda = Agenda(proj / ".agent" / "agenda.json")
    past = datetime.now().replace(second=0, microsecond=0) - timedelta(minutes=5)

    t1 = agenda.add("Task 1 OK", past.strftime("%Y-%m-%d"), past.strftime("%H:%M"), auto_run=True, auto_mode="assistant")
    agenda.add("Task 2 Unauth", past.strftime("%Y-%m-%d"), past.strftime("%H:%M"), auto_run=True, auto_mode="assistant")
    t3 = agenda.add("Task 3 OK", past.strftime("%Y-%m-%d"), past.strftime("%H:%M"), auto_run=True, auto_mode="assistant")

    queue = ScheduledQueue(tmp_path / "queue.json")
    queue.authorize_task(proj, t1)
    queue.authorize_task(proj, t3)

    queue.collect(proj)
    titles = [j["title"] for j in queue.view()]
    assert "Task 1 OK" in titles
    assert "Task 3 OK" in titles
    assert "Task 2 Unauth" not in titles


def test_b4_send_busy_lock_prevents_concurrent_turns(tmp_path, monkeypatch):
    import threading
    from akatikito import attachments as att_mod
    from akatikito import session_runner
    from akatikito.app_api import AppState

    state = AppState()
    state.connect(
        provider="DeepSeek", base_url="", model="deepseek-chat", api_key="sk-test-1234",
        project=str(tmp_path), max_steps=10, verify="",
    )

    orig_content = att_mod.Attachments.content

    def slow_content(self, items, vision=False):
        threading.Event().wait(0.002)
        return orig_content(self, items, vision)

    monkeypatch.setattr(att_mod.Attachments, "content", slow_content)

    for _ in range(50):
        started_turns = []
        gate = threading.Event()
        turn_done = threading.Event()

        def fake_turn(st, *_a, **_k):
            try:
                started_turns.append(1)
                gate.wait(5.0)
            finally:
                st.busy = False
                turn_done.set()

        monkeypatch.setattr(session_runner, "run_chat_turn", fake_turn)
        state.busy = False
        state.msg_queue.clear()

        barrier = threading.Barrier(2)
        results = []

        def worker(idx):
            barrier.wait()
            results.append(state.send(f"msg-{idx}"))

        t1 = threading.Thread(target=worker, args=(1,))
        t2 = threading.Thread(target=worker, args=(2,))
        t1.start()
        t2.start()
        t1.join(timeout=5)
        t2.join(timeout=5)
        gate.set()
        if started_turns:
            turn_done.wait(timeout=5)
        assert len(started_turns) == 1, f"expected 1 turn, got {len(started_turns)} ({results})"
        assert any(r.get("queued") or r.get("error") for r in results)


def test_b2_gateway_notifies_every_distinct_approval_ticket(tmp_path):
    import json
    import threading
    from types import SimpleNamespace
    from akatikito.channel_sdk import Inbound
    from akatikito.gateway import Gateway

    svc = Gateway.__new__(Gateway)
    svc.stop_event = threading.Event()
    svc.active = {}
    svc.active_lock = threading.RLock()
    svc.adapters = {}
    notified_tickets = []
    svc._notify_pending_approval = lambda ev, item: notified_tickets.append(item["id"])
    finished = []
    svc.store = SimpleNamespace(
        route=lambda ev: "sess1",
        finish=lambda row_id, msg, status="done": finished.append((row_id, msg, status)),
        delivery=lambda *a, **k: None,
    )
    svc.configs = {"telegram": {"mode": "code", "project": str(tmp_path), "allowed_users": ["u1"]}}

    step = {"i": 0}
    fake_state = SimpleNamespace(
        busy=True,
        error="",
        transcript=[{"role": "assistant", "text": "done"}],
        approvals=SimpleNamespace(),
        close=lambda: None,
        stop=lambda: None,
        send=lambda text: {"ok": True},
    )

    def fake_pending():
        step["i"] += 1
        if step["i"] == 1:
            return [{"id": "t1", "kind": "command"}]
        if step["i"] == 2:
            return [{"id": "t2", "kind": "command"}]
        fake_state.busy = False
        return []

    fake_state.approvals.pending = fake_pending
    svc._state = lambda ev, cfg, sid: fake_state

    ev = Inbound(platform="telegram", bot="b1", chat="c1", user="u1", text="run two cmds", update="1")
    svc.process({"id": "r1", "payload": json.dumps(ev.payload())})
    assert notified_tickets == ["t1", "t2"]


def test_b1_incremental_utf8_decoding_across_4096_boundary_and_env(tmp_path):
    import io
    from types import SimpleNamespace
    from akatikito.bg_processes import _reader_loop
    from akatikito.toolchain_env import build_command_env

    env = build_command_env(None)
    assert env.get("PYTHONIOENCODING") == "utf-8"
    assert env.get("PYTHONUTF8") == "1"

    # Build a payload where a 2-byte Greek UTF-8 character ('Γ' = 0xCE 0x93) spans byte 4095..4096
    raw = (b"a" * 4095) + "Γειά σου κόσμε".encode("utf-8")
    stream = io.BytesIO(raw)
    collected: list[str] = []
    entry = SimpleNamespace(
        proc=SimpleNamespace(stdout=stream, poll=lambda: 0),
        job=None,
        append=collected.append,
    )
    _reader_loop(entry)
    out = "".join(collected)
    assert "\ufffd" not in out
    assert "Γειά σου κόσμε" in out


def test_g1_steer_at_end_of_turn_triggers_extra_step_and_begin_clears_stale(tmp_path):
    from akatikito.agent import Akatikito
    from akatikito.config import Config

    class _SteerModel:
        def __init__(self):
            self.calls = 0

        def chat(self, messages, tools=None, cache_key=""):
            self.calls += 1
            if self.calls == 1:
                # Simulate owner sending steer while step 1 is finishing
                agent.steer("Πρόσθεσε και το Β")
                return {"content": "Πρώτη απάντηση.", "tool_calls": []}, {"prompt_tokens": 10, "completion_tokens": 5}
            return {"content": "Τελική με Β.", "tool_calls": []}, {"prompt_tokens": 10, "completion_tokens": 5}

    cfg = Config(model="unit", base_url="https://unit.invalid", api_key="sk-test", checkpoints=False, stream_responses=False)
    model = _SteerModel()
    agent = Akatikito(str(tmp_path), cfg, model=model)
    # Seed stale steer before turn begins — _begin_turn must clear it
    agent.steer("παλιό ξεχασμένο steer")
    ans = agent.chat("Πες γεια")
    assert model.calls == 2
    assert "Τελική με Β." in ans
    assert not any("παλιό ξεχασμένο steer" in str(m.get("content", "")) for m in agent.messages)


def test_g2_mcp_notifications_do_not_overflow_response_queue():
    import collections
    import io
    import json
    import queue
    from types import SimpleNamespace
    from akatikito.mcp_client import StdioClient

    client = StdioClient.__new__(StdioClient)
    client.closed = False
    client.queue = queue.Queue(maxsize=256)
    client._notifications = collections.deque(maxlen=256)
    client._stderr_lines = collections.deque(maxlen=20)
    client._secrets = []
    terminated = []
    lines = [
        (json.dumps({"jsonrpc": "2.0", "method": "notifications/progress", "params": {"n": i}}) + "\n").encode()
        for i in range(300)
    ]
    lines.append((json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"ok": True}}) + "\n").encode())
    client.process = SimpleNamespace(
        stdout=io.BytesIO(b"".join(lines)),
        terminate=lambda: terminated.append(True),
    )
    client._reader()
    assert not terminated
    resp = client.queue.get_nowait()
    assert isinstance(resp, dict) and resp.get("id") == 1 and resp["result"]["ok"] is True


def test_g3_session_approval_survives_request_in_another_session(tmp_path):
    import threading
    from akatikito.approvals import ApprovalBroker

    broker = ApprovalBroker(timeout=2)
    # 1. Approve cmd in session A with session=True
    got_a = []
    t = threading.Thread(
        target=lambda: got_a.append(broker.request(tmp_path, "command", {"command": "echo hi"}, "normal", session_id="sessA")),
        daemon=True,
    )
    t.start()
    while not broker.pending():
        threading.Event().wait(0.005)
    ticket_a = broker.pending()[0]["id"]
    broker.respond(ticket_a, allow=True, session=True)
    t.join(timeout=2)
    assert got_a == [True]

    # 2. Request in session B (deny immediately)
    got_b = []
    tb = threading.Thread(
        target=lambda: got_b.append(broker.request(tmp_path, "command", {"command": "echo hi"}, "normal", session_id="sessB")),
        daemon=True,
    )
    tb.start()
    while not broker.pending():
        threading.Event().wait(0.005)
    broker.respond(broker.pending()[0]["id"], allow=False)
    tb.join(timeout=2)
    assert got_b == [False]

    # 3. Same command in session A must STILL be approved without prompting
    assert broker.request(tmp_path, "command", {"command": "echo hi"}, "normal", session_id="sessA") is True


def test_g4_gateway_stop_marks_interrupted_and_allows_next_message(tmp_path):
    import threading
    from types import SimpleNamespace
    from akatikito.channel_sdk import Inbound
    from akatikito.gateway import Gateway
    from akatikito.gateway_store import GatewayStore

    store = GatewayStore(tmp_path / "queue.sqlite3")
    ev1 = Inbound(platform="telegram", bot="b1", chat="c1", user="u1", text="first", update="1")
    ev2 = Inbound(platform="telegram", bot="b1", chat="c1", user="u1", text="second", update="2")
    store.admit("telegram:b1", "1", [ev1, ev2])
    row1 = store.next()
    assert row1 is not None

    svc = Gateway.__new__(Gateway)
    svc.store = store
    svc.stop_event = threading.Event()
    svc.stop_event.set()
    svc.active = {}
    svc.active_lock = threading.RLock()
    svc.adapters = {}
    svc.configs = {"telegram": {"mode": "ask", "project": str(tmp_path), "allowed_users": ["u1"]}}
    fake_state = SimpleNamespace(
        busy=True, error="", transcript=[], approvals=SimpleNamespace(pending=lambda: []),
        close=lambda: None, stop=lambda: None, send=lambda text: {"ok": True},
    )
    svc._state = lambda ev, cfg, sid: fake_state
    svc.process(row1)

    # Simulate restart recovery: row1 must NOT block ev2
    store.recover()
    row2 = store.next()
    assert row2 is not None and "second" in row2["payload"]


def test_g5_gateway_worker_survives_sqlite_operational_error():
    import json
    import sqlite3
    import threading
    from types import SimpleNamespace
    from akatikito.channel_sdk import Inbound
    from akatikito.gateway import Gateway

    svc = Gateway.__new__(Gateway)
    svc.stop_event = threading.Event()
    svc.dispatch_lock = threading.Lock()
    svc.scheduled = set()
    svc.configs = {"telegram": {"project": "/p"}}
    svc._worker_backoff_base = 0.01
    ev = Inbound(platform="telegram", bot="b1", chat="c1", user="u1", text="ok", update="1")
    row = {"id": "r1", "payload": json.dumps(ev.payload())}
    calls = {"n": 0}
    processed = []

    def flaky_next(_pred):
        calls["n"] += 1
        if calls["n"] == 1:
            raise sqlite3.OperationalError("database is locked")
        if calls["n"] == 2:
            return row
        svc.stop_event.set()
        return None

    svc.store = SimpleNamespace(outbox=lambda: [], next=flaky_next)
    svc.process = lambda r: processed.append(r["id"])
    svc.work()
    assert processed == ["r1"]


def test_g6_github_updater_rollback_deletes_newly_added_files(tmp_path):
    import hashlib
    import json
    from pathlib import Path
    import zipfile
    from akatikito.github_updater import apply_github_update, restore_github_update_backup

    app_root = tmp_path / "app"
    (app_root / "akatikito").mkdir(parents=True)
    (app_root / "akatikito" / "old.py").write_text("v = 1\n", encoding="utf-8")

    zpath = tmp_path / "update.zip"
    old_new = b"v = 2\n"
    added_new = b"x = 99\n"
    manifest = {
        "version": "2.6.3",
        "files": [
            {"path": "akatikito/old.py", "sha256": hashlib.sha256(old_new).hexdigest()},
            {"path": "akatikito/x.py", "sha256": hashlib.sha256(added_new).hexdigest()},
        ],
    }
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.writestr("akatikito/old.py", old_new)
        zf.writestr("akatikito/x.py", added_new)
        zf.writestr("MANIFEST.json", json.dumps(manifest))

    zip_bytes = zpath.read_bytes()
    zip_sha = hashlib.sha256(zip_bytes).hexdigest()
    sha_bytes = f"{zip_sha}  update.zip\n".encode("utf-8")
    zip_url = "https://github.com/rodos4312/akatikito-ai/releases/download/v2.6.3/update.zip"
    sha_url = "https://github.com/rodos4312/akatikito-ai/releases/download/v2.6.3/SHA256SUMS.txt"

    def _fetch(url, _max, _accept="application/octet-stream", _timeout=25):
        return zip_bytes if url == zip_url else sha_bytes

    res = apply_github_update(app_root, zip_url, sha_url, zip_name="update.zip", fetcher=_fetch)
    assert res["ok"] is True
    assert (app_root / "akatikito" / "x.py").is_file()

    rb = restore_github_update_backup(app_root, Path(res["backup_dir"]))
    assert rb["ok"] is True
    assert (app_root / "akatikito" / "old.py").read_text(encoding="utf-8") == "v = 1\n"
    assert not (app_root / "akatikito" / "x.py").exists()


def test_g7_model_retry_wait_aborts_promptly_on_stop():
    import threading
    import time
    from akatikito.config import Config
    from akatikito.model import ModelStopped, OpenAIModel

    cfg = Config(model="unit", base_url="https://unit.invalid", api_key="sk-test", model_retry_delay=4.0, model_retry_backoff=1.0)
    m = OpenAIModel.__new__(OpenAIModel)
    m.config = cfg
    stop_ev = threading.Event()
    timer = threading.Timer(0.25, stop_ev.set)
    timer.start()
    t0 = time.monotonic()
    try:
        try:
            m._handle_stream_failure(
                ConnectionError("temporary"), False, 0, 3, [], [], "", lambda _d: None, stop_ev.is_set
            )
            aborted = False
        except ModelStopped:
            aborted = True
    finally:
        timer.cancel()
    elapsed = time.monotonic() - t0
    assert aborted is True
    assert elapsed < 1.5, f"retry wait did not abort promptly: {elapsed:.2f}s"


def test_g8_topic_timeline_matches_greek_case_and_accent_insensitive(tmp_path):
    """Topic timeline matches Greek topics case-insensitively and ignoring Greek accents."""
    from akatikito.memory_store import MemoryStore

    store = MemoryStore(tmp_path / "mem.sqlite3")
    try:
        store.add("Επίσκεψη στο Λονδίνο τον Μάιο", topic="Λονδίνος", scope="general")
        by_accented = store.topic_timeline("λονδίνος", scope="general")
        by_unaccented = store.topic_timeline("λονδινος", scope="general")
        assert len(by_accented) == 1
        assert len(by_unaccented) == 1
        assert by_accented[0]["topic"] == "Λονδίνος"
    finally:
        store.close()
