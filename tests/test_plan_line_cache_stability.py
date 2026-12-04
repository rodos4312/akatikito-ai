"""Regression test: task plan line stays cache-identical across follow-up turns."""
from __future__ import annotations

import copy
from pathlib import Path
from types import SimpleNamespace as NS

from akatikito.agent import Akatikito
from akatikito.config import Config
from akatikito.model import OpenAIModel


def test_task_plan_line_does_not_mutate_prefix_on_follow_up_turn(tmp_path: Path):
    (tmp_path / "billing.py").write_text("def compute_invoice(x):\n    return x * 1.24\n", encoding="utf-8")
    sent = []
    replies = iter(["Η compute_invoice υπολογίζει το ΦΠΑ.", "Έτοιμο."])

    def create(**kwargs):
        sent.append(copy.deepcopy(kwargs))
        msg = NS(content=next(replies), tool_calls=[], reasoning_content="")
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

    agent = Akatikito(str(tmp_path), cfg, model)
    agent.chat("Διόρθωσε το compute_invoice στο billing.py")
    agent.chat("Τέλεια, συνέχισε με έλεγχο.")

    assert len(sent) == 2
    t1_msgs = sent[0]["messages"]
    t2_msgs = sent[1]["messages"]
    # Prefix sent on turn 2 MUST match turn 1 byte-for-byte so KV prompt cache hits!
    assert t2_msgs[:len(t1_msgs)] == t1_msgs
