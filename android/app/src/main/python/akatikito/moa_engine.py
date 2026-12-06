"""Mixture-of-Agents (`/moa`) parallel proposer ensemble for Akatikito.

When the user prefixes a prompt with `/moa <πρόβλημα>` (or calls `/api/moa`), queries
3 distinct architectural/verification lenses concurrently (using configured `smart_model`,
primary `model`, and `fast_model` routes when available, or role-differentiated calls on
the active model) and injects a synthesized `<moa_ensemble>` brief into the lead agent turn
so the lead agent retains full tool access and execution control.
"""
from __future__ import annotations

import copy
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any

_MOA_RE = re.compile(r"^\s*/moa\b(.*)$", re.I | re.S)

_PROPOSER_ROLES: tuple[tuple[str, str, str], ...] = (
    (
        "Αρχιτεκτονική & Ακρίβεια",
        "smart",
        "Είσαι Σύμβουλος Αρχιτεκτονικής & Edge-Cases. Δώσε συνοπτικά (έως 180 λέξεις) την πιο στιβαρή σχεδίαση, "
        "τους αλγοριθμικούς κανόνες και τις παγίδες/edge-cases που πρέπει να προσεχθούν.",
    ),
    (
        "Απλότητα & Ταχύτητα",
        "primary",
        "Είσαι Σύμβουλος Καθαρού Κώδικα & Απόδοσης. Δώσε συνοπτικά (έως 180 λέξεις) την πιο καθαρή, γρήγορη και "
        "χωρίς περιττή πολυπλοκότητα προσέγγιση υλοποίησης.",
    ),
    (
        "Ασφάλεια & Επαλήθευση",
        "fast",
        "Είσαι Σύμβουλος Επαλήθευσης & Bugs. Δώσε συνοπτικά (έως 180 λέξεις) ποια σημεία σπάνε συνήθως, "
        "τι ελέγχους ασφαλείας χρειάζεται και ποια tests θα αποδείξουν ότι δουλεύει 100%.",
    ),
)


def parse_moa_command(text: str) -> str | None:
    """Return the problem body if `text` starts with `/moa`, else `None`."""
    m = _MOA_RE.match(str(text or ""))
    if not m:
        return None
    return m.group(1).strip()


def _client_for_tier(agent: Any, tier: str):
    if agent is None or getattr(agent, "model", None) is None:
        return None, "none"
    cfg = getattr(agent, "config", None)
    # ScriptedModel or custom test double: reuse directly
    if hasattr(agent.model, "script") or cfg is None:
        return agent.model, str(getattr(cfg, "model", "scripted") or "scripted")
    from .code_engine_orchestrator import resolve_worker_route
    from .model import OpenAIModel

    workload = "complex" if tier == "smart" else ("routine" if tier == "fast" else "")
    m_name, b_url, a_key = resolve_worker_route(agent, "ask", workload=workload)
    if m_name == cfg.model and b_url == cfg.base_url:
        return agent.model, m_name
    sub_cfg = copy.copy(cfg)
    sub_cfg.model = m_name
    sub_cfg.base_url = b_url
    sub_cfg.api_key = a_key
    return OpenAIModel(sub_cfg), m_name


def _query_proposer(agent: Any, label: str, tier: str, sys_prompt: str, problem: str) -> tuple[str, str, str]:
    client, model_name = _client_for_tier(agent, tier)
    if client is None:
        return label, model_name, ""
    msgs = [
        {"role": "system", "content": sys_prompt},
        {"role": "user", "content": problem},
    ]
    try:
        reply, _usage = client.chat(msgs, tools=[])
        text = str(reply.get("content") or "").strip()
        return label, model_name, text[:1200]
    except Exception:  # quality: allow BLE001 — single proposer failure must never abort /moa turn
        return label, model_name, ""


def gather_moa_perspectives(agent: Any, problem: str) -> list[dict[str, str]]:
    """Run the 3 MoA proposer lenses concurrently (or sequentially on ScriptedModel)."""
    clean = str(problem or "").strip()
    if not clean or agent is None:
        return []
    is_scripted = hasattr(getattr(agent, "model", None), "script")
    rows: list[tuple[str, str, str]] = []
    if is_scripted:
        for label, tier, sys_p in _PROPOSER_ROLES[:2]:
            rows.append(_query_proposer(agent, label, tier, sys_p, clean))
    else:
        with ThreadPoolExecutor(max_workers=3, thread_name_prefix="akatikito-moa") as pool:
            futs = [pool.submit(_query_proposer, agent, lbl, tr, sp, clean) for lbl, tr, sp in _PROPOSER_ROLES]
            rows = [f.result() for f in futs]
    return [
        {"lens": lbl, "model": mdl, "proposal": txt}
        for lbl, mdl, txt in rows
        if txt
    ]


def expand_moa_prompt(problem: str, agent: Any = None) -> str:
    """Gather MoA proposer perspectives and build the enriched lead-agent prompt."""
    perspectives = gather_moa_perspectives(agent, problem)
    if not perspectives:
        return (
            f"[MIXTURE-OF-AGENTS /moa] Εξέτασε το πρόβλημα από 3 οπτικές (Αρχιτεκτονική, Απλότητα/Απόδοση, "
            f"Επαλήθευση/Edge-Cases), σύνθεσε τη βέλτιστη λύση και εκτέλεσέ την:\n\n{problem}"
        )
    blocks = "\n\n".join(
        f"### Οπτική {i}: {p['lens']} (`{p['model']}`)\n{p['proposal']}"
        for i, p in enumerate(perspectives, 1)
    )
    return (
        f"{problem}\n\n"
        "<moa_ensemble>\n"
        "Παρακάτω είναι οι ανεξάρτητες αναλύσεις των συμβούλων Mixture-of-Agents. "
        "Κράτα τα δυνατότερα σημεία κάθε οπτικής, απόρριψε τυχόν αντιφάσεις και προχώρα απευθείας στην υλοποίηση/απάντηση:\n\n"
        f"{blocks}\n"
        "</moa_ensemble>"
    )
