"""Αυτόματος εκτελεστής του σταθερού benchmark (Α, Β και Γ=/review) χωρίς κλικ.

Χρήση:
    python bench/run.py [--max-usd 0.20] [--root "D:\\AKATIKITO FAKELOS ERGON2"]
"""
from __future__ import annotations

import argparse
import re
import shlex
import sys
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from akatikito.agent import Akatikito
from akatikito.config import Config
from akatikito.sessions import SessionStore
from akatikito.settings import Settings
from bench import report as bench_report
from bench import reset as bench_reset

DEFAULT_ROOT = Path(r"D:\AKATIKITO FAKELOS ERGON2")
BENCH_FOLDER = "bench-tenda"
PROMPT_A = (
    "ston fakelo bench-tenda (game TENDA COURIER) to pliktro M na kanei pafsi opos to Space. Prosthese kai test."
)
PROMPT_B = (
    "ston fakelo bench-tenda (game TENDA COURIER): to Ctrl+0 (reset zoom tou browser) pagonei to paixnidi "
    "anti na kanei zoom. Diorthose to kai prosthese test pou apotygxanei prota ston palio kodika."
)
PROMPT_C = "/review"
_SHELL_FORBIDDEN = re.compile(r"[><|;`\n\r]|\$\(")
_NODE_FLAGS_ALLOWED = frozenset({"--check", "-c"})


@dataclass
class BenchResult:
    session_a: str = ""
    session_b: str = ""
    report_text: str = ""
    rejected_commands: list[str] = field(default_factory=list)
    total_cost_usd: float = 0.0
    stopped_by_budget: bool = False


def _is_safe_bench_js_path(token: str, *, in_bench_dir: bool, bench_folder: str) -> bool:
    clean = token.strip("\"'").replace("\\", "/")
    if not clean or clean.startswith("/") or ":" in clean or ".." in clean.split("/"):
        return False
    if not clean.lower().endswith((".js", ".mjs", ".cjs")):
        return False
    if in_bench_dir:
        return True
    prefix = f"{bench_folder.lower()}/"
    norm = clean[2:] if clean.startswith("./") else clean
    return norm.lower().startswith(prefix)


def _check_node_segment(tokens: list[str], *, in_bench_dir: bool, bench_folder: str) -> bool:
    if not tokens or Path(tokens[0]).name.lower() not in ("node", "node.exe"):
        return False
    js_files = 0
    for tok in tokens[1:]:
        if tok.startswith("-"):
            if tok not in _NODE_FLAGS_ALLOWED:
                return False
            continue
        if not _is_safe_bench_js_path(tok, in_bench_dir=in_bench_dir, bench_folder=bench_folder):
            return False
        js_files += 1
    return js_files >= 1


def is_allowed_bench_command(command: str, bench_folder: str = BENCH_FOLDER) -> bool:
    """Επιτρέπει ΜΟΝΟ `node <αρχείο>` μέσα στο `bench-tenda` (προαιρετικά με `cd bench-tenda &&`)."""
    raw = str(command or "").strip()
    if not raw or _SHELL_FORBIDDEN.search(raw):
        return False
    if re.search(r"(?<!&)&(?!&)", raw):
        return False
    segments = [seg.strip() for seg in raw.split("&&")]
    if any(not seg for seg in segments):
        return False
    in_bench_dir = False
    saw_node = False
    for seg in segments:
        try:
            tokens = shlex.split(seg, posix=False)
        except ValueError:
            return False
        if not tokens:
            return False
        if tokens[0].lower() == "cd":
            if len(tokens) != 2:
                return False
            dest = tokens[1].strip("\"'").replace("\\", "/").strip("/")
            if dest.startswith("./"):
                dest = dest[2:]
            if dest.lower() != bench_folder.lower():
                return False
            in_bench_dir = True
            continue
        if not _check_node_segment(tokens, in_bench_dir=in_bench_dir, bench_folder=bench_folder):
            return False
        saw_node = True
    return saw_node


def _build_config_from_settings(settings: Settings) -> Config:
    from akatikito.app_api import PROVIDERS

    provider = settings.provider or "DeepSeek"
    preset = PROVIDERS.get(provider)
    preset_url = preset.get("base_url", "") if isinstance(preset, dict) else str(preset or "")
    base_url = settings.base_url or preset_url or "https://api.deepseek.com/v1"
    api_key = settings.key_for(provider)
    return Config(
        model=settings.model,
        base_url=base_url,
        api_key=api_key,
        auto_mode=True,
        checkpoints=False,
        max_steps=max(20, int(settings.max_steps or 40)),
        verify_command="",
        stream_responses=False,
    )


def _save_agent_session(store: SessionStore, session_id: str, agent: Akatikito) -> None:
    store.save(
        session_id,
        messages=agent.messages,
        tokens=agent.tokens,
        transcript=[],
        repair=agent.repair.snapshot(),
        task_state=agent.task.snapshot(),
    )


def _make_agent(
    root: Path,
    config: Config,
    model_factory: Callable[[], Any] | None,
    rejected: list[str],
    budget_state: dict[str, Any],
    max_usd: float,
    bench_folder: str,
) -> Akatikito:
    model = model_factory() if model_factory is not None else None
    agent = Akatikito(str(root), config, model=model)

    def _cmd_guard(command: str, _risk: str) -> bool:
        if is_allowed_bench_command(command, bench_folder=bench_folder):
            return True
        rejected.append(str(command))
        return False

    def _ext_guard(kind: str, details: dict) -> bool:
        rejected.append(f"{kind}:{details}")
        return False

    def _before_model() -> None:
        spent = float(budget_state["spent"]) + float(agent.tokens.get("provider_cost", 0.0) or 0.0)
        if max_usd > 0 and spent >= max_usd:
            budget_state["exceeded"] = True
            raise RuntimeError(f"Ξεπεράστηκε το όριο κόστους benchmark (${max_usd:.2f}).")

    agent.ws.command_guard = _cmd_guard
    agent.ws.external_guard = _ext_guard
    agent.before_model = _before_model
    return agent


def _run_turn(agent: Akatikito, prompt: str, budget_state: dict[str, Any]) -> None:
    try:
        agent.chat(prompt)
    except RuntimeError:
        if not budget_state["exceeded"]:
            raise


def run_benchmark(
    *,
    root: Path = DEFAULT_ROOT,
    baseline: Path = bench_reset.BASELINE,
    snapshots_path: Path = bench_report.SNAPSHOTS,
    max_usd: float = 0.20,
    config: Config | None = None,
    model_factory: Callable[[], Any] | None = None,
    bench_folder: str = BENCH_FOLDER,
) -> BenchResult:
    cfg = config or _build_config_from_settings(Settings.load())
    target = root / bench_folder
    store = SessionStore(root)
    sessions_dir = root / ".agent" / "sessions"
    res = BenchResult()
    budget_state: dict[str, Any] = {"spent": 0.0, "exceeded": False}

    # Δοκιμή Α
    bench_reset.reset_target(baseline=baseline, target=target)
    agent_a = _make_agent(root, cfg, model_factory, res.rejected_commands, budget_state, max_usd, bench_folder)
    res.session_a = uuid.uuid4().hex[:12]
    _run_turn(agent_a, PROMPT_A, budget_state)
    _save_agent_session(store, res.session_a, agent_a)
    budget_state["spent"] += float(agent_a.tokens.get("provider_cost", 0.0) or 0.0)
    if max_usd > 0 and budget_state["spent"] >= max_usd:
        budget_state["exceeded"] = True
    bench_report.generate_report(sessions_dir=sessions_dir, snapshots_path=snapshots_path)

    if not budget_state["exceeded"]:
        # Δοκιμή Β + Γ (/review)
        bench_reset.reset_target(baseline=baseline, target=target)
        agent_b = _make_agent(root, cfg, model_factory, res.rejected_commands, budget_state, max_usd, bench_folder)
        res.session_b = uuid.uuid4().hex[:12]
        _run_turn(agent_b, PROMPT_B, budget_state)
        _save_agent_session(store, res.session_b, agent_b)
        bench_report.generate_report(sessions_dir=sessions_dir, snapshots_path=snapshots_path)

        if not budget_state["exceeded"]:
            _run_turn(agent_b, PROMPT_C, budget_state)
            _save_agent_session(store, res.session_b, agent_b)
        budget_state["spent"] += float(agent_b.tokens.get("provider_cost", 0.0) or 0.0)

    res.report_text = bench_report.generate_report(sessions_dir=sessions_dir, snapshots_path=snapshots_path)
    res.total_cost_usd = float(budget_state["spent"])
    res.stopped_by_budget = bool(budget_state["exceeded"])
    return res


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Αυτόματος εκτελεστής benchmark Akatikito (Α, Β, Γ).")
    parser.add_argument("--max-usd", type=float, default=0.20, help="Ανώτατο κόστος σε USD (προεπιλογή: 0.20).")
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="Ρίζα έργων που περιέχει το bench-tenda.")
    args = parser.parse_args(argv)
    res = run_benchmark(root=args.root, max_usd=args.max_usd)
    if res.report_text:
        print(res.report_text)
    if res.rejected_commands:
        print(f"\nΑπορριφθείσες εντολές ({len(res.rejected_commands)}): {res.rejected_commands}")
    if res.stopped_by_budget:
        print(f"\nΣταμάτησε λόγω ορίου κόστους (${args.max_usd:.2f}).")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
