"""Owner decisions are request-bound, cancellable and shared with child tasks."""
from __future__ import annotations
import hashlib
import json
import threading
import time
import uuid


from .command_policy import command_risk

DENIAL_BREAKER_LIMIT = 3
DENIAL_BREAKER_ADDENDUM = (
    "[Ο χρήστης έχει αρνηθεί 3 φορές σε αυτή την εργασία. "
    "Μην ξαναζητήσεις έγκριση· ολοκλήρωσε με ό,τι έχεις και εξήγησε τι έμεινε.]"
)


class ApprovalBroker:
    def __init__(self, notify=lambda:None, remember=lambda value:None, allowed=(), timeout=600):
        self.notify, self.remember = notify, remember
        self._entries: dict[str, dict] = {}
        for item in allowed or ():
            if isinstance(item, dict) and str(item.get('hash') or '').strip():
                h = str(item['hash']).strip()
                self._entries[h] = {'hash': h, 'command': str(item.get('command') or ''), 'at': float(item.get('at') or 0.0)}
            elif isinstance(item, str) and item.strip():
                h = item.strip()
                self._entries[h] = {'hash': h, 'command': '', 'at': 0.0}
        self.allowed = set(self._entries.keys())
        self._session_allowed: set[str] = set()
        self._active_session_id: str = ''
        self._denials: dict[str, int] = {}
        self.timeout = timeout
        self._pending = {}
        self._lock = threading.RLock()

    def _sync_session(self, session_id: str) -> str:
        sid = str(session_id or '')
        if sid != self._active_session_id:
            self._session_allowed.clear()
            self._active_session_id = sid
        return sid

    def is_breaker_tripped(self, session_id: str = '') -> bool:
        with self._lock:
            return self._denials.get(str(session_id or ''), 0) >= DENIAL_BREAKER_LIMIT

    def allowed_entries(self) -> list[dict]:
        with self._lock:
            return [dict(e) for e in sorted(self._entries.values(), key=lambda x: (-float(x.get('at') or 0.0), x['hash']))]

    def sync_entries(self, entries: list[dict]) -> None:
        with self._lock:
            self._entries = {str(e['hash']): dict(e) for e in entries if isinstance(e, dict) and e.get('hash')}
            self.allowed = set(self._entries.keys())

    @staticmethod
    def key(root,kind,details):
        return hashlib.sha256(json.dumps([str(root),kind,details],sort_keys=True,ensure_ascii=False).encode()).hexdigest()

    def pending(self):
        with self._lock:
            return [dict(v['view']) for v in self._pending.values() if not v['event'].is_set()]

    def request(self,root,kind,details,risk='normal',autonomous=False,stopped=lambda:False,session_id='',reason=''):
        if stopped():return False
        key = self.key(root,kind,details)
        with self._lock:
            sid = self._sync_session(session_id)
            if self._denials.get(sid, 0) >= DENIAL_BREAKER_LIMIT:
                return False
            if risk=='safe' or (risk!='dangerous' and (autonomous or key in self.allowed or key in self._session_allowed)):
                return True
        ticket = uuid.uuid4().hex
        view = {'id':ticket,'kind':kind,'details':details,'risk':risk,'project':str(root),'session_id':sid,'reason':str(reason or '').strip()}
        item = {'event':threading.Event(),'allowed':False,'view':view,'key':key}
        with self._lock:self._pending[ticket]=item
        self.notify()
        deadline=time.monotonic()+self.timeout
        try:
            while not item['event'].wait(.05):
                if stopped() or time.monotonic()>=deadline:return False
            return item['allowed'] and not stopped()
        finally:
            with self._lock:self._pending.pop(ticket,None)
            self.notify()

    def respond(self,ticket,allow=False,always=False,session=False):
        with self._lock:
            item=self._pending.get(ticket)
            if item is None or item['event'].is_set():return False
            item['allowed']=allow is True
            sid = str(item['view'].get('session_id') or '')
            if item['allowed']:
                self._denials.pop(sid, None)
                if session and item['view']['risk']!='dangerous':
                    self._session_allowed.add(item['key'])
                if always and item['view']['risk']!='dangerous' and item['view']['kind']=='command':
                    cmd = str((item['view'].get('details') or {}).get('command') or '')
                    self._entries[item['key']] = {'hash': item['key'], 'command': cmd, 'at': time.time()}
                    self.allowed.add(item['key'])
                    self.remember(self.allowed_entries())
            else:
                self._denials[sid] = self._denials.get(sid, 0) + 1
            item['event'].set()
        return True

    def cancel(self, session_id: str | None = None):
        sid = str(session_id or '').strip() if session_id is not None else ''
        with self._lock:
            for item in self._pending.values():
                if sid and item['view'].get('session_id') != sid:
                    continue
                item['allowed']=False;item['event'].set()

    def revoke(self, hash_prefix: str, *, raise_on_ambiguous: bool = False) -> tuple[bool, str | None]:
        prefix = str(hash_prefix or '').strip()
        if not prefix:
            return False, 'Χρειάζεται hash έγκρισης.'
        with self._lock:
            matches = [h for h in self._entries if h.startswith(prefix)]
            if len(matches) > 1:
                msg = 'Το πρόθεμα hash ταιριάζει σε περισσότερες από μία εγκρίσεις.'
                if raise_on_ambiguous:
                    raise ValueError(msg)
                return False, msg
            if not matches:
                return False, 'Δεν βρέθηκε έγκριση.'
            self._entries.pop(matches[0], None)
            self.allowed.discard(matches[0])
            self.remember(self.allowed_entries())
            return True, None

    def revoke_all(self) -> int:
        with self._lock:
            removed = len(self._entries)
            self._entries.clear()
            self.allowed.clear()
            self.remember([])
            return removed
