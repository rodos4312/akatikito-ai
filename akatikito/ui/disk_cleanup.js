/* Plugin Tools category: two separate safe tools — 💻 PC Disk Clean & 🤖 Akatikito Clean. */
(function () {
  const TOOLS = {
    'pc-clean': {
      paneId: 'plg-pane-pc-clean',
      navId: 'plg-nav-pc-clean',
      dotId: 'dot-pc-clean',
      scope: 'pc',
      navLabel: '💻 PC Disk Clean',
      titleEl: '💻 PC Disk Clean (Υπολογιστής & Windows)',
      titleEn: '💻 PC Disk Clean (Windows & Caches)',
      hintEl: '🛡️ Πάντα πρώτα σάρωση (προεπισκόπηση). Καθαρίζει μόνο ασφαλείς cache (Temp, Browser Cache, Κάδο, Dev Caches) — ποτέ cookies, κωδικούς ή προσωπικά αρχεία.',
      hintEn: '🛡️ Always scan (preview) first. Cleans only safe caches (Temp, Browser Cache, Recycle Bin, Dev Caches) — never cookies, passwords, or personal files.',
      emptyEl: 'Πάτησε «🔍 Σάρωση PC» για να δεις με ασφάλεια τι πιάνει χώρο στον υπολογιστή σου.',
      emptyEn: 'Click "🔍 Scan PC" to safely preview what uses space on your PC.',
      scanBtnEl: '🔍 Σάρωση PC',
      scanBtnEn: '🔍 Scan PC',
    },
    'akatikito-clean': {
      paneId: 'plg-pane-akatikito-clean',
      navId: 'plg-nav-akatikito-clean',
      dotId: 'dot-akatikito-clean',
      scope: 'akatikito',
      navLabel: '🤖 Akatikito Clean',
      titleEl: '🤖 Akatikito Clean (Καθαρισμός Δεδομένων Agent)',
      titleEn: '🤖 Akatikito Clean (Agent Housekeeping)',
      hintEl: '🛡️ Καθαρίζει μόνο παλιά προσωρινά/cache, logs (>14 ημερών) και άδειους φακέλους του Akatikito — ποτέ projects, sessions, memories, skills ή Git.',
      hintEn: '🛡️ Cleans only stale temp/cache, old logs (>14 days), and empty scratch folders in Akatikito — never projects, sessions, memories, skills, or Git.',
      emptyEl: 'Πάτησε «🔍 Σάρωση Akatikito» για να δεις παλιά προσωρινά αρχεία και cache του Akatikito.',
      emptyEn: 'Click "🔍 Scan Akatikito" to preview stale temp files and cache inside Akatikito.',
      scanBtnEl: '🔍 Σάρωση Akatikito',
      scanBtnEn: '🔍 Scan Akatikito',
    },
  };

  const toolStates = {};
  for (const key of Object.keys(TOOLS)) {
    toolStates[key] = {
      report: null,
      selected: new Set(),
      drive: '',
      busy: false,
      busyMode: '',
      startedAt: 0,
      timerId: null,
      pendingConfirm: false,
      lastResult: null,
    };
  }

  function ensureProgressStyle() {
    if (document.getElementById('dc-progress-style') || !document.head) return;
    const style = document.createElement('style');
    style.id = 'dc-progress-style';
    style.textContent = '@keyframes dcSlide{0%{transform:translateX(-100%)}100%{transform:translateX(350%)}}'
      + '.dc-prog-track{height:6px;border-radius:999px;background:var(--border);overflow:hidden;position:relative}'
      + '.dc-prog-fill{height:100%;width:32%;border-radius:999px;background:var(--accent,#4f8cff);'
      + 'animation:dcSlide 1.2s ease-in-out infinite}';
    document.head.appendChild(style);
  }

  function startBusy(key, mode) {
    const st = toolStates[key];
    st.busy = true;
    st.busyMode = mode;
    st.startedAt = Date.now();
    st.pendingConfirm = false;
    if (st.timerId) clearInterval(st.timerId);
    if (typeof setInterval === 'function') {
      st.timerId = setInterval(() => {
        const lbl = document.getElementById('dc-prog-elapsed-' + key);
        if (lbl) lbl.textContent = Math.max(0, Math.floor((Date.now() - st.startedAt) / 1000)) + 's';
      }, 500);
    }
    renderPane(key);
  }

  function stopBusy(key) {
    const st = toolStates[key];
    st.busy = false;
    st.busyMode = '';
    if (st.timerId) {
      clearInterval(st.timerId);
      st.timerId = null;
    }
    renderPane(key);
  }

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

  function mountNavAndPanes() {
    const list = document.getElementById('plugins-md-list');
    const detail = document.querySelector('#view-plugins .md-detail');
    if (!list || !detail || document.getElementById('plg-sec-plugin-tools')) return;

    const mcpAnchor = document.getElementById('md-mcp-list');
    const insertBeforeEl = mcpAnchor ? mcpAnchor.previousElementSibling : null;

    const sec = elNode('div', { class: 'md-list-sec', id: 'plg-sec-plugin-tools' }, 'Plugin Tools');
    const box = elNode('div', { id: 'md-plugin-tools-list', style: 'display:flex;flex-direction:column;gap:3px' });

    for (const [key, cfg] of Object.entries(TOOLS)) {
      const btn = elNode('button', { class: 'md-item', id: cfg.navId, type: 'button' });
      btn.append(elNode('span', null, cfg.navLabel), elNode('span', { class: 'md-dot on', id: cfg.dotId }));
      btn.onclick = () => selectToolPane(key);
      box.appendChild(btn);

      const pane = elNode('div', { class: 'menu-card', id: cfg.paneId, style: 'display:none' });
      detail.appendChild(pane);
      renderPane(key);
    }

    if (insertBeforeEl && insertBeforeEl.parentNode === list) {
      list.insertBefore(sec, insertBeforeEl);
      list.insertBefore(box, insertBeforeEl);
    } else {
      list.append(sec, box);
    }
  }

  function hideAllPluginToolPanes() {
    for (const cfg of Object.values(TOOLS)) {
      const p = document.getElementById(cfg.paneId);
      const n = document.getElementById(cfg.navId);
      if (p) p.style.display = 'none';
      if (n && n.classList) n.classList.remove('active');
    }
  }

  function activateToolPaneOnly(key) {
    for (const name of ['channels', 'gateway', 'python', 'mcp']) {
      const p = document.getElementById('plg-pane-' + name);
      const n = document.getElementById('plg-nav-' + name);
      if (p) p.style.display = 'none';
      if (n && n.classList) n.classList.remove('active');
    }
    hideAllPluginToolPanes();
    const cfg = TOOLS[key];
    const pane = document.getElementById(cfg.paneId);
    const nav = document.getElementById(cfg.navId);
    if (pane) pane.style.display = '';
    if (nav && nav.classList) nav.classList.add('active');
    renderPane(key);
  }

  function hookSelectPluginPane() {
    const orig = window.selectPluginPane;
    if (typeof orig !== 'function' || orig._diskCleanupWrapped) return;
    const wrapped = function (which) {
      if (TOOLS[which]) {
        activateToolPaneOnly(which);
        return;
      }
      hideAllPluginToolPanes();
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

  function selectToolPane(key) {
    if (!TOOLS[key]) return;
    if (typeof window.selectPluginPane === 'function') {
      window.selectPluginPane(key);
    } else {
      activateToolPaneOnly(key);
    }
  }

  async function runScan(key) {
    const cfg = TOOLS[key];
    const st = toolStates[key];
    if (!cfg || !st || st.busy) return;
    startBusy(key, 'scan');
    try {
      const payload = { scope: cfg.scope };
      if (cfg.scope === 'pc' && st.drive) payload.drive = st.drive;
      const res = await postJson('/api/disk-cleanup/scan', payload);
      if (res && res.ok) {
        st.report = res;
        st.selected.clear();
        for (const c of (res.categories || [])) {
          if (c.cleanable && !c.confirm_extra && (c.files > 0 || c.bytes > 0)) {
            st.selected.add(c.id);
          }
        }
      } else {
        st.lastResult = { error: (res && res.error) || t('Η σάρωση απέτυχε.', 'Scan failed.') };
      }
    } catch (err) {
      st.lastResult = { error: String(err && err.message ? err.message : err) };
    } finally {
      stopBusy(key);
    }
  }

  async function executeClean(key) {
    const cfg = TOOLS[key];
    const st = toolStates[key];
    if (!cfg || !st || st.busy || st.selected.size === 0) return;
    startBusy(key, 'clean');
    try {
      const cats = Array.from(st.selected);
      const payload = { categories: cats, confirm: true };
      if (cfg.scope === 'pc' && st.drive) payload.drive = st.drive;
      const res = await postJson('/api/disk-cleanup/clean', payload);
      st.lastResult = res || { error: t('Άγνωστο σφάλμα.', 'Unknown error.') };
      if (res && res.ok) {
        stopBusy(key);
        await runScan(key);
        return;
      }
    } catch (err) {
      st.lastResult = { error: String(err && err.message ? err.message : err) };
    } finally {
      if (st.busy) stopBusy(key);
    }
  }

  function selectDrive(key, drive) {
    const st = toolStates[key];
    if (!st || st.busy) return;
    st.drive = String(drive || '');
    st.pendingConfirm = false;
    runScan(key);
  }

  function renderDriveCards(pane, key, drives) {
    if (!drives || !drives.length) return;
    const st = toolStates[key];
    pane.appendChild(elNode(
      'div',
      { class: 'hint', style: 'margin-top:8px;font-size:11.5px' },
      t('🎯 Επίλεξε δίσκο για σάρωση (κλικ στην κάρτα):', '🎯 Select drive to scan (click a card):')
    ));
    const grid = elNode('div', {
      id: 'dc-drives-grid',
      style: 'display:grid;grid-template-columns:repeat(auto-fit,minmax(175px,1fr));gap:8px;margin-top:4px',
    });

    const allActive = !st.drive;
    const allCard = elNode('button', {
      id: 'dc-drive-all',
      type: 'button',
      style: 'text-align:left;cursor:pointer;padding:8px 10px;border-radius:8px;display:flex;flex-direction:column;gap:4px;'
        + 'color:var(--text);background:' + (allActive ? 'rgba(79,140,255,0.12)' : 'var(--panel2)')
        + ';border:1px solid ' + (allActive ? 'var(--accent,#4f8cff)' : 'var(--border)'),
    });
    allCard.disabled = st.busy;
    allCard.onclick = () => selectDrive(key, '');
    allCard.append(
      elNode('div', { style: 'font-size:12px;font-weight:600' }, (allActive ? '✓ ' : '') + t('🌐 Όλοι οι δίσκοι', '🌐 All drives')),
      elNode('span', { class: 'hint', style: 'font-size:11px' }, t('Windows + ενεργό project', 'Windows + active project'))
    );
    grid.appendChild(allCard);

    for (const d of drives) {
      const active = st.drive && st.drive.toUpperCase() === String(d.drive).toUpperCase();
      const color = d.pct >= 90 ? 'var(--red,#e5534b)' : (d.pct >= 75 ? 'var(--warn,#e2a03f)' : 'var(--accent,#4f8cff)');
      const drvId = 'dc-drive-' + String(d.drive).replace(/[^a-zA-Z0-9]/g, '').toLowerCase();
      const card = elNode('button', {
        id: drvId,
        type: 'button',
        style: 'text-align:left;cursor:pointer;padding:8px 10px;border-radius:8px;display:flex;flex-direction:column;gap:4px;'
          + 'color:var(--text);background:' + (active ? 'rgba(79,140,255,0.12)' : 'var(--panel2)')
          + ';border:1px solid ' + (active ? 'var(--accent,#4f8cff)' : 'var(--border)'),
      });
      card.disabled = st.busy;
      card.onclick = () => selectDrive(key, d.drive);
      const top = elNode('div', { style: 'display:flex;justify-content:space-between;width:100%;font-size:12px;font-weight:600' });
      top.append(elNode('span', null, (active ? '✓ ' : '') + '💾 ' + d.drive), elNode('span', { style: 'color:' + color }, d.pct + '%'));
      const barBg = elNode('div', { style: 'height:6px;width:100%;border-radius:999px;background:var(--border);overflow:hidden' });
      barBg.appendChild(elNode('div', { style: 'height:100%;width:' + Math.min(100, d.pct) + '%;background:' + color }));
      const sub = elNode(
        'span',
        { class: 'hint', style: 'font-size:11px' },
        d.free_human + t(' ελεύθερα από ', ' free of ') + d.total_human
      );
      card.append(top, barBg, sub);
      grid.appendChild(card);
    }
    pane.appendChild(grid);
  }

  function renderHistoryBadge(pane, key, history) {
    if (!history || !history.runs) return;
    pane.appendChild(elNode(
      'div',
      { id: 'dc-history-' + key, class: 'hint', style: 'margin-top:6px;font-size:11.5px' },
      t('📈 Σύνολο χώρου που ελευθερώθηκε μέχρι σήμερα: ', '📈 Lifetime space freed: ')
        + history.total_freed_human + ' (' + history.runs + t(' καθαρισμοί)', ' runs)')
    ));
  }

  function selectAllSafe(key, check) {
    const st = toolStates[key];
    if (!st || !st.report) return;
    st.selected.clear();
    if (check) {
      for (const c of (st.report.categories || [])) {
        if (c.cleanable && !c.confirm_extra && (c.files > 0 || c.bytes > 0)) {
          st.selected.add(c.id);
        }
      }
    }
    st.pendingConfirm = false;
    renderPane(key);
  }

  function renderCategoryRow(key, cat) {
    const st = toolStates[key];
    const row = elNode('div', {
      style: 'display:flex;flex-direction:column;gap:6px;padding:8px 10px;'
        + 'border:1px solid var(--border);border-radius:8px;background:var(--panel2)',
    });
    const top = elNode('div', { style: 'display:flex;align-items:flex-start;justify-content:space-between;gap:10px' });
    const left = elNode('label', {
      style: 'display:flex;align-items:flex-start;gap:8px;flex:1;min-width:0;cursor:'
        + (cat.cleanable ? 'pointer' : 'default'),
    });
    if (cat.cleanable) {
      const chk = elNode('input', { type: 'checkbox', id: 'dc-chk-' + cat.id, style: 'width:auto;margin-top:3px' });
      chk.checked = st.selected.has(cat.id);
      chk.disabled = st.busy || (cat.files === 0 && cat.bytes === 0);
      chk.onchange = () => {
        if (chk.checked) st.selected.add(cat.id);
        else st.selected.delete(cat.id);
        st.pendingConfirm = false;
        renderPane(key);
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
    top.append(left, badge);
    row.appendChild(top);

    if (cat.preview && cat.preview.length) {
      const det = elNode('details', { style: 'margin-left:22px;font-size:11px' });
      det.appendChild(elNode(
        'summary',
        { class: 'hint', style: 'cursor:pointer' },
        t('👁️ Δείγμα αρχείων (' + cat.preview.length + ')', '👁️ Preview sample (' + cat.preview.length + ')')
      ));
      const pbox = elNode('div', { style: 'display:flex;flex-direction:column;gap:2px;margin-top:4px' });
      for (const p of cat.preview) {
        pbox.appendChild(elNode('div', { class: 'hint', style: 'word-break:break-all;font-family:Consolas,monospace' }, p));
      }
      det.appendChild(pbox);
      row.appendChild(det);
    }
    return row;
  }

  async function revealFile(filePath, key) {
    const st = toolStates[key];
    const res = await postJson('/api/disk-cleanup/reveal', { path: filePath, drive: (st && st.drive) || '' });
    if (res && res.error) {
      toolStates[key].lastResult = { error: res.error };
      renderPane(key);
    }
  }

  function renderLargeFiles(pane, key, largeFiles) {
    if (!largeFiles || !largeFiles.length) return;
    const det = elNode('details', { style: 'margin-top:8px;padding:6px 8px;border:1px solid var(--border);border-radius:8px' });
    det.appendChild(elNode(
      'summary',
      { style: 'cursor:pointer;font-size:12px;font-weight:600' },
      t('🔎 Προβολή μεγάλων αρχείων (' + largeFiles.length + ')', '🔎 View large files (' + largeFiles.length + ')')
    ));
    const box = elNode('div', { style: 'display:flex;flex-direction:column;gap:5px;margin-top:6px;font-size:11.5px' });
    for (const lf of largeFiles) {
      const item = elNode('div', { style: 'display:flex;align-items:center;justify-content:space-between;gap:8px' });
      item.appendChild(elNode('span', { class: 'hint', style: 'word-break:break-all;flex:1' }, lf.size_human + ' — ' + lf.path));
      const revBtn = elNode('button', {
        class: 'btn',
        type: 'button',
        style: 'width:auto;padding:2px 7px;font-size:11px;flex:0 0 auto',
      }, t('📁 Φάκελος', '📁 Reveal'));
      revBtn.onclick = () => revealFile(lf.path, key);
      item.appendChild(revBtn);
      box.appendChild(item);
    }
    det.appendChild(box);
    pane.appendChild(det);
  }

  function renderConfirmBar(pane, key) {
    const st = toolStates[key];
    if (!st.pendingConfirm || st.selected.size === 0) return;
    const cats = (st.report && st.report.categories) || [];
    const chosen = cats.filter((c) => st.selected.has(c.id));
    const bar = elNode('div', {
      id: 'dc-confirm-bar-' + key,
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
    const okBtn = elNode('button', { class: 'btn danger', id: 'dc-confirm-go-' + key, type: 'button', style: 'width:auto' },
      t('✅ Επιβεβαίωση Καθαρισμού', '✅ Confirm Cleanup'));
    okBtn.onclick = () => executeClean(key);
    const cancelBtn = elNode('button', { class: 'btn', id: 'dc-confirm-cancel-' + key, type: 'button', style: 'width:auto' },
      t('Ακύρωση', 'Cancel'));
    cancelBtn.onclick = () => { st.pendingConfirm = false; renderPane(key); };
    btns.append(okBtn, cancelBtn);
    bar.appendChild(btns);
    pane.appendChild(bar);
  }

  function renderProgressBar(pane, key) {
    const st = toolStates[key];
    if (!st.busy) return;
    ensureProgressStyle();
    const wrap = elNode('div', {
      id: 'dc-progress-' + key,
      style: 'margin-top:8px;padding:9px 10px;border:1px solid var(--accent,#4f8cff);border-radius:8px;'
        + 'background:var(--panel2);display:flex;flex-direction:column;gap:6px',
    });
    const top = elNode('div', { style: 'display:flex;justify-content:space-between;align-items:center;font-size:12px' });
    const label = st.busyMode === 'clean'
      ? t('🧹 Γίνεται ασφαλής καθαρισμός επιλεγμένων κατηγοριών (τοπικά, χωρίς LLM)…',
          '🧹 Safely cleaning selected categories (local, no LLM)…')
      : (key === 'pc-clean'
        ? t('🔍 Σάρωση PC: Temp, Browser Cache, Κάδος, Dev Caches & Μεγάλα αρχεία (τοπικά, 0 tokens)…',
            '🔍 Scanning PC: Temp, Browser Cache, Recycle Bin, Dev Caches & Large files (local, 0 tokens)…')
        : t('🔍 Σάρωση Akatikito: προσωρινά, παλιά logs & άδειοι φάκελοι (τοπικά, 0 tokens)…',
            '🔍 Scanning Akatikito: temp, old logs & empty folders (local, 0 tokens)…'));
    const secs = Math.max(0, Math.floor((Date.now() - st.startedAt) / 1000)) + 's';
    top.append(
      elNode('span', { style: 'font-weight:600' }, label),
      elNode('span', { class: 'hint', id: 'dc-prog-elapsed-' + key }, secs)
    );
    const track = elNode('div', { class: 'dc-prog-track' });
    track.appendChild(elNode('div', { class: 'dc-prog-fill' }));
    wrap.append(top, track);
    pane.appendChild(wrap);
  }

  function renderStatusBanner(pane, key) {
    const res = toolStates[key].lastResult;
    if (!res) return;
    const msg = res.error
      ? ('❌ ' + res.error)
      : t(
          '✅ Ολοκληρώθηκε: διαγράφηκαν ' + res.deleted_total + ' στοιχεία, ελευθερώθηκαν '
            + res.freed_human + ' (παραλείφθηκαν ' + res.skipped_total + ').',
          '✅ Done: deleted ' + res.deleted_total + ' items, freed '
            + res.freed_human + ' (skipped ' + res.skipped_total + ').'
        );
    pane.appendChild(elNode('div', {
      id: 'dc-status-' + key,
      style: 'margin-top:8px;padding:8px 10px;border-radius:8px;border:1px solid var(--border);font-size:12px',
    }, msg));
  }

  function renderPane(key) {
    const cfg = TOOLS[key];
    const st = toolStates[key];
    const pane = cfg && document.getElementById(cfg.paneId);
    if (!pane) return;
    pane.replaceChildren();

    pane.appendChild(elNode('h4', null, t(cfg.titleEl, cfg.titleEn)));
    pane.appendChild(elNode('p', { class: 'hint' }, t(cfg.hintEl, cfg.hintEn)));

    const bar = elNode('div', { style: 'display:flex;gap:8px;flex-wrap:wrap;align-items:center' });
    const scanBtn = elNode('button', { class: 'btn primary', id: 'dc-scan-btn-' + key, type: 'button', style: 'width:auto' },
      st.busy ? t('⏳ Σάρωση…', '⏳ Scanning…') : t(cfg.scanBtnEl, cfg.scanBtnEn));
    scanBtn.disabled = st.busy;
    scanBtn.onclick = () => runScan(key);

    const cleanBtn = elNode('button', { class: 'btn danger', id: 'dc-clean-btn-' + key, type: 'button', style: 'width:auto' },
      t('🧹 Καθαρισμός Επιλεγμένων', '🧹 Clean Selected'));
    cleanBtn.disabled = st.busy || !st.report || st.selected.size === 0;
    cleanBtn.onclick = () => { st.pendingConfirm = true; renderPane(key); };

    bar.append(scanBtn, cleanBtn);
    if (st.report) {
      const selAllBtn = elNode('button', {
        class: 'btn',
        id: 'dc-sel-all-' + key,
        type: 'button',
        style: 'width:auto;font-size:11.5px;padding:4px 8px',
      }, t('☑ Επιλογή ασφαλών', '☑ Select safe'));
      selAllBtn.disabled = st.busy;
      selAllBtn.onclick = () => selectAllSafe(key, true);

      const selNoneBtn = elNode('button', {
        class: 'btn',
        id: 'dc-sel-none-' + key,
        type: 'button',
        style: 'width:auto;font-size:11.5px;padding:4px 8px',
      }, t('☐ Καμία', '☐ None'));
      selNoneBtn.disabled = st.busy;
      selNoneBtn.onclick = () => selectAllSafe(key, false);

      bar.append(
        selAllBtn,
        selNoneBtn,
        elNode(
          'span',
          { class: 'hint', id: 'dc-total-hint-' + key },
          t('Καθαρίσιμος χώρος: ', 'Cleanable space: ') + st.report.total_cleanable_human
        )
      );
    }
    pane.appendChild(bar);

    renderProgressBar(pane, key);
    renderStatusBanner(pane, key);
    renderConfirmBar(pane, key);

    if (!st.report) {
      pane.appendChild(elNode('p', { class: 'hint', style: 'margin-top:10px' }, t(cfg.emptyEl, cfg.emptyEn)));
      return;
    }

    if (cfg.scope === 'pc') renderDriveCards(pane, key, st.report.drives || []);
    renderHistoryBadge(pane, key, st.report.history);

    const list = elNode('div', { style: 'display:flex;flex-direction:column;gap:6px;margin-top:10px' });
    for (const c of (st.report.categories || [])) list.appendChild(renderCategoryRow(key, c));
    pane.appendChild(list);
    if (cfg.scope === 'pc') renderLargeFiles(pane, key, st.report.large_files || []);
  }

  function boot() {
    mountNavAndPanes();
    hookSelectPluginPane();
    hookFilterPlugins();
  }

  window.DiskCleanupUI = { boot, runScan, executeClean, selectToolPane, _states: toolStates };
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
