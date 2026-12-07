// Akatikito Gemini — Antigravity 2.0 UI Experience Layer
// Pure DOM creation (createElement & textContent only), CC <= 12 per function.
(function (root) {
  'use strict';

  let atItems = [];
  let atActiveIdx = 0;
  let inspectActive = false;
  let stepsCollapsed = false;

  function byId(id) {
    return typeof document !== 'undefined' ? document.getElementById(id) : null;
  }

  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function tr(elTxt, enTxt) {
    const v = String(root.currentUiLang || byId('ui-lang')?.value || 'el').toLowerCase();
    return v.startsWith('en') ? enTxt : elTxt;
  }

  // ---------- 1. Antigravity Left Sidebar CTA & Health Footer ----------
  function mountAntigravitySidebar() {
    const sb = byId('sidebar');
    if (!sb || byId('ag-sidebar-cta')) return;
    const cta = el('div');
    cta.id = 'ag-sidebar-cta';
    const btn = el('button', 'btn primary', tr('＋ Νέα Συνομιλία', '＋ New Conversation'));
    btn.type = 'button';
    btn.id = 'ag-new-chat-btn';
    btn.onclick = () => {
      if (typeof root.showTab === 'function') root.showTab('sess');
      if (typeof root.newSession === 'function') root.newSession();
    };
    cta.appendChild(btn);
    sb.appendChild(cta);

    const foot = el('div');
    foot.id = 'ag-sidebar-foot';
    const docSpan = el('span', '', tr('● Γιατρός: Έτοιμος', '● Doctor: Ready'));
    docSpan.id = 'ag-doc-status';
    const verSpan = el('span', '', byId('ver')?.textContent || 'Antigravity UI');
    verSpan.id = 'ag-ver-foot';
    foot.append(docSpan, verSpan);
    sb.appendChild(foot);
  }

  // ---------- 2. Topbar Live Focus Pill & Live Steps Card ----------
  function mountTopbarFocusPill() {
    const topbar = byId('topbar');
    if (!topbar || byId('ag-focus-pill')) return;
    const pill = el('span');
    pill.id = 'ag-focus-pill';
    const dot = el('span');
    dot.id = 'ag-focus-dot';
    const txt = el('span', '', '');
    txt.id = 'ag-focus-text';
    pill.append(dot, txt);
    const anchor = byId('busy-badge');
    if (anchor && anchor.parentNode === topbar) topbar.insertBefore(pill, anchor);
    else topbar.appendChild(pill);
  }

  function syncFocusPill(statusObj) {
    const pill = byId('ag-focus-pill');
    const txt = byId('ag-focus-text');
    if (!pill || !txt) return;
    const busy = Boolean(statusObj && statusObj.busy);
    pill.classList.toggle('active', busy);
    if (!busy) return;
    const label = (statusObj && (statusObj.activity || statusObj.step_label)) || tr('Εκτέλεση βημάτων agent…', 'Running agent steps…');
    txt.textContent = String(label);
  }

  function ensureStepsCard() {
    const ws = byId('chat-workspace');
    if (!ws) return null;
    let card = byId('ag-steps-card');
    if (card) return card;
    card = el('div');
    card.id = 'ag-steps-card';
    card.style.display = 'none';
    const head = el('button');
    head.type = 'button';
    head.id = 'ag-steps-head';
    const left = el('span');
    const cnt = el('span', '', '0/0');
    cnt.id = 'ag-steps-count';
    const title = el('span', '', tr('Πλάνο Εκτέλεσης (Live Steps)', 'Execution Plan (Live Steps)'));
    left.append(cnt, title);
    const chev = el('span', 'hint', '▾');
    chev.id = 'ag-steps-chev';
    head.append(left, chev);
    const body = el('div');
    body.id = 'ag-steps-body';
    head.onclick = () => {
      stepsCollapsed = !stepsCollapsed;
      body.style.display = stepsCollapsed ? 'none' : 'flex';
      chev.textContent = stepsCollapsed ? '▸' : '▾';
    };
    card.append(head, body);
    const chat = byId('chat');
    if (chat && chat.parentNode === ws) ws.insertBefore(card, chat);
    else ws.appendChild(card);
    return card;
  }

  function syncStepsCard(statusObj) {
    const todos = Array.isArray(statusObj && statusObj.todos) ? statusObj.todos : [];
    const card = ensureStepsCard();
    if (!card) return;
    if (!todos.length) {
      card.style.display = 'none';
      return;
    }
    card.style.display = 'block';
    const body = byId('ag-steps-body');
    const cnt = byId('ag-steps-count');
    if (!body || !cnt) return;
    body.replaceChildren();
    let doneCount = 0;
    for (const item of todos) {
      const st = String(item.status || '').toLowerCase();
      const isDone = st === 'done' || st === 'completed' || item.done === true;
      const isRun = st === 'in_progress' || st === 'active';
      if (isDone) doneCount += 1;
      const row = el('div', 'ag-step-row');
      const icon = el('span', '', isDone ? '✓' : isRun ? '⟳' : '○');
      const lbl = el('span', isDone ? 'ag-step-done' : '', item.content || item.title || item.text || '');
      row.append(icon, lbl);
      body.appendChild(row);
    }
    cnt.textContent = doneCount + '/' + todos.length;
  }

  // ---------- 3. Collapsed Parallel Tool Call Group Accordion ----------
  function isToolNode(node) {
    if (!node || !node.classList) return false;
    return node.classList.contains('tool-msg') || node.classList.contains('tool-card') || node.classList.contains('pro-tool-row');
  }

  function wrapToolRun(chat, runNodes) {
    const first = runNodes[0];
    if (!first || first.parentNode !== chat) return;
    const grp = el('div', 'ag-tool-group collapsed');
    const btn = el('button', 'ag-tool-group-btn');
    btn.type = 'button';
    const lbl = el('span', '', tr(`⚡ Εκτελέστηκαν ${runNodes.length} ενέργειες εργαλείων`, `⚡ Executed ${runNodes.length} tool actions`));
    const chev = el('span', 'hint', '▸');
    btn.append(lbl, chev);
    const body = el('div', 'ag-tool-group-body');
    btn.onclick = () => {
      const col = grp.classList.toggle('collapsed');
      chev.textContent = col ? '▸' : '▾';
    };
    chat.insertBefore(grp, first);
    for (const n of runNodes) body.appendChild(n);
    grp.append(btn, body);
  }

  function compactConsecutiveTools() {
    const chat = byId('chat');
    if (!chat || !Array.isArray(chat.children) && !chat.children) return;
    const kids = Array.from(chat.children || []);
    let run = [];
    for (const child of kids) {
      if (isToolNode(child)) {
        run.push(child);
      } else {
        if (run.length >= 3) wrapToolRun(chat, run);
        run = [];
      }
    }
    if (run.length >= 3) wrapToolRun(chat, run);
  }

  // ---------- 4. Live @ Context Mentions Chips & Autocomplete ----------
  function addContextChip(token) {
    const box = byId('ag-context-chips');
    const prompt = byId('prompt');
    if (!box || !token) return;
    const existing = Array.from(box.children || []).some((c) => c.dataset && c.dataset.tok === token);
    if (!existing) {
      const chip = el('span', 'ag-chip');
      chip.dataset.tok = token;
      const lbl = el('span', '', token);
      const rm = el('button', '', '×');
      rm.type = 'button';
      rm.onclick = () => chip.remove();
      chip.append(lbl, rm);
      box.appendChild(chip);
    }
    if (prompt && !String(prompt.value || '').includes(token)) {
      const cur = String(prompt.value || '');
      const replaced = cur.replace(/@([^\s@]*)$/, token + ' ');
      prompt.value = replaced !== cur ? replaced : (cur ? cur + ' ' + token + ' ' : token + ' ');
      prompt.focus?.();
    }
    closeAtPopover();
  }

  function closeAtPopover() {
    const pop = byId('ag-at-popover');
    if (pop) pop.style.display = 'none';
    atItems = [];
  }

  function renderAtPopover(items) {
    const pop = byId('ag-at-popover');
    const bar = byId('inputbar');
    if (!pop || !bar) return;
    atItems = items || [];
    atActiveIdx = 0;
    if (!atItems.length) {
      closeAtPopover();
      return;
    }
    pop.replaceChildren();
    atItems.forEach((it, idx) => {
      const btn = el('button', 'ag-at-item' + (idx === 0 ? ' active' : ''));
      btn.type = 'button';
      const tok = el('span', 'ag-at-tok', it.token);
      const desc = el('span', 'ag-at-desc', it.desc || it.kind || '');
      btn.append(tok, desc);
      btn.onclick = () => addContextChip(it.token);
      pop.appendChild(btn);
    });
    pop.style.display = 'flex';
    if (typeof bar.getBoundingClientRect === 'function') {
      const r = bar.getBoundingClientRect();
      pop.style.left = Math.max(12, Math.round(r.left)) + 'px';
      pop.style.bottom = Math.max(18, Math.round((root.innerHeight || 800) - r.top + 8)) + 'px';
    }
  }

  async function queryAtMentions(q) {
    if (typeof root.api !== 'function') return;
    const r = await root.api('/api/ag/context-suggest', { query: q, limit: 14 });
    if (r && Array.isArray(r.items)) renderAtPopover(r.items);
  }

  function handlePromptAtInput() {
    const prompt = byId('prompt');
    if (!prompt) return;
    const val = String(prompt.value || '');
    const m = /(?:^|\s)@([^\s@]*)$/.exec(val);
    if (!m) {
      closeAtPopover();
      return;
    }
    queryAtMentions(m[1] || '');
  }

  function handlePromptAtKeydown(e) {
    const pop = byId('ag-at-popover');
    if (!pop || pop.style.display !== 'flex' || !atItems.length) return;
    if (e.key === 'Escape') {
      e.preventDefault();
      closeAtPopover();
      return;
    }
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const delta = e.key === 'ArrowDown' ? 1 : -1;
      atActiveIdx = (atActiveIdx + delta + atItems.length) % atItems.length;
      Array.from(pop.children || []).forEach((c, i) => c.classList?.toggle('active', i === atActiveIdx));
      return;
    }
    if (e.key === 'Enter' || e.key === 'Tab') {
      e.preventDefault();
      if (atItems[atActiveIdx]) addContextChip(atItems[atActiveIdx].token);
    }
  }

  function mountComposerAtSupport() {
    const bar = byId('inputbar');
    const prompt = byId('prompt');
    if (!bar || !prompt || byId('ag-context-chips')) return;
    const chips = el('div');
    chips.id = 'ag-context-chips';
    if (prompt.parentNode === bar) bar.insertBefore(chips, prompt);
    else bar.appendChild(chips);

    const pop = el('div');
    pop.id = 'ag-at-popover';
    pop.setAttribute('role', 'listbox');
    document.body?.appendChild(pop);

    const dockLeft = byId('composer-dock')?.children?.[0];
    if (dockLeft && !byId('ag-at-btn')) {
      const atBtn = el('button', 'composer-pill', '@ Context');
      atBtn.type = 'button';
      atBtn.id = 'ag-at-btn';
      atBtn.title = tr('Προσθήκη @αρχείου, @φακέλου, @git-diff, @terminal ή @memory', 'Attach @file, @folder, @git-diff, @terminal or @memory');
      atBtn.onclick = (ev) => {
        ev?.stopPropagation?.();
        queryAtMentions('');
      };
      dockLeft.appendChild(atBtn);
    }
    prompt.addEventListener?.('input', handlePromptAtInput);
    prompt.addEventListener?.('keydown', handlePromptAtKeydown, true);
  }

  // ---------- 5. Visual Preview Inspector (Point & Edit on /preview/*) ----------
  function togglePreviewInspector() {
    const frame = byId('page-dock-frame');
    const btn = byId('ag-inspect-btn');
    if (!frame) return;
    const curSrc = String(frame.getAttribute('src') || '');
    if (!curSrc) return;
    inspectActive = !inspectActive;
    btn?.classList?.toggle('active', inspectActive);
    const clean = curSrc.replace(/[?&]ag_inspect=1/, '');
    const next = inspectActive ? (clean + (clean.includes('?') ? '&' : '?') + 'ag_inspect=1') : clean;
    frame.setAttribute('src', next);
  }

  function ensurePreviewInspectorButton() {
    const head = byId('page-dock-head');
    if (!head || byId('ag-inspect-btn')) return;
    const btn = el('button', 'btn', tr('🎯 Επιλογή', '🎯 Inspect'));
    btn.type = 'button';
    btn.id = 'ag-inspect-btn';
    btn.style.cssText = 'width:auto;padding:0 8px;font-size:11px';
    btn.title = tr('Κλικ σε στοιχείο της σελίδας για αποστολή στο chat', 'Click any element in preview to reference in chat');
    btn.onclick = togglePreviewInspector;
    const maxBtn = byId('page-dock-max');
    if (maxBtn && maxBtn.parentNode === head) head.insertBefore(btn, maxBtn);
    else head.appendChild(btn);
  }

  function bindPreviewPickListener() {
    if (typeof root.addEventListener !== 'function') return;
    root.addEventListener('message', (ev) => {
      const frame = byId('page-dock-frame');
      if (!frame || !ev || !ev.data || ev.data.type !== 'akatikito_preview_pick') return;
      if (frame.contentWindow && ev.source !== frame.contentWindow) return;
      const sel = String(ev.data.selector || 'element');
      const txt = String(ev.data.text || '').slice(0, 48);
      const snippet = txt ? `[Preview ${sel}: "${txt}"] ` : `[Preview ${sel}] `;
      const prompt = byId('prompt');
      if (prompt) {
        prompt.value = (prompt.value ? prompt.value + ' ' : '') + snippet;
        prompt.focus?.();
      }
      if (inspectActive) togglePreviewInspector();
    });
  }

  // ---------- 6. 4th Auxiliary Tab: Agents, Worktrees & Live Terminal ----------
  function renderWorktreeCard(ct, pane) {
    const ready = ct.stage === 'awaiting_apply';
    const card = el('div', 'ag-aux-card' + (ready ? ' ready' : ''));
    const top = el('div', 'ag-aux-row');
    top.append(el('strong', '', '🛡 ' + ct.task_id), el('span', 'hint', ct.stage));
    const desc = el('div', '', ct.description || '');
    const files = el('div', 'hint', tr('Αρχεία: ', 'Files: ') + ((ct.changed_files || []).join(', ') || '—'));
    card.append(top, desc, files);
    if (ready) {
      const actions = el('div', 'ag-aux-row');
      const applyB = el('button', 'btn primary', tr('✓ Εφαρμογή (SHA-256)', '✓ Apply (SHA-256)'));
      applyB.type = 'button';
      applyB.onclick = async () => {
        const r = await root.api?.('/api/ag/coding-task-decide', { task_id: ct.task_id, decision: 'apply', fingerprint: ct.fingerprint });
        root.showNotice?.(r && r.error ? 'err' : 'ok', (r && r.error) || tr('Εφαρμόστηκε το worktree!', 'Worktree applied!'));
        refreshAgentsPane();
      };
      const discB = el('button', 'btn', tr('Απόρριψη', 'Discard'));
      discB.type = 'button';
      discB.onclick = async () => {
        await root.api?.('/api/ag/coding-task-decide', { task_id: ct.task_id, decision: 'discard' });
        refreshAgentsPane();
      };
      actions.append(applyB, discB);
      card.appendChild(actions);
    }
    pane.appendChild(card);
  }

  function renderProcessCard(proc, pane) {
    const card = el('div', 'ag-aux-card');
    const top = el('div', 'ag-aux-row');
    top.append(el('strong', '', '🖥 ' + (proc.label || proc.proc_id)), el('span', 'hint', proc.status));
    const pre = el('pre', 'ag-term-pre', proc.tail || tr('(καμία έξοδος)', '(no output)'));
    card.append(top, pre);
    if (proc.running) {
      const row = el('div', 'ag-stdin-row');
      const inp = el('input');
      inp.placeholder = tr('Είσοδος stdin + Enter…', 'Send stdin + Enter…');
      const sendB = el('button', 'btn', '↵');
      sendB.type = 'button';
      sendB.style.width = 'auto';
      const sendFn = async () => {
        if (!inp.value) return;
        await root.api?.('/api/ag/bg-action', { action: 'stdin', proc_id: proc.proc_id, text: inp.value });
        inp.value = '';
        refreshAgentsPane();
      };
      inp.onkeydown = (e) => { if (e.key === 'Enter') { e.preventDefault(); sendFn(); } };
      sendB.onclick = sendFn;
      const stopB = el('button', 'btn danger', '■');
      stopB.type = 'button';
      stopB.style.width = 'auto';
      stopB.onclick = async () => {
        await root.api?.('/api/ag/bg-action', { action: 'stop', proc_id: proc.proc_id });
        refreshAgentsPane();
      };
      row.append(inp, sendB, stopB);
      card.appendChild(row);
    }
    pane.appendChild(card);
  }

  async function refreshAgentsPane() {
    const pane = byId('wb-agents-pane');
    if (!pane || typeof root.api !== 'function') return;
    const r = await root.api('/api/ag/agents-state', {});
    if (!r || r.error) return;
    pane.replaceChildren();

    // Quick Interactive Terminal Launcher
    const launch = el('div', 'ag-aux-card');
    const lRow = el('div', 'ag-stdin-row');
    const cmdIn = el('input');
    cmdIn.id = 'ag-new-term-cmd';
    cmdIn.placeholder = tr('Νέα εντολή background (π.χ. python -i)…', 'Start background process…');
    const startB = el('button', 'btn primary', '▶');
    startB.type = 'button';
    startB.style.width = 'auto';
    startB.onclick = async () => {
      if (!cmdIn.value.trim()) return;
      const res = await root.api('/api/ag/bg-action', { action: 'start', command: cmdIn.value.trim() });
      if (res && res.error) root.showNotice?.('err', res.error);
      cmdIn.value = '';
      refreshAgentsPane();
    };
    lRow.append(cmdIn, startB);
    launch.append(el('strong', '', tr('🖥 Ζωντανό Τερματικό (stdin/stdout)', '🖥 Live Terminal (stdin/stdout)')), lRow);
    pane.appendChild(launch);

    (r.coding_tasks || []).forEach((ct) => renderWorktreeCard(ct, pane));
    (r.bg_processes || []).forEach((p) => renderProcessCard(p, pane));

    const rulesCnt = (r.rules || []).length;
    const hooksCnt = (r.hooks || []).length;
    const meta = el('div', 'hint', tr(`Κανόνες (.agent/rules): ${rulesCnt} · Zero-token Hooks: ${hooksCnt}`, `Rules: ${rulesCnt} · Hooks: ${hooksCnt}`));
    pane.appendChild(meta);
  }

  function mountAgentsWorkbenchTab() {
    const tabs = byId('wb-tabs');
    const panel = byId('files-panel');
    if (!tabs || !panel || byId('wb-tab-agents')) return;
    const b = el('button', 'wb-tab', 'Agents');
    b.type = 'button';
    b.id = 'wb-tab-agents';
    b.onclick = () => root.ProStudio?.applyWorkbenchTab?.('agents');
    tabs.appendChild(b);

    const pane = el('div');
    pane.id = 'wb-agents-pane';
    panel.appendChild(pane);
  }

  function hookStatusUpdates() {
    const prev = root.updateBadges;
    if (typeof prev !== 'function' || prev._agStudioWrapped) return;
    const wrapped = function (s) {
      const out = prev.apply(this, arguments);
      try {
        syncFocusPill(s);
        syncStepsCard(s);
        compactConsecutiveTools();
        ensurePreviewInspectorButton();
      } catch (_e) { /* UI resilience */ }
      return out;
    };
    wrapped._agStudioWrapped = true;
    root.updateBadges = wrapped;
  }

  function init() {
    mountAntigravitySidebar();
    mountTopbarFocusPill();
    mountComposerAtSupport();
    mountAgentsWorkbenchTab();
    ensurePreviewInspectorButton();
    bindPreviewPickListener();
    hookStatusUpdates();
  }

  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
    else init();
  }

  root.AntigravityStudio = {
    init,
    refreshAgents: refreshAgentsPane,
    queryAtMentions,
    addContextChip,
    compactConsecutiveTools,
  };
})(typeof globalThis !== 'undefined' ? globalThis : window);
