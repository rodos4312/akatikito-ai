"""Autonomous `/goal` verification loop runner and slash parser."""
from __future__ import annotations

import re
from typing import Any

from .tools import dispatch

_GOAL_RE = re.compile(r"^\s*/goal\b(.*)$", re.I | re.S)


def parse_goal_command(text: str) -> dict[str, Any] | None:
    """Parse `/goal <goal> [--verify \"<cmd>\"] [--max-rounds N]`, or None."""
    m = _GOAL_RE.match(str(text or ""))
    if not m:
        return None
    rest = m.group(1).strip()
    verify_cmd = ""
    max_rounds = 4

    mv = re.search(r'--verify\s+(?:"([^"]+)"|\'([^\']+)\'|(\S+))', rest)
    if mv:
        verify_cmd = next(g for g in mv.groups() if g is not None).strip()
        rest = (rest[: mv.start()] + " " + rest[mv.end() :]).strip()

    mr = re.search(r"--max-rounds\s+(\d+)", rest)
    if mr:
        max_rounds = max(1, min(8, int(mr.group(1))))
        rest = (rest[: mr.start()] + " " + rest[mr.end() :]).strip()

    return {"goal": rest, "verify": verify_cmd, "max_rounds": max_rounds}


def run_goal_loop(agent: Any, raw_text: str) -> dict[str, Any]:
    """Run autonomous goal rounds until `verify` passes with returncode=0 or stop/limit."""
    parsed = parse_goal_command(raw_text)
    if parsed is None or not parsed["goal"]:
        return {"error": "Δώσε στόχο μετά το /goal (π.χ. `/goal φτιάξε το parser --verify \"python -m pytest -q\"`)."}

    goal = parsed["goal"]
    verify_cmd = parsed["verify"] or str(getattr(agent.config, "verify_command", "") or "").strip()
    max_rounds = int(parsed["max_rounds"])
    if verify_cmd:
        agent.config.verify_command = verify_cmd

    rounds_done = 0
    last_answer = ""
    last_verify = ""
    passed = False

    prompt = (
        f"[ΑΥΤΟΝΟΜΟΣ ΣΤΟΧΟΣ /goal] {goal}\n"
        + (f"Υποχρεωτική επαλήθευση πριν ολοκληρώσεις: `{verify_cmd}`." if verify_cmd else "Ολοκλήρωσε και επαλήθευσε το αποτέλεσμα.")
    )

    for round_idx in range(1, max_rounds + 1):
        if getattr(agent, "_stop", False):
            break
        rounds_done = round_idx
        last_answer = agent.chat(prompt, internal=(round_idx > 1))
        if not verify_cmd:
            passed = True
            break
        last_verify = dispatch(agent.ws, "run_command", {"command": verify_cmd})
        if last_verify.startswith("returncode=0"):
            passed = True
            break
        prompt = (
            f"[ΣΥΝΕΧΕΙΑ /goal · γύρος {round_idx + 1}/{max_rounds}] Η επαλήθευση `{verify_cmd}` απέτυχε:\n"
            f"{last_verify[:2000]}\nΔιόρθωσε τη ρίζα και επαλήθευσε ξανά."
        )

    return {
        "ok": True,
        "goal": goal,
        "verify": verify_cmd,
        "rounds": rounds_done,
        "verified": passed,
        "answer": last_answer,
        "verify_output": last_verify[:1500],
    }
