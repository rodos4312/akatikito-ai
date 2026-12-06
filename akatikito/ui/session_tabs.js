// MEU-style Session Tabs bar, Per-Tab Drafts, Attention Badges, Bg-Done Toast & Projects Hub Auto-Focus.
(function (root) {
  'use strict';

  let openTabs = [];
  let cachedRows = [];
  let dismissedFocusPath = '';
  let activeDraftKey = '';
  const draftsByKey = Object.create(null);
  let toastTimer = null;

  function byId(id) {
    return document.getElementById(id);
  }

  function draftKey(sid, proj) {
    return `${proj || ''}::${sid || '__new__'}`;
  }

  function stashCurrentDraft() {
    const el = byId('prompt');
    if (!el || !activeDraftKey) return;
    const v = el.value || '';
    if (v) draftsByKey[activeDraftKey] = v;
    else delete draftsByKey[activeDraftKey];
  }

  function restoreDraftFor(sid, proj) {
    const nextKey = draftKey(sid, proj);
    if (activeDraftKey && activeDraftKey !== nextKey) stashCurrentDraft();
    activeDraftKey = nextKey;
    const el = byId('prompt');
    if (!el) return;
    const saved = draftsByKey[nextKey] || '';
    if (el.value !== saved) {
      el.value = saved;
      if (typeof root.grow === 'function') root.grow(el);
    }
  }

  function ensureTabsBar() {
    const ws = byId('chat-workspace');
    if (!ws) return null;
    let bar = byId('session-tabs-bar');
    if (!bar) {
      bar = document.createElement('div');
      bar.id = 'session-tabs-bar';
      if (typeof ws.insertBefore === 'function' && ws.firstElementChild) ws.insertBefore(bar, ws.firstElementChild);
      else ws.appendChild(bar);
    }
    return bar;
  }

  function replayLiveEvents(events, stream) {
    if (Array.isArray(events) && typeof root.addStep === 'function') {
      for (const ev of events) {
        if (ev && ev.kind) root.addStep(ev.kind, ev.data || {});
      }
    }
    if (stream && typeof root.syncStream === 'function') root.syncStream(stream);
  }

  async function applyOpenedSession(st) {
    if (!st || st.error) return;
    stashCurrentDraft();
    root.clearStream?.(); root.ChatPro?.resetTrail?.();
    root.clearFileView?.();
    byId('chat')?.replaceChildren();
    root.renderTranscript?.(st.transcript || []);
    replayLiveEvents(st.live_events, st.stream);
    restoreDraftFor(st.session_id || '', st.project || '');
    root.MsgQueueUI?.renderQueueBar?.(st.queued_messages || []);
    root.updateBadges?.(st);
    await root.loadSessions?.();
    await root.poll?.();
  }

  async function openTabSession(tab) {
    if (typeof root.api !== 'function') return;
    stashCurrentDraft();
    const st = await root.api('/api/session/open', { id: tab.id, project: tab.project });
    if (st && st.error) { root.showNotice?.('err', st.error); return; }
    await applyOpenedSession(st);
  }

  function showBgDoneToast(ev) {
    if (!ev || !ev.session_id || typeof document === 'undefined' || !document.body) return;
    let box = byId('bg-done-toast');
    if (!box) {
      box = document.createElement('div');
      box.id = 'bg-done-toast';
      box.setAttribute(
        'style',
        'position:fixed;right:18px;bottom:76px;z-index:999;display:flex;align-items:center;gap:10px;'
        + 'padding:9px 12px;border-radius:10px;border:1px solid var(--border);background:var(--panel2);'
        + 'box-shadow:0 8px 24px rgba(0,0,0,.35);font-size:12.5px;max-width:360px'
      );
      document.body.appendChild(box);
    }
    box.replaceChildren();
    const label = document.createElement('span');
    label.textContent = ev.error
      ? `⚠️ Σφάλμα σε «${ev.title || ev.session_id}»`
      : `✅ Ολοκληρώθηκε: «${ev.title || ev.session_id}»`;
    const openBtn = document.createElement('button');
    openBtn.type = 'button';
    openBtn.className = 'btn primary';
    openBtn.setAttribute('style', 'width:auto;padding:3px 9px;font-size:11.5px');
    openBtn.textContent = 'Άνοιγμα';
    openBtn.onclick = () => {
      box.style.display = 'none';
      openTabSession({ id: ev.session_id, project: ev.project || '' });
    };
    const closeBtn = document.createElement('button');
    closeBtn.type = 'button';
    closeBtn.className = 'btn';
    closeBtn.setAttribute('style', 'width:auto;padding:2px 6px;font-size:11px');
    closeBtn.textContent = '✕';
    closeBtn.onclick = () => { box.style.display = 'none'; };
    box.append(label, openBtn, closeBtn);
    box.style.display = 'flex';
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { if (box) box.style.display = 'none'; }, 8000);
  }

  function buildTabButton(tab, isAct, currentSid, currentProj) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'sess-tab' + (isAct ? ' active' : '');
    const lbl = document.createElement('span');
    lbl.className = 'sess-tab-title';
    lbl.textContent = tab.title || 'Συνομιλία';
    btn.appendChild(lbl);
    if (tab.needs_approval) {
      const attn = document.createElement('span');
      attn.className = 'sess-attn';
      attn.textContent = '⚠️';
      attn.title = 'Ζητάει έγκριση';
      btn.appendChild(attn);
    } else if (tab.running) {
      btn.appendChild(Object.assign(document.createElement('span'), { className: 'sess-spin' }));
    } else if (tab.unread) {
      btn.appendChild(Object.assign(document.createElement('span'), { className: 'sess-unread' }));
    }
    if (tab.id) {
      const x = document.createElement('span');
      x.className = 'sess-tab-x';
      x.textContent = '×';
      x.title = 'Κλείσιμο καρτέλας';
      x.onclick = (e) => {
        e?.stopPropagation?.();
        openTabs = openTabs.filter((t) => !(t.id === tab.id && t.project === tab.project));
        renderSessionTabsBar(currentSid, currentProj);
      };
      btn.appendChild(x);
      btn.onclick = () => { if (!isAct) openTabSession(tab); };
    }
    return btn;
  }

  function renderSessionTabsBar(currentSid, currentProj) {
    const bar = ensureTabsBar();
    if (!bar) return;
    bar.replaceChildren();
    const list = openTabs.slice();
    if (!currentSid) {
      list.push({ id: '', project: currentProj || '', title: 'Νέα συνομιλία', running: false, unread: false, needs_approval: false });
    } else if (!list.length) {
      list.push({ id: currentSid, project: currentProj || '', title: 'Συνομιλία', running: false, unread: false, needs_approval: false });
    }
    for (const tab of list) {
      const isAct = tab.id === (currentSid || '') && (!tab.project || tab.project === (currentProj || ''));
      bar.appendChild(buildTabButton(tab, isAct, currentSid, currentProj));
    }
    const add = document.createElement('button');
    add.type = 'button';
    add.className = 'sess-tab-add';
    add.textContent = '＋';
    add.title = 'Νέα συνομιλία στο ίδιο έργο';
    add.onclick = () => {
      stashCurrentDraft();
      if (typeof root.newSession === 'function') root.newSession({ keepProject: true });
    };
    bar.appendChild(add);
  }

  function syncOpenTabs(currentSid, currentProj, rows) {
    if (Array.isArray(rows)) cachedRows = rows.slice();
    if (!activeDraftKey) activeDraftKey = draftKey(currentSid, currentProj);
    if (currentSid && !openTabs.some((t) => t.id === currentSid && t.project === currentProj)) {
      const meta = cachedRows.find((r) => r.id === currentSid && r.project === currentProj);
      openTabs.push({ id: currentSid, project: currentProj || '', title: (meta && meta.title) || 'Συνομιλία' });
      if (openTabs.length > 6) openTabs = openTabs.slice(-6);
    }
    for (const tab of openTabs) {
      const meta = cachedRows.find((r) => r.id === tab.id && r.project === tab.project);
      if (meta) {
        tab.title = meta.title || tab.title;
        tab.running = Boolean(meta.running);
        tab.unread = Boolean(meta.unread);
        tab.needs_approval = Boolean(meta.needs_approval);
      }
    }
    renderSessionTabsBar(currentSid, currentProj);
  }

  async function applyProjectFocus(bar, info) {
    dismissedFocusPath = info.path;
    bar.classList?.remove('show');
    if (typeof root.api !== 'function') return;
    const sw = await root.api('/api/project/switch', { project: info.path });
    if (sw && sw.error) { root.showNotice?.('err', sw.error); return; }
    if (sw && typeof root.updateBadges === 'function') root.updateBadges(sw);
    if (typeof root.loadSessions === 'function') root.loadSessions();
    root.showNotice?.('ok', `Εστίαση στο έργο: ${info.name || info.path}`);
  }

  function renderProjectFocusBanner(info) {
    const ws = byId('chat-workspace');
    const anchor = byId('attachment-panel') || byId('inputbar');
    if (!ws || !anchor) return;
    let bar = byId('proj-focus-banner');
    if (!bar) {
      bar = document.createElement('div');
      bar.id = 'proj-focus-banner';
      if (anchor.parentNode === ws && typeof ws.insertBefore === 'function') ws.insertBefore(bar, anchor);
      else ws.appendChild(bar);
    }
    if (!info || !info.path || info.path === dismissedFocusPath) {
      bar.classList?.remove('show');
      bar.replaceChildren();
      return;
    }
    bar.replaceChildren();
    const txt = document.createElement('span');
    txt.textContent = `📂 Δημιουργήθηκε νέο έργο «${info.name || info.path}» — θέλεις να εστιάσεις μόνο σε αυτό;`;
    const acts = document.createElement('span');
    acts.style.cssText = 'display:inline-flex;gap:6px;align-items:center;flex:none';
    const go = document.createElement('button');
    go.type = 'button';
    go.className = 'btn primary';
    go.style.cssText = 'width:auto;padding:4px 10px;font-size:12px';
    go.textContent = '📂 Εστίαση στο έργο';
    go.onclick = () => applyProjectFocus(bar, info);
    const dim = document.createElement('button');
    dim.type = 'button';
    dim.className = 'btn';
    dim.style.cssText = 'width:auto;padding:4px 8px;font-size:12px';
    dim.textContent = '✕';
    dim.title = 'Απόρριψη';
    dim.onclick = () => { dismissedFocusPath = info.path; bar.classList?.remove('show'); };
    acts.append(go, dim);
    bar.append(txt, acts);
    bar.classList?.add('show');
  }

  const EFFORT_CYCLE = ['', 'low', 'medium', 'high'];
  const EFFORT_LABELS = { '': 'Think: Auto', low: 'Think: Low', medium: 'Think: Med', high: 'Think: High' };

  function syncReasoningPill(effort) {
    const cur = EFFORT_LABELS[effort || ''] ? (effort || '') : '';
    let btn = byId('reasoning-effort-pill');
    if (!btn) {
      const anchor = byId('code-engine-pill') || byId('model-badge');
      if (!anchor || !anchor.parentNode) return;
      btn = document.createElement('button');
      btn.id = 'reasoning-effort-pill';
      btn.type = 'button';
      btn.className = 'btn';
      btn.setAttribute('style', 'width:auto;padding:3px 8px;font-size:11.5px;flex:none');
      btn.title = 'Επίπεδο σκέψης μοντέλου (Reasoning Effort: Auto / Low / Med / High)';
      btn.onclick = async () => {
        const now = btn.dataset.effort || '';
        const next = EFFORT_CYCLE[(EFFORT_CYCLE.indexOf(now) + 1) % EFFORT_CYCLE.length];
        syncReasoningPill(next);
        if (typeof root.api === 'function') await root.api('/api/reasoning_effort', { effort: next });
      };
      anchor.parentNode.insertBefore(btn, anchor.nextSibling);
    }
    btn.dataset.effort = cur;
    btn.textContent = EFFORT_LABELS[cur];
  }

  function patchHooks() {
    if (typeof root.updateBadges === 'function' && !root.updateBadges._stWrapped) {
      const orig = root.updateBadges;
      const wrapped = function (s) {
        const res = orig.apply(this, arguments);
        if (s && typeof s === 'object') {
          renderProjectFocusBanner(s.suggested_project_focus || null);
          syncOpenTabs(s.session_id || '', s.project || '');
          syncReasoningPill(s.reasoning_effort || '');
        }
        return res;
      };
      wrapped._stWrapped = true;
      root.updateBadges = wrapped;
    }
    if (typeof root.api === 'function' && !root._stPollHooked) {
      root._stPollHooked = true;
      const origApi = root.api;
      root.api = async function (url) {
        const r = await origApi.apply(this, arguments);
        if (url === '/api/poll' && r && Array.isArray(r.events)) {
          for (const ev of r.events) {
            if (ev && ev.kind === 'bg_session_done' && ev.data) showBgDoneToast(ev.data);
          }
        }
        return r;
      };
    }
  }

  root.applyOpenedSession = applyOpenedSession;
  root.SessionTabsUI = {
    syncOpenTabs, renderSessionTabsBar, renderProjectFocusBanner, patchHooks,
    applyOpenedSession, showBgDoneToast, stashCurrentDraft, restoreDraftFor,
  };
  if (typeof document !== 'undefined' && document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', patchHooks, { once: true });
  } else {
    patchHooks();
  }
})(globalThis);
