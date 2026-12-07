// Akatikito Gemini — Antigravity 2.0 UI Experience Layer
// Pure DOM creation (createElement & textContent only), CC <= 12 per function.
(function (root) {
  'use strict';

  let atItems = [];
  let atActiveIdx = 0;
  let inspectActive = false;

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

  // ---------- 1. Collapsed Parallel Tool Call Group Accordion ----------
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
    const slashMenu = byId('slash-menu');
    if (slashMenu && slashMenu.style) slashMenu.style.display = 'none';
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
    const wrapped = function () {
      const out = prev.apply(this, arguments);
      try {
        compactConsecutiveTools();
        ensurePreviewInspectorButton();
      } catch (_e) { /* UI resilience */ }
      return out;
    };
    wrapped._agStudioWrapped = true;
    root.updateBadges = wrapped;
  }

  function init() {
    const staleSteps = byId('ag-steps-card');
    if (staleSteps) staleSteps.remove();
    const staleFocus = byId('ag-focus-pill');
    if (staleFocus) staleFocus.remove();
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
