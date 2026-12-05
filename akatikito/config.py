"""Ρυθμίσεις του Akatikito."""

from __future__ import annotations

import os
from dataclasses import dataclass

# Ενιαία σημεία αλήθειας για τα όρια της παρτίδας (τα μοιράζονται Config και Settings).
DEFAULT_MAX_STEPS = 50
DEFAULT_MAX_STEPS_CEILING = 200
DEFAULT_TURN_BUDGET_SECONDS = 600


@dataclass
class Config:
    # Μοντέλο (OpenAI-compatible: DeepSeek, OpenRouter, Ollama, ...)
    model: str = os.getenv("AKATIKITO_MODEL", "deepseek-chat")
    fast_provider: str = ""
    fast_model: str = ""   # Προαιρετικό οικονομικό/γρήγορο μοντέλο για απλές εργασίες (Auto routing)
    fast_base_url: str = ""
    fast_api_key: str = ""
    smart_provider: str = ""
    smart_model: str = ""  # Προαιρετικό ισχυρό μοντέλο για δύσκολες/reasoning εργασίες
    smart_base_url: str = ""
    smart_api_key: str = ""
    fallback_provider: str = ""
    fallback_model: str = ""  # Ρητά ορισμένος εναλλακτικός πάροχος/μοντέλο μόνο σε βλάβη (PRO-PLAN B3)
    fallback_base_url: str = ""
    fallback_api_key: str = ""
    base_url: str = os.getenv("AKATIKITO_BASE_URL", "https://api.deepseek.com/v1")
    api_key: str = os.getenv("AKATIKITO_API_KEY", "")
    temperature: float = 0.0
    reasoning_effort: str = ""  # "", "low", "medium", "high"

    # Όρια ασφαλείας
    hard_step_ceiling: int = 400  # εσωτερικό ταβάνι ασφαλείας, ΔΕΝ είναι ρύθμιση χρήστη
    no_progress_steps: int = 12  # σταματάει αν περάσουν N βήματα χωρίς πρόοδο (0=off)
    max_steps: int = DEFAULT_MAX_STEPS  # deprecated: kept for legacy settings.json compatibility
    max_steps_ceiling: int = DEFAULT_MAX_STEPS_CEILING  # deprecated: kept for legacy settings.json compatibility
    turn_budget_seconds: int = DEFAULT_TURN_BUDGET_SECONDS  # 10m wall-clock turn deadline with 85% wrap-up nudge (0=off)
    max_retries: int = 5
    command_timeout: int = 120
    parallel_tool_workers: int = 4  # independent reads only; writes/commands are barriers
    stream_responses: bool = True
    model_stream_timeout: float = 90.0
    max_output_chars: int = 12000

    # Σύνθεση system prompt: μη-περικοπτόμενα τμήματα (κανόνες, προτιμήσεις,
    # mode, runtime) μπαίνουν πάντα ολόκληρα· οι μνήμες κόβονται στο υπόλοιπο budget.
    system_prompt_budget: int = 11500
    memory_excerpt_overhead: int = 220
    # Κεντρική μνήμη (MEMORY-PLAN): προφίλ + μνήμες ως κατάσταση εφαρμογής, ανάκληση όταν δεν χωρούν όλες.
    # False = ακριβώς η παλιά συμπεριφορά (αποσπάσματα από MEMORY.md / profile.json).
    memory_recall: bool = True
    memory_core_chars: int = 4000  # same ceiling the legacy profile excerpt had
    memory_recall_chars: int = 3000

    # Περιορισμένη προβολή προς το μοντέλο, με πλήρες τοπικό ιστορικό.
    context_economy: bool = True
    auto_compact: bool = True
    auto_compact_threshold: float = 0.50
    context_active_max_bytes: int = 0  # deprecated: kept for legacy callers; auto_compact_threshold is primary
    context_max_chars: int = 36000
    context_recent_groups: int = 4
    repo_map: bool = True
    repo_map_max_chars: int = 6000  # 12000 was measured worse: 1/5 fixes vs 5/5, twice the calls; a fuller map distracted the model
    repo_map_time_limit: float = 1.0
    search_time_limit: float = 2.0  # wall-clock budget for one search_project scan

    # Retry ρυθμίσεις για κλήσεις μοντέλου
    model_retry_attempts: int = 3
    model_retry_delay: float = 1.0
    notes_folder: str = ""
    email_account_path: str = ""
    model_retry_backoff: float = 2.0

    # Αυτόματη επιλογή λειτουργίας (ask / architect / code / debug) από την εργασία
    auto_mode: bool = True

    # Αυτόματος έλεγχος μετά από αλλαγή (π.χ. "python -m pytest -q")
    verify_command: str = ""

    subtask_limit: int = 4
    subtask_max_steps: int = 0  # 0: token-governed (no tight step cap; safety net = 100)
    subtask_token_limit: int = 200000
    # Αυτόματος έλεγχος από δεύτερο μοντέλο μετά από κάθε μεγάλη αλλαγή· κλειστός από προεπιλογή (ζητιέται με /review).
    auto_model_review: bool = False
    subtask_total_token_limit: int = 500000
    max_parallel_subtasks: int = 2
    code_engine_mode: str = "advanced"  # "classic" | "advanced" (Hybrid Architect + Fast Workers)
    code_engine_workers: int = 3       # 1..3 parallel fast workers in advanced mode
    subtask_grace_seconds: float = 5.0
    supports_vision: bool = False
    checkpoints: bool = False  # Desktop enables it; library callers can opt in.

    # Γλώσσα απαντήσεων & διεπαφής (el, en, ru, de, es, fr)
    language: str = "greek"
    ui_language: str = "el"
