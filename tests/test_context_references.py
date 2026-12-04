"""Tests for inline `@file` context references and KV cache stability."""
from __future__ import annotations

import copy
from pathlib import Path
from types import SimpleNamespace as NS

from akatikito.agent import Akatikito
from akatikito.config import Config
from akatikito.context_references import expand_at_references
from akatikito.model import OpenAIModel


def _capture_model(replies: list[str]):
    sent = []
    it = iter(replies)

    def create(**kwargs):
        sent.append(copy.deepcopy(kwargs))
        msg = NS(content=next(it), tool_calls=[], reasoning_content="")
        usage = NS(prompt_tokens=100, completion_tokens=5, prompt_cache_hit_tokens=80, prompt_cache_miss_tokens=20)
        return NS(choices=[NS(message=msg)], usage=usage)

    cfg = Config(
        model="synthetic-cache-model",
        base_url="https://unit.invalid",
        api_key="synthetic",
        auto_mode=False,
        stream_responses=False,
    )
    model = OpenAIModel.__new__(OpenAIModel)
    model.config = cfg
    model._client = NS(chat=NS(completions=NS(create=create)))
    return cfg, model, sent


def test_expand_at_references_skips_emails_sensitive_and_outside(tmp_path: Path):
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "billing.py").write_text("VAT = 0.24\n", encoding="utf-8")
    (proj / ".env").write_text("SECRET=1234\n", encoding="utf-8")
    (tmp_path / "outside.txt").write_text("OUTSIDE\n", encoding="utf-8")

    class _Ws:
        root = proj

        def resolve(self, rel):
            p = (proj / rel).resolve()
            if proj.resolve() not in p.parents and p != proj.resolve():
                raise PermissionError("outside")
            return p

        def relative(self, p):
            return str(p.relative_to(proj)).replace("\\", "/")

    ws = _Ws()
    out = expand_at_references(ws, "Στείλε στον user@billing.py. Έλεγξε @billing.py, @.env και @../outside.txt.")
    assert "VAT = 0.24" in out
    assert "--- @billing.py ---" in out
    assert "SECRET=1234" not in out
    assert "OUTSIDE" not in out
    assert expand_at_references(ws, "Γεια σου foo@bar.com") == ""


def test_at_reference_expands_in_outbound_prompt_while_history_and_cache_stay_clean(tmp_path: Path):
    (tmp_path / "billing.py").write_text("def tax(x):\n    return x * 0.24\n", encoding="utf-8")
    cfg, model, sent = _capture_model(["Το tax υπολογίζει 24%.", "Έτοιμο."])
    agent = Akatikito(str(tmp_path), cfg, model)

    ans1 = agent.chat("Εξήγησε @billing.py.")
    ans2 = agent.chat("Πόσο θα επιστρέψει για 100;")

    assert ans1 == "Το tax υπολογίζει 24%." and ans2 == "Έτοιμο."
    assert any(m.get("role") == "user" and m.get("content") == "Εξήγησε @billing.py." for m in agent.messages)
    t1_msgs = sent[0]["messages"]
    t2_msgs = sent[1]["messages"]
    assert "return x * 0.24" in str(t1_msgs[-1]["content"])
    # Turn 2 prefix matches Turn 1 byte-for-byte so prompt cache never breaks!
    assert t2_msgs[:len(t1_msgs)] == t1_msgs
