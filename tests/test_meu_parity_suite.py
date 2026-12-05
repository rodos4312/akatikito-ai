"""Tests for MEU parity features: Credential Pool + Auto-Recovery, Native Adapters,
Stateful Browser Session + Blind Vault, TTS, /goal Loop, and OpenAI /v1/* + HMAC Webhooks.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import urllib.request
from types import SimpleNamespace

import pytest

from akatikito.config import Config
from akatikito.credential_pool import CREDENTIAL_POOL, parse_key_list
from akatikito.model import OpenAIModel, ScriptedModel
from akatikito.settings import Settings
from akatikito.workspace import Workspace


def test_credential_pool_rotates_keys_and_auto_recovers_before_failure():
    CREDENTIAL_POOL.clear()
    assert parse_key_list("sk-1, sk-2; sk-1\nsk-3") == ["sk-1", "sk-2", "sk-3"]

    s = Settings()
    s.set_key("DeepSeek", "sk-first, sk-second")
    assert s.keys_for("DeepSeek") == ["sk-first", "sk-second"]

    cfg = Config(model="deepseek-chat", base_url="https://api.deepseek.com/v1", api_key="sk-key-one, sk-key-two", model_retry_attempts=1)
    cfg.auto_recover_delays = (0.01,)
    model = OpenAIModel(cfg)

    used_keys: list[str] = []

    class FakeAuthErr(RuntimeError):
        status_code = 401
        response = SimpleNamespace(status_code=401, headers={})

    class FakeTransientErr(RuntimeError):
        status_code = 503
        response = SimpleNamespace(status_code=503, headers={})

    calls = [0]

    def fake_create(**_kw):
        calls[0] += 1
        cur = model._active_api_key
        used_keys.append(cur)
        if cur == "sk-key-one":
            raise FakeAuthErr("bad first key")
        if calls[0] == 2:
            raise FakeTransientErr("upstream 503")
        msg = SimpleNamespace(content="Recovered response", tool_calls=[], reasoning_content=None)
        usage = SimpleNamespace(prompt_tokens=10, completion_tokens=5, prompt_tokens_details=None)
        return SimpleNamespace(choices=[SimpleNamespace(message=msg)], usage=usage)

    model._client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=fake_create)))
    # Preserve fake client across key rotation for offline test verification.
    orig_rotate = model._rotate_pool_key

    def test_rotate(exc, rotated_count):
        ok = orig_rotate(exc, rotated_count)
        if ok:
            model._client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=fake_create)))
        return ok

    model._rotate_pool_key = test_rotate
    reply, _usage = model.chat([{"role": "user", "content": "hi"}])
    assert reply["content"] == "Recovered response"
    assert used_keys[0] == "sk-key-one" and "sk-key-two" in used_keys


def test_native_adapters_detect_and_translate_anthropic_gemini_codex(monkeypatch):
    from akatikito import model_adapters as ma

    assert ma.detect_protocol(Config(base_url="https://api.anthropic.com/v1")) == "anthropic"
    assert ma.detect_protocol(Config(base_url="https://generativelanguage.googleapis.com/v1beta")) == "gemini"
    assert ma.detect_protocol(Config(base_url="https://generativelanguage.googleapis.com/v1beta/openai")) == "openai"
    assert ma.detect_protocol(Config(base_url="https://api.openai.com/v1/responses")) == "codex"
    assert ma.detect_protocol(Config(base_url="https://api.deepseek.com/v1")) == "openai"

    seen: list[tuple[str, dict, dict]] = []

    def fake_post(url, headers, payload, timeout):
        seen.append((url, headers, payload))
        if "/messages" in url:
            return {
                "content": [
                    {"type": "thinking", "thinking": "Checking...", "signature": "sig_abc"},
                    {"type": "tool_use", "id": "tu_1", "name": "read_file", "input": {"path": "a.py"}},
                ],
                "usage": {"input_tokens": 12, "output_tokens": 6, "cache_read_input_tokens": 4},
            }
        if "generateContent" in url:
            return {
                "candidates": [{"content": {"parts": [{"text": "Gemini OK"}]}}],
                "usageMetadata": {"promptTokenCount": 8, "candidatesTokenCount": 3},
            }
        return {
            "output": [{"type": "message", "content": [{"type": "output_text", "text": "Codex OK"}]}],
            "usage": {"input_tokens": 9, "output_tokens": 4},
        }

    monkeypatch.setattr(ma, "_post_adapter_json", fake_post)

    ant_cfg = Config(model="claude-sonnet-4-20250514", base_url="https://api.anthropic.com/v1", api_key="sk-ant", reasoning_effort="low")
    ant_model = OpenAIModel(ant_cfg)
    assert ant_model.preserves_tool_reasoning is True
    r_ant, u_ant = ant_model.chat([{"role": "system", "content": "sys"}, {"role": "user", "content": "read"}])
    assert r_ant["tool_calls"][0]["name"] == "read_file"
    assert r_ant["thinking_signature"] == "sig_abc" and u_ant["cache_hit_tokens"] == 4

    gem_cfg = Config(model="gemini-2.5-flash", base_url="https://generativelanguage.googleapis.com/v1beta", api_key="gem-key")
    r_gem, _ = OpenAIModel(gem_cfg).chat([{"role": "user", "content": "hello"}])
    assert r_gem["content"] == "Gemini OK"
    assert seen[-1][1].get("x-goog-api-key") == "gem-key"

    cod_cfg = Config(model="gpt-5-codex", base_url="https://api.openai.com/v1/responses", api_key="sk-codex")
    r_cod, _ = OpenAIModel(cod_cfg).chat([{"role": "user", "content": "code"}])
    assert r_cod["content"] == "Codex OK"


def test_browser_vault_and_stateful_session_keep_secrets_blind(tmp_path, monkeypatch):
    from akatikito import browser_sessions as bs
    from akatikito import browser_vault as bv

    monkeypatch.setenv("AKATIKITO_VAULT_FILE", str(tmp_path / "vault.json"))
    ws = Workspace(tmp_path)

    save_msg = bv.browser_vault_tool(
        ws, "save", entry_id="gh1", domain="github.com", label="GitHub", username="rodos4312", secret="SuperSecretPass!99"
    )
    assert "SuperSecretPass!99" not in save_msg
    listed = bv.browser_vault_tool(ws, "list")
    assert "github.com" in listed and "SuperSecretPass!99" not in listed
    assert bv.domain_matches("github.com", "https://github.com/login") is True
    assert bv.domain_matches("github.com", "https://evil-github.com/login") is False
    assert bv.domain_matches("github.com", "http://github.com/login") is False

    # SSRF guard on browser_session open
    with pytest.raises(PermissionError):
        bs.browser_session_tool(ws, "open", url="http://127.0.0.1:8080/admin")

    # Mock live session DOM actions + fill_secret
    typed_values: list[str] = []
    fake_cdp = SimpleNamespace(
        deadline=0.0,
        command=lambda method, params=None, session=True: {
            "result": {
                "value": json.dumps({
                    "url": "https://github.com/login",
                    "title": "Sign in",
                    "text": "Username Password",
                    "refs": {"@e1": '[data-ak-ref="@e1"]'},
                    "interactive": ['@e1 <input type=password> Password'],
                })
            }
        },
    )
    fake_sess = SimpleNamespace(
        session_id="default", url="https://github.com/login", title="Sign in", refs={"@e1": '[data-ak-ref="@e1"]'},
        cdp=fake_cdp, last_used=9999999999.0,
    )
    monkeypatch.setattr(bs.SESSION_MANAGER, "get", lambda _sid: fake_sess)
    monkeypatch.setattr(bs, "run_cdp_actions", lambda _cdp, steps, _s, _d: (typed_values.append(steps[0].get("value", "")) or [{"ok": True}]))

    res = bs.browser_session_tool(ws, "fill_secret", ref="@e1", vault_id="gh1")
    assert "SuperSecretPass!99" not in res
    assert typed_values == ["SuperSecretPass!99"]

    fake_sess.url = "https://phishing.example.org/login"
    with pytest.raises(PermissionError):
        bs.browser_session_tool(ws, "fill_secret", ref="@e1", vault_id="gh1")


def test_tts_tool_synthesizes_audio_and_guards_paths(tmp_path, monkeypatch):
    from akatikito.tts_tools import text_to_speech_tool

    ws = Workspace(tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-tts-test")
    monkeypatch.setattr("akatikito.tts_tools._synthesize_openai_audio", lambda *_a: b"ID3fake-mp3-bytes")
    out = text_to_speech_tool(ws, "Καλημέρα Akatikito", output_path="media/hello.mp3", voice="nova")
    assert "ΕΓΙΝΕ" in out and (tmp_path / "media" / "hello.mp3").read_bytes() == b"ID3fake-mp3-bytes"

    if os.name == "nt":
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        out_wav = text_to_speech_tool(ws, "Test one two", output_path="media/offline.wav")
        assert "windows-sapi-offline" in out_wav
        assert (tmp_path / "media" / "offline.wav").read_bytes()[:4] == b"RIFF"


def test_goal_loop_and_openai_v1_and_hmac_webhook(tmp_path, monkeypatch):
    from akatikito.agent import Akatikito
    from akatikito.app_api import AppState
    from akatikito.app_api_server import start_server
    from akatikito.goal_runner import parse_goal_command, run_goal_loop
    from akatikito.slash_commands import expand_prompt_slash_command

    parsed = parse_goal_command('/goal build module --verify "python -c pass" --max-rounds 3')
    assert parsed == {"goal": "build module", "verify": "python -c pass", "max_rounds": 3}

    agent = Akatikito(str(tmp_path), Config(api_key="sk-test"), ScriptedModel([{"content": "done1"}, {"content": "done2"}]))
    expanded, ok = expand_prompt_slash_command('/goal ship it --verify "python -V"', agent)
    assert ok and "ship it" in expanded and agent.config.verify_command == "python -V"

    attempts = [0]

    def fake_dispatch(_ws, _name, _args):
        attempts[0] += 1
        return "returncode=1\nfail" if attempts[0] == 1 else "returncode=0\nok"

    monkeypatch.setattr("akatikito.goal_runner.dispatch", fake_dispatch)
    res = run_goal_loop(agent, '/goal fix test --verify "pytest" --max-rounds 3')
    assert res["verified"] is True and res["rounds"] == 2

    state = AppState()
    state.connect(provider="DeepSeek", base_url="", model="deepseek-chat", api_key="sk-test", project=str(tmp_path), max_steps=10, verify="")
    state.agent.model = ScriptedModel([{"content": "OpenAI bridge OK"}])
    url, srv = start_server(state)
    import threading
    srv_thread = threading.Thread(target=srv.serve_forever, daemon=True)
    srv_thread.start()
    monkeypatch.setenv("AKATIKITO_WEBHOOK_SECRET", "whsec_test_123")
    try:
        mreq = urllib.request.Request(f"{url}/v1/models", headers={"Authorization": f"Bearer {srv.auth_token}"})
        with urllib.request.urlopen(mreq, timeout=5) as mr:
            mbody = json.loads(mr.read().decode("utf-8"))
        assert mbody["object"] == "list" and any(m["id"] == "deepseek-chat" for m in mbody["data"])

        # Standard /api/* routes must still reject Authorization: Bearer (require X-Akatikito-Token)
        with pytest.raises(urllib.error.HTTPError) as denied:
            urllib.request.urlopen(urllib.request.Request(f"{url}/api/status", headers={"Authorization": f"Bearer {srv.auth_token}"}), timeout=5)
        assert denied.value.code == 403

        req = urllib.request.Request(
            f"{url}/v1/chat/completions",
            data=json.dumps({"model": "deepseek-chat", "messages": [{"role": "user", "content": "hi"}]}).encode("utf-8"),
            headers={"Authorization": f"Bearer {srv.auth_token}", "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=5) as r:
            body = json.loads(r.read().decode("utf-8"))
        assert body["object"] == "chat.completion"
        assert body["choices"][0]["message"]["content"] == "OpenAI bridge OK"

        wh_payload = json.dumps({"source": "github", "event": "push", "message": "main updated"}).encode("utf-8")
        sig = "sha256=" + hmac.new(b"whsec_test_123", wh_payload, hashlib.sha256).hexdigest()
        wh_req = urllib.request.Request(
            f"{url}/api/webhook",
            data=wh_payload,
            headers={"X-Akatikito-Signature": sig, "X-Akatikito-Delivery": "deliv-1", "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(wh_req, timeout=5) as wr:
            wh_res = json.loads(wr.read().decode("utf-8"))
        assert wh_res["ok"] is True and wh_res["source"] == "github"

        # Replay of identical delivery ID must be rejected (403)
        with pytest.raises(urllib.error.HTTPError) as err_info:
            urllib.request.urlopen(wh_req, timeout=5)
        assert err_info.value.code == 403
    finally:
        srv.shutdown()
        srv.server_close()
        srv_thread.join(timeout=2)
