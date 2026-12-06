"""Συνεδρίες: οι συζητήσεις αποθηκεύονται ανά project και μπορείς να τις συνεχίσεις.

Κάθε συνεδρία είναι ένα αρχείο `.agent/sessions/<id>.json` μέσα στο project. Κρατάει
τα πλήρη μηνύματα (για να συνεχίσει το μοντέλο από εκεί που έμεινε), τον μετρητή
tokens και ένα σύντομο «transcript» (μόνο όσα λες εσύ και όσα απαντάει) για την οθόνη.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import unicodedata
import uuid
from pathlib import Path

from .workspace import AGENT_DIR

SESSIONS_DIR = "sessions"
DEFAULT_TITLE = "Νέα συνομιλία"
TITLE_MAX = 60


def resolve_sessions_dir(root: str | Path) -> Path:
    """Resolve isolated per-installation session storage (`data/sessions/<project>_<hash10>`).

    Under pytest (unless `AKATIKITO_SESSIONS_HOME` is explicitly set), uses `<root>/.agent/sessions`
    so self-contained workspace test fixtures stay untouched.
    """
    resolved = Path(root).expanduser().resolve()
    explicit = str(os.environ.get("AKATIKITO_SESSIONS_HOME") or "").strip()
    if not explicit and (os.environ.get("PYTEST_CURRENT_TEST") or os.environ.get("AKATIKITO_TESTING") == "1"):
        return resolved / AGENT_DIR / SESSIONS_DIR
    from .settings import DEFAULT_PATH

    home = Path(explicit).expanduser().resolve() if explicit else (DEFAULT_PATH.parent / "sessions")
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", resolved.name).strip("_")[:36] or "project"
    digest = hashlib.sha256(str(resolved).casefold().encode("utf-8")).hexdigest()[:10]
    return home / f"{slug}_{digest}"


class SessionStore:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).expanduser().resolve()
        self.dir = resolve_sessions_dir(self.root)

    # ---------- αρχεία ----------

    def _path(self, session_id: str) -> Path:
        return self.dir / f"{session_id}.json"

    def _write(self, rec: dict) -> None:
        from .redact import collect_user_secrets, redact_obj

        self.dir.mkdir(parents=True, exist_ok=True)
        known = collect_user_secrets()
        safe = dict(rec)
        msgs_changed = False
        for field in ("title", "transcript", "repair", "messages"):
            if field in safe:
                cleaned, changed = redact_obj(safe[field], known)
                safe[field] = cleaned
                if field == "messages" and changed:
                    msgs_changed = True
        if msgs_changed and "request_cache" in safe:
            # Redacted messages no longer match the old transport prefix digest.
            safe["request_cache"] = {}
        payload = json.dumps(safe, ensure_ascii=False, indent=2) + "\n"
        target = self._path(str(rec["id"]))
        temp = target.with_suffix(".tmp")
        temp.write_text(payload, encoding="utf-8")
        try:
            temp.replace(target)
        except OSError:
            # Σπάνια περίπτωση: αν το replace αποτύχει, προσπάθησε άμεση εγγραφή.
            target.write_text(payload, encoding="utf-8")

    # ---------- ενέργειες ----------

    def create(self, source=None, session_id=None) -> str:
        """Φτιάχνει μια κενή συνεδρία και γυρίζει το id της."""
        rec = {
            "id": session_id or uuid.uuid4().hex[:12],
            "source": dict(source or {"platform":"desktop"}),
            "title": DEFAULT_TITLE,
            "created_at": time.time(),
            "updated_at": time.time(),
            "messages": [],
            "tokens": {"prompt_tokens": 0, "completion_tokens": 0},
            "transcript": [],
        }
        if not str(rec["id"]).isalnum() or self._path(rec["id"]).exists():
            raise ValueError("Μη έγκυρη ή υπάρχουσα συνεδρία.")
        self._write(rec)
        return rec["id"]

    def load(self, session_id: str) -> dict | None:
        """Διαβάζει μια συνεδρία. Αν λείπει ή είναι χαλασμένη, γυρίζει None (να μη σκάσει)."""
        p = self._path(session_id)
        if not p.is_file():
            return None
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return None
        if not isinstance(data, dict) or not data.get("id"):
            return None
        data.setdefault("messages", [])
        data.setdefault("tokens", {"prompt_tokens": 0, "completion_tokens": 0})
        data.setdefault("transcript", [])
        return data

    def save(
        self,
        session_id: str,
        *,
        messages: list[dict] | None = None,
        tokens: dict | None = None,
        transcript: list[dict] | None = None,
        title: str | None = None,
        repair: dict | None = None,
        task_state: dict | None = None,
        request_cache: dict | None = None,
        files: list[dict] | None = None,
    ) -> dict:
        """Γράφει (ή ενημερώνει) μια συνεδρία. Ο τίτλος βγαίνει από το πρώτο σου μήνυμα."""
        rec = self.load(session_id) or {"id": session_id, "created_at": time.time()}
        rec["id"] = session_id
        if messages is not None:
            rec["messages"] = list(messages)
        if tokens is not None:
            rec["tokens"] = dict(tokens)
        if transcript is not None:
            rec["transcript"] = list(transcript)
        if repair is not None:
            rec["repair"] = dict(repair)
        if task_state is not None:
            rec["task_state"] = dict(task_state)
        if request_cache is not None:
            rec['request_cache'] = dict(request_cache)
        if files is not None:
            rec['files'] = list(files)
        if title is not None:
            rec["title"] = str(title)[:TITLE_MAX] or DEFAULT_TITLE
        elif not rec.get("title") or rec.get("title") == DEFAULT_TITLE:
            rec["title"] = self._title_from(rec.get("transcript") or []) or DEFAULT_TITLE
        rec.setdefault("messages", [])
        rec.setdefault("tokens", {"prompt_tokens": 0, "completion_tokens": 0})
        rec.setdefault("transcript", [])
        rec["updated_at"] = time.time()
        self._write(rec)
        return rec

    def list(self) -> list[dict]:
        """Όλες οι συνεδρίες του project, οι πιο πρόσφατες πρώτα (χωρίς το βαρύ περιεχόμενο)."""
        if not self.dir.is_dir():
            return []
        rows: list[dict] = []
        for p in sorted(self.dir.glob("*.json")):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                continue
            if not isinstance(data, dict) or not data.get("id"):
                continue
            rows.append(
                {
                    "id": data.get("id"),
                    "title": data.get("title") or DEFAULT_TITLE,
                    "pinned": bool(data.get("pinned", False)),
                    "created_at": float(data.get("created_at") or 0),
                    "updated_at": float(data.get("updated_at") or 0),
                    "messages": len(data.get("messages") or []),
                    "source": data.get("source") or {"platform":"desktop"},
                }
            )
        rows.sort(key=lambda r: (r["pinned"], r["updated_at"]), reverse=True)
        return rows

    def set_pinned(self, session_id: str, pinned: bool) -> dict | None:
        rec = self.load(session_id)
        if rec is None:
            return None
        rec["pinned"] = bool(pinned)
        self._write(rec)
        return rec

    def rename(self, session_id: str, title: str) -> dict | None:
        clean = " ".join(str(title or "").split()).strip()[:TITLE_MAX]
        if not clean:
            return None
        rec = self.load(session_id)
        if rec is None:
            return None
        rec["title"] = clean
        rec["updated_at"] = time.time()
        self._write(rec)
        return rec

    def search(self, query: str, limit: int = 20) -> list[dict]:
        """Full-text diacritic-insensitive search across session titles and user/assistant transcripts."""
        tokens = [t for t in _fold_text(query).split() if t]
        if not tokens or not self.dir.is_dir():
            return []
        hits: list[dict] = []
        for p in sorted(self.dir.glob("*.json")):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                continue
            if not isinstance(data, dict) or not data.get("id"):
                continue
            match = _match_session_record(data, tokens)
            if match is not None:
                hits.append(match)
        hits.sort(key=lambda r: (r["pinned"], r["score"], r["updated_at"]), reverse=True)
        return hits[: max(1, min(100, int(limit or 20)))]

    def delete(self, session_id: str) -> bool:
        p = self._path(session_id)
        if not p.is_file():
            return False
        p.unlink()
        return True

    # ---------- βοηθητικά ----------

    @staticmethod
    def _title_from(transcript: list[dict]) -> str:
        for item in transcript:
            if item.get("role") == "user":
                text = " ".join(str(item.get("text", "")).split()).strip()
                if text:
                    return text[:TITLE_MAX]
        return ""


def _fold_text(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", str(text or ""))
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn").casefold()


def _snippet_around(raw: str, needle: str, radius: int = 55) -> str:
    folded = _fold_text(raw)
    idx = folded.find(needle)
    if idx < 0:
        return raw[: radius * 2].strip()
    start = max(0, idx - radius)
    end = min(len(raw), idx + len(needle) + radius)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(raw) else ""
    return prefix + " ".join(raw[start:end].split()) + suffix


def _match_session_record(data: dict, tokens: list[str]) -> dict | None:
    title = str(data.get("title") or DEFAULT_TITLE)
    parts = [title]
    for item in data.get("transcript") or []:
        if isinstance(item, dict) and item.get("role") in ("user", "assistant"):
            txt = str(item.get("text") or "").strip()
            if txt:
                parts.append(txt)
    folded_all = _fold_text("\n".join(parts))
    if not all(tok in folded_all for tok in tokens):
        return None
    score = sum(folded_all.count(tok) for tok in tokens)
    if all(tok in _fold_text(title) for tok in tokens):
        score += 5
    snippet = ""
    for part in parts[1:]:
        if any(tok in _fold_text(part) for tok in tokens):
            snippet = _snippet_around(part, tokens[0])
            break
    return {
        "id": data.get("id"),
        "title": title,
        "pinned": bool(data.get("pinned", False)),
        "updated_at": float(data.get("updated_at") or 0),
        "source": data.get("source") or {"platform": "desktop"},
        "snippet": snippet or title,
        "score": score,
    }
