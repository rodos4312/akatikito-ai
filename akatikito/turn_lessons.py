"""Μια γνώση που βρέθηκε και δούλεψε δεν χάνεται: γίνεται skill του project.

Το akatikito ήδη γράφει πρόχειρα script και τρέχει εντολές· ό,τι πετυχαίνει ζει μόνο
μέσα στη συζήτηση. Εδώ, στο τέλος του γύρου, διαβάζουμε τι έγινε πραγματικά
(αρχεία που γράφτηκαν + εντολή που πέτυχε) και το κρατάμε ως συνταγή στο
`<project>/.akatikito/skills/<όνομα>.md` — ορατή στα Skills του έργου, με ιστορικό
και δυνατότητα διαγραφής.

Κανόνες:
- Γράφεται μόνο όταν υπάρχει **απόδειξη επιτυχίας** (returncode=0 ή «ΕΓΙΝΕ»), όχι όποτε «κάτι έγινε».
- Καμία διπλή εγγραφή: αν η συνταγή υπάρχει, προστίθεται βήμα με ημερομηνία.
- Αποτυχημένες εντολές που διορθώθηκαν κρατιούνται ως σημείωση (παγίδα).
- Ποτέ δεν σπάει τον γύρο: κάθε σφάλμα εδώ είναι σιωπηλό για τον agent.
"""
from __future__ import annotations

import re
import time
import unicodedata
from pathlib import Path

_GREEK = str.maketrans({
    "α": "a", "β": "v", "γ": "g", "δ": "d", "ε": "e", "ζ": "z", "η": "i", "θ": "th",
    "ι": "i", "κ": "k", "λ": "l", "μ": "m", "ν": "n", "ξ": "x", "ο": "o", "π": "p", "ρ": "r",
    "σ": "s", "ς": "s", "τ": "t", "υ": "y", "φ": "f", "χ": "ch", "ψ": "ps", "ω": "o",
    "ά": "a", "έ": "e", "ή": "i", "ί": "i", "ό": "o", "ύ": "y", "ώ": "o", "ϊ": "i", "ϋ": "y",
})
MAX_STEPS = 8


def _slug(text: str) -> str:
    norm = unicodedata.normalize("NFD", str(text or "").lower().translate(_GREEK))
    norm = "".join(c for c in norm if not unicodedata.combining(c))
    words = re.findall(r"[a-z0-9]+", norm)[:4]
    slug = "-".join(words)[:48].strip("-")
    return slug if len(slug) >= 2 else "project-recipe"


def _name_of(call: dict) -> str:
    return str(((call or {}).get("function") or {}).get("name") or "")


def _args_of(call: dict):
    import json

    raw = ((call or {}).get("function") or {}).get("arguments")
    if isinstance(raw, dict):
        return raw
    try:
        return json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}


def _turn_slice(messages: list) -> list:
    """Μόνο ο τελευταίος γύρος: από το τελευταίο μήνυμα χρήστη και μετά."""
    rows = [m for m in (messages or []) if isinstance(m, dict)]
    start = 0
    for index, row in enumerate(rows):
        if row.get("role") == "user":
            start = index
    return rows[start:]


def _collect(rows: list) -> dict:
    written: list[str] = []
    commands: list[str] = []
    failures: list[str] = []
    results = [r for r in rows if r.get("role") == "tool"]
    for row in rows:
        for call in row.get("tool_calls") or []:
            name = _name_of(call)
            args = _args_of(call)
            if name in ("write_file", "edit_file") and isinstance(args.get("path"), str):
                written.append(args["path"])
            elif name == "run_command" and isinstance(args.get("command"), str):
                commands.append(args["command"].strip())
    for row in results:
        text = str(row.get("content") or "")
        if row.get("name") == "run_command":
            if re.match(r"^returncode=0(\s|$)", text):
                continue
            if re.match(r"^returncode=[1-9]", text):
                failures.append(text.splitlines()[0][:120])
    success = any(re.match(r"^returncode=0(\s|$)", str(r.get("content") or ""))
                  for r in results if r.get("name") == "run_command")
    return {"written": list(dict.fromkeys(written)), "commands": list(dict.fromkeys(commands)),
            "failures": failures, "success": success}


def _runnable(files: list[str]) -> list[str]:
    """Αρχεία που μπορούν να τρέξουν ξανά ως script συνταγής."""
    return [f for f in files if str(f).lower().endswith((".py", ".js", ".mjs"))]


def build_lesson(rows: list) -> dict | None:
    """Επιστρέφει {name, description, steps, notes} ή None όταν δεν υπάρχει αποδεδειγμένη γνώση."""
    facts = _collect(rows)
    if not facts["written"] or not facts["success"]:
        return None
    files = facts["written"][:5]
    dirs = [Path(p).parts[0] for p in files if len(Path(p).parts) > 1]
    topic = dirs[0] if dirs and len(set(dirs)) == 1 else Path(files[0]).stem
    steps = [f"Δημιουργήθηκε/ενημερώθηκε το `{p}`." for p in files]
    for command in facts["commands"][:3]:
        steps.append(f"Εκτελέστηκε `{command}` και πέτυχε.")
    notes = [f"Παγίδα: η εντολή απέτυχε πρώτα — {f}" for f in facts["failures"][:2]]
    return {
        "name": _slug(topic) + "-setup",
        "description": f"Τι δούλεψε για «{topic}»: {len(files)} αρχεία και {len(facts['commands'])} εντολή/ές.",
        "steps": steps[:MAX_STEPS],
        "notes": notes,
    }


def capture(agent, *, scope: str = "project") -> dict | None:
    """Γράφει τη γνώση του γύρου ως skill. Επιστρέφει {'name':…, 'path':…} ή None."""
    try:
        from .skills import Skills

        lesson = build_lesson(_turn_slice(getattr(agent, "messages", [])))
        if not lesson:
            return None
        rows = _turn_slice(getattr(agent, "messages", []))
        facts = _collect(rows)
        skills = Skills(Path(agent.ws.root))
        existing = skills.project_skill_exists(lesson["name"]) if hasattr(skills, "project_skill_exists") else False
        if existing:
            skills.patch(lesson["name"], add_steps=[f"[{time.strftime('%d/%m')}] " + lesson["steps"][0]],
                         add_notes=lesson["notes"])
        else:
            skills.save_owner_skill(
                lesson["name"], lesson["description"], lesson["steps"], scope=scope,
                category="project", notes=lesson["notes"],
                required_tools=["run_command", "run_skill_script"],
            )
        # Ό,τι έτρεξε και δούλεψε κρατιέται ως script της συνταγής — γνώση που εκτελείται.
        copied = []
        for rel in _runnable(facts["written"])[:3]:
            try:
                from .skill_scripts import save_script

                copied.append(save_script(Path(agent.ws.root), lesson["name"],
                                          Path(agent.ws.root) / rel).name)
            except Exception:  # quality: allow BLE001 — ένα script που δεν αποθηκεύεται δεν ακυρώνει το μάθημα
                continue
        return {"name": lesson["name"], "description": lesson["description"], "scripts": copied}
    except Exception:  # quality: allow BLE001 — η καταγραφή μαθήματος είναι προαιρετική
        return None
