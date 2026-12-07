// Akatikito Pro Studio — MEU / Cursor 2-Row Composer, Mode/Model Popovers & 3-Tab IDE Workbench.
(function (root) {
  'use strict';

  const SVG_NS = 'http://www.w3.org/2000/svg';
  const ICONS = {
    mode: 'M12 3l8 4.5v9L12 21l-8-4.5v-9L12 3zM12 12l8-4.5M12 12v9M12 12L4 7.5',
    cpu: 'M9 3v2m6-2v2M9 19v2m6-2v2M3 9h2m-2 6h2m14-6h2m-2 6h2M7 7h10v10H7z',
    branch: 'M6 3v12M18 9a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM6 21a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM18 9a9 9 0 0 1-9 9',
    panel: 'M4 4h16v16H4zM14 4v16',
  };

  let activeWbTab = 'files';
  let lastSessionFiles = [];
  let activePopover = null;

  function byId(id) {
    return typeof document !== 'undefined' ? document.getElementById(id) : null;
  }

  function makeSvg(pathData) {
    if (typeof document === 'undefined' || typeof document.createElementNS !== 'function') return null;
    const svg = document.createElementNS(SVG_NS, 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('fill', 'none');
    svg.setAttribute('stroke', 'currentColor');
    svg.setAttribute('stroke-width', '1.8');
    svg.setAttribute('stroke-linecap', 'round');
    svg.setAttribute('stroke-linejoin', 'round');
    const path = document.createElementNS(SVG_NS, 'path');
    path.setAttribute('d', pathData);
    svg.appendChild(path);
    return svg;
  }

  function uiLang() {
    const v = String(root.currentUiLang || byId('ui-lang')?.value || 'el').toLowerCase().slice(0, 2);
    return v === 'en' ? 'en' : 'el';
  }

  function tr(elText, enText) {
    return uiLang() === 'en' ? enText : elText;
  }

  function closePopover() {
    if (activePopover && activePopover.parentNode) activePopover.remove();
    activePopover = null;
  }

  function openAnchoredPopover(anchor, items) {
    closePopover();
    if (!anchor || typeof document === 'undefined' || !document.body) return;
    const pop = document.createElement('div');
    pop.className = 'pro-popover';
    pop.setAttribute('role', 'menu');
    for (const it of items) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'pro-pop-item' + (it.active ? ' active' : '');
      const lbl = document.createElement('span');
      lbl.textContent = it.label;
      btn.appendChild(lbl);
      if (it.meta) {
        const m = document.createElement('span');
        m.className = 'hint';
        m.textContent = it.meta;
        btn.appendChild(m);
      }
      btn.onclick = () => {
        closePopover();
        it.onSelect();
      };
      pop.appendChild(btn);
    }
    document.body.appendChild(pop);
    activePopover = pop;
    if (typeof anchor.getBoundingClientRect === 'function') {
      const r = anchor.getBoundingClientRect();
      pop.style.left = Math.max(12, Math.round(r.left)) + 'px';
      pop.style.bottom = Math.max(16, Math.round((root.innerHeight || 800) - r.top + 6)) + 'px';
    }
  }

  function openModeMenu(anchor) {
    const sel = byId('mode');
    if (!sel || !sel.options) return;
    const items = [];
    for (let i = 0; i < sel.options.length; i++) {
      const opt = sel.options[i];
      items.push({
        label: String(opt.textContent || opt.value).trim(),
        active: opt.value === sel.value,
        onSelect: () => {
          sel.value = opt.value;
          if (typeof root.setMode === 'function') root.setMode(opt.value);
          syncComposerPills();
        },
      });
    }
    if (items.length) openAnchoredPopover(anchor, items);
  }

  function openModelMenu(anchor) {
    const sel = byId('model');
    const items = [];
    if (sel && sel.options) {
      for (let i = 0; i < sel.options.length; i++) {
        const opt = sel.options[i];
        if (!opt.value) continue;
        items.push({
          label: String(opt.textContent || opt.value).trim(),
          active: opt.value === sel.value,
          onSelect: () => {
            sel.value = opt.value;
            if (typeof root.setModel === 'function') root.setModel(opt.value);
            syncComposerPills();
          },
        });
      }
    }
    items.push({
      label: tr('Ρύθμιση Παρόχων & Μοντέλων…', 'Configure Providers & Models…'),
      meta: '→',
      active: false,
      onSelect: () => { if (typeof root.showTab === 'function') root.showTab('providers'); },
    });
    openAnchoredPopover(anchor, items);
  }

  function makeComposerPill(id, iconKey, fallbackText, onClick) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.id = id;
    btn.className = 'composer-pill';
    const svg = makeSvg(ICONS[iconKey]);
    if (svg) btn.appendChild(svg);
    const txt = document.createElement('span');
    txt.id = id + '-lbl';
    txt.textContent = fallbackText;
    btn.appendChild(txt);
    btn.onclick = (e) => {
      if (e && e.stopPropagation) e.stopPropagation();
      onClick(btn);
    };
    return btn;
  }

  async function runQuickBranch() {
    if (typeof root.api !== 'function') return;
    const r = await root.api('/api/session/branch', {});
    if (r && r.error) {
      root.showNotice?.('err', r.error);
      return;
    }
    root.showNotice?.('ok', tr('Δημιουργήθηκε νέος κλάδος συνομιλίας.', 'Branched current conversation.'));
    if (typeof root.loadSessions === 'function') root.loadSessions();
  }

  function mountComposerDock() {
    const bar = byId('inputbar');
    const prompt = byId('prompt');
    if (!bar || !prompt || byId('composer-dock')) return;

    const dock = document.createElement('div');
    dock.id = 'composer-dock';
    const left = document.createElement('div');
    left.className = 'composer-left';
    const right = document.createElement('div');
    right.className = 'composer-right';

    left.append(
      makeComposerPill('pro-mode-btn', 'mode', tr('Κώδικας', 'Code'), openModeMenu),
      makeComposerPill('pro-model-btn', 'cpu', tr('Μοντέλο', 'Model'), openModelMenu)
    );

    const existing = Array.from(bar.children || []).filter((n) => n !== prompt);
    const branchBtn = document.createElement('button');
    branchBtn.type = 'button';
    branchBtn.id = 'pro-branch-btn';
    branchBtn.className = 'btn';
    branchBtn.title = tr('Διακλάδωση συνομιλίας (/branch)', 'Branch conversation (/branch)');
    const bSvg = makeSvg(ICONS.branch);
    if (bSvg) { bSvg.style.width = '14px'; bSvg.style.height = '14px'; branchBtn.appendChild(bSvg); }
    else branchBtn.textContent = '⑂';
    branchBtn.onclick = runQuickBranch;

    for (const node of existing) {
      if (node.id === 'sendbtn' || node.id === 'stopbtn') continue;
      right.appendChild(node);
    }
    right.appendChild(branchBtn);
    if (byId('stopbtn')) right.appendChild(byId('stopbtn'));
    if (byId('sendbtn')) right.appendChild(byId('sendbtn'));

    dock.append(left, right);
    bar.appendChild(dock);
    dockFloatingPills();
    syncComposerPills();
  }

  function dockFloatingPills() {
    for (const hidId of ['ce-chat-pill', 'ce-topbar-pill']) {
      const legacy = byId(hidId);
      if (legacy) legacy.style.display = 'none';
    }
    const dock = byId('composer-dock');
    const left = dock && dock.children && dock.children[0];
    if (!left) return;
    for (const id of ['reasoning-effort-pill', 'auto-pill']) {
      const pill = byId(id);
      if (pill && pill.parentNode !== left) left.appendChild(pill);
    }
  }

  function syncModePill(statusObj) {
    const modeLbl = byId('pro-mode-btn-lbl');
    if (!modeLbl) return;
    const modeSel = byId('mode');
    const idx = modeSel && modeSel.options ? modeSel.selectedIndex : -1;
    const optText = idx >= 0 && modeSel.options[idx] ? modeSel.options[idx].textContent : '';
    const raw = optText || (statusObj && statusObj.mode_label) || tr('Κώδικας', 'Code');
    modeLbl.textContent = String(raw).replace(/^[^\p{L}\p{N}]+/u, '').trim() || raw;
  }

  function syncModelPill(statusObj) {
    const modelLbl = byId('pro-model-btn-lbl');
    if (!modelLbl) return;
    const modelSel = byId('model');
    const fromStatus = statusObj && statusObj.model ? statusObj.model : '';
    const fromSel = modelSel && modelSel.value ? modelSel.value : '';
    const m = fromStatus || fromSel || root.currentModel || '';
    const shortModel = m.includes('/') ? m.split('/').pop() : m;
    modelLbl.textContent = shortModel || tr('Επιλογή μοντέλου', 'Select model');
    const btn = byId('pro-model-btn');
    const prov = (statusObj && statusObj.provider) || root.currentProvider || '';
    if (btn) btn.title = [prov, m].filter(Boolean).join(' · ');
  }

  function syncComposerPills(statusObj) {
    dockFloatingPills();
    syncModePill(statusObj);
    syncModelPill(statusObj);
  }

  function mountTopbarWorkbenchBtn() {
    const topbar = byId('topbar');
    if (!topbar || byId('pro-wb-toggle')) return;
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.id = 'pro-wb-toggle';
    btn.className = 'btn';
    btn.title = tr('Workbench: Αρχεία / Αλλαγές / Preview (Ctrl+B)', 'Workbench: Files / Changes / Preview (Ctrl+B)');
    const svg = makeSvg(ICONS.panel);
    if (svg) { svg.style.width = '14px'; svg.style.height = '14px'; btn.appendChild(svg); }
    else btn.textContent = '◫';
    btn.onclick = () => { if (typeof root.toggleFiles === 'function') root.toggleFiles(); };
    topbar.appendChild(btn);
  }

  function isWbCoreNode(node) {
    if (!node) return true;
    if (node.classList && node.classList.contains('files-heading')) return true;
    if (node.classList && node.classList.contains('panel-resizer')) return true;
    return node.id === 'wb-tabs';
  }

  function toggleSingleWbChild(child, showFiles) {
    if (!child || !child.dataset) return;
    if (showFiles) {
      if (child.dataset.wbHid === '1') {
        child.style.display = child.dataset.wbPrevDisplay || '';
        delete child.dataset.wbHid;
      }
      return;
    }
    if (child.dataset.wbHid !== '1') {
      child.dataset.wbPrevDisplay = child.style.display || '';
      child.dataset.wbHid = '1';
    }
    child.style.display = 'none';
  }

  function openWbPreviewPane() {
    const known = root.LivePreviewUI && root.LivePreviewUI.current ? root.LivePreviewUI.current() : '';
    if (known && root.PageDock && root.PageDock.open) root.PageDock.open(known);
    else {
      const pageBtn = byId('icon-bar')?.querySelector?.('[data-icon="page"]');
      if (pageBtn && pageBtn.click) pageBtn.click();
    }
    const liveDock = byId('page-dock');
    if (liveDock) {
      liveDock.hidden = false;
      liveDock.style.flex = '1';
      liveDock.style.height = 'auto';
    }
  }

  function activateWorkbenchView(tab, dock) {
    if (dock && tab !== 'preview') {
      dock.hidden = true;
      dock.style.display = 'none';
      dock.style.flex = '';
    }
    if (tab === 'diff') renderDiffWorkbench();
    else if (tab === 'preview') {
      if (dock) dock.style.display = '';
      openWbPreviewPane();
    } else if (tab === 'agents') root.AntigravityStudio?.refreshAgents?.();
  }

  function applyWorkbenchTab(tab) {
    const panel = byId('files-panel');
    if (!panel) return;
    activeWbTab = tab;
    for (const k of ['files', 'diff', 'preview', 'agents']) {
      byId('wb-tab-' + k)?.classList?.toggle('active', k === tab);
    }
    const diffPane = byId('wb-diff-pane');
    const agentsPane = byId('wb-agents-pane');
    const dock = byId('page-dock');
    const keepSet = new Set([diffPane, agentsPane, dock]);
    for (const child of Array.from(panel.children || [])) {
      if (isWbCoreNode(child) || keepSet.has(child)) continue;
      toggleSingleWbChild(child, tab === 'files');
    }
    if (diffPane) diffPane.style.display = tab === 'diff' ? 'flex' : 'none';
    if (agentsPane) agentsPane.style.display = tab === 'agents' ? 'flex' : 'none';
    activateWorkbenchView(tab, dock);
  }

  async function loadSingleFileDiff(relPath, outBox) {
    if (!outBox || typeof root.api !== 'function') return;
    outBox.replaceChildren();
    const loading = document.createElement('span');
    loading.className = 'hint';
    loading.textContent = tr('Φόρτωση diff…', 'Loading diff…');
    outBox.appendChild(loading);
    const r = await root.api('/api/files/diff', { path: relPath });
    outBox.replaceChildren();
    if (!r || r.error) {
      const err = document.createElement('span');
      err.className = 'hint';
      err.textContent = (r && r.error) || tr('Δεν υπάρχει διαθέσιμο diff.', 'No diff available.');
      outBox.appendChild(err);
      return;
    }
    const pre = document.createElement('div');
    pre.className = 'wb-diff-code';
    const lines = Array.isArray(r.lines) ? r.lines : [];
    if (!lines.length) {
      pre.textContent = r.is_new ? tr('Νέο αρχείο (δημιουργήθηκε σε αυτή τη συνεδρία).', 'New file created in this session.') : tr('Καμία διαφορά.', 'No changes.');
    } else {
      for (const row of lines) {
        const ln = document.createElement('div');
        const txt = String(row.text || '');
        ln.className = txt.startsWith('+') ? 'wb-line-add' : txt.startsWith('-') ? 'wb-line-del' : txt.startsWith('@@') ? 'wb-line-hdr' : '';
        ln.textContent = txt;
        pre.appendChild(ln);
      }
    }
    outBox.appendChild(pre);
  }

  function renderDiffWorkbench() {
    const pane = byId('wb-diff-pane');
    if (!pane) return;
    pane.replaceChildren();
    const bar = document.createElement('div');
    bar.className = 'wb-diff-toolbar';
    const title = document.createElement('span');
    title.className = 'hint';
    title.textContent = tr(`Αλλαγμένα αρχεία συνεδρίας (${lastSessionFiles.length})`, `Session modified files (${lastSessionFiles.length})`);
    const undoBtn = document.createElement('button');
    undoBtn.type = 'button';
    undoBtn.className = 'btn';
    undoBtn.style.cssText = 'width:auto;height:24px;padding:0 8px;font-size:11px';
    undoBtn.textContent = tr('↩ Αναίρεση Checkpoint', '↩ Undo Checkpoint');
    undoBtn.onclick = async () => {
      if (typeof root.api !== 'function') return;
      const r = await root.api('/api/checkpoint/undo', {});
      root.showNotice?.(r && r.error ? 'err' : 'ok', (r && r.error) || tr('Έγινε επαναφορά του τελευταίου checkpoint.', 'Restored last checkpoint.'));
    };
    bar.append(title, undoBtn);
    pane.appendChild(bar);

    const codeHost = document.createElement('div');
    if (!lastSessionFiles.length) {
      const empty = document.createElement('span');
      empty.className = 'hint';
      empty.textContent = tr('Δεν έχουν καταγραφεί αλλαγές αρχείων σε αυτή τη συνεδρία.', 'No file modifications in this session yet.');
      pane.appendChild(empty);
      return;
    }
    for (const f of lastSessionFiles) {
      const row = document.createElement('div');
      row.className = 'wb-diff-file';
      const p = document.createElement('strong');
      p.style.cssText = 'overflow:hidden;text-overflow:ellipsis;white-space:nowrap';
      p.textContent = f.path;
      const act = document.createElement('span');
      act.className = 'hint';
      act.textContent = f.action || 'modified';
      row.append(p, act);
      row.onclick = () => loadSingleFileDiff(f.path, codeHost);
      pane.appendChild(row);
    }
    pane.appendChild(codeHost);
    if (lastSessionFiles[0]?.path) loadSingleFileDiff(lastSessionFiles[0].path, codeHost);
  }

  function mountWorkbenchTabs() {
    const panel = byId('files-panel');
    if (!panel || byId('wb-tabs')) return;
    const heading = panel.querySelector?.('.files-heading');
    const tabs = document.createElement('div');
    tabs.id = 'wb-tabs';
    tabs.setAttribute('role', 'tablist');
    const defs = [
      ['files', tr('Αρχεία', 'Files')],
      ['diff', tr('Αλλαγές', 'Changes')],
      ['preview', 'Preview'],
    ];
    for (const [key, label] of defs) {
      const b = document.createElement('button');
      b.type = 'button';
      b.id = 'wb-tab-' + key;
      b.className = 'wb-tab' + (key === 'files' ? ' active' : '');
      b.textContent = label;
      b.onclick = () => applyWorkbenchTab(key);
      tabs.appendChild(b);
    }
    const diffPane = document.createElement('div');
    diffPane.id = 'wb-diff-pane';
    if (heading && heading.parentNode === panel && typeof panel.insertBefore === 'function') {
      panel.insertBefore(tabs, heading.nextSibling || null);
      panel.insertBefore(diffPane, tabs.nextSibling || null);
    } else {
      panel.append(tabs, diffPane);
    }
  }

  function syncProjectShortName(s) {
    const lbl = byId('proj-label');
    if (!lbl || !s) return;
    const raw = String(s.project || s.files_project || '').trim();
    if (!raw) return;
    const parts = raw.replace(/\\/g, '/').replace(/\/+$/, '').split('/');
    const base = parts[parts.length - 1] || raw;
    lbl.textContent = base;
    lbl.title = raw;
  }

  function syncWorkbenchBadges(s) {
    if (!s || typeof s !== 'object') return;
    if (Array.isArray(s.files)) lastSessionFiles = s.files;
    const diffBtn = byId('wb-tab-diff');
    if (diffBtn) {
      const n = lastSessionFiles.length;
      diffBtn.textContent = tr('Αλλαγές', 'Changes') + (n > 0 ? ` (${n})` : '');
    }
    const prevBtn = byId('wb-tab-preview');
    if (prevBtn) {
      const hasHtml = lastSessionFiles.some((f) => /\.html?$/i.test(String(f?.path || '')));
      prevBtn.textContent = hasHtml ? 'Preview ●' : 'Preview';
    }
  }

  function patchLiveSync() {
    if (typeof root.updateBadges === 'function' && !root.updateBadges._proStudioWrapped) {
      const orig = root.updateBadges;
      const wrapped = function (s) {
        const res = orig.apply(this, arguments);
        syncComposerPills(s);
        syncProjectShortName(s);
        syncWorkbenchBadges(s);
        return res;
      };
      wrapped._proStudioWrapped = true;
      root.updateBadges = wrapped;
    }
  }

  function boot() {
    mountTopbarWorkbenchBtn();
    mountComposerDock();
    mountWorkbenchTabs();
    patchLiveSync();
    if (typeof document !== 'undefined' && typeof document.addEventListener === 'function') {
      document.addEventListener('click', (e) => {
        if (!activePopover) return;
        const t = e && e.target;
        if (t && t.closest && (t.closest('.pro-popover') || t.closest('.composer-pill'))) return;
        closePopover();
      });
    }
  }

  root.ProStudio = {
    boot,
    syncComposerPills,
    applyWorkbenchTab,
    renderDiffWorkbench,
    activeWorkbenchTab: () => activeWbTab,
  };

  if (typeof document !== 'undefined' && document.readyState === 'loading' && typeof document.addEventListener === 'function') {
    document.addEventListener('DOMContentLoaded', boot, { once: true });
  } else {
    boot();
  }
})(typeof globalThis !== 'undefined' ? globalThis : window);
