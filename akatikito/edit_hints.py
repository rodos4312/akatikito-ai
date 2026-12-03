"""Μηνύματα για αλλαγές αρχείων που δεν εφαρμόστηκαν: τι έφταιξε και τι να γίνει μετά."""
from __future__ import annotations


SAFER_ROUTE = (
    " Αντί για ξανά edit_file με search/replace: για αλλαγή μέσα σε συνάρτηση χρησιμοποίησε "
    "replace_symbol(path, symbol, new_code) με ολόκληρη τη ΝΕΑ συνάρτηση· αλλιώς edit_file με diff_text "
    "(<<<<<<< SEARCH, το παλιό, =======, το νέο, >>>>>>> REPLACE), ώστε να γράφεις πρώτα το παλιό και μετά το νέο."
)


def noop_hint(edits) -> str:
    """Στη δοκιμή 2026-12-01 το 54% των εγγραφών απέτυχε έτσι: το μοντέλο έγραφε το παλιό κείμενο και στα δύο πεδία."""
    same=[i for i,e in enumerate(edits or [],1) if isinstance(e,dict) and e.get("search") is not None and e.get("search")==e.get("replace")]
    if same and len(same)==len(edits or []):
        return " Όλα τα «replace» είναι αντίγραφα του «search»: έγραψες το παλιό κείμενο και στα δύο."+SAFER_ROUTE
    if same:return f" Στις αλλαγές {same} το «replace» είναι ίδιο με το «search»· γράψε στο «replace» το νέο κείμενο."
    return " Το αρχείο έχει ήδη αυτό το περιεχόμενο· μην το ξαναστείλεις, προχώρα στον έλεγχο."


def _noop_context_snippet(target, edits) -> str:
    """Όταν search == replace υπάρχει αυτούσιο στο αρχείο, δείξε 5 γραμμές γύρω από το σημείο."""
    needle = next(
        (str(e.get("search") or "") for e in (edits or []) if isinstance(e, dict) and e.get("search") and e.get("search") == e.get("replace")),
        "",
    )
    if not needle or not target or not hasattr(target, "read_text"):
        return ""
    try:
        text = target.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    pos = text.find(needle)
    if pos < 0:
        return ""
    lines = text.splitlines()
    hit_line = text[:pos].count("\n")
    lo = max(0, hit_line - 2)
    hi = min(len(lines), lo + 5)
    lo = max(0, hi - 5)
    body = "\n".join(f"  {i + 1}: {lines[i]}" for i in range(lo, hi))
    return f"\nΤρέχον περιβάλλον ({target.name}:{lo + 1}-{hi}):\n{body}"


def noop_message(ws, target, edits) -> str:
    """Η 2η συνεχόμενη αλλαγή χωρίς αποτέλεσμα στο ίδιο αρχείο γίνεται ΑΠΟΡΡΙΨΗ, ώστε να μετρά ως επανάληψη."""
    streak=ws.__dict__.setdefault("_noop_streak",{})
    streak[str(target)]=streak.get(str(target),0)+1
    ctx = _noop_context_snippet(target, edits)
    if streak[str(target)]>=2:
        return (f"ΑΠΟΡΡΙΨΗ [ΕΠΑΝΑΛΗΨΗ NO-OP ×{streak[str(target)]}]: καμία αλλαγή ξανά στο {target.name}. Μην ξαναστείλεις "
                "την ίδια αλλαγή με search/replace· προχώρα αν η αλλαγή υπάρχει ήδη."+SAFER_ROUTE+ctx)
    return "ΠΡΟΕΙΔΟΠΟΙΗΣΗ [NO-OP]: καμία αλλαγή (changed_lines=0) — το κείμενο ήταν ήδη ίδιο."+noop_hint(edits)+ctx


def bracket_hint(edits) -> str:
    """Δείχνει ποια αλλαγή χάλασε τις αγκύλες, το πιο συχνό αίτιο «Unexpected end of input»."""
    notes=[]
    for i,e in enumerate(edits or [],1):
        if not isinstance(e,dict) or not isinstance(e.get("search"),str) or not isinstance(e.get("replace"),str):continue
        for ch in "{}()[]":
            a,b=e["search"].count(ch),e["replace"].count(ch)
            if a!=b:notes.append(f"αλλαγή {i}: «{ch}» {a} στο search αλλά {b} στο replace")
    if not notes:return ""
    return " Πιθανή αιτία — "+"; ".join(notes[:4])+". Μάλλον έκοψες κλείσιμο όπως «});» από το replace."


def fold_top_level_edits(args) -> None:
    """edit_file με files ΚΑΙ edits/diff_text έξω από αυτά: όπως ο Meu, διορθώνουμε ό,τι είναι μονοσήμαντο.
    Δοκιμή 2026-12-01: το μοντέλο έγραφε τις ίδιες αλλαγές και μέσα στο files και απ' έξω· 2 χαμένες κλήσεις."""
    files = args.get("files")
    if not isinstance(files, list) or not all(isinstance(f, dict) for f in files):
        return
    for key in ("edits", "diff_text"):
        if key not in args:
            continue
        outer = args[key]
        if any(f.get(key) == outer for f in files):
            args.pop(key)  # διπλότυπο αυτού που ήδη υπάρχει μέσα σε ένα αρχείο
            continue
        empty = [f for f in files if "edits" not in f and "diff_text" not in f]
        if len(empty) == 1:
            empty[0][key] = args.pop(key)  # το μοναδικό αρχείο χωρίς αλλαγές τις παίρνει
