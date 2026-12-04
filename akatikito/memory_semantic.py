"""Offline local semantic memory vectorization & hybrid scoring (MEMORY-PLAN M9).

Pure-Python, zero network, zero heavy ML binary dependencies (PC + Android compatible).
Uses stopword-filtered content tokens, Snowball stems, Greek/Greeklish skeletons,
intra-word char 4-grams (solving compound words like ``Urlaub``/``Familienurlaub``),
and compact cross-lingual concept clusters projected into a signed 256-dim L2-normalized vector.
"""
from __future__ import annotations

import hashlib
import math
import re
from functools import lru_cache

from .memory_text import STOPWORDS, detect_lang, fold, skeleton, stem

DIM = 512
MIN_SEMANTIC_SIM = 0.20

_ALL_STOP = frozenset().union(*STOPWORDS.values())
_TOKEN_RE = re.compile(r"[^\W\d_]{2,}|\d{2,}")

# Compact cross-lingual (Greek / Greeklish / English) concept clusters for zero-download paraphrase recall.
_CONCEPT_CLUSTERS: tuple[tuple[str, ...], ...] = (
    ("vacation", "holiday", "holidays", "trip", "travel", "leave", "urlaub", "διακοπ", "ταξιδ", "αδει"),
    ("salary", "payroll", "wage", "wages", "income", "μισθ", "αμοιβ", "πληρωμ"),
    ("invoice", "invoices", "receipt", "billing", "vat", "tax", "τιμολογ", "αποδειξ", "φπα", "φορ"),
    ("security", "auth", "password", "token", "secret", "credential", "ασφαλει", "κωδικ", "ταυτοποι"),
    ("database", "sql", "sqlite", "postgres", "table", "query", "βαση", "δεδομεν", "πινακ"),
    ("backup", "snapshot", "checkpoint", "restore", "undo", "αντιγραφ", "επαναφορ", "αναιρεσ"),
    ("schedule", "reminder", "alarm", "calendar", "cron", "υπενθυμ", "προγραμμα", "ραντεβ"),
    ("music", "song", "audio", "mp3", "youtube", "video", "τραγουδ", "μουσικ", "βιντεο", "ηχ"),
    ("theme", "dark", "light", "appearance", "font", "εμφανισ", "θεμα", "σκοτειν", "φωτειν"),
    ("build", "release", "deploy", "apk", "android", "flutter", "εκδοσ", "εφαρμογ", "κινητ"),
    ("email", "mail", "inbox", "newsletter", "μειλ", "αλληλογραφ", "ταχυδρομ"),
    ("language", "greek", "english", "translate", "translation", "γλωσσ", "ελληνικ", "αγγλικ", "μεταφρασ"),
    ("bug", "error", "crash", "fix", "debug", "test", "σφαλμ", "βλαβ", "διορθωσ", "ελεγχ"),
    ("budget", "cost", "price", "euro", "dollar", "money", "κοστ", "τιμ", "χρημ", "ευρω", "προυπολογ"),
    ("editor", "ide", "vscode", "shortcut", "keybinding", "συντομευσ", "επεξεργαστ"),
)


def _signed_hash(feature: str) -> tuple[int, float]:
    digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
    idx = int.from_bytes(digest[:4], "little") % DIM
    sign = 1.0 if (digest[4] & 1) == 0 else -1.0
    return idx, sign


def _add_feature(vec: list[float], feature: str, weight: float) -> None:
    idx, sign = _signed_hash(feature)
    vec[idx] += sign * weight


def _extract_tokens(text: str) -> tuple[list[tuple[str, float]], frozenset[int]]:
    folded = fold(text)
    if not folded.strip():
        return [], frozenset()
    lang = detect_lang(folded)
    feats: list[tuple[str, float]] = []
    concepts: set[int] = set()
    for tok in _TOKEN_RE.findall(folded):
        if tok in _ALL_STOP:
            continue
        feats.append((f"w:{tok}", 2.2))
        st = stem(tok, lang)
        if st and st != tok:
            feats.append((f"s:{st}", 1.8))
        sk = skeleton(tok)
        if sk:
            feats.append((f"k:{sk}", 1.6))
        if len(tok) >= 4:
            for i in range(len(tok) - 3):
                feats.append((f"g4:{tok[i:i + 4]}", 1.0))
        for cid, stems in enumerate(_CONCEPT_CLUSTERS):
            if any(tok.startswith(prefix) or (len(prefix) >= 5 and prefix in tok) for prefix in stems):
                concepts.add(cid)
    return feats, frozenset(concepts)


@lru_cache(maxsize=2048)
def embed_text(text: str) -> tuple[tuple[float, ...], frozenset[int]]:
    """Compute a normalized 512-dim local lexical/subword vector + matched concept IDs."""
    feats, concepts = _extract_tokens(text)
    if not feats:
        return (), concepts
    vec = [0.0] * DIM
    for feat, weight in feats:
        _add_feature(vec, feat, weight)
    norm = math.sqrt(sum(x * x for x in vec))
    if norm <= 1e-12:
        return (), concepts
    return tuple(x / norm for x in vec), concepts


def cosine_similarity(a: tuple[tuple[float, ...], frozenset[int]], b: tuple[tuple[float, ...], frozenset[int]]) -> float:
    avec, aconc = a
    bvec, bconc = b
    lex = max(0.0, sum(x * y for x, y in zip(avec, bvec))) if avec and bvec and len(avec) == len(bvec) else 0.0
    concept_boost = 0.0
    if aconc and bconc:
        shared = len(aconc & bconc)
        if shared:
            concept_boost = 0.36 * (shared / len(aconc))
    return min(1.0, max(lex, concept_boost) + 0.25 * min(lex, concept_boost))


def semantic_candidates(store, question: str, scopes: list[str], limit: int = 50,
                        *, min_similarity: float = MIN_SEMANTIC_SIM) -> list[tuple[dict, float]]:
    """Score active memories in *scopes* against *question* via offline hybrid cosine similarity."""
    qvec = embed_text(question)
    if not qvec[0] and not qvec[1]:
        return []
    rows = store.scan_keys(scopes)
    scored: list[tuple[dict, float]] = []
    for row, _, _ in rows:
        doc_text = " ".join(part for part in (row.get("topic") or "", row.get("text") or "", row.get("keywords") or "") if part)
        dvec = embed_text(doc_text)
        sim = cosine_similarity(qvec, dvec)
        if sim >= min_similarity:
            scored.append((row, sim))
    scored.sort(key=lambda pair: pair[1], reverse=True)
    return scored[:limit]
