"""Tests for Code Engine Pro Orchestrator (Classic vs Advanced: Hybrid Architect + Fast Workers)."""
from __future__ import annotations

from types import SimpleNamespace

from akatikito.agent_routing import apply_model_routing
from akatikito.code_engine_orchestrator import (
    architect_prompt_block,
    effective_parallel_workers,
    effective_subtask_limit,
    preflight_subtask_spec,
    resolve_worker_route,
    set_code_engine,
    status_snapshot,
    sync_pending_to_agent,
    verify_worker_writes_syntax,
    worker_contract_suffix,
)
from akatikito.config import Config
from akatikito.settings import Settings
from akatikito.workspace import Workspace


def _make_parent(
    *,
    mode: str = "classic",
    workers: int = 2,
    model: str = "smart-default",
    fast_model: str = "fast-coder",
    fast_base_url: str = "",
    fast_api_key: str = "",
):
    cfg = Config(
        model=model,
        base_url="https://api.primary.test/v1",
        api_key="sk-primary",
        fast_model=fast_model,
        fast_base_url=fast_base_url,
        fast_api_key=fast_api_key,
        code_engine_mode=mode,
        code_engine_workers=workers,
    )
    return SimpleNamespace(
        config=cfg,
        _default_model_name=model,
        _default_base_url=cfg.base_url,
        _default_api_key=cfg.api_key,
    )


def test_settings_roundtrip_code_engine(tmp_path):
    p = tmp_path / "settings.json"
    s = Settings(code_engine_mode="advanced", code_engine_workers=3)
    s.save(p)
    loaded = Settings.load(p)
    assert loaded.code_engine_mode == "advanced"
    assert loaded.code_engine_workers == 3


def test_worker_route_classic_vs_advanced():
    classic_parent = _make_parent(mode="classic")
    assert resolve_worker_route(classic_parent, "ask")[0] == "fast-coder"
    assert resolve_worker_route(classic_parent, "code")[0] == "smart-default"

    adv_parent = _make_parent(mode="advanced")
    assert resolve_worker_route(adv_parent, "ask")[0] == "fast-coder"
    assert resolve_worker_route(adv_parent, "code")[0] == "fast-coder"


def test_worker_route_blocks_cross_provider_key_leak():
    parent = _make_parent(
        mode="advanced",
        fast_model="other-fast",
        fast_base_url="https://api.other-host.test/v1",
        fast_api_key="",
    )
    m, url, key = resolve_worker_route(parent, "code")
    assert (m, url, key) == ("smart-default", "https://api.primary.test/v1", "sk-primary")

    # Localhost without key is allowed (e.g. Ollama)
    local_parent = _make_parent(
        mode="advanced",
        fast_model="qwen2.5-coder",
        fast_base_url="http://127.0.0.1:11434/v1",
        fast_api_key="",
    )
    lm, lurl, lkey = resolve_worker_route(local_parent, "code")
    assert lm == "qwen2.5-coder"
    assert lurl == "http://127.0.0.1:11434/v1"
    assert lkey == ""


def test_preflight_and_limits():
    cfg_classic = Config(code_engine_mode="classic", subtask_limit=4, max_parallel_subtasks=2)
    cfg_adv = Config(code_engine_mode="advanced", code_engine_workers=3, subtask_limit=4)
    assert effective_subtask_limit(cfg_classic) == 4
    assert effective_subtask_limit(cfg_adv) == 8
    assert effective_parallel_workers(cfg_classic) == 2
    assert effective_parallel_workers(cfg_adv) == 3

    assert preflight_subtask_spec(cfg_classic, "code", []) is None
    assert preflight_subtask_spec(cfg_adv, "ask", []) is None
    assert preflight_subtask_spec(cfg_adv, "code", []) is not None
    assert preflight_subtask_spec(cfg_adv, "code", ["app.py"]) is None


def test_verify_worker_writes_syntax(tmp_path):
    ws = Workspace(str(tmp_path))
    (tmp_path / "good.py").write_text("def ok():\n    return 1\n", encoding="utf-8")
    (tmp_path / "bad.py").write_text("def broken(:\n    pass\n", encoding="utf-8")

    ok, errs = verify_worker_writes_syntax(ws, ["good.py"])
    assert ok is True and errs == []

    ok2, errs2 = verify_worker_writes_syntax(ws, ["good.py", "bad.py"])
    assert ok2 is False
    assert len(errs2) == 1 and "bad.py" in errs2[0]


def test_prompts_and_busy_pending_toggle():
    cfg = Config(code_engine_mode="advanced", code_engine_workers=2, fast_model="gemini-2.5-flash")
    assert "Lead Architect" in architect_prompt_block(cfg, "code", child_depth=0)
    assert "Independent Review" in architect_prompt_block(cfg, "code", child_depth=0)
    assert architect_prompt_block(cfg, "code", child_depth=1) == ""
    assert architect_prompt_block(cfg, "ask", child_depth=0) == ""
    assert "Fast Coding Worker" in worker_contract_suffix(cfg, "code")
    assert "Fast Recon Worker" in worker_contract_suffix(cfg, "ask")

    settings = Settings(model="base-m", smart_model="smart-m", fast_model="fast-m")
    agent = SimpleNamespace(
        config=Config(model="base-m", code_engine_mode="classic", code_engine_workers=2),
        _default_model_name="base-m",
    )
    saved = {"n": 0}
    state = SimpleNamespace(
        settings=settings,
        agent=agent,
        busy=True,
        _resolve_routing_creds=lambda _p: ("", ""),
        _save_settings=lambda: saved.__setitem__("n", saved["n"] + 1),
        status=lambda: {"code_engine": status_snapshot(settings, agent, busy=True)},
    )
    res = set_code_engine(state, {"code_engine_mode": "advanced", "code_engine_workers": 3})
    assert saved["n"] == 1
    assert res["code_engine"]["mode"] == "advanced"
    assert res["code_engine"]["pending_apply"] is True
    assert agent.config.code_engine_mode == "classic"

    sync_pending_to_agent(state)
    assert agent.config.code_engine_mode == "advanced"
    assert agent.config.code_engine_workers == 3


def test_advanced_mode_routes_architect_to_smart_tier():
    cfg = Config(
        model="base-m",
        fast_model="fast-m",
        smart_model="smart-m",
        auto_mode=True,
        code_engine_mode="advanced",
    )
    events: list[tuple] = []
    model_obj = SimpleNamespace(model="base-m")
    agent = SimpleNamespace(
        config=cfg,
        mode="assistant",
        model=model_obj,
        _default_model_name="base-m",
        _default_base_url=cfg.base_url,
        _default_model_client=model_obj,
        events=SimpleNamespace(emit=lambda *a, **kw: events.append((a, kw))),
    )
    apply_model_routing(agent, "hello", fresh=True, is_direct_skill=False)
    assert agent.config.model == "smart-m"


def test_doctor_reports_code_engine_mode_and_missing_fast_model(tmp_path):
    import json
    from akatikito.doctor_checks_v26 import check_subagents_runtime

    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "settings.json").write_text(
        json.dumps({"code_engine_mode": "advanced", "code_engine_workers": 3, "fast_model": ""}),
        encoding="utf-8",
    )
    doc = SimpleNamespace(data_dir=data_dir)
    mk = lambda cid, title, status, msg, **kw: {"id": cid, "title": title, "status": status, "message": msg, **kw}
    res = check_subagents_runtime(doc, mk)
    assert res["status"] == "warn"
    assert "Advanced" in res["message"]
    assert res["meta"]["workers"] == 3


def test_session_runner_reports_actual_routed_model_and_provider():
    from akatikito.session_runner import _resolve_actual_model_and_provider

    st = Settings(provider="OpenRouter", model="fast-m", smart_provider="DeepSeek", smart_model="deepseek-reasoner")
    ag = SimpleNamespace(config=Config(model="deepseek-reasoner"), _session_route_tier="smart")
    m, p = _resolve_actual_model_and_provider(ag, st, "fast-m", "OpenRouter")
    assert (m, p) == ("deepseek-reasoner", "DeepSeek")


def test_and_save_provider_key_persists_only_on_success():
    from akatikito.code_engine_orchestrator import test_and_save_provider_key

    st = Settings()
    saved = {"n": 0}
    state = SimpleNamespace(
        settings=st,
        load_models=lambda p, _u, k: {"error": "401"} if k == "bad" else {"models": ["m1", "m2"]},
        _save_settings=lambda: saved.__setitem__("n", saved["n"] + 1),
        status=lambda: {"ok": True},
    )
    bad_res = test_and_save_provider_key(state, {"provider": "OpenAI", "api_key": "bad"})
    assert "error" in bad_res and not st.has_key("OpenAI") and saved["n"] == 0

    ok_res = test_and_save_provider_key(state, {"provider": "OpenAI", "api_key": "sk-good-12345"})
    assert ok_res["ok"] is True and ok_res["models"] == ["m1", "m2"]
    assert st.has_key("OpenAI") and saved["n"] == 1


def test_classic_mode_ignores_stale_fast_model_on_simple_prompt():
    cfg = Config(
        model="primary-chosen-model",
        fast_model="particle-ai/particle-1",
        smart_model="primary-chosen-model",
        auto_mode=True,
        code_engine_mode="classic",
    )
    model_obj = SimpleNamespace(model="primary-chosen-model")
    agent = SimpleNamespace(
        config=cfg,
        mode="ask",
        model=model_obj,
        _default_model_name="primary-chosen-model",
        _default_base_url=cfg.base_url,
        _default_model_client=model_obj,
        events=SimpleNamespace(emit=lambda *a, **kw: None),
    )
    apply_model_routing(agent, "kalispera", fresh=True, is_direct_skill=False)
    assert agent.config.model == "primary-chosen-model"


def test_independent_reviewer_spec_and_verdict_parsing():
    from akatikito.code_engine_orchestrator import build_review_subtask_spec, parse_review_verdict

    spec = build_review_subtask_spec(
        "Πρόσθεσε /btw endpoint",
        ["akatikito/side_question.py", "akatikito/app_api_server.py"],
        verify_summary="2 passed",
    )
    assert spec["mode"] == "ask"
    assert "akatikito/side_question.py" in spec["goal"]
    assert "2 passed" in spec["goal"]
    assert "APPROVE" in spec["goal"]

    ok = parse_review_verdict("APPROVE\nΌλα καθαρά.")
    assert ok == {"approved": True, "verdict": "approve", "issues": []}

    bad = parse_review_verdict("CHANGES_REQUIRED:\n- Λείπει έλεγχος None στο parser\n- Πρόσθεσε test για άδειο input")
    assert bad["approved"] is False
    assert bad["verdict"] == "changes_required"
    assert len(bad["issues"]) == 2
    assert "parser" in bad["issues"][0]
