"""Συνεχόμενη «σάρωση» ενός αρχείου σε κομμάτια γίνεται «όλο το υπόλοιπο» σε μία κλήση.

Δοκιμή 2026-12-01 (1): αρχείο tests 909 γραμμών διαβάστηκε σε 9 διαδοχικά κομμάτια (470-560, 556-640, 640-700…),
καθένα νέα κλήση με όλο το ιστορικό ξανά. Όπως ο Meu: δεν απαγορεύουμε, διορθώνουμε την κλήση.
Δοκιμή 2026-12-01 (2): η επέκταση σε ΟΠΟΙΟΔΗΠΟΤΕ 3ο κομμάτι έδωσε 54k χαρακτήρες ήδη διαβασμένου κώδικα όταν ο agent
ζήτησε 58 γραμμές σε άλλο σημείο. Άρα: μόνο όταν το κομμάτι συνεχίζει εκεί που τελείωσε το προηγούμενο, και
μετά από τουλάχιστον μία τέτοια συνέχεια ήδη (σάρωση, όχι στοχευμένη ματιά). Μία φορά ανά αρχείο και δουλειά.
"""
from __future__ import annotations

CONTINUATIONS_BEFORE_WIDENING = 1
OVERLAP = 10  # γραμμές επικάλυψης που μετράνε ακόμα ως «συνέχεια»
WIDEN_NOTE = ("\n[Σημείωση: διαβάζεις το ίδιο αρχείο συνεχόμενα σε κομμάτια — δόθηκε όλο το υπόλοιπο σε μία κλήση. "
              "Για ολόκληρο αρχείο: read_file με full=true.]")


def _state(agent) -> dict:
    task = getattr(agent, "_task_started_at", None)
    state = getattr(agent, "_slice_reads", None)
    if not state or state.get("task") != task:
        state = agent._slice_reads = {"task": task, "files": {}, "widened": set()}
    return state


def widen_sliced_read(agent, name: str, args: dict) -> bool:
    """Αν αυτό το read_file συνεχίζει μια σάρωση του ίδιου αρχείου, ζήτα από το start ως το τέλος (full)."""
    if name != "read_file" or args.get("full") or args.get("outline") or args.get("anchor_line") is not None:
        return False
    if args.get("end") is None:
        return False
    try:
        rel = agent.ws.relative(agent.ws.resolve(str(args.get("path") or "")))
        start, end = int(args.get("start") or 1), int(args["end"])
    except (OSError, ValueError, PermissionError, TypeError):
        return False
    state = _state(agent)
    prev = state["files"].get(rel)
    continues = prev is not None and prev["end"] - OVERLAP <= start <= prev["end"] + 1
    chain = prev["chain"] + 1 if continues else 0
    state["files"][rel] = {"end": end, "chain": chain}
    if chain <= CONTINUATIONS_BEFORE_WIDENING or rel in state["widened"]:
        return False
    state["widened"].add(rel)
    args["full"] = True
    args.pop("end", None)
    return True
