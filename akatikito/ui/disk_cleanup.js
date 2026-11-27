/* Plugin Tools category + Safe Two-Phase Disk Cleanup UI (strict DOM creation, no raw HTML strings). */
(function () {
  const state = {
    report: null,
    selected: new Set(),
    busy: false,
    pendingConfirm: false,
    lastResult: null,
  };

  function isEn() {
    const lang = (document.documentElement && document.documentElement.lang) || 'el';
    return String(lang).toLowerCase().startsWith('en');
  }

  function t(el, en) {
    return isEn() ? en : el;
  }

  function elNode(tag, attrs, text) {
    const n = document.createElement(tag);
    if (attrs) {
      for (const [k, v] of Object.entries(attrs)) {
        if (k === 'class') n.className = v;
        else if (k === 'style') n.setAttribute('style', v);
        else n.setAttribute(k, v);
      }
    }
    if (text != null) n.textContent = String(text);
    return n;
  }

  async function postJson(url, body) {
    if (typeof window.api === 'function') return window.api(url, body || {});
    const res = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {}),
    });
    return res.json();
  }

  function mountNavAndPane() {
    const list = document.getElementById('plugins-md-list');
    const detail = document.querySelector('#view-plugins .md-detail');
    if (!list || !detail || document.getElementById('plg-nav-disk-cleanup')) return;

    const mcpAnchor = document.getElementById('md-mcp-list');
    const insertBeforeEl = mcpAnchor ? mcpAnchor.previousElementSibling : null;

    const sec = elNode('div', { class: 'md-list-sec', id: 'plg-sec-plugin-tools' }, 'Plugin Tools');
    const box = elNode('div', { id: 'md-plugin-tools-list', style: 'display:flex;flex-direction:column;gap:3px' });
    const btn = elNode('button', { class: 'md-item', id: 'plg-nav-disk-cleanup', type: 'button' });
    btn.append(
      elNode('span', null, '🧹 Disk Cleanup'),
      elNode('span', { class: 'md-dot on', id: 'dot-disk-cleanup' })
    );
    btn.onclick = () => selectDiskCleanupPane();
    box.appendChild(btn);

    if (insertBeforeEl && insertBeforeEl.parentNode === list) {
      list.insertBefore(sec, insertBeforeEl);
      list.insertBefore(box, insertBeforeEl);
    } else {
      list.append(sec, box);
    }

    const pane = elNode('div', { class: 'menu-card', id: 'plg-pane-disk-cleanup', style: 'display:none' });
    detail.appendChild(pane);
    renderPane();
  }

  function activateDiskCleanupOnly() {
    for (const name of ['channels', 'gateway', 'python', 'mcp']) {
      const p = document.getElementById('plg-pane-' + name);
      const n = document.getElementById('plg-nav-' + name);
      if (p) p.style.display = 'none';
      if (n && n.classList) n.classList.remove('active');
    }
    const pane = document.getElementById('plg-pane-disk-cleanup');
    const nav = document.getElementById('plg-nav-disk-cleanup');
    if (pane) pane.style.display = '';
    if (nav && nav.classList) nav.classList.add('active');
    renderPane();
  }

  function hookSelectPluginPane() {
    const orig = window.selectPluginPane;
    if (typeof orig !== 'function' || orig._diskCleanupWrapped) return;
    const wrapped = function (which) {
      if (which === 'disk-cleanup') {
        activateDiskCleanupOnly();
        return;
      }
      const pane = document.getElementById('plg-pane-disk-cleanup');
      const nav = document.getElementById('plg-nav-disk-cleanup');
      if (pane) pane.style.display = 'none';
      if (nav && nav.classList) nav.classList.remove('active');
      return orig.apply(this, arguments);
    };
    wrapped._diskCleanupWrapped = true;
    window.selectPluginPane = wrapped;
  }

  function hookFilterPlugins() {
    const origFilter = window.filterPluginsMasterList;
    if (typeof origFilter !== 'function' || origFilter._diskCleanupWrapped) return;
    const wf = function (query) {
      origFilter.apply(this, arguments);
      const q = String(query || '').trim().toLowerCase();
      const box = document.getElementById('md-plugin-tools-list');
      if (!box || !box.children) return;
      for (const row of box.children) {
        const txt = (row.textContent || '').toLowerCase();
        row.style.display = (!q || txt.includes(q)) ? '' : 'none';
      }
    };
    wf._diskCleanupWrapped = true;
    window.filterPluginsMasterList = wf;
  }

  function selectDiskCleanupPane() {
    if (typeof window.selectPluginPane === 'function') {
      window.selectPluginPane('disk-cleanup');
    } else {
      const pane = document.getElementById('plg-pane-disk-cleanup');
      if (pane) pane.style.display = '';
      renderPane();
    }
  }

  async function runScan() {
    if (state.busy) return;
    state.busy = true;
    state.pendingConfirm = false;
    renderPane();
    try {
      const res = await postJson('/api/disk-cleanup/scan', { scope: 'all' });
      if (res && res.ok) {
        state.report = res;
        state.selected.clear();
        for (const c of (res.categories || [])) {
          if (c.cleanable && !c.confirm_extra && (c.files > 0 || c.bytes > 0)) {
            state.selected.add(c.id);
          }
        }
      } else {
        state.lastResult = { error: (res && res.error) || t('Η σάρωση απέτυχε.', 'Scan failed.') };
      }
    } catch (err) {
      state.lastResult = { error: String(err && err.message ? err.message : err) };
    } finally {
      state.busy = false;
      renderPane();
    }
  }

  async function executeClean() {
    if (state.busy || state.selected.size === 0) return;
    state.busy = true;
    state.pendingConfirm = false;
    renderPane();
    try {
      const cats = Array.from(state.selected);
      const res = await postJson('/api/disk-cleanup/clean', { categories: cats, confirm: true });
      state.lastResult = res || { error: t('Άγνωστο σφάλμα.', 'Unknown error.') };
      if (res && res.ok) {
        state.busy = false;
        await runScan();
        return;
      }
    } catch (err) {
      state.lastResult = { error: String(err && err.message ? err.message : err) };
    } finally {
      state.busy = false;
      renderPane();
    }
  }

  function renderCategoryRow(cat) {
    const row = elNode('div', {
      style: 'display:flex;align-items:flex-start;justify-content:space-between;gap:10px;padding:8px 10px;'
        + 'border:1px solid var(--border);border-radius:8px;background:var(--panel2)',
    });
    const left = elNode('label', {
      style: 'display:flex;align-items:flex-start;gap:8px;flex:1;min-width:0;cursor:'
        + (cat.cleanable ? 'pointer' : 'default'),
    });
    if (cat.cleanable) {
      const chk = elNode('input', {
        type: 'checkbox',
        id: 'dc-chk-' + cat.id,
        style: 'width:auto;margin-top:3px',
      });
      chk.checked = state.selected.has(cat.id);
      chk.disabled = state.busy || (cat.files === 0 && cat.bytes === 0);
      chk.onchange = () => {
        if (chk.checked) state.selected.add(cat.id);
        else state.selected.delete(cat.id);
        state.pendingConfirm = false;
        renderPane();
      };
      left.appendChild(chk);
    }
    const info = elNode('div', { style: 'display:flex;flex-direction:column;gap:2px;min-width:0' });
    info.appendChild(elNode('strong', { style: 'font-size:12.5px' }, isEn() ? cat.title_en : cat.title_el));
    info.appendChild(elNode('span', { class: 'hint', style: 'font-size:11.5px' }, isEn() ? cat.desc_en : cat.desc_el));
    if (cat.confirm_extra) {
      info.appendChild(elNode(
        'span',
        { style: 'font-size:11px;color:var(--warn, #e2a03f)' },
        t('⚠️ Οριστική διαγραφή — επιλέξτε μόνο αν είστε σίγουρος.', '⚠️ Permanent deletion — check only if sure.')
      ));
    }
    left.appendChild(info);

    const badge = elNode(
      'span',
      { class: 'hint', style: 'white-space:nowrap;font-weight:600;font-size:12px' },
      cat.size_human + ' (' + cat.files + ')'
    );
    row.append(left, badge);
    return row;
  }

  function renderGroup(pane, title, categories) {
    if (!categories.length) return;
    pane.appendChild(elNode('h5', { style: 'margin:10px 0 4px;font-size:12.5px;opacity:0.9' }, title));
    const list = elNode('div', { style: 'display:flex;flex-direction:column;gap:6px' });
    for (const c of categories) list.appendChild(renderCategoryRow(c));
    pane.appendChild(list);
  }

  function renderLargeFiles(pane, largeFiles) {
    if (!largeFiles || !largeFiles.length) return;
    const det = elNode('details', { style: 'margin-top:6px;padding:6px 8px;border:1px solid var(--border);border-radius:8px' });
    det.appendChild(elNode(
      'summary',
      { style: 'cursor:pointer;font-size:12px;font-weight:600' },
      t('🔎 Προβολή μεγάλων αρχείων (' + largeFiles.length + ')', '🔎 View large files (' + largeFiles.length + ')')
    ));
    const box = elNode('div', { style: 'display:flex;flex-direction:column;gap:4px;margin-top:6px;font-size:11.5px' });
    for (const lf of largeFiles) {
      box.appendChild(elNode('div', { class: 'hint', style: 'word-break:break-all' }, lf.size_human + ' — ' + lf.path));
    }
    det.appendChild(box);
    pane.appendChild(det);
  }

  function renderConfirmBar(pane) {
    if (!state.pendingConfirm || state.selected.size === 0) return;
    const cats = (state.report && state.report.categories) || [];
    const chosen = cats.filter((c) => state.selected.has(c.id));
    const bar = elNode('div', {
      id: 'dc-confirm-bar',
      style: 'margin-top:8px;padding:10px;border:1px solid var(--red, #e5534b);border-radius:8px;'
        + 'background:rgba(229,83,75,0.08);display:flex;flex-direction:column;gap:8px',
    });
    const names = chosen.map((c) => (isEn() ? c.title_en : c.title_el)).join(', ');
    bar.appendChild(elNode(
      'div',
      { style: 'font-size:12px;font-weight:600' },
      t('Επιβεβαίωση καθαρισμού για: ', 'Confirm cleanup for: ') + names
    ));
    const btns = elNode('div', { style: 'display:flex;gap:8px;flex-wrap:wrap' });
    const okBtn = elNode('button', { class: 'btn danger', id: 'dc-confirm-go', type: 'button', style: 'width:auto' },
      t('✅ Επιβεβαίωση Καθαρισμού', '✅ Confirm Cleanup'));
    okBtn.onclick = () => executeClean();
    const cancelBtn = elNode('button', { class: 'btn', id: 'dc-confirm-cancel', type: 'button', style: 'width:auto' },
      t('Ακύρωση', 'Cancel'));
    cancelBtn.onclick = () => { state.pendingConfirm = false; renderPane(); };
    btns.append(okBtn, cancelBtn);
    bar.appendChild(btns);
    pane.appendChild(bar);
  }

  function renderPane() {
    const pane = document.getElementById('plg-pane-disk-cleanup');
    if (!pane) return;
    pane.replaceChildren();

    pane.appendChild(elNode('h4', null, t('🧹 Καθαρισμός Δίσκου (Disk Cleanup)', '🧹 Disk Cleanup (PC & Akatikito)')));
    pane.appendChild(elNode(
      'p',
      { class: 'hint' },
      t(
        '🛡️ Πάντα πρώτα σάρωση (προεπισκόπηση). Καμία διαγραφή χωρίς δική σου επιλογή & επιβεβαίωση. Ποτέ cookies, κωδικοί, προσωπικά αρχεία ή projects.',
        '🛡️ Always scan (preview) first. Nothing is deleted without your selection & confirmation. Never touches cookies, passwords, personal files, or projects.'
      )
    ));

    const bar = elNode('div', { style: 'display:flex;gap:8px;flex-wrap:wrap;align-items:center' });
    const scanBtn = elNode('button', { class: 'btn primary', id: 'dc-scan-btn', type: 'button', style: 'width:auto' },
      state.busy ? t('⏳ Σάρωση…', '⏳ Scanning…') : t('🔍 Σάρωση (Προεπισκόπηση)', '🔍 Scan (Preview)'));
    scanBtn.disabled = state.busy;
    scanBtn.onclick = () => runScan();

    const cleanBtn = elNode('button', { class: 'btn danger', id: 'dc-clean-btn', type: 'button', style: 'width:auto' },
      t('🧹 Καθαρισμός Επιλεγμένων', '🧹 Clean Selected'));
    cleanBtn.disabled = state.busy || !state.report || state.selected.size === 0;
    cleanBtn.onclick = () => { state.pendingConfirm = true; renderPane(); };

    bar.append(scanBtn, cleanBtn);
    if (state.report) {
      bar.appendChild(elNode(
        'span',
        { class: 'hint', id: 'dc-total-hint' },
        t('Καθαρίσιμος χώρος: ', 'Cleanable space: ') + state.report.total_cleanable_human
      ));
    }
    pane.appendChild(bar);

    if (state.lastResult) {
      const msg = state.lastResult.error
        ? ('❌ ' + state.lastResult.error)
        : t(
            '✅ Ολοκληρώθηκε: διαγράφηκαν ' + state.lastResult.deleted_total + ' στοιχεία, ελευθερώθηκαν '
              + state.lastResult.freed_human + ' (παραλείφθηκαν ' + state.lastResult.skipped_total + ').',
            '✅ Done: deleted ' + state.lastResult.deleted_total + ' items, freed '
              + state.lastResult.freed_human + ' (skipped ' + state.lastResult.skipped_total + ').'
          );
      pane.appendChild(elNode('div', {
        id: 'dc-status-banner',
        style: 'margin-top:8px;padding:8px 10px;border-radius:8px;border:1px solid var(--border);font-size:12px',
      }, msg));
    }

    renderConfirmBar(pane);

    if (!state.report) {
      pane.appendChild(elNode(
        'p',
        { class: 'hint', style: 'margin-top:10px' },
        t('Πάτησε «🔍 Σάρωση» για να δεις με ασφάλεια τι πιάνει χώρο στον υπολογιστή και στο Akatikito.',
          'Click "🔍 Scan" to safely preview what uses space on your PC and in Akatikito.')
      ));
      return;
    }

    const cats = state.report.categories || [];
    renderGroup(pane, t('💻 1. Καθαρισμός Υπολογιστή (Windows & Caches)', '💻 1. PC Cleanup (Windows & Caches)'),
      cats.filter((c) => c.group === 'pc'));
    renderLargeFiles(pane, state.report.large_files || []);
    renderGroup(pane, t('🤖 2. Καθαρισμός Akatikito (Housekeeping)', '🤖 2. Akatikito Housekeeping'),
      cats.filter((c) => c.group === 'akatikito'));
  }

  function boot() {
    mountNavAndPane();
    hookSelectPluginPane();
    hookFilterPlugins();
  }

  window.DiskCleanupUI = { boot, runScan, executeClean, selectDiskCleanupPane, _state: state };
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
