"""Code Engine Pro Orchestrator: Classic vs Advanced (Hybrid Architect + Fast Workers).

Provides model routing for coding workers, cross-provider key leak protection,
preflight file-claim validation, automatic post-worker syntax verification,
pre-wave checkpointing, and the Boomerang Orchestrator prompt contract.
"""
from __future__ import annotations

import json

from typing import Any

from .editing import check_syntax

CODE_ENGINE_MODES = ("classic", "advanced")
MIN_WORKERS = 1
MAX_WORKERS = 3
DEFAULT_WORKERS = 2
ADVANCED_SUBTASK_LIMIT = 8


def normalize_engine_mode(raw: Any) -> str:
    val = str(raw or "").strip().casefold()
    return val if val in CODE_ENGINE_MODES else "classic"


def normalize_engine_workers(raw: Any) -> int:
    try:
        n = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_WORKERS
    return max(MIN_WORKERS, min(MAX_WORKERS, n))


def is_advanced_engine(config: Any) -> bool:
    return normalize_engine_mode(getattr(config, "code_engine_mode", "classic")) == "advanced"


def effective_subtask_limit(config: Any) -> int:
    cfg_limit = int(getattr(config, "subtask_limit", 4) or 4)
    if is_advanced_engine(config):
        return max(ADVANCED_SUBTASK_LIMIT, cfg_limit)
    return min(4, cfg_limit)


def effective_parallel_workers(config: Any) -> int:
    if is_advanced_engine(config):
        return normalize_engine_workers(getattr(config, "code_engine_workers", DEFAULT_WORKERS))
    return max(1, min(3, int(getattr(config, "max_parallel_subtasks", DEFAULT_WORKERS) or DEFAULT_WORKERS)))


def _is_local_url(url: str) -> bool:
    low = (url or "").casefold()
    return ("127.0.0.1" in low) or ("localhost" in low)


def _resolve_tier_route(cfg: Any, tier: str, default_model: str, default_url: str, default_key: str) -> tuple[str, str, str]:
    """Resolve fast or smart tier route safely without leaking primary provider API keys."""
    model = str(getattr(cfg, f"{tier}_model", "") or "").strip()
    if not model:
        return default_model, default_url, default_key
    url = str(getattr(cfg, f"{tier}_base_url", "") or "").strip()
    key = str(getattr(cfg, f"{tier}_api_key", "") or "").strip()
    is_diff_endpoint = bool(url and url != default_url)
    if is_diff_endpoint and not key and not _is_local_url(url):
        return default_model, default_url, default_key
    target_url = url or default_url
    target_key = key if is_diff_endpoint else (key or default_key)
    return model, target_url, target_key


def resolve_worker_route(parent: Any, mode: str, workload: str = "") -> tuple[str, str, str]:
    """Return (model, base_url, api_key) for a child worker using semantic workload or mode."""
    cfg = parent.config
    default_model = getattr(parent, "_default_model_name", cfg.model)
    default_url = getattr(parent, "_default_base_url", cfg.base_url)
    default_key = getattr(parent, "_default_api_key", cfg.api_key)
    wl = str(workload or "").strip().casefold()
    if wl in ("complex", "review", "architect"):
        return _resolve_tier_route(cfg, "smart", default_model, default_url, default_key)
    if wl in ("routine", "vision", "web"):
        return _resolve_tier_route(cfg, "fast", default_model, default_url, default_key)
    if mode == "ask" or is_advanced_engine(cfg):
        return _resolve_tier_route(cfg, "fast", default_model, default_url, default_key)
    return default_model, default_url, default_key


def preflight_subtask_spec(config: Any, mode: str, raw_files: list[str]) -> str | None:
    """In Advanced mode, require explicit `files` on coding subtasks before spending tokens."""
    if not is_advanced_engine(config):
        return None
    if mode == "ask":
        return None
    cleaned = [str(f).strip() for f in (raw_files or []) if str(f).strip()]
    if not cleaned:
        return "Advanced Code Engine: δήλωσε ρητά τη λίστα `files` για κάθε coding worker."
    return None


def verify_worker_writes_syntax(ws: Any, writes: set[str] | list[str]) -> tuple[bool, list[str]]:
    """Run syntax checks on files written by a worker; returns (all_ok, error_messages)."""
    errors: list[str] = []
    for rel in sorted(writes or ()):
        try:
            target = ws.resolve(rel)
            if not target.is_file():
                continue
            text = target.read_text(encoding="utf-8", errors="replace")
            err = check_syntax(target, text)
            if err:
                errors.append(f"{rel}: {err}")
        except (OSError, ValueError) as exc:
            errors.append(f"{rel}: {exc}")
    return not errors, errors


def maybe_wave_checkpoint(parent: Any, pending: list[dict]) -> None:
    """Create one clean parent checkpoint before a parallel coding wave in Advanced mode."""
    if not is_advanced_engine(parent.config):
        return
    if not any(item.get("mode") != "ask" for item in (pending or ())):
        return
    store = getattr(parent, "checkpoint_store", None)
    if store is None or not hasattr(store, "create"):
        return
    try:
        store.create("code-engine: pre-worker wave")
    except (OSError, RuntimeError, ValueError):
        return


def engine_identity_line(config: Any) -> str:
    """Compact runtime identity line so the agent always knows its active Code Engine & models."""
    primary = str(getattr(config, "model", "") or "unknown").strip()
    if is_advanced_engine(config):
        workers = normalize_engine_workers(getattr(config, "code_engine_workers", DEFAULT_WORKERS))
        fast_m = str(getattr(config, "fast_model", "") or primary).strip()
        return f"Ενεργή μηχανή: Code Engine=Advanced (Architect: {primary} · Workers: {fast_m} x{workers})"
    return f"Ενεργή μηχανή: Code Engine=Classic (Μοντέλο: {primary})"


def architect_prompt_block(config: Any, mode: str, child_depth: int = 0) -> str:
    """Return the Hybrid Architect + Boomerang Orchestrator instructions for the lead agent."""
    if child_depth > 0 or mode == "ask" or not is_advanced_engine(config):
        return ""
    workers = normalize_engine_workers(getattr(config, "code_engine_workers", DEFAULT_WORKERS))
    fast_m = str(getattr(config, "fast_model", "") or "").strip()
    worker_note = f" (μοντέλο βοηθών: {fast_m})" if fast_m else ""
    return (
        f"\nCode Engine — Advanced Mode (Unified Lead Architect + έως {workers} παράλληλοι Fast Workers{worker_note}):\n"
        "- Είσαι ο Lead Architect. Κλιμακώνεις αυτόματα τον τρόπο εκτέλεσης χωρίς να ρωτάς τον χρήστη για mode:\n"
        "- Μικρές/άμεσες αλλαγές (1–2 αρχεία): υλοποίησέ τες απευθείας με παράλληλες κλήσεις για μέγιστη ταχύτητα και μηδέν σπατάλη tokens.\n"
        "- Μεγάλες ή ριψοκίνδυνες αλλαγές πολλών αρχείων: κάλεσε `coding_task(action='start', description=...)` (μέσω `tool_search` αν χρειάζεται) "
        "για εκτέλεση σε απομονωμένο worktree με Impact Graph, Coder ⇄ Reviewer και SHA-256 `apply`/`discard`, ή χώρισε ανεξάρτητα αρχεία:\n"
        "  1. Recon & Plan: αν χρειάζεται διάβασμα πολλών αρχείων, στείλε read-only βοηθούς (mode='ask') να φέρουν σύνοψη. "
        "Καθόρισε ρητά συμβόλαια (paths, function signatures, exports).\n"
        f"  2. Coding Workers (έως {workers} παράλληλα με run_subtasks): μοίρασε ανεξάρτητα, μη-επικαλυπτόμενα αρχεία (`files=[...]`) "
        "με αυτοτελές brief στο `context`. Αν ένα αρχείο εξαρτάται από άλλο, τρέξ' τα σε 2 κύματα.\n"
        "  3. Επίβλεψη & Escalation: έλεγξε το Boomerang summary και το `syntax_ok` κάθε βοηθού. Αν ένας βοηθός αποτύχει, δώσε το πολύ 1 στοχευμένη διόρθωση ή ανάλαβε ο ίδιος.\n"
        "  4. Verify & Complete: επαλήθευσε με tests/checks (χρησιμοποίησε AST `read_symbol`/`replace_symbol` σε μεγάλα αρχεία) "
        "και απάντησε απευθείας καθαρά. Independent Review (`/review`) τρέχει μόνο όταν ζητηθεί ρητά ή με `auto_model_review`."
    )


REVIEW_GOAL_LIMIT = 5800  # κάτω από το όριο των 6000 χαρακτήρων μιας υποεργασίας (agent_subtasks)
REVIEW_PACKET_BUDGET = 4300  # ώστε οδηγία + diff να χωράνε στο όριο χωρίς δεύτερη περικοπή
REVIEW_MAX_STEPS = 4  # χωρίς όριο ο ελεγκτής έκανε έως 100 βήματα και κοβόταν στα 200k tokens χωρίς απάντηση


def build_review_subtask_spec(
    goal: str, changed_files: list[str], verify_summary: str = "", packet: str = ""
) -> dict[str, Any]:
    """Build a MEU-style read-only Independent Reviewer subtask spec for changed files."""
    files = [str(f).strip() for f in (changed_files or []) if str(f).strip()][:12]
    file_list = ", ".join(files) if files else "(τρέξε git_status_diff)"
    verify_note = f"\nΑποτέλεσμα ελέγχων: {verify_summary.strip()[:400]}" if str(verify_summary or "").strip() else ""
    if packet.strip():
        head = (
            f"Independent Code Review για τον στόχο: {str(goal or '').strip()[:300]}\n"
            f"Αλλαγμένα αρχεία: {file_list}{verify_note}\n\n"
            f"Οι αλλαγές είναι έτοιμες παρακάτω ως diff (από την αρχή της δουλειάς). Έχεις το πολύ {REVIEW_MAX_STEPS} βήματα:\n"
            "κρίνε κυρίως από το diff· άνοιξε συγκεκριμένες γραμμές (read_file/search_in_file) μόνο αν κάτι είναι\n"
            "πραγματικά ασαφές, και δώσε την απάντηση το αργότερο στο 3ο βήμα.\n\n"
        )
        tail = (
            "\n\nΈλεγξε: bugs, edge cases, regressions, ασφάλεια, ελλείψεις tests. Μην επεξεργαστείς τίποτα. "
            "Κλείσε ΑΥΣΤΗΡΑ με την πρώτη γραμμή 'APPROVE' ή 'CHANGES_REQUIRED:' ακολουθούμενη από bullets."
        )
        # Η υποεργασία δέχεται έως 6000 χαρακτήρες· με όλο το diff (έως 8000) ο έλεγχος απορριπτόταν πάντα.
        room = max(800, REVIEW_GOAL_LIMIT - len(head) - len(tail))
        body = packet.strip()
        if len(body) > room:
            body = body[: room - 80].rstrip() + "\n… (το diff κόπηκε· ζήτα τις συγκεκριμένες γραμμές που χρειάζεσαι)"
        return {
            "mode": "ask",
            "files": [],
            "goal": head + body + tail,
        }
    return {
        "mode": "ask",
        "files": files,
        "goal": (
            f"Independent Code Review για τον στόχο: {str(goal or '').strip()[:300]}\n"
            f"Αλλαγμένα αρχεία: {file_list}{verify_note}\n"
            "Διάβασε τα αλλαγμένα αρχεία (ή git_status_diff) με φρέσκο μάτι για bugs, edge cases, "
            "regressions, ασφάλεια και ελλείψεις tests. Μην επεξεργαστείς τίποτα. "
            "Κλείσε ΑΥΣΤΗΡΑ με την πρώτη γραμμή 'APPROVE' ή 'CHANGES_REQUIRED:' ακολουθούμενη από bullets."
        ),
    }


def parse_review_verdict(text: str) -> dict[str, Any]:
    """Parse an Independent Reviewer reply into a structured verdict.

    A worker prefix such as ``[model]`` or ``Απάντηση:`` may precede the verdict line; the
    first line that carries a verdict decides, never a later mention inside the analysis.
    """
    raw = str(text or "").strip()
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    verdict_line = ""
    for line in lines[:5]:
        if line.upper().startswith(("APPROVE", "CHANGES_REQUIRED")):
            verdict_line = line
            break
    if verdict_line.upper().startswith("APPROVE") and "CHANGES_REQUIRED" not in verdict_line.upper():
        return {"approved": True, "verdict": "approve", "issues": []}
    issues: list[str] = []
    body = [ln for ln in lines if ln is not verdict_line] if verdict_line else lines
    for ln in body:
        cleaned = ln.lstrip("-*•0123456789.) ").strip()
        if cleaned:
            issues.append(cleaned)
    return {
        "approved": False,
        "verdict": "changes_required",
        "issues": issues or ([raw[:240]] if raw else ["Κενή απάντηση reviewer."]),
    }


def review_answer_text(raw_result: str) -> str:
    """The reviewer's own words.

    ``run_subtask`` returns its bookkeeping row as JSON, and the reply lives in ``summary``.
    Reading the envelope as if it were the answer made an ``APPROVE`` verdict parse as
    ``changes_required`` (first line ``{"id": ...``), blocking work that had passed review.
    """
    text = str(raw_result or "").strip()
    if text.startswith("{"):
        try:
            row = json.loads(text)
        except ValueError:
            row = None
        if isinstance(row, dict):
            summary = str(row.get("summary") or "").strip()
            if summary:
                return summary
    return _extract_subtask_reply(text)


def _extract_subtask_reply(raw_result: str) -> str:
    text = str(raw_result or "").strip()
    if text.startswith("Απάντηση:\n"):
        return text[len("Απάντηση:\n"):].strip()
    marker = "\nΑπάντηση:\n"
    if marker in text:
        return text.split(marker, 1)[1].strip()
    return text


REVIEW_MIN_FILES = 4    # αυτόματος έλεγχος από δεύτερο μοντέλο μόνο σε μεγάλες αλλαγές·
REVIEW_MIN_LINES = 150  # για μικρές ο χρήστης ζητά /review (όπως Meu / Claude Code)


def review_is_worth_it(changed: list[str], packet: str) -> bool:
    """Μια υποεργασία ελέγχου ξαναπληρώνει όλο το system prompt· σε μικρές αλλαγές κοστίζει περισσότερο απ' όσο πιάνει."""
    lines = [ln for ln in str(packet or "").splitlines()
             if ln[:1] in "+-" and not ln.startswith(("+++", "---"))]
    return len(changed or []) >= REVIEW_MIN_FILES or len(lines) >= REVIEW_MIN_LINES or "[κόπηκε" in str(packet or "")


def _model_review(agent: Any, goal: str, changed: list[str], pending: dict, rules_verdict: dict) -> tuple[dict, str]:
    """Έλεγχος από δεύτερο μοντέλο: κλειστός από προεπιλογή (όπως Meu / Claude Code ζητιέται με /review)·
    αν ανοίξει (config.auto_model_review), τρέχει μόνο σε μεγάλες αλλαγές, με όριο βημάτων."""
    if not getattr(agent.config, "auto_model_review", False):
        return rules_verdict, ""
    from .review_packet import build_change_packet
    from .review_rules import merge_review_verdicts

    packet = build_change_packet(agent, changed, budget=REVIEW_PACKET_BUDGET)
    if not review_is_worth_it(changed, packet):
        return rules_verdict, ""
    spec = build_review_subtask_spec(goal, changed, verify_summary=str(pending.get("evidence") or ""), packet=packet)
    raw = agent._run_subtask(spec["goal"], "ask", max_steps=REVIEW_MAX_STEPS, workload="review")
    model_verdict = parse_review_verdict(review_answer_text(raw))
    return merge_review_verdicts(rules_verdict, model_verdict), str(raw or "")[:8000]


def run_independent_review(agent: Any, step: int) -> dict[str, Any]:
    """Run deterministic review rules in every mode; add LLM reviewer subtask only in advanced mode."""
    from .review_rules import evaluate_review_rules
    from .task_scope import task_scopes

    changed = sorted(str(p) for p in (getattr(agent, "_task_writes", set()) or ()) if str(p).strip())
    new_writes = sorted(str(p) for p in (getattr(agent, "_task_new_writes", set()) or ()) if str(p).strip())
    rewrites = sorted(str(p) for p in (getattr(agent, "_task_full_rewrites", set()) or ()) if str(p).strip())
    pending = getattr(agent, "_pending_completion", None) or {}
    goal = str(getattr(agent, "_current_task", "") or "")
    plan = getattr(agent, "_task_plan", None) or {}
    rules_verdict = evaluate_review_rules(
        agent.ws.root,
        changed,
        new_files=new_writes,
        rewritten_files=rewrites,
        goal=goal,
        plan_files=plan.get("files"),
        plan_symbols=plan.get("symbols"),
        plan_confirmed=bool(plan.get("confirmed")),
        task_scopes=task_scopes(agent),
    )
    raw_verdict = ""
    verdict = rules_verdict
    if is_advanced_engine(agent.config):
        verdict, raw_verdict = _model_review(agent, goal, changed, pending, rules_verdict)
    round_num = int(getattr(agent, "_review_rounds", 0) or 0) + 1
    result = {
        "approved": bool(verdict.get("approved")),
        "verdict": str(verdict.get("verdict") or "changes_required"),
        "severity": str(verdict.get("severity") or "FIX"),
        "issues": list(verdict.get("issues") or []),
        "raw_verdict": raw_verdict,
        "round": round_num,
        "files": changed,
        "step": step,
    }
    agent._last_review = result
    agent.events.emit("review", **result)
    return result


def worker_contract_suffix(config: Any, mode: str) -> str:
    if not is_advanced_engine(config):
        return ""
    if mode == "ask":
        return "\nΕίσαι Fast Recon Worker. Επέστρεψε σύντομη, δομημένη σύνοψη με ακριβή paths, γραμμές και σύμβολα."
    return (
        "\nΕίσαι Fast Coding Worker. Τήρησε αυστηρά τα συμβόλαια και τα δηλωμένα `files`. "
        "Επέστρεψε σύντομο Boomerang summary: αρχεία που άλλαξαν, τι υλοποιήθηκε, τυχόν έλεγχοι και εκκρεμότητες."
    )


def apply_code_engine_settings(state: Any, data: dict) -> str | None:
    """Validate and apply code_engine_mode / code_engine_workers to settings & agent."""
    changed = False
    if "code_engine_mode" in data:
        raw_mode = str(data.get("code_engine_mode") or "").strip().casefold()
        if raw_mode not in CODE_ENGINE_MODES:
            return "Μη έγκυρη λειτουργία Code Engine (classic ή advanced)."
        state.settings.code_engine_mode = raw_mode
        changed = True
    if "code_engine_workers" in data:
        try:
            workers = int(data.get("code_engine_workers"))
        except (TypeError, ValueError):
            return "Μη έγκυρος αριθμός βοηθών (1 έως 3)."
        if workers < MIN_WORKERS or workers > MAX_WORKERS:
            return "Οι παράλληλοι βοηθοί πρέπει να είναι από 1 έως 3."
        state.settings.code_engine_workers = workers
        changed = True
    if not changed:
        return None
    if state.agent is not None and not getattr(state, "busy", False):
        state.agent.config.code_engine_mode = state.settings.code_engine_mode
        state.agent.config.code_engine_workers = state.settings.code_engine_workers
        state.agent._session_route_tier = ""
    return None


def _maybe_reconnect_primary(state: Any) -> dict | None:
    if getattr(state, "busy", False) or not hasattr(state, "connect"):
        return None
    target_prov = str(state.settings.smart_provider or state.settings.provider or "").strip()
    target_model = str(state.settings.smart_model or state.settings.model or "").strip()
    proj = str(state.agent.ws.root) if state.agent is not None else str(state.settings.project or "")
    if not (target_prov and target_model and proj):
        return None
    res = state.connect(
        target_prov,
        state.settings.base_url if target_prov == "Custom" else "",
        target_model,
        "",
        proj,
        state.settings.max_steps,
        state.settings.verify_command,
    )
    return res if isinstance(res, dict) and not res.get("error") else None


def set_code_engine(state: Any, data: dict) -> dict:
    """Update Code Engine mode, workers, and optional Architect/Worker/Fallback models."""
    payload = data if isinstance(data, dict) else {}
    err = apply_code_engine_settings(state, payload)
    if err:
        return {"error": err}
    for prefix in ("fast", "smart", "fallback"):
        pk, mk = f"{prefix}_provider", f"{prefix}_model"
        if pk in payload:
            val = str(payload.get(pk) or "").strip()
            setattr(state.settings, pk, val)
            if state.agent is not None and not getattr(state, "busy", False):
                setattr(state.agent.config, pk, val)
                url, key = state._resolve_routing_creds(val)
                setattr(state.agent.config, f"{prefix}_base_url", url)
                setattr(state.agent.config, f"{prefix}_api_key", key)
                state.agent._session_route_tier = ""
        if mk in payload:
            val = str(payload.get(mk) or "").strip()
            setattr(state.settings, mk, val)
            if state.agent is not None and not getattr(state, "busy", False):
                setattr(state.agent.config, mk, val)
                state.agent._session_route_tier = ""
    state._save_settings()
    if payload.get("apply_primary"):
        reconnected = _maybe_reconnect_primary(state)
        if reconnected is not None:
            return reconnected
    return state.status()


def test_and_save_provider_key(state: Any, data: dict) -> dict:
    """Test a provider's API key via load_models and persist it immediately on success."""
    payload = data if isinstance(data, dict) else {}
    provider = str(payload.get("provider") or "").strip()
    base_url = str(payload.get("base_url") or "").strip()
    api_key = str(payload.get("api_key") or "").strip()
    if not provider:
        return {"error": "Επίλεξε πρώτα πάροχο."}
    res = state.load_models(provider, base_url, api_key)
    if not isinstance(res, dict) or res.get("error"):
        return res if isinstance(res, dict) else {"error": "Αποτυχία δοκιμής σύνδεσης."}
    if api_key:
        state.settings.set_key(provider, api_key)
        if base_url and provider == "Custom":
            state.settings.base_url = base_url
        state._save_settings()
    return {"ok": True, "provider": provider, "models": res.get("models", []), "status": state.status()}


def sync_pending_to_agent(state: Any) -> None:
    """Apply any code engine / routing settings changed while busy before the next turn starts."""
    agent = getattr(state, "agent", None)
    if agent is None:
        return
    prev_mode = getattr(agent.config, "code_engine_mode", "classic")
    new_mode = normalize_engine_mode(getattr(state.settings, "code_engine_mode", "classic"))
    agent.config.code_engine_mode = new_mode
    agent.config.code_engine_workers = normalize_engine_workers(getattr(state.settings, "code_engine_workers", DEFAULT_WORKERS))
    if prev_mode != new_mode:
        agent._session_route_tier = ""
    for prefix in ("fast", "smart", "fallback"):
        pv = str(getattr(state.settings, f"{prefix}_provider", "") or "").strip()
        mv = str(getattr(state.settings, f"{prefix}_model", "") or "").strip()
        if getattr(agent.config, f"{prefix}_provider", "") != pv or getattr(agent.config, f"{prefix}_model", "") != mv:
            agent._session_route_tier = ""
        setattr(agent.config, f"{prefix}_provider", pv)
        setattr(agent.config, f"{prefix}_model", mv)
        if hasattr(state, "_resolve_routing_creds"):
            url, key = state._resolve_routing_creds(pv)
            setattr(agent.config, f"{prefix}_base_url", url)
            setattr(agent.config, f"{prefix}_api_key", key)


def _provider_missing_key(settings: Any, provider_name: str) -> bool:
    prov = str(provider_name or "").strip()
    active = str(getattr(settings, "provider", "") or "").strip()
    if not prov or prov == active or "ollama" in prov.casefold():
        return False
    has_key = getattr(settings, "has_key", None)
    return not bool(has_key(prov)) if callable(has_key) else False


def status_snapshot(settings: Any, agent: Any, *, busy: bool = False) -> dict:
    mode = normalize_engine_mode(getattr(settings, "code_engine_mode", "classic"))
    workers = normalize_engine_workers(getattr(settings, "code_engine_workers", DEFAULT_WORKERS))
    active_mode = normalize_engine_mode(getattr(agent.config, "code_engine_mode", mode)) if agent else mode
    active_workers = normalize_engine_workers(getattr(agent.config, "code_engine_workers", workers)) if agent else workers
    base_model = (getattr(agent, "_default_model_name", "") if agent else "") or getattr(settings, "model", "")
    smart_provider = str(getattr(settings, "smart_provider", "") or "").strip()
    smart_model = str(getattr(settings, "smart_model", "") or "").strip()
    fast_model = str(getattr(settings, "fast_model", "") or "").strip()
    fast_provider_raw = str(getattr(settings, "fast_provider", "") or "").strip()
    fallback_provider_raw = str(getattr(settings, "fallback_provider", "") or "").strip()
    fallback_model = str(getattr(settings, "fallback_model", "") or "").strip()
    fast_provider = fast_provider_raw or getattr(settings, "provider", "")
    architect_model = smart_model or base_model
    worker_model = fast_model or base_model
    known = settings.known_providers() if callable(getattr(settings, "known_providers", None)) else []
    configured_providers = [p for p in known if callable(getattr(settings, "has_key", None)) and settings.has_key(p)]
    return {
        "mode": mode,
        "workers": workers,
        "active_mode": active_mode,
        "active_workers": active_workers,
        "pending_apply": bool(busy and (mode != active_mode or workers != active_workers)),
        "architect_model": architect_model,
        "worker_model": worker_model,
        "worker_provider": fast_provider if fast_model else getattr(settings, "provider", ""),
        "has_fast_model": bool(fast_model),
        "smart_missing_key": _provider_missing_key(settings, smart_provider),
        "fast_missing_key": _provider_missing_key(settings, fast_provider_raw),
        "fallback_missing_key": _provider_missing_key(settings, fallback_provider_raw),
        "fallback_provider": fallback_provider_raw,
        "fallback_model": fallback_model,
        "configured_providers": configured_providers,
        "last_review": getattr(agent, "_last_review", None),
        "task_plan": getattr(agent, "_task_plan", None),
    }
