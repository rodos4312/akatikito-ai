// MEU-style Session Tabs bar & Projects Hub Auto-Focus banner.
(function (root) {
  'use strict';

  let openTabs = [];
  let cachedRows = [];
  let dismissedFocusPath = '';

  function byId(id) {
    return document.getElementById(id);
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

  async function applyOpenedSession(st) {
    if (!st || st.error) return;
    if (typeof root.clearStream === 'function') root.clearStream();
    if (typeof root.clearFileView === 'function') root.clearFileView();
    const chatEl = byId('chat');
    if (chatEl) chatEl.replaceChildren();
    if (typeof root.renderTranscript === 'function') root.renderTranscript(st.transcript || []);
    if (Array.isArray(st.live_events) && typeof root.addStep === 'function') {
      for (const ev of st.live_events) {
        if (ev && ev.kind) root.addStep(ev.kind, ev.data || {});
      }
    }
    if (st.stream && typeof root.syncStream === 'function') root.syncStream(st.stream);
    if (typeof root.updateBadges === 'function') root.updateBadges(st);
    if (typeof root.loadSessions === 'function') await root.loadSessions();
    if (typeof root.poll === 'function') await root.poll();
  }

  async function openTabSession(tab) {
    if (typeof root.api !== 'function') return;
    const st = await root.api('/api/session/open', { id: tab.id, project: tab.project });
    if (st && st.error) { root.showNotice?.('err', st.error); return; }
    await applyOpenedSession(st);
  }

  function buildTabButton(tab, isAct, currentSid, currentProj) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'sess-tab' + (isAct ? ' active' : '');
    const lbl = document.createElement('span');
    lbl.className = 'sess-tab-title';
    lbl.textContent = tab.title || 'Συνομιλία';
    btn.appendChild(lbl);
    if (tab.running) btn.appendChild(Object.assign(document.createElement('span'), { className: 'sess-spin' }));
    else if (tab.unread) btn.appendChild(Object.assign(document.createElement('span'), { className: 'sess-unread' }));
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
      list.push({ id: '', project: currentProj || '', title: 'Νέα συνομιλία', running: false, unread: false });
    } else if (!list.length) {
      list.push({ id: currentSid, project: currentProj || '', title: 'Συνομιλία', running: false, unread: false });
    }
    for (const tab of list) {
      const isAct = tab.id === (currentSid || '') && (!tab.project || tab.project === (currentProj || ''));
      bar.appendChild(buildTabButton(tab, isAct, currentSid, currentProj));
    }
    const add = document.createElement('button');
    add.type = 'button';
    add.className = 'sess-tab-add';
    add.textContent = '＋';
    add.title = 'Νέα συνομιλία';
    add.onclick = () => { if (typeof root.newSession === 'function') root.newSession(); };
    bar.appendChild(add);
  }

  function syncOpenTabs(currentSid, currentProj, rows) {
    if (Array.isArray(rows)) cachedRows = rows.slice();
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
      if (typeof ws.insertBefore === 'function') ws.insertBefore(bar, anchor);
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

  function patchHooks() {
    if (typeof root.updateBadges === 'function' && !root.updateBadges._stWrapped) {
      const orig = root.updateBadges;
      const wrapped = function (s) {
        const res = orig.apply(this, arguments);
        if (s && typeof s === 'object') {
          renderProjectFocusBanner(s.suggested_project_focus || null);
          syncOpenTabs(s.session_id || '', s.project || '');
        }
        return res;
      };
      wrapped._stWrapped = true;
      root.updateBadges = wrapped;
    }
  }

  root.applyOpenedSession = applyOpenedSession;
  root.SessionTabsUI = { syncOpenTabs, renderSessionTabsBar, renderProjectFocusBanner, patchHooks, applyOpenedSession };
  if (typeof document !== 'undefined' && document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', patchHooks, { once: true });
  } else {
    patchHooks();
  }
})(globalThis);
