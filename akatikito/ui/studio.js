// Akatikito Studio UI: crisp SVG navigation, collapsible sidebar, Settings Master-Detail, Mobile tab.
(function (root) {
  'use strict';

  const SVG_NS = 'http://www.w3.org/2000/svg';
  const NAV_PATHS = {
    sess: 'M4 5h16v11H9l-5 4z',
    agenda: 'M5 5h14v15H5zM8 2v5m8-5v5M5 10h14M8 14h3m3 0h2m-8 4h3',
    providers: 'M12 3v3m-5 1h10a3 3 0 0 1 3 3v8H4v-8a3 3 0 0 1 3-3zM8 13h1m6 0h1M9 17h6',
    plugins: 'M8 3v5m8-5v5M6 8h12v4a6 6 0 0 1-12 0zM12 18v3',
    skills: 'M4 4h6a3 3 0 0 1 3 3v13a4 4 0 0 0-4-3H4zM20 4h-4a3 3 0 0 0-3 3m0 13a4 4 0 0 1 4-3h3z',
    memory: 'M9 4a4 4 0 0 0-6 4 4 4 0 0 0 0 7 4 4 0 0 0 6 5m6-16a4 4 0 0 1 6 4 4 4 0 0 1 0 7 4 4 0 0 1-6 5M12 3v18M6 10h3m6 4h3',
    mobile: 'M7 3h10v18H7zM10 6h4m-3 12h2',
    set: 'M12 3l2 3 4-1 1 4 3 3-3 3-1 4-4-1-2 3-2-3-4 1-1-4-3-3 3-3 1-4 4 1zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6',
  };
  const NAV_ORDER = ['sess', 'agenda', 'providers', 'plugins', 'skills', 'memory', 'mobile', 'set'];
  const SETTINGS_PANES = ['general', 'routing', 'security', 'voice', 'budget'];

  let sidebarCollapsed = false;
  let activeSettingsPane = 'general';
  let searchTimer = null;

  function byId(id) {
    return document.getElementById(id);
  }

  function stripLeadingEmoji(text) {
    return String(text || '')
      .replace(/^[\u{1F000}-\u{1FAFF}\u{2600}-\u{27BF}\uFE0F\u200D\s]+/u, '')
      .trim() || String(text || '').trim();
  }

  function makeSvg(pathData) {
    if (typeof document.createElementNS !== 'function') return null;
    const svg = document.createElementNS(SVG_NS, 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('fill', 'none');
    svg.setAttribute('stroke', 'currentColor');
    svg.setAttribute('stroke-width', '1.75');
    svg.setAttribute('stroke-linecap', 'round');
    svg.setAttribute('stroke-linejoin', 'round');
    const path = document.createElementNS(SVG_NS, 'path');
    path.setAttribute('d', pathData);
    svg.appendChild(path);
    return svg;
  }

  function initNavIcons() {
    const firstTab = byId('tab-sess');
    const nav = firstTab && firstTab.parentElement;
    if (nav && typeof nav.setAttribute === 'function') {
      nav.setAttribute('role', 'tablist');
      nav.setAttribute('aria-orientation', 'vertical');
    }
    for (const key of NAV_ORDER) {
      const btn = byId('tab-' + key);
      if (!btn || byId('studio-label-' + key)) continue;
      const i18nKey = typeof btn.getAttribute === 'function' ? btn.getAttribute('data-i18n') : '';
      const rawText = stripLeadingEmoji(btn.textContent || key);
      if (i18nKey && typeof btn.removeAttribute === 'function') btn.removeAttribute('data-i18n');
      btn.replaceChildren();
      if (typeof btn.setAttribute === 'function') {
        btn.setAttribute('role', 'tab');
        btn.setAttribute('aria-controls', 'view-' + key);
        btn.setAttribute('aria-label', rawText);
        btn.setAttribute('title', rawText);
      }
      const iconWrap = document.createElement('span');
      iconWrap.className = 'studio-nav-icon';
      if (typeof iconWrap.setAttribute === 'function') iconWrap.setAttribute('aria-hidden', 'true');
      const svg = makeSvg(NAV_PATHS[key] || NAV_PATHS.sess);
      if (svg) iconWrap.appendChild(svg);
      const lbl = document.createElement('span');
      lbl.className = 'studio-nav-label';
      lbl.id = 'studio-label-' + key;
      if (i18nKey && typeof lbl.setAttribute === 'function') lbl.setAttribute('data-i18n', i18nKey);
      lbl.textContent = rawText;
      btn.append(iconWrap, lbl);
    }
    if (nav && typeof nav.addEventListener === 'function' && !nav._studioKeyBound) {
      nav._studioKeyBound = true;
      nav.addEventListener('keydown', (e) => {
        if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(e.key)) return;
        const items = NAV_ORDER.map((k) => byId('tab-' + k)).filter(Boolean);
        const idx = items.indexOf(document.activeElement);
        if (idx < 0) return;
        e.preventDefault();
        const next = e.key === 'Home' ? 0
          : e.key === 'End' ? items.length - 1
          : (idx + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length;
        items[next].focus?.();
        items[next].click?.();
      });
    }
  }

  function updateMemoryTabLabel(labelText, pendingCount) {
    const clean = stripLeadingEmoji(labelText || 'Μνήμη');
    const finalText = pendingCount ? `${clean} · ${pendingCount}` : clean;
    const span = byId('studio-label-memory');
    const btn = byId('tab-memory');
    if (span) {
      span.textContent = finalText;
      if (btn && typeof btn.setAttribute === 'function') {
        btn.setAttribute('title', finalText);
        btn.setAttribute('aria-label', finalText);
      }
    } else if (btn) {
      btn.textContent = pendingCount ? `${labelText} · ${pendingCount}` : labelText;
    }
  }

  function refreshNavTooltips() {
    for (const key of NAV_ORDER) {
      const lbl = byId('studio-label-' + key);
      const btn = byId('tab-' + key);
      if (!lbl || !btn) continue;
      const clean = stripLeadingEmoji(lbl.textContent || '');
      if (clean && clean !== lbl.textContent) lbl.textContent = clean;
      if (typeof btn.setAttribute === 'function') {
        btn.setAttribute('title', clean);
        btn.setAttribute('aria-label', clean);
      }
    }
  }

  function applySidebarCollapsed(collapsed) {
    sidebarCollapsed = collapsed === true;
    document.body?.classList?.toggle('sidebar-collapsed', sidebarCollapsed);
    const btn = byId('sidebar-toggle');
    if (btn) {
      btn.textContent = sidebarCollapsed ? '☰' : '⇤';
      if (typeof btn.setAttribute === 'function') {
        btn.setAttribute('aria-expanded', String(!sidebarCollapsed));
        btn.setAttribute('title', sidebarCollapsed ? 'Επέκταση πλαϊνού μενού (Ctrl+\\)' : 'Σύμπτυξη πλαϊνού μενού (Ctrl+\\)');
      }
    }
    const chk = byId('settings-sidebar-collapsed');
    if (chk) chk.checked = sidebarCollapsed;
  }

  async function toggleSidebar(explicit) {
    const next = typeof explicit === 'boolean' ? explicit : !sidebarCollapsed;
    applySidebarCollapsed(next);
    if (typeof root.api === 'function') {
      try {
        await root.api('/api/preferences', { sidebar_collapsed: next });
      } catch (_) {}
    }
  }

  function selectSettingsPane(which) {
    const target = SETTINGS_PANES.includes(which) ? which : 'general';
    activeSettingsPane = target;
    for (const key of SETTINGS_PANES) {
      const pane = byId('set-pane-' + key);
      const nav = byId('set-nav-' + key);
      if (pane) pane.style.display = key === target ? '' : 'none';
      if (nav) {
        nav.classList?.toggle('active', key === target);
        if (typeof nav.setAttribute === 'function') nav.setAttribute('aria-selected', String(key === target));
      }
    }
    if (target === 'budget') loadUsageInsights().catch(() => {});
  }

  async function loadUsageInsights() {
    const box = byId('usage-insights-box');
    if (!box || typeof root.api !== 'function') return;
    const r = await root.api('/api/usage/insights', {});
    if (r.error) { box.textContent = r.error; return; }
    const fmtTok = (n) => n >= 1000 ? (n / 1000).toFixed(1) + 'k' : String(n || 0);
    const totalLine = r.has_prices
      ? `Μήνας ${r.month} · Σύνολο: $${Number(r.total_cost || 0).toFixed(4)} (${r.calls} κλήσεις)`
      : `Μήνας ${r.month} · ${fmtTok((r.prompt_tokens || 0) + (r.completion_tokens || 0))} tokens (${r.calls} κλήσεις · χωρίς ορισμένες τιμές)`;
    const lines = [totalLine];
    if (r.sparkline) lines.push(`Ανά μέρα:    ${r.sparkline}`);
    if (r.cache_hit_pct > 0 || r.cache_saved > 0) {
      const saveTxt = r.cache_saved > 0 ? ` (εξοικονόμηση ~$${Number(r.cache_saved).toFixed(4)})` : '';
      lines.push(`Cache hit:   ${r.cache_hit_pct}%${saveTxt}`);
    }
    if (r.projected_month_cost) lines.push(`Πρόβλεψη:    ~$${Number(r.projected_month_cost).toFixed(2)} / μήνα`);
    if ((r.by_model || []).length) {
      lines.push('Ανά μοντέλο: ' + r.by_model.slice(0, 4).map((m) =>
        `${m.name} ${m.cost > 0 ? '$' + m.cost.toFixed(4) : fmtTok(m.tokens) + ' tok'}`
      ).join(' · '));
    }
    if ((r.by_project || []).length) {
      lines.push('Ανά project: ' + r.by_project.slice(0, 4).map((p) =>
        `${p.name} ${p.cost > 0 ? '$' + p.cost.toFixed(4) : fmtTok(p.tokens) + ' tok'}`
      ).join(' · '));
    }
    box.textContent = lines.join('\n');
  }

  function notifyChatPro(s) {
    if (typeof root.ChatPro !== 'undefined' && root.ChatPro.syncStatus) root.ChatPro.syncStatus(s);
  }

  function syncSettingsControls(s) {
    if (!s || typeof s !== 'object') return;
    const prefs = s.preferences || {};
    if (typeof prefs.sidebar_collapsed === 'boolean' && prefs.sidebar_collapsed !== sidebarCollapsed) {
      applySidebarCollapsed(prefs.sidebar_collapsed);
    }
    const fbp = byId('fallback-provider');
    const fbm = byId('fallback-model');
    if (fbp && document.activeElement !== fbp && typeof s.fallback_provider === 'string') fbp.value = s.fallback_provider;
    if (fbm && document.activeElement !== fbm && typeof s.fallback_model === 'string') fbm.value = s.fallback_model;
    const themeSel = byId('settings-ui-theme');
    if (themeSel && prefs.ui_theme && document.activeElement !== themeSel) themeSel.value = prefs.ui_theme;
    const fontRange = byId('settings-font-size');
    const fontVal = byId('font-size-val');
    const fontLbl = byId('settings-font-val');
    const sz = Number(prefs.ui_font_size || root.currentFontSize || 14);
    if (fontRange && document.activeElement !== fontRange) fontRange.value = String(sz);
    if (fontVal) fontVal.textContent = sz + 'px';
    if (fontLbl) fontLbl.textContent = sz + 'px';
    renderBackgroundStatus(s.background_service_status);
    notifyChatPro(s);
  }

  function searchSessionsFullText(query) {
    clearTimeout(searchTimer);
    const sessionsBox = byId('sessions');
    if (!sessionsBox || !sessionsBox.parentElement) return;
    let hitsBox = byId('sessions-search-hits');
    const q = String(query || '').trim();
    if (q.length < 2) {
      if (hitsBox) { hitsBox.replaceChildren(); hitsBox.style.display = 'none'; }
      return;
    }
    if (!hitsBox) {
      hitsBox = document.createElement('div');
      hitsBox.id = 'sessions-search-hits';
      hitsBox.style.cssText = 'display:none;flex-direction:column;gap:4px;border-top:1px solid var(--border);padding-top:6px;margin-top:4px';
      sessionsBox.parentElement.appendChild(hitsBox);
    }
    searchTimer = setTimeout(async () => {
      if (typeof root.api !== 'function') return;
      try {
        const r = await root.api('/api/sessions/search', { query: q, limit: 10 });
        hitsBox.replaceChildren();
        const rows = (r && r.results) || [];
        if (!rows.length) { hitsBox.style.display = 'none'; return; }
        const hdr = document.createElement('div');
        hdr.className = 'hint';
        hdr.textContent = `Μέσα σε κείμενα (${rows.length}):`;
        hitsBox.appendChild(hdr);
        for (const item of rows) {
          const btn = document.createElement('button');
          btn.className = 'btn';
          btn.style.cssText = 'text-align:left;padding:6px 8px;font-size:11.5px;display:flex;flex-direction:column;gap:2px';
          const title = document.createElement('strong');
          title.textContent = (item.pinned ? '📌 ' : '') + (item.title || item.id);
          const snip = document.createElement('span');
          snip.className = 'hint';
          snip.textContent = item.snippet || '';
          btn.append(title, snip);
          btn.onclick = async () => {
            const st = await root.api('/api/session/open', { id: item.id, project: item.project });
            if (st.error) { root.showNotice?.('err', st.error); return; }
            await root.applyOpenedSession?.(st);
          };
          hitsBox.appendChild(btn);
        }
        hitsBox.style.display = 'flex';
      } catch (_) {}
    }, 220);
  }

  function bindGlobalShortcuts() {
    if (typeof document.addEventListener !== 'function' || document._studioShortcutBound) return;
    document._studioShortcutBound = true;
    document.addEventListener('keydown', (e) => {
      if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key === '\\') {
        e.preventDefault();
        toggleSidebar();
      }
    });
  }

  async function loadFamilyProfiles() {
    const sel = document.getElementById('family-profile-select');
    const stEl = document.getElementById('family-profile-status');
    if (!sel || typeof root.api !== 'function') return;
    try {
      const r = await root.api('/api/profiles');
      sel.replaceChildren();
      for (const p of r.profiles || []) {
        const opt = document.createElement('option');
        opt.value = p.id;
        opt.textContent = `${p.display_name || p.id} (${p.role})`;
        if (r.active && r.active.id === p.id) opt.selected = true;
        sel.appendChild(opt);
      }
      if (stEl) {
        stEl.textContent = r.active
          ? `Ενεργό προφίλ: ${r.active.display_name || r.active.id} (${r.active.role})`
          : 'Ένα προφίλ (προεπιλογή) — τα υπάρχοντα δεδομένα μένουν αυτούσια.';
      }
    } catch (_) {}
  }

  async function switchFamilyProfile() {
    const sel = document.getElementById('family-profile-select');
    if (!sel || !sel.value || typeof root.api !== 'function') return;
    const pin = typeof root.prompt === 'function' ? (root.prompt('Κωδικός PIN (κενό αν δεν απαιτείται):') || '') : '';
    const r = await root.api('/api/profiles/action', { action: 'switch', id: sel.value, pin });
    if (r.error) { root.showNotice?.('err', r.error); return; }
    root.showNotice?.('ok', `Αλλαγή στο προφίλ: ${(r.active && r.active.display_name) || sel.value}`);
    await loadFamilyProfiles();
    root.loadProviders?.();
    root.loadSessions?.();
  }

  async function loadEmailDrafts() {
    const box = document.getElementById('email-drafts-list');
    if (!box || typeof root.api !== 'function') return;
    try {
      const r = await root.api('/api/email/drafts');
      box.replaceChildren();
      const drafts = r.drafts || [];
      if (!drafts.length) { box.textContent = 'Καμία πρόχειρη απάντηση email.'; return; }
      for (const d of drafts) {
        const row = document.createElement('div');
        row.style.cssText = 'display:flex;justify-content:space-between;align-items:center;gap:8px;padding:6px 0;border-bottom:1px solid var(--border)';
        const info = document.createElement('span');
        info.textContent = `${d.to} — ${d.subject} [${d.status}]`;
        const btns = document.createElement('span');
        btns.style.cssText = 'display:flex;gap:6px';
        if (d.status !== 'sent') {
          const sendBtn = document.createElement('button');
          sendBtn.className = 'btn primary';
          sendBtn.style.width = 'auto';
          sendBtn.textContent = 'Αποστολή';
          sendBtn.onclick = () => sendEmailDraft(d.id, d.to, d.subject);
          btns.appendChild(sendBtn);
        }
        const delBtn = document.createElement('button');
        delBtn.className = 'btn';
        delBtn.style.width = 'auto';
        delBtn.textContent = 'Διαγραφή';
        delBtn.onclick = () => deleteEmailDraft(d.id);
        btns.appendChild(delBtn);
        row.append(info, btns);
        box.appendChild(row);
      }
    } catch (_) {}
  }

  async function sendEmailDraft(id, to, subject) {
    if (typeof root.confirm === 'function' && !root.confirm(`Να σταλεί το email προς ${to} με θέμα «${subject}»;`)) return;
    const r = await root.api('/api/email/action', { action: 'send', id, user_approved: true });
    if (r.error) { root.showNotice?.('err', r.error); return; }
    root.showNotice?.('ok', 'Το email στάλθηκε.');
    await loadEmailDrafts();
  }

  async function deleteEmailDraft(id) {
    const r = await root.api('/api/email/action', { action: 'delete', id });
    if (r.error) { root.showNotice?.('err', r.error); return; }
    root.showNotice?.('ok', 'Το πρόχειρο διαγράφηκε.');
    await loadEmailDrafts();
  }

  function renderBackgroundStatus(bg) {
    const chk = document.getElementById('background-service');
    const st = document.getElementById('background-service-status');
    if (chk && bg) chk.checked = !!bg.enabled;
    if (st && bg) st.textContent = bg.running ? 'τρέχει' : 'σταματημένο';
  }

  async function toggleBackgroundService(enabled) {
    if (typeof root.api !== 'function') return;
    const budgetEl = document.getElementById('daily-budget');
    const budget = budgetEl ? Number(budgetEl.value || 0) : undefined;
    const body = { background_service: !!enabled };
    if (enabled && Number.isFinite(budget) && budget > 0) body.daily_budget = budget;
    const r = await root.api('/api/preferences', body);
    if (r.error) {
      root.showNotice?.('err', r.error);
      const chk = document.getElementById('background-service');
      if (chk) chk.checked = !enabled;
      return;
    }
    renderBackgroundStatus(r.background_service_status);
    root.showNotice?.('ok', enabled ? 'Η υπηρεσία 24/7 ξεκίνησε.' : 'Η υπηρεσία 24/7 σταμάτησε.');
  }

  async function stopBackgroundService() {
    if (typeof root.api !== 'function') return;
    const r = await root.api('/api/background/stop', {});
    if (r.error) { root.showNotice?.('err', r.error); return; }
    renderBackgroundStatus(r.background_service_status);
    root.showNotice?.('ok', 'Η υπηρεσία 24/7 σταμάτησε.');
  }

  function slugProfileId(name) {
    const clean = String(name || '').toLowerCase().replace(/[^a-z0-9_-]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 24);
    if (/^[a-z][a-z0-9_-]{1,31}$/.test(clean)) return clean;
    return 'p-' + Math.random().toString(36).slice(2, 8);
  }

  function validateNewProfileForm(name, role, pin, confirmPin) {
    if (!name) return 'Γράψε όνομα για το νέο προφίλ.';
    if (role === 'admin') {
      if (pin.length < 4) return 'Το προφίλ ενήλικα απαιτεί PIN τουλάχιστον 4 χαρακτήρων.';
      if (pin !== confirmPin) return 'Τα δύο πεδία PIN δεν ταιριάζουν.';
    }
    return '';
  }

  async function createFamilyProfile() {
    if (typeof root.api !== 'function') return;
    const name = String(byId('fp-name')?.value || '').trim();
    const role = String(byId('fp-role')?.value || 'restricted').trim();
    const pin = String(byId('fp-pin')?.value || '').trim();
    const confirmPin = String(byId('fp-pin-confirm')?.value || '').trim();
    const adminPin = String(byId('fp-admin-pin')?.value || '').trim();
    const err = validateNewProfileForm(name, role, pin, confirmPin);
    if (err) { root.showNotice?.('err', err); return; }
    const r = await root.api('/api/profiles/action', {
      action: 'create',
      id: slugProfileId(name),
      display_name: name,
      role,
      pin,
      admin_pin: adminPin,
    });
    if (r.error) { root.showNotice?.('err', r.error); return; }
    for (const id of ['fp-name', 'fp-pin', 'fp-pin-confirm', 'fp-admin-pin']) {
      if (byId(id)) byId(id).value = '';
    }
    root.showNotice?.('ok', `Δημιουργήθηκε το προφίλ: ${name}`);
    await loadFamilyProfiles();
  }

  async function openIssueReport(errorContext = '') {
    if (typeof root.api !== 'function') return;
    const prev = await root.api('/api/diagnostics/preview');
    if (prev.error) { root.showNotice?.('err', prev.error); return; }
    let dlg = byId('issue-report-dialog');
    if (!dlg) {
      dlg = document.createElement('div');
      dlg.id = 'issue-report-dialog';
      dlg.setAttribute('role', 'dialog');
      dlg.style.cssText = 'position:fixed;inset:0;z-index:1100;background:#000b;display:flex;align-items:center;justify-content:center;padding:18px';
      document.body.appendChild(dlg);
    }
    const card = document.createElement('div');
    card.style.cssText = 'background:var(--panel);border:1px solid var(--border);border-radius:12px;padding:18px;width:min(620px,100%);max-height:88vh;overflow:auto;display:flex;flex-direction:column;gap:10px';
    const title = document.createElement('h3');
    title.textContent = '🐛 Αναφορά προβλήματος (προεπισκόπηση — τίποτα δεν στέλνεται αυτόματα)';
    const note = document.createElement('textarea');
    note.id = 'issue-report-note';
    note.rows = 3;
    note.placeholder = 'Περίγραψε τι έγινε (προαιρετικό)…';
    if (errorContext) note.value = String(errorContext).slice(0, 300);
    const list = document.createElement('pre');
    list.style.cssText = 'max-height:240px;overflow:auto;font-size:11.5px;white-space:pre-wrap;background:var(--bg);padding:8px;border-radius:8px;border:1px solid var(--border)';
    list.textContent = (prev.files || []).map((f) => `=== ${f.name} (${f.bytes} B) ===\n${f.preview}`).join('\n\n');
    const actions = document.createElement('div');
    actions.style.cssText = 'display:flex;gap:8px;flex-wrap:wrap';
    const saveBtn = document.createElement('button');
    saveBtn.className = 'btn primary';
    saveBtn.style.width = 'auto';
    saveBtn.textContent = '💾 Αποθήκευση zip';
    saveBtn.onclick = async () => {
      const r = await root.api('/api/diagnostics/export', {});
      root.showNotice?.(r.error ? 'err' : 'ok', r.error || ('Αποθηκεύτηκε: ' + (r.path || 'zip')));
    };
    const ghBtn = document.createElement('button');
    ghBtn.className = 'btn';
    ghBtn.style.width = 'auto';
    ghBtn.textContent = '🐙 Άνοιγμα GitHub issue';
    ghBtn.onclick = () => { if (prev.issue_url && typeof root.open === 'function') root.open(prev.issue_url, '_blank', 'noopener'); };
    const closeBtn = document.createElement('button');
    closeBtn.className = 'btn';
    closeBtn.style.width = 'auto';
    closeBtn.textContent = 'Κλείσιμο';
    closeBtn.onclick = () => { dlg.style.display = 'none'; };
    actions.append(saveBtn, ghBtn, closeBtn);
    card.append(title, note, list, actions);
    dlg.replaceChildren(card);
    dlg.style.display = 'flex';
  }

  const collapsedProjects = {};
  const expandedProjects = {};

  function wrapWorkspaceControls(viewSess, firstCard) {
    if (byId('workspace-ctl-group')) return;
    const det = document.createElement('details');
    det.className = 'set-group';
    det.id = 'workspace-ctl-group';
    const sum = document.createElement('summary');
    sum.textContent = '🎯 Τρόπος Εργασίας & Μοντέλο';
    const body = document.createElement('div');
    body.className = 'set-body';
    const heading = firstCard.querySelector?.('h4');
    if (heading) heading.style.display = 'none';
    firstCard.style.border = 'none';
    firstCard.style.padding = '0';
    firstCard.style.background = 'transparent';
    det.append(sum, body);
    if (typeof viewSess.insertBefore === 'function') viewSess.insertBefore(det, firstCard);
    body.appendChild(firstCard);
  }

  function organizeSidebarLayout() {
    const viewSess = byId('view-sess');
    const sessList = byId('sessions');
    if (!viewSess || !sessList) return;
    const sessCard = sessList.parentElement;
    if (sessCard && sessCard.classList) sessCard.classList.add('sessions-shell');
    const firstCard = viewSess.firstElementChild;
    const isMenuCard = firstCard && firstCard !== sessCard && firstCard.classList?.contains('menu-card');
    if (isMenuCard) {
      const newBtn = firstCard.querySelector?.('button[onclick*="newSession"]');
      if (newBtn && typeof viewSess.insertBefore === 'function') {
        newBtn.style.marginBottom = '2px';
        viewSess.insertBefore(newBtn, viewSess.firstElementChild);
      }
      if (sessCard && typeof viewSess.insertBefore === 'function') viewSess.insertBefore(sessCard, firstCard);
      wrapWorkspaceControls(viewSess, firstCard);
    }
    const tabSess = byId('tab-sess');
    if (tabSess && !tabSess._railExpandBound && typeof tabSess.addEventListener === 'function') {
      tabSess._railExpandBound = true;
      tabSess.addEventListener('click', () => { if (sidebarCollapsed) toggleSidebar(false); });
    }
  }

  function makeSessionRow(s, ctx) {
    const source = (s.source && s.source.platform) || 'desktop';
    const isActive = s.id === ctx.currentSession && s.project === ctx.currentProject;
    const row = document.createElement('div');
    row.className = 'sess' + (isActive ? ' active' : '');
    const open = document.createElement('button');
    open.className = 'btn';
    open.textContent = (source === 'desktop' ? '' : `[${source}] `) + (s.title || 'Συνομιλία');
    open.title = s.project ? `${s.title || ''}\n${s.project}` : (s.title || '');
    open.onclick = () => ctx.onOpen(s, source);
    const pin = document.createElement('button');
    pin.className = 'btn sess-act';
    pin.textContent = s.pinned ? '📌' : '📍';
    pin.title = s.pinned ? 'Ξεκαρφίτσωμα' : 'Καρφίτσωμα στην κορυφή';
    pin.onclick = () => ctx.onPin(s);
    const del = document.createElement('button');
    del.className = 'btn del sess-act';
    del.textContent = '🗑';
    if (source !== 'desktop') {
      del.disabled = true;
      del.title = 'Νέα συνομιλία με /new στο κανάλι';
    }
    const ren = document.createElement('button');
    ren.className = 'btn sess-act';
    ren.title = 'Μετονομασία συνομιλίας';
    ren.textContent = '✏️';
    ren.onclick = () => ctx.onRename && ctx.onRename(s);
    del.onclick = () => ctx.onDelete(s);
    const statusDot = s.running
      ? Object.assign(document.createElement('span'), { className: 'sess-spin', title: 'Εκτελείται στο παρασκήνιο' })
      : s.unread
        ? Object.assign(document.createElement('span'), { className: 'sess-unread', title: 'Νέα απάντηση' })
        : null;
    if (statusDot) row.append(open, statusDot, pin, ren, del);
    else row.append(open, pin, ren, del);
    return row;
  }

  function renderProjectGroup(box, key, group, ctx) {
    const wrap = document.createElement('div');
    wrap.className = 'proj-group';
    const hdr = document.createElement('div');
    hdr.className = 'proj-hdr';
    const toggleBtn = document.createElement('button');
    toggleBtn.type = 'button';
    toggleBtn.className = 'proj-hdr-btn';
    const isCollapsed = collapsedProjects[key] === true;
    const icon = document.createElement('span');
    icon.textContent = isCollapsed ? '▸ 📁' : '▾ 📁';
    const name = document.createElement('span');
    name.className = 'proj-hdr-name';
    name.textContent = group.name;
    toggleBtn.title = group.project || group.name;
    toggleBtn.append(icon, name);
    toggleBtn.onclick = () => {
      collapsedProjects[key] = !isCollapsed;
      if (typeof root.loadSessions === 'function') root.loadSessions();
    };
    const addBtn = document.createElement('button');
    addBtn.type = 'button';
    addBtn.className = 'proj-new-btn';
    addBtn.textContent = '＋';
    addBtn.title = `Νέα συνομιλία στο ${group.name}`;
    addBtn.onclick = () => ctx.onNewInProject?.(group.project);
    hdr.append(toggleBtn, addBtn);
    wrap.appendChild(hdr);
    if (!isCollapsed) {
      const itemsWrap = document.createElement('div');
      itemsWrap.className = 'proj-items';
      const showAll = expandedProjects[key] === true;
      const limit = showAll ? group.items.length : 5;
      for (const s of group.items.slice(0, limit)) itemsWrap.appendChild(makeSessionRow(s, ctx));
      if (group.items.length > limit) {
        const more = document.createElement('button');
        more.type = 'button';
        more.className = 'proj-more-btn';
        more.textContent = `Εμφάνιση περισσότερων (+${group.items.length - limit})`;
        more.onclick = () => {
          expandedProjects[key] = true;
          if (typeof root.loadSessions === 'function') root.loadSessions();
        };
        itemsWrap.appendChild(more);
      }
      wrap.appendChild(itemsWrap);
    }
    box.appendChild(wrap);
  }

  function renderFlatSessions(box, sessions, ctx) {
    if (root.SessionTabsUI && typeof root.SessionTabsUI.syncOpenTabs === 'function') {
      root.SessionTabsUI.syncOpenTabs(ctx.currentSession || '', ctx.currentProject || '', sessions);
    }
    box.replaceChildren();
    const pinned = sessions.filter((s) => s.pinned);
    const regular = sessions.filter((s) => !s.pinned);
    if (pinned.length) {
      const ph = document.createElement('div');
      ph.className = 'sess-sec-hdr';
      ph.textContent = 'Καρφιτσωμένα';
      box.appendChild(ph);
      for (const s of pinned) box.appendChild(makeSessionRow(s, ctx));
    }
    if (regular.length) {
      const ch = document.createElement('div');
      ch.className = 'sess-sec-hdr';
      ch.textContent = 'Συνομιλίες';
      box.appendChild(ch);
      for (const s of regular) box.appendChild(makeSessionRow(s, ctx));
    }
  }

  function renderGroupedSessions(box, sessions, ctx) {
    if (root.SessionTabsUI && typeof root.SessionTabsUI.syncOpenTabs === 'function') {
      root.SessionTabsUI.syncOpenTabs(ctx.currentSession || '', ctx.currentProject || '', sessions);
    }
    box.replaceChildren();
    const pinned = [];
    const groups = new Map();
    for (const s of sessions) {
      if (s.pinned) pinned.push(s);
      const pKey = String(s.project || s.project_name || 'general').toLowerCase();
      if (!groups.has(pKey)) {
        groups.set(pKey, { name: s.project_name || 'Γενικά', project: s.project || '', items: [] });
      }
      groups.get(pKey).items.push(s);
    }
    if (pinned.length) {
      const ph = document.createElement('div');
      ph.className = 'sess-sec-hdr';
      ph.textContent = 'Καρφιτσωμένα';
      box.appendChild(ph);
      for (const s of pinned) box.appendChild(makeSessionRow(s, ctx));
    }
    const eh = document.createElement('div');
    eh.className = 'sess-sec-hdr';
    eh.textContent = 'Έργα';
    box.appendChild(eh);
    const activeKey = String(ctx.currentProject || '').toLowerCase();
    const ordered = Array.from(groups.entries()).sort(([ka], [kb]) => (ka === activeKey ? -1 : kb === activeKey ? 1 : 0));
    for (const [key, grp] of ordered) renderProjectGroup(box, key, grp, ctx);
  }

  function _applyPanelWidth(el, w) {
    if (!el || !w) return;
    el.style.width = `${w}px`;
    el.style.minWidth = `${w}px`;
  }

  function _attachPanelResizer(panel, side, storeKey, minW, maxW) {
    if (!panel || panel.querySelector(`.panel-resizer.${side}`)) return;
    const saved = Number(root.localStorage?.getItem(storeKey) || 0);
    if (saved >= minW && saved <= maxW && !panel.classList.contains('collapsed')) {
      _applyPanelWidth(panel, saved);
    }
    const handle = document.createElement('div');
    handle.className = `panel-resizer ${side}`;
    handle.title = 'Σύρε για αλλαγή πλάτους (διπλό κλικ για επαναφορά)';
    handle.addEventListener('dblclick', () => {
      panel.style.width = '';
      panel.style.minWidth = '';
      try { root.localStorage?.removeItem(storeKey); } catch (_) { /* ignore */ }
    });
    handle.addEventListener('mousedown', (ev) => {
      if (panel.classList.contains('collapsed')) return;
      ev.preventDefault();
      const startX = ev.clientX;
      const startW = panel.getBoundingClientRect().width;
      handle.classList.add('dragging');
      document.body.style.userSelect = 'none';
      const onMove = (e) => {
        const dx = side === 'right' ? (e.clientX - startX) : (startX - e.clientX);
        const w = Math.max(minW, Math.min(maxW, Math.round(startW + dx)));
        _applyPanelWidth(panel, w);
        try { root.localStorage?.setItem(storeKey, String(w)); } catch (_) { /* ignore */ }
      };
      const onUp = () => {
        handle.classList.remove('dragging');
        document.body.style.userSelect = '';
        document.removeEventListener('mousemove', onMove);
        document.removeEventListener('mouseup', onUp);
      };
      document.addEventListener('mousemove', onMove);
      document.addEventListener('mouseup', onUp);
    });
    panel.appendChild(handle);
  }

  function initPanelResizers() {
    _attachPanelResizer(byId('sidebar'), 'right', 'akatikito_sidebar_w', 220, 520);
    _attachPanelResizer(byId('files-panel'), 'left', 'akatikito_files_w', 220, 580);
  }

  function boot() {
    initNavIcons();
    organizeSidebarLayout();
    initPanelResizers();
    selectSettingsPane(activeSettingsPane);
    bindGlobalShortcuts();
  }

  root.StudioUI = {
    boot,
    initNavIcons,
    stripLeadingEmoji,
    updateMemoryTabLabel,
    refreshNavTooltips,
    applySidebarCollapsed,
    toggleSidebar,
    selectSettingsPane,
    loadUsageInsights,
    syncSettingsControls,
    searchSessionsFullText,
    loadFamilyProfiles,
    switchFamilyProfile,
    createFamilyProfile,
    loadEmailDrafts,
    sendEmailDraft,
    deleteEmailDraft,
    renderBackgroundStatus,
    toggleBackgroundService,
    stopBackgroundService,
    openIssueReport,
    organizeSidebarLayout,
    renderFlatSessions,
    renderGroupedSessions,
    isSidebarCollapsed: () => sidebarCollapsed,
    activeSettingsPane: () => activeSettingsPane,
  };
  root.toggleSidebar = toggleSidebar;
  root.selectSettingsPane = selectSettingsPane;

  if (typeof document.addEventListener === 'function') {
    document.addEventListener('DOMContentLoaded', boot, { once: true });
  }
})(globalThis);
