"""Τοπικό HTTP API για το παράθυρο της εφαρμογής (pywebview).

Δεν ανοίγει browser: ο server ακούει μόνο σε 127.0.0.1 σε τυχαία πόρτα
και το παράθυρο (pywebview) φορτώνει τη σελίδα από εκεί.
"""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
import secrets
from .api_security import request_allowed, endpoint_identity, MAX_BODY
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import memory as global_memory
from . import modes, plan_gate
from .config import Config
from .model import PROVIDER_HINTS, PROVIDER_MODELS, PROVIDERS, list_models
from .sessions import SessionStore
from .settings import Settings, clamp_auto_compact_threshold, clamp_context_active_max_bytes, short_key
from .workspace import detect_verify
from .app_api_ops import OpsStateMixin
from .app_api_memory import MemoryStateMixin
from .app_api_files import FilesStateMixin
from .app_api_sessions import SessionsUpgradeStateMixin

APP_ROOT = Path(__file__).resolve().parents[1]


def requests_self_upgrade(text: str, current_project: str = "") -> bool:
    from .intent import self_upgrade
    own_project = bool(current_project and Path(current_project).resolve() == APP_ROOT.resolve())
    return self_upgrade(text, own_project=own_project)


class AppState(OpsStateMixin, FilesStateMixin, SessionsUpgradeStateMixin, MemoryStateMixin):
    """Ό,τι «θυμάται» η εφαρμογή: agent, ρυθμίσεις, ουρά γεγονότων."""

    def __init__(self) -> None:
        self.settings = Settings.load()
        self.agent = None
        self.store: SessionStore | None = None
        self.session_id: str | None = None
        self.transcript: list[dict] = []
        self.files: list[dict] = []  # αρχεία που άλλαξε/έφτιαξε ο βοηθός στη συνεδρία
        self.busy = False
        self.stop_flag = False
        self.error = ""
        self.notice = ""
        from collections import deque
        from .message_queue import ChatMessageQueue, SubmissionTracker
        self.msg_queue, self.submissions, self.events = ChatMessageQueue(), SubmissionTracker(), deque(maxlen=400)
        self.event_seq = 0
        self.started_at = 0.0
        self.self_update = None
        self.restart_required = False
        self.streaming = None
        self._lock = threading.RLock()
        from .usage_ledger import UsageLedger
        from .settings import DEFAULT_PATH
        from .mcp_client import MCPHub
        from .voice import VoiceService
        self.usage_ledger, self.mcp, self.voice = UsageLedger(DEFAULT_PATH.parent/'usage.json'), MCPHub(DEFAULT_PATH.parent/'mcp.json'), VoiceService(DEFAULT_PATH.parent/'voice')
        from .approvals import ApprovalBroker
        from .clarify import ClarifyBroker
        self.approvals = ApprovalBroker(lambda:self.push('approval_changed'), self._remember_commands, self.settings.allowed_commands)
        self.clarify = ClarifyBroker(lambda: self.push('clarify_changed'))
        self._learning_tick = 0
        self._pending_auto_tasks: list[tuple[str, str]] = []
        self._auto_drain_lock = threading.Lock()
        self._drain_owner_tid = 0
        from .gateway_control import GatewayControl
        self.gateway=GatewayControl(DEFAULT_PATH.parent)
        from .mobile_bridge import MobileBridge
        self.mobile_bridge = MobileBridge(self, DEFAULT_PATH.parent / 'mobile_bridge.json')
        self.mobile_bridge.maybe_autostart()

    # ---------------------------------------------------------------- βοηθητικά

    def push(self, kind: str, **data) -> None:
        with self._lock:
            self.event_seq += 1
            self.events.append({"seq": self.event_seq, "kind": kind, "data": data, "at": time.time()})

    def _apply_stream_event(self, event) -> None:
        if event.kind == "stream_start":
            self.streaming = {"id": event.data["stream_id"], "text": "", "reasoning": "", "status": "active", "model": event.data.get("model", "")}
            return
        if event.kind not in ("stream_delta", "stream_reasoning", "stream_end") or not self.streaming or self.streaming["id"] != event.data.get("stream_id"):
            return
        cur = dict(self.streaming)
        if event.kind == "stream_delta": cur["text"] += event.data.get("text", "")
        elif event.kind == "stream_reasoning": cur["reasoning"] = cur.get("reasoning", "") + event.data.get("text", "")
        else: cur["status"] = event.data.get("status", "complete")
        self.streaming = None if cur["status"] == "tools" else cur

    def emit_event(self, event) -> None:
        """Ακροατής για τα γεγονότα του agent → ουρά για το UI."""
        if event.kind == "checkpoint": self._save_session(); return
        if event.kind == "interim": plan_gate.record_interim(self, event.data)
        self._apply_stream_event(event)
        if (event.kind == 'tool_result' and event.data.get('name') in ('edit_file','replace_symbol','write_file','create_word_document','create_excel_sheet','create_pdf_document','convert_data_file')
                and (str(event.data.get('result','')).startswith(('ΕΓΙΝΕ', 'OK:')) or event.data.get('recovery_required'))):
            try:
                paths = event.data.get('paths') or [event.data.get('path')]
                for path in paths:
                    if path:
                        action='ατελής επαναφορά' if event.data.get('recovery_required') else 'νέο' if event.data['name'] in ('write_file','create_word_document','create_excel_sheet','create_pdf_document','convert_data_file') else 'αλλαγή'
                        self._remember_file(path, action)
            except (ValueError, TypeError, OSError, PermissionError):
                pass  # An invalid path must never become an actionable file row.
        self.push(event.kind, **event.data)
        if event.kind=='subtask' and event.data.get('status')!='running':
            for path in event.data.get('files',[]):
                try:self._remember_file(path,'ατελής επαναφορά' if event.data.get('recovery_required') else 'αλλαγή')
                except (OSError,ValueError,PermissionError):pass

    def _remember_commands(self, values):
        self.settings.allowed_commands = list(values); self._save_settings()
    def approvals_allowed(self) -> list[dict]: return self.approvals.allowed_entries()
    def approvals_revoke(self, hash_prefix: str) -> bool: return self.approvals.revoke(hash_prefix, raise_on_ambiguous=True)[0]
    def approvals_revoke_all(self) -> int: return self.approvals.revoke_all()

    def _bind_permissions(self, agent):
        agent.mcp=self.mcp
        _sid=lambda:getattr(agent,'_session_id','')
        agent.ws.external_guard=lambda kind,details:self.approvals.request(agent.ws.root,kind,details,stopped=lambda:agent._stop,session_id=_sid(),reason=f"Για ενέργεια {kind}")
        agent.ws.clarify_callback=lambda qs:self.clarify.request(qs,session_id=_sid(),stopped=lambda:agent._stop)
        price_key=lambda:self.settings.provider+'|'+agent.config.base_url+'|'+agent.config.model
        agent.before_model=lambda:self.usage_ledger.check(self.settings.daily_budget,agent.cache_id,self.settings.model_prices.get(price_key()))
        agent.usage_hook=lambda usage:self.usage_ledger.record(
            agent.cache_id, usage, self.settings.model_prices.get(price_key()),
            model=agent.config.model, project=agent.ws.root.name,
        )
        agent.config.supports_vision = endpoint_identity(agent.config.base_url)+'|'+agent.config.model in self.settings.vision_models
        def cmd_guard(command, risk):
            ok, reason = self.check_profile_access(tool_name='run_command', project_path=agent.ws.root)
            if not ok: raise PermissionError(reason)
            why = f"Για να εκτελεστεί: {command[:80]}"
            return self.approvals.request(agent.ws.root,'command',{'command':command},risk,autonomous=self.settings.autonomous,stopped=lambda:agent._stop,session_id=_sid(),reason=why)
        cmd_guard.denial_breaker = lambda: self.approvals.is_breaker_tripped(_sid()); agent.ws.command_guard = cmd_guard
        def review(target,original,updated):
            ok, reason = self.check_profile_access(tool_name='write_file', project_path=target)
            if not ok: raise PermissionError(reason)
            if not self.settings.cautious_edits:return True
            import difflib,hashlib
            sha=hashlib.sha256(updated).hexdigest()
            is_binary=(b'\0' in updated) or (original is not None and b'\0' in original) or target.suffix.lower() in ('.pdf','.docx','.xlsx','.png','.jpg','.jpeg','.webp')
            if is_binary:
                action_lbl='Αντικατάσταση' if original is not None else 'Δημιουργία'
                prev_sz=len(original) if original is not None else 0
                text=f"[{action_lbl} δυαδικού αρχείου {agent.ws.relative(target)}: {prev_sz} → {len(updated)} bytes, sha256={sha}]"
            else:
                text = ''.join(difflib.unified_diff((original or b'').decode('utf-8-sig',errors='replace').splitlines(True),
                    updated.decode('utf-8-sig',errors='replace').splitlines(True),fromfile=str(target),tofile=str(target)))
                if len(text)>120000:raise PermissionError('Η διαφορά ξεπερνά το όριο πλήρους προεπισκόπησης 120000 χαρακτήρων. Κάνε μικρότερη αλλαγή.')
            return self.approvals.request(agent.ws.root,'write',{'path':agent.ws.relative(target),
                'sha256':sha,'diff':text[:120000]},stopped=lambda:agent._stop,session_id=_sid(),reason=f"Για να γραφτεί το αρχείο {agent.ws.relative(target)}")
        agent.ws.review_write = review

    def answer_approval(self, ticket, allow=False, always=False, autonomous=False, session=False):
        if isinstance(ticket,str) and ticket.startswith('gateway:'):
            return self.plugin_action({'action':'approval','id':ticket.split(':',1)[1],'allow':allow})
        if allow is True and autonomous is True:
            pending = next((p for p in self.approvals.pending() if p.get('id') == ticket), None)
            if pending and pending.get('risk') != 'dangerous' and pending.get('kind') == 'command' and not self._profile_denial_for_prefs({'autonomous': True}):
                self.settings.autonomous = True; self._save_settings()
        return {'ok':self.approvals.respond(ticket,allow,always,session=session)}

    def _resolve_routing_creds(self, provider_name: str) -> tuple[str, str]:
        p = str(provider_name or '').strip()
        if not p:
            return '', ''
        url = str(PROVIDERS.get(p, '') or '').strip()
        if not url:
            return '', ''
        key = self.settings.key_for(p)
        is_local = ('127.0.0.1' in url) or ('localhost' in url)
        if not key and not is_local:
            # Never route to a remote provider that has no saved API key of its own
            return '', ''
        return url, key

    def set_preferences(self, data):
        if self.busy:
            return {'error': 'Περίμενε να ολοκληρωθεί η εργασία.'}
        for step in (
            self._profile_denial_for_prefs,
            self._apply_bool_prefs,
            self._apply_routing_and_model_prefs,
            self._apply_budget_and_prices_prefs,
            self._apply_background_service_pref,
            self._apply_vision_prefs,
            self._apply_ui_and_advanced_prefs,
        ):
            err = step(data)
            if err:
                return {'error': err}
        if self.agent and 'checkpoints' in data:
            from .checkpoints import Checkpoints
            self.agent.config.checkpoints = self.settings.checkpoints
            self.agent.checkpoint_store = Checkpoints(self.agent.ws.root) if self.settings.checkpoints else None
        self._save_settings()
        return self.status()

    def _apply_bool_prefs(self, data: dict) -> str | None:
        for key in ('autonomous', 'cautious_edits', 'checkpoints', 'advanced_view', 'supports_vision'):
            if key in data and type(data[key]) is not bool:
                return 'Χρειάζεται boolean προτίμηση.'
        for name in ('autonomous', 'cautious_edits', 'checkpoints', 'advanced_view'):
            if name in data:
                setattr(self.settings, name, data[name])
        return None

    def _apply_routing_and_model_prefs(self, data: dict) -> str | None:
        for prefix in ('fast', 'smart', 'fallback'):
            prov_key, mod_key = f'{prefix}_provider', f'{prefix}_model'
            if prov_key in data:
                val = str(data.get(prov_key) or '').strip()
                setattr(self.settings, prov_key, val)
                if self.agent is not None:
                    setattr(self.agent.config, prov_key, val)
                    url, key = self._resolve_routing_creds(val)
                    setattr(self.agent.config, f'{prefix}_base_url', url)
                    setattr(self.agent.config, f'{prefix}_api_key', key)
            if mod_key in data:
                val = str(data.get(mod_key) or '').strip()
                setattr(self.settings, mod_key, val)
                if self.agent is not None:
                    setattr(self.agent.config, mod_key, val)
        if 'auto_mode' in data and type(data['auto_mode']) is bool and self.agent is not None:
            self.agent.config.auto_mode = data['auto_mode']
            if data['auto_mode']:
                self.agent._manual_mode = False
        if 'model' in data:
            val = str(data.get('model') or '').strip()
            if val:
                self.settings.model = val
                if self.agent is not None:
                    self.agent.config.model = val
                    self.agent._default_model_name = val
                    if hasattr(self.agent.model, 'model'):
                        self.agent.model.model = val
        from . import code_engine_orchestrator as _ce; return _ce.apply_code_engine_settings(self, data)

    def _apply_budget_and_prices_prefs(self, data: dict) -> str | None:
        if 'daily_budget' not in data and 'prices' not in data:
            return None
        import math
        try:
            budget = float(data.get('daily_budget', self.settings.daily_budget))
            if not math.isfinite(budget) or budget < 0:
                raise ValueError('Μη έγκυρο όριο.')
            prices = data.get('prices')
            if prices is not None:
                if not self.agent or not isinstance(prices, dict) or set(prices) != {'input', 'cached', 'output'}:
                    raise ValueError('Χρειάζονται τρεις τιμές ανά εκατομμύριο tokens.')
                parsed = {k: float(v) for k, v in prices.items()}
                if any(not math.isfinite(v) or v < 0 for v in parsed.values()):
                    raise ValueError('Μη έγκυρες τιμές.')
                key = f"{self.settings.provider}|{self.agent.config.base_url}|{self.agent.config.model}"
                self.settings.model_prices[key] = parsed
            self.settings.daily_budget = budget
        except (TypeError, ValueError) as exc:
            return str(exc)
        return None

    def _apply_vision_prefs(self, data: dict) -> str | None:
        if 'supports_vision' not in data:
            return None
        if not self.agent or type(data['supports_vision']) is not bool:
            return 'Συνδέσου και όρισε boolean υποστήριξη εικόνων.'
        name = endpoint_identity(self.agent.config.base_url) + '|' + self.agent.config.model
        self.settings.vision_models = [x for x in self.settings.vision_models if x != name] + (
            [name] if data['supports_vision'] else []
        )
        self.agent.config.supports_vision = data['supports_vision']
        return None

    def _apply_ui_and_advanced_prefs(self, data: dict) -> str | None:
        if 'ui_language' in data:
            from .i18n import SUPPORTED_LANGUAGES
            lang = str(data.get('ui_language') or '').strip().lower()
            if lang not in SUPPORTED_LANGUAGES:
                return 'Μη υποστηριζόμενη γλώσσα διεπαφής.'
            self.settings.ui_language = lang
            if self.agent:
                self.agent.config.ui_language = lang
        if 'ui_theme' in data:
            theme = str(data.get('ui_theme') or '').strip().lower()
            if theme not in ('dark', 'light'):
                return 'Μη έγκυρο θέμα εμφάνισης.'
            self.settings.ui_theme = theme
        if 'ui_font_size' in data:
            try:
                fsize = int(data.get('ui_font_size'))
                if not 12 <= fsize <= 20:
                    raise ValueError('Εκτός ορίων (12–20).')
                self.settings.ui_font_size = fsize
            except (TypeError, ValueError) as exc:
                return str(exc)
        if 'sidebar_collapsed' in data:
            if type(data['sidebar_collapsed']) is not bool:
                return 'Χρειάζεται boolean για τη σύμπτυξη μενού.'
            self.settings.sidebar_collapsed = data['sidebar_collapsed']
        nf_err = self._apply_notes_folder_pref(data)
        if nf_err:
            return nf_err
        from . import advanced
        err = advanced.apply_preferences(self.settings, self.agent, data)
        if not err and self.agent is not None and 'advanced_features' in data and not data.get('apply_now', True):
            note = self.agent.defer_setting_change('advanced_features', apply_now=False)
            self.notice = note.get('notice', '')
        return err

    def upload_attachment(self,data):
        if self.busy or not self.agent:return {'error':'Συνδέσου και περίμενε να τελειώσει η εργασία.'}
        if data.get('project') is not None and (data.get('project')!=str(self.agent.ws.root) or (data.get('session_id') or '')!=(self.session_id or '')):return {'error':'Άλλαξε η συνομιλία. Επίλεξε ξανά το συνημμένο.'}
        from .attachments import Attachments
        try:return Attachments(self.agent.ws).upload(data.get('name',''),data.get('base64',''))
        except (OSError,ValueError,TypeError) as exc:return {'error':str(exc)}

    def capture_screenshot(self, data=None):
        if self.busy or not self.agent:return {'error':'Συνδέσου πρώτα σε project.'}
        try:
            import io, base64
            from PIL import ImageGrab
            from .attachments import Attachments
            img = ImageGrab.grab()
            buf = io.BytesIO()
            img.save(buf, format='PNG')
            b64 = base64.b64encode(buf.getvalue()).decode('ascii')
            name = f'screenshot-{int(time.time())}.png'
            return Attachments(self.agent.ws).upload(name, b64)
        except Exception as exc:
            return {'error': f'Δεν λήφθηκε στιγμιότυπο οθόνης: {exc}'}

    def connect(self, provider: str, base_url: str, model: str, api_key: str,
                project: str, max_steps: int = 50, verify: str = "", confirm_key_destination: bool = False,
                context_active_max_bytes: int | None = None, auto_compact_threshold: float | None = None) -> dict:
        from .agent import Akatikito  # τοπικό import: αποφεύγει κύκλο

        with self._lock:
            if self.busy:
                return {"error": "Περίμενε να ολοκληρωθεί η τρέχουσα εργασία."}
            if self.self_update is not None:
                return {"error": "Ολοκλήρωσε ή ακύρωσε πρώτα την αυτοαναβάθμιση."}
            # Το UI στέλνει κενή διεύθυνση για τους έτοιμους παρόχους — τη βρίσκουμε εδώ.
            resolved_url = (base_url or "").strip() or PROVIDERS.get(provider, "")
            # Κενό πεδίο κλειδιού; → ξαναχρησιμοποίησε το αποθηκευμένο κλειδί του πάροχου.
            entered_key = (api_key or "").strip()
            key = entered_key or self.settings.key_for(provider)
            try:
                destination = endpoint_identity(resolved_url)
                known = self.settings.key_origins.get(provider) or ((self.settings.base_url or PROVIDERS.get(provider,'')) if self.settings.provider == provider else PROVIDERS.get(provider,''))
                known = endpoint_identity(known) if known else ''
            except ValueError as exc:
                return {'error':str(exc)}
            if key and not entered_key and known != destination and not confirm_key_destination:
                return {'error':'Το αποθηκευμένο κλειδί ανήκει σε διαφορετική διεύθυνση.',
                        'requires_key_confirmation':True, 'destination':destination}
            try:
                steps = int(max_steps)
            except (TypeError, ValueError):
                steps = 50
            picked_model = ((model or "").strip() or self.settings.models.get(provider)
                            or (self.settings.model if provider == self.settings.provider else "")
                            or (PROVIDER_MODELS.get(provider) or [""])[0])
            if not picked_model:
                return {"error": "Διάλεξε μοντέλο για αυτόν τον πάροχο ή φόρτωσε τη λίστα μοντέλων."}
            fu, fk = self._resolve_routing_creds(self.settings.fast_provider)
            su, sk = self._resolve_routing_creds(self.settings.smart_provider)
            fbu, fbk = self._resolve_routing_creds(self.settings.fallback_provider)
            config = Config(
                model=picked_model,
                fast_provider=self.settings.fast_provider,
                fast_model=self.settings.fast_model,
                fast_base_url=fu,
                fast_api_key=fk,
                smart_provider=self.settings.smart_provider,
                smart_model=self.settings.smart_model,
                smart_base_url=su,
                smart_api_key=sk,
                fallback_provider=self.settings.fallback_provider,
                fallback_model=self.settings.fallback_model,
                fallback_base_url=fbu,
                fallback_api_key=fbk,
                base_url=resolved_url,
                api_key=key,
                max_steps=max(1,min(150,steps)),
                verify_command=(verify or "").strip(),
                checkpoints=self.settings.checkpoints, code_engine_mode=self.settings.code_engine_mode, code_engine_workers=self.settings.code_engine_workers, reasoning_effort=self.settings.reasoning_effort, turn_budget_seconds=self.settings.turn_budget_seconds, max_steps_ceiling=self.settings.max_steps_ceiling,
                auto_compact_threshold=clamp_auto_compact_threshold(auto_compact_threshold, self.settings.auto_compact_threshold),
                context_active_max_bytes=clamp_context_active_max_bytes(context_active_max_bytes, self.settings.context_active_max_bytes),
                ui_language=self.settings.ui_language,
                notes_folder=self.settings.notes_folder,
                email_account_path=self._configured_email_account_str(),
            )
            try:
                new_agent = Akatikito(root=project, config=config)
            except Exception as exc:  # noqa: BLE001 — μήνυμα λάθους, όχι κρασάρισμα του server
                return {"error": f"{type(exc).__name__}: {exc}"}
            import copy
            updated = copy.deepcopy(self.settings)
            updated.provider = provider
            updated.base_url = (base_url or "").strip()
            updated.model = picked_model
            updated.models[provider] = picked_model
            updated.max_steps = config.max_steps
            updated.auto_compact_threshold = config.auto_compact_threshold
            updated.context_active_max_bytes = config.context_active_max_bytes
            updated.verify_command = (verify or "").strip()
            updated.project = project
            updated.remember_project(project)
            if key:
                updated.set_key(provider, key)
                updated.key_origins[provider] = destination
            updated.onboarding_complete = True
            try:self._save_settings(updated)
            except (OSError,ValueError):
                return {'error':'Δεν αποθηκεύτηκαν οι ρυθμίσεις. Ο οδηγός δεν ολοκληρώθηκε· η προηγούμενη σύνδεση διατηρήθηκε.'}
            self.settings=updated
            self.agent=new_agent
            from . import advanced
            self.agent._blocked_advanced_tools = advanced.blocked_tools(updated)
            self.agent.ws.advanced_settings = updated
            self.agent._ui_sub = self.agent.events.subscribe(self.emit_event)
            self._bind_permissions(self.agent)
            self.store = SessionStore(project)
            self.session_id = None
            self.transcript = []
            self.streaming = None
            self.files = []
            self.error = ""
            self.busy = False
            self.notice = "Συνδέθηκες."
            from .features import AGENDA_LOCK
            with AGENDA_LOCK:
                self._load_auto_queue()
            if not getattr(self, '_gateway_worker', False):
                threading.Thread(target=self._auto_connect_mcp, daemon=True).start()
            return self.status()

    def _auto_connect_mcp(self):
        try:
            self.mcp.auto_connect()
        except Exception:
            pass

    def _ce_status(self, agent): from .code_engine_orchestrator import status_snapshot; return status_snapshot(self.settings, agent, busy=self.busy)
    def usage_status(self):
        agent=self.agent;view=self.usage_ledger.view(agent.cache_id if agent else '')
        if agent:
            missing=max(0,agent.tokens.get('prompt_tokens',0)-view['session'].get('prompt_tokens',0))
            if missing:view['session']={**view['session'],'unknown':view['session'].get('unknown',0)+1,'legacy_prompt_tokens':missing}
        return view

    def usage_insights(self, month: str = "") -> dict:
        try:
            return self.usage_ledger.monthly_insights(month or None)
        except (OSError, ValueError) as exc:
            return {"error": str(exc)}

    def status(self) -> dict:
        agent = self.agent
        streaming = self.streaming
        detected = ""
        if agent is not None and not agent.config.verify_command:
            try:
                detected = detect_verify(agent.ws.root)
            except Exception:  # noqa: BLE001
                detected = ""
        gateway=self.gateway.status()
        remote_approvals=[{**row,"id":"gateway:"+row["id"],"channel":True} for row in gateway.get("approvals",[])]
        return {
            "gateway": gateway, "queued_messages": self.msg_queue.list_items(__import__('akatikito.message_queue', fromlist=['active_queue_key']).active_queue_key(self)),
            "app_root": str(APP_ROOT),
            "connected": agent is not None,
            "fast_provider": self.settings.fast_provider,
            "fast_model": self.settings.fast_model,
            "smart_provider": self.settings.smart_provider,
            "smart_model": self.settings.smart_model,
            "fallback_provider": self.settings.fallback_provider,
            "fallback_model": self.settings.fallback_model, "code_engine": self._ce_status(agent),
            "suggested_project_focus": getattr(self, "suggested_project_focus", None),
            "busy": self.busy,
            "project": str(agent.ws.root) if agent else self.settings.project,
            "recent_projects": list(self.settings.recent_projects),
            "model": agent.config.model if agent else self.settings.model,
            "provider": self.settings.provider,
            "mode": agent.mode if agent else modes.DEFAULT_MODE,
            "mode_label": (("Αυτόματο · " if agent.config.auto_mode and not agent._manual_mode else "") + modes.label(agent.mode)) if agent else "",
            "auto_mode": bool(agent and agent.config.auto_mode and not agent._manual_mode),
            "verify": agent.config.verify_command if agent else self.settings.verify_command,
            "detected_verify": detected,
            "tokens": agent.tokens if agent else {},
            "context": agent.context.metrics if agent else {},
            "turn_usage": agent.turn_usage if agent else {},
            "transcript": self.transcript,
            "stream": dict(streaming) if streaming else None,
            "error": self.error,
            "notice": self.notice,
            "session_id": self.session_id,
            "version": _version(),
            "files": list(self.files),
            "files_project": str(self._files_root()),
            "last_seq": self.event_seq,
            "self_update": self.self_update.status() if self.self_update else None,
            "restart_required": self.restart_required,
            'voice':self.voice_status(),
            'onboarding':{'complete':self.settings.onboarding_complete},
            'mcp':self.mcp_status(),
            'usage_ledger':self.usage_status(),
            'subtasks':list(agent.subtasks) if agent else [],
            'todos':list(agent.task.todos) if agent else [],
            'reminders':self.reminders(),
            'agenda':self.agenda_list().get('tasks',[]),
            'approvals':self.approvals.pending()+remote_approvals,'approval_breaker':self.approvals.is_breaker_tripped(self.session_id),
            'clarify':self.clarify.pending_for(self.session_id), 'plan_pending':plan_gate.pending(agent),
            'reasoning_effort':self.settings.reasoning_effort,
            'learning':self.learning_summary(),
            'preferences': {
                'autonomous': self.settings.autonomous,
                'cautious_edits': self.settings.cautious_edits,
                'checkpoints': self.settings.checkpoints,
                'supports_vision': bool(agent and agent.config.supports_vision),
                'advanced_view': self.settings.advanced_view,
                'advanced_features': list(self.settings.advanced_features),
                'daily_budget': self.settings.daily_budget,
                'ui_language': self.settings.ui_language,
                'ui_theme': self.settings.ui_theme,
                'ui_font_size': self.settings.ui_font_size,
                'sidebar_collapsed': self.settings.sidebar_collapsed,
                'notes_folder': self.settings.notes_folder,
                'background_service': self.settings.background_service,
            },
            'background_service_status': self.background_service_status(),
            'advanced_catalog': __import__('akatikito.advanced', fromlist=['catalog']).catalog(self.settings),
        }

    # ---------------------------------------------------------------- chat

    def _maybe_route_self_upgrade(self, resolved: str) -> tuple[dict | None, bool]:
        if self.self_update is not None or not requests_self_upgrade(resolved, str(self.agent.ws.root)):
            return None, False
        from . import advanced
        if not advanced.enabled(self.settings, "self_update"):
            return {"error": "Η αυτοαναβάθμιση είναι κλειστή. Ενεργοποίησέ την από Ρυθμίσεις → Advanced."}, False
        if getattr(self, "_gateway_worker", False):
            return {"error": "Η ελεγχόμενη αυτοαναβάθμιση γίνεται από το παράθυρο της εφαρμογής."}, False
        if self.agent._manual_mode and self.agent.mode == "ask":
            return {"error": "Για αυτοαναβάθμιση επίλεξε Αυτόματο ή Κώδικα από το μενού."}, False
        requested_mode = self.agent.mode if self.agent._manual_mode else modes.classify(resolved)
        result = self.start_upgrade()
        if result.get("error"):
            return result, False
        if requested_mode == "architect":
            self.agent.set_mode("architect")
        return None, True

    def send(self, text: str, attachments=None, submission_id: str = "") -> dict:
        prev = self.submissions.get(submission_id) if submission_id else None
        if prev is not None: return {**prev, "duplicate": True}
        if self.restart_required: return {"error": "Η αναβάθμιση εφαρμόστηκε. Κλείσε και άνοιξε την εφαρμογή."}
        if self.agent is None: return {"error": "Δεν έχεις συνδεθεί ακόμα."}
        if self.busy:
            from .message_queue import enqueue_if_busy
            res = enqueue_if_busy(self, text, attachments)
            self.submissions.record(submission_id, res) if res.get("ok") else None
            return res
        voice_job=self.voice.status().get('job') or {}
        if self.voice.busy() and voice_job.get('kind')=='transcribe':return {'error':'Ολοκλήρωσε ή ακύρωσε πρώτα την υπαγόρευση.'}
        text = (text or "").strip(); __import__("akatikito.code_engine_orchestrator", fromlist=["sync_pending_to_agent"]).sync_pending_to_agent(self)
        if not text: return {"error": "Κενό μήνυμα."}
        from .attachments import Attachments
        try: attachment_blocks,attachment_names=Attachments(self.agent.ws).content(attachments or [],self.agent.config.supports_vision)
        except (OSError,ValueError,TypeError) as exc:return {'error':str(exc)}
        from .intent import resolve_selection
        resolved, _ = resolve_selection(text, self.agent.messages)
        routed = False
        boundary_seq = self.event_seq
        route_err, routed = self._maybe_route_self_upgrade(resolved)
        if route_err: return route_err
        routed = __import__("akatikito.projects_hub", fromlist=["maybe_auto_isolate_new_project"]).maybe_auto_isolate_new_project(self, resolved, already_routed=routed)
        if routed: boundary_seq = self.event_seq
        if resolved != text:
            self.agent._pending_owner_goal = resolved
            self.agent.task.begin(resolved, self.agent.messages)
        self.busy = True
        self.streaming = None
        self.stop_flag = False
        self.error = ""
        self.started_at = time.time()
        model_name = self.agent.config.model
        provider = self.settings.provider
        self.transcript.append({"role": "user", "text": text, "attachments":attachment_names})
        self._save_session()
        self.agent._session_id = str(self.session_id or "")
        self.push("user", text=text)

        run_agent = self.agent
        self.suggested_project_focus = None
        from .session_runner import run_chat_turn
        threading.Thread(
            target=run_chat_turn,
            args=(self, run_agent, text, attachment_blocks, model_name, provider),
            daemon=True,
        ).start()
        out = {"ok": True, "conversation_changed": True, "last_seq": boundary_seq} if routed else {"ok": True}
        self.submissions.record(submission_id, out)
        return out

    def steer(self, text: str) -> dict:
        clean = str(text or "").strip()
        if not clean:
            return {"error": "Κενή οδηγία."}
        if self.agent is None or not self.busy:
            return {"error": "Δεν εκτελείται εργασία αυτή τη στιγμή."}
        self.agent.steer(clean)
        self.transcript.append({"role": "user", "text": "🧭 " + clean})
        self.push("steer", text=clean)
        return {"ok": True}

    def stop(self) -> dict:
        self.stop_flag = True
        self.approvals.cancel(session_id=self.session_id or None)
        self.clarify.cancel(session_id=self.session_id or None)
        scheduled = getattr(self, "_scheduled_active", None)
        if scheduled is not None:
            try:
                scheduled.stop()
            except Exception:
                pass
        if self.agent is not None:
            self.agent.stop()
            self.push("stopped_request")
        return {"ok": True}

    # ---------------------------------------------------------------- ρυθμίσεις

    def set_mode(self, name: str) -> dict:
        if self.busy:
            return {"error": "Περίμενε να ολοκληρωθεί η απάντηση."}
        if self.agent is None:
            return {"error": "Δεν έχεις συνδεθεί."}
        ok = self.agent.set_mode(name)
        return {"ok": ok, "mode": self.agent.mode, "label": self.status()["mode_label"], "auto_mode": self.status()["auto_mode"]}

    def change_model(self, name: str) -> dict:
        name = (name or "").strip()
        if not name:
            return {"error": "Διάλεξε μοντέλο."}
        if self.busy:
            return {"error": "Το μοντέλο αλλάζει όταν ολοκληρωθεί η απάντηση."}
        if self.agent is None:
            return {"error": "Δεν έχεις συνδεθεί."}
        try:
            self.agent.change_model(name)
            self.agent.config.supports_vision=endpoint_identity(self.agent.config.base_url)+'|'+name in self.settings.vision_models
            self.settings.model = name
            self.settings.models[self.settings.provider] = name
            self.settings.save()
            return {"ok": True, "model": name}
        except Exception as exc:  # noqa: BLE001
            return {"error": f"{type(exc).__name__}: {exc}"}

    def providers(self) -> dict:
        saved = self.settings
        return {
            "providers": list(PROVIDERS),
            "hints": PROVIDER_HINTS,
            "suggested": PROVIDER_MODELS,
            "current": saved.provider,
            "base_url": saved.base_url,
            "model": saved.model,
            "models": saved.models,
            "project": saved.project,
            "max_steps": saved.max_steps,
            "auto_compact_threshold": saved.auto_compact_threshold,
            "context_active_max_bytes": saved.context_active_max_bytes,
            "verify": saved.verify_command,
            "keys": {name: short_key(saved.key_for(name)) for name in saved.known_providers()},
            "warning": saved.warning,
            'onboarding':{'complete':saved.onboarding_complete},
        }

    def load_models(self, provider: str, base_url: str, api_key: str) -> dict:
        url = (base_url or "").strip() or PROVIDERS.get(provider, "")
        entered = (api_key or '').strip()
        key = entered or self.settings.key_for(provider)
        try:
            known = self.settings.key_origins.get(provider) or ((self.settings.base_url or PROVIDERS.get(provider,'')) if self.settings.provider == provider else PROVIDERS.get(provider,''))
            if key and not entered and (not known or endpoint_identity(known) != endpoint_identity(url)):
                return {'models':[], 'error':'Επιβεβαίωσε πρώτα τη νέα διεύθυνση με Σύνδεση πριν σταλεί αποθηκευμένο κλειδί.'}

            found = list_models(url, key, force=True)
            return {"models": found, "error": "" if found else "Ο πάροχος δεν επέστρεψε μοντέλα."}
        except Exception as exc:  # noqa: BLE001
            from .onboarding_helpers import friendly_connection_error
            return {"models": [], "error": friendly_connection_error(exc, self.settings.ui_language)}

    def backups(self) -> list[dict]:
        return self.agent.ws.list_backups(limit=20) if self.agent else []

    def restore(self, backup: str) -> dict:
        if self.agent is None:
            return {"error": "Δεν έχεις συνδεθεί."}
        try:
            restored = self.agent.ws.restore(backup)
            return {"ok": True, "restored": restored}
        except Exception as exc:  # noqa: BLE001
            return {"error": str(exc)}

    def voice_status(self):
        return {**self.voice.status(),'model':self.settings.voice_model,'language':self.settings.voice_language}

    def configure_voice(self,data):
        from .voice_worker import MODELS,LANGUAGES
        model=data.get('model',self.settings.voice_model)
        language=data.get('language',self.settings.voice_language)
        if self.busy or self.voice.busy():return {'error':'Περίμενε να ολοκληρωθεί η εργασία.'}
        if model not in MODELS or language not in LANGUAGES:return {'error':'Μη έγκυρη ρύθμιση φωνής.'}
        self.settings.voice_model=model;self.settings.voice_language=language;self._save_settings()
        return self.voice_status()

    def start_voice(self,data,prepare=False):
        from .voice import VoiceError
        if self.busy:return {'error':'Περίμενε να ολοκληρωθεί η εργασία.'}
        try:
            if prepare:return self.voice.prepare(self.settings.voice_model)
            if not self.agent:return {'error':'Συνδέσου πρώτα σε project.'}
            context=[str(self.agent.ws.root),self.session_id or '']
            if [data.get('project'),data.get('session_id') or '']!=context:return {'error':'Άλλαξε η συνομιλία. Η υπαγόρευση δεν στάλθηκε.'}
            return self.voice.transcribe(data.get('base64'),data.get('mime'),self.settings.voice_model,
                                         self.settings.voice_language,context)
        except (VoiceError,OSError,TypeError) as exc:return {'error':str(exc)}

    def close(self):
        if self.agent:self.agent.stop()
        self.approvals.cancel()
        self.voice.close()
        self.mcp.close()
        if getattr(self, 'mobile_bridge', None):
            self.mobile_bridge.stop()

    def mcp_connect(self,name):
        if self.busy or not self.agent:return {'error':'Συνδέσου και ολοκλήρωσε την εργασία.'}
        self.busy=True
        def run():
            try:self.mcp.connect(name,lambda details:self.approvals.request(self.agent.ws.root,'mcp_connect',details,'dangerous',stopped=lambda:self.stop_flag),stopped=lambda:self.stop_flag)
            except Exception as exc:self.error=str(exc);self.push('fatal',text=str(exc))
            finally:self.busy=False;self.push('done')
        self.stop_flag=False;threading.Thread(target=run,daemon=True).start();return {'ok':True}

    def mcp_status(self):
        try:
            pub=self.mcp.public_configs()
            warnings={}
            for n,c in self.mcp.servers.items():
                if getattr(c,'warnings',[]):warnings[n]=list(c.warnings)
            for n,w in getattr(self.mcp,'auto_warnings',{}).items():
                if w:warnings.setdefault(n,[]).extend(w)
            return {
                'configured':list(pub),
                'configs':pub,
                'connected':[n for n,c in self.mcp.servers.items() if not getattr(c,'closed',False)],
                'tools':[n for n,r in self.mcp.entries.items() if not getattr(self.mcp.servers.get(r['server']),'closed',True)],
                'server_tools':self.mcp.server_tools(),
                'warnings':warnings,
            }
        except (OSError,ValueError) as exc:return {'error':str(exc),'configured':[],'configs':{},'connected':[],'tools':[],'server_tools':{}}

    def mcp_save(self,data):
        if self.busy:return {'error':'Περίμενε να ολοκληρωθεί η εργασία.'}
        try:
            self.mcp.save_server(str(data.get('name') or '').strip(),data.get('config') or {})
            return {'ok':True,'mcp':self.mcp_status()}
        except (OSError,ValueError) as exc:return {'error':str(exc)}

    def mcp_import(self,data):
        if self.busy:return {'error':'Περίμενε να ολοκληρωθεί η εργασία.'}
        try:
            res=self.mcp.import_json(str(data.get('json') or ''))
            return {'ok':True,'imported':res['imported'],'mcp':self.mcp_status()}
        except (OSError,ValueError) as exc:return {'error':str(exc)}

    def mcp_remove(self,name):
        if self.busy:return {'error':'Περίμενε να ολοκληρωθεί η εργασία.'}
        try:
            self.mcp.remove_server(str(name or '').strip())
            return {'ok':True,'mcp':self.mcp_status()}
        except (OSError,ValueError) as exc:return {'error':str(exc)}



from .app_api_server import _version, make_handler, start_server  # noqa: E402, F401
