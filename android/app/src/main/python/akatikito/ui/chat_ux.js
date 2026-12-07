// Chat UX Pro: mouse-first partial Copy/Paste, floating selection toolbar,
// right-click context menu, and MEU-style large paste -> .txt attachment.
(function (root) {
  'use strict';

  const LARGE_PASTE_THRESHOLD = 3000;
  let _selTimer = null;
  let _lastSelectionText = '';

  function _isEditable(el) {
    if (!el || el.readOnly || el.disabled) return false;
    const tag = String(el.tagName || '').toUpperCase();
    if (tag === 'TEXTAREA') return true;
    if (tag === 'INPUT') {
      const t = String(el.type || 'text').toLowerCase();
      return ['text', 'password', 'search', 'url', 'email', 'tel'].includes(t);
    }
    return false;
  }

  function _getWindowSelectionText() {
    try {
      const sel = typeof window !== 'undefined' && window.getSelection ? window.getSelection() : null;
      return sel ? String(sel.toString() || '') : '';
    } catch (_) {
      return '';
    }
  }

  function _getSelectedText(activeEl) {
    const el = activeEl || (typeof document !== 'undefined' ? document.activeElement : null);
    if (_isEditable(el) && typeof el.selectionStart === 'number' && el.selectionStart !== el.selectionEnd) {
      return String(el.value || '').slice(el.selectionStart, el.selectionEnd);
    }
    return _getWindowSelectionText();
  }

  function _quoteIntoPrompt(text) {
    const clean = String(text || '').trim();
    const promptEl = typeof document !== 'undefined' ? document.getElementById('prompt') : null;
    if (!clean || !promptEl) return;
    const quoted = clean.split('\n').map((line) => '> ' + line).join('\n') + '\n\n';
    const cur = String(promptEl.value || '');
    promptEl.value = cur ? (cur.endsWith('\n') ? cur + quoted : cur + '\n' + quoted) : quoted;
    if (typeof promptEl.focus === 'function') promptEl.focus();
    if (typeof promptEl.selectionStart === 'number') {
      promptEl.selectionStart = promptEl.selectionEnd = promptEl.value.length;
    }
    if (typeof grow === 'function') grow(promptEl);
    if (typeof promptEl.dispatchEvent === 'function' && typeof Event === 'function') {
      promptEl.dispatchEvent(new Event('input', { bubbles: true }));
    }
  }

  function _cleanMessageText(msgEl) {
    if (!msgEl) return '';
    if (typeof msgEl.cloneNode === 'function') {
      const clone = msgEl.cloneNode(true);
      if (typeof clone.querySelectorAll === 'function') {
        const drop = clone.querySelectorAll('.model-label, .model-time, .btn, .msg-actions, .code-head button, .file-cards-row');
        drop.forEach((n) => { if (n && n.remove) n.remove(); });
      }
      return String(clone.textContent || '').trim();
    }
    return String(msgEl.textContent || '').trim();
  }

  function _ensureSelBar() {
    if (typeof document === 'undefined' || !document.body) return null;
    let bar = document.getElementById('sel-copy-bar');
    if (bar) return bar;
    bar = document.createElement('div');
    bar.id = 'sel-copy-bar';
    bar.setAttribute('role', 'toolbar');
    bar.setAttribute('aria-label', 'Επιλεγμένο κείμενο');

    const copyBtn = document.createElement('button');
    copyBtn.type = 'button';
    copyBtn.textContent = '📋 Αντιγραφή';
    copyBtn.onmousedown = (e) => { if (e && e.preventDefault) e.preventDefault(); };
    copyBtn.onclick = () => {
      const txt = _getWindowSelectionText() || _lastSelectionText;
      if (txt && typeof copyText === 'function') copyText(txt);
      hideSelectionBar();
    };

    const quoteBtn = document.createElement('button');
    quoteBtn.type = 'button';
    quoteBtn.textContent = '💬 Παράθεση';
    quoteBtn.onmousedown = (e) => { if (e && e.preventDefault) e.preventDefault(); };
    quoteBtn.onclick = () => {
      const txt = _getWindowSelectionText() || _lastSelectionText;
      if (txt) _quoteIntoPrompt(txt);
      hideSelectionBar();
    };

    bar.append(copyBtn, quoteBtn);
    document.body.appendChild(bar);
    return bar;
  }

  function hideSelectionBar() {
    const bar = typeof document !== 'undefined' ? document.getElementById('sel-copy-bar') : null;
    if (bar && bar.classList) bar.classList.remove('show');
  }

  function _nodeInsideChat(node) {
    const chatEl = typeof document !== 'undefined' ? document.getElementById('chat') : null;
    if (!chatEl || !node) return false;
    let cur = node.nodeType === 3 ? node.parentNode : node;
    while (cur) {
      if (cur === chatEl) return true;
      cur = cur.parentNode;
    }
    return false;
  }

  function updateSelectionBar() {
    const sel = typeof window !== 'undefined' && window.getSelection ? window.getSelection() : null;
    const text = sel ? String(sel.toString() || '').trim() : '';
    if (!text || !sel || !sel.rangeCount || !_nodeInsideChat(sel.anchorNode)) {
      hideSelectionBar();
      return;
    }
    _lastSelectionText = sel.toString();
    const bar = _ensureSelBar();
    if (!bar) return;
    let left = 24, top = 64;
    try {
      const rect = sel.getRangeAt(0).getBoundingClientRect();
      if (rect && (rect.width > 0 || rect.height > 0)) {
        const vw = typeof window !== 'undefined' && window.innerWidth ? window.innerWidth : 1200;
        left = Math.max(12, Math.min(vw - 220, Math.round(rect.left + rect.width / 2 - 90)));
        top = rect.top > 56 ? Math.round(rect.top - 42) : Math.round(rect.bottom + 8);
      }
    } catch (_) {
      // Fallback coordinates already set.
    }
    bar.style.left = left + 'px';
    bar.style.top = top + 'px';
    bar.classList.add('show');
  }

  function _ensureContextMenu() {
    if (typeof document === 'undefined' || !document.body) return null;
    let menu = document.getElementById('chat-ctx-menu');
    if (menu) return menu;
    menu = document.createElement('div');
    menu.id = 'chat-ctx-menu';
    menu.setAttribute('role', 'menu');
    document.body.appendChild(menu);
    return menu;
  }

  function hideContextMenu() {
    const menu = typeof document !== 'undefined' ? document.getElementById('chat-ctx-menu') : null;
    if (menu && menu.classList) menu.classList.remove('show');
  }

  function _addCtxItem(menu, label, kbd, onClick) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'ctx-item';
    btn.setAttribute('role', 'menuitem');
    const lbl = document.createElement('span');
    lbl.textContent = label;
    btn.appendChild(lbl);
    if (kbd) {
      const hint = document.createElement('span');
      hint.className = 'ctx-kbd';
      hint.textContent = kbd;
      btn.appendChild(hint);
    }
    btn.onmousedown = (e) => { if (e && e.preventDefault) e.preventDefault(); };
    btn.onclick = () => { hideContextMenu(); onClick(); };
    menu.appendChild(btn);
  }

  function _addCtxSep(menu) {
    const sep = document.createElement('div');
    sep.className = 'ctx-sep';
    menu.appendChild(sep);
  }

  function _cutEditable(el) {
    if (!_isEditable(el) || typeof el.selectionStart !== 'number') return;
    const start = el.selectionStart, end = el.selectionEnd;
    if (start === end) return;
    const picked = String(el.value || '').slice(start, end);
    if (typeof copyText === 'function') copyText(picked);
    if (typeof el.setRangeText === 'function') {
      el.setRangeText('', start, end, 'start');
    } else {
      el.value = String(el.value || '').slice(0, start) + String(el.value || '').slice(end);
    }
    if (typeof el.dispatchEvent === 'function' && typeof Event === 'function') {
      el.dispatchEvent(new Event('input', { bubbles: true }));
    }
  }

  function _findClosestMsg(el) {
    let cur = el && el.nodeType === 3 ? el.parentNode : el;
    while (cur) {
      if (cur.classList && cur.classList.contains('msg')) return cur;
      cur = cur.parentNode;
    }
    return null;
  }

  function _buildContextMenuItems(menu, target) {
    const editable = _isEditable(target);
    const selected = editable ? _getSelectedText(target) : _getWindowSelectionText();
    const inChat = _nodeInsideChat(target);
    const msgEl = inChat ? _findClosestMsg(target) : null;
    const promptEl = typeof document !== 'undefined' ? document.getElementById('prompt') : null;

    if (selected) {
      _addCtxItem(menu, '📋 Αντιγραφή', 'Ctrl+C', () => {
        if (typeof copyText === 'function') copyText(selected);
      });
      if (editable) {
        _addCtxItem(menu, '✂️ Αποκοπή', 'Ctrl+X', () => _cutEditable(target));
      } else if (inChat) {
        _addCtxItem(menu, '💬 Παράθεση στο chat', '', () => _quoteIntoPrompt(selected));
      }
    }

    if (editable) {
      if (selected) _addCtxSep(menu);
      _addCtxItem(menu, '📥 Επικόλληση', 'Ctrl+V', () => {
        if (typeof pasteInto === 'function') pasteInto(target);
      });
      _addCtxItem(menu, '🔘 Επιλογή όλων', 'Ctrl+A', () => {
        if (typeof target.focus === 'function') target.focus();
        if (typeof target.select === 'function') target.select();
      });
      return true;
    }

    if (inChat) {
      if (selected) _addCtxSep(menu);
      if (msgEl) {
        _addCtxItem(menu, '📄 Αντιγραφή απάντησης', '', () => {
          const body = _cleanMessageText(msgEl);
          if (body && typeof copyText === 'function') copyText(body);
        });
      }
      if (promptEl) {
        _addCtxItem(menu, '📥 Επικόλληση στο chat', 'Ctrl+V', () => {
          if (typeof pasteInto === 'function') pasteInto(promptEl);
        });
      }
      return true;
    }
    return Boolean(selected);
  }

  function showContextMenu(event) {
    if (!event) return false;
    const target = event.target;
    const menu = _ensureContextMenu();
    if (!menu) return false;
    menu.replaceChildren();
    if (!_buildContextMenuItems(menu, target) || !menu.children.length) {
      hideContextMenu();
      return false;
    }
    if (event.preventDefault) event.preventDefault();
    hideSelectionBar();
    const vw = typeof window !== 'undefined' && window.innerWidth ? window.innerWidth : 1200;
    const vh = typeof window !== 'undefined' && window.innerHeight ? window.innerHeight : 800;
    const x = Math.max(8, Math.min(vw - 220, Number(event.clientX || 0)));
    const y = Math.max(8, Math.min(vh - 180, Number(event.clientY || 0)));
    menu.style.left = x + 'px';
    menu.style.top = y + 'px';
    menu.classList.add('show');
    return true;
  }

  function _utf8ToBase64(text) {
    if (typeof Buffer !== 'undefined') return Buffer.from(String(text || ''), 'utf8').toString('base64');
    const bytes = new TextEncoder().encode(String(text || ''));
    let bin = '';
    const chunk = 0x8000;
    for (let i = 0; i < bytes.length; i += chunk) {
      bin += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
    }
    return btoa(bin);
  }

  async function maybeAttachLargePaste(text) {
    const raw = String(text || '');
    if (raw.length <= LARGE_PASTE_THRESHOLD) return false;
    if (typeof connected === 'undefined' || !connected) return false;
    if (typeof api !== 'function' || typeof attachments === 'undefined' || !Array.isArray(attachments)) return false;
    if (attachments.length >= 8) return false;
    const stamp = Date.now().toString(36);
    const name = 'pasted_content_' + stamp + '.txt';
    try {
      const result = await api('/api/attachments/upload', {
        name,
        base64: _utf8ToBase64(raw),
        project: typeof currentProject !== 'undefined' ? currentProject : '',
        session_id: typeof currentSession !== 'undefined' ? currentSession : '',
      });
      if (!result || result.error) return false;
      result.previewText = raw.slice(0, 12000);
      result.pasted = true;
      attachments.push(result);
      if (typeof showAttachments === 'function') showAttachments();
      const kb = Math.max(1, Math.round(raw.length / 1024));
      if (typeof showNotice === 'function') {
        showNotice('ok', '📄 Μεγάλη επικόλληση (' + kb + ' KB) → συνημμένο ' + (result.name || name));
      }
      return true;
    } catch (_) {
      return false;
    }
  }

  function _onDocKeyUp(e) {
    if (e && e.key === 'Escape') { hideSelectionBar(); hideContextMenu(); return; }
    if (e && (e.shiftKey || e.key === 'Shift')) updateSelectionBar();
  }

  function _onDocMouseDown(e) {
    const menu = document.getElementById('chat-ctx-menu');
    if (menu && menu.classList && menu.classList.contains('show') && !menu.contains(e.target)) {
      hideContextMenu();
    }
    const bar = document.getElementById('sel-copy-bar');
    if (bar && bar.classList && bar.classList.contains('show') && !bar.contains(e.target)) {
      hideSelectionBar();
    }
  }

  function _fallbackInsertPlain(target, plain) {
    const start = target.selectionStart ?? target.value.length;
    const end = target.selectionEnd ?? start;
    if (typeof target.setRangeText === 'function') target.setRangeText(plain, start, end, 'end');
    else target.value += plain;
    if (typeof grow === 'function') grow(target);
  }

  function _onDocPaste(e) {
    const target = e && e.target;
    if (!target || target.id !== 'prompt') return;
    const cd = e.clipboardData;
    const plain = cd && typeof cd.getData === 'function' ? String(cd.getData('text/plain') || '') : '';
    if (plain.length <= LARGE_PASTE_THRESHOLD || typeof connected === 'undefined' || !connected) return;
    e.preventDefault();
    void maybeAttachLargePaste(plain).then((ok) => {
      if (!ok) _fallbackInsertPlain(target, plain);
    });
  }

  function _bindListeners() {
    if (typeof document === 'undefined' || !document.addEventListener) return;
    document.addEventListener('mouseup', () => {
      if (_selTimer) clearTimeout(_selTimer);
      _selTimer = setTimeout(updateSelectionBar, 30);
    });
    document.addEventListener('keyup', _onDocKeyUp);
    document.addEventListener('mousedown', _onDocMouseDown);
    document.addEventListener('contextmenu', showContextMenu);
    document.addEventListener('paste', _onDocPaste);
    const chatEl = document.getElementById('chat');
    if (chatEl && chatEl.addEventListener) {
      chatEl.addEventListener('scroll', () => { hideSelectionBar(); hideContextMenu(); }, { passive: true });
    }
  }

  _bindListeners();

  // ---------- 2-column Master-Detail Skills UI ----------
  let _skillsState = { panel: null, catalog: [], proposals: [], selected: '', query: '' };

  function _skillSourceLabel(src) {
    const map = { builtin: 'ενσωματωμένο', user: 'δικό σου / AI (global)', project: 'project', 'legacy-project': 'project' };
    return map[src] || 'τοπικό';
  }

  function _skillStepsText(row) {
    const bi = row.source === 'builtin' && typeof i18nText === 'function' ? i18nText('sk_bi_steps_' + row.name, '') : '';
    let txt = bi || (Array.isArray(row.steps) ? row.steps.map((s, i) => `${i + 1}. ${s}`).join('\n') : '');
    if (Array.isArray(row.notes) && row.notes.length) {
      txt += '\n\nΣημειώσεις:\n' + row.notes.map((n) => '- ' + n).join('\n');
    }
    if (row.template) txt += '\n\nΠρότυπο:\n' + row.template;
    return txt.trim();
  }

  function _skillMarkdownPreview(row) {
    const lines = ['---', 'name: ' + row.name];
    if (row.category) lines.push('category: ' + row.category);
    if (row.description) lines.push('description: ' + row.description);
    lines.push('---', '', _skillStepsText(row) || '(χωρίς καταγεγραμμένα βήματα)');
    return lines.join('\n');
  }

  function _makeSkillDetailCard(row) {
    const card = document.createElement('div');
    card.className = 'skills-detail-card';
    if (!row) {
      const empty = document.createElement('p');
      empty.className = 'hint';
      empty.textContent = 'Διάλεξε ένα skill από τη λίστα αριστερά για να δεις τις λεπτομέρειες.';
      card.appendChild(empty);
      return card;
    }
    const title = document.createElement('div');
    title.className = 'skills-detail-title';
    title.textContent = '/' + row.name;
    card.appendChild(title);

    const desc = document.createElement('div');
    desc.className = 'skills-detail-desc';
    desc.textContent = row.source === 'builtin' && typeof i18nText === 'function'
      ? i18nText('sk_bi_desc_' + row.name, row.description || '')
      : (row.description || '');
    card.appendChild(desc);

    const meta = document.createElement('div');
    meta.className = 'skills-meta-row';
    const pills = [_skillSourceLabel(row.source)];
    if (row.category) pills.push(row.category);
    if (row.uses) pills.push('χρήσεις: ' + row.uses);
    if (row.telemetry) pills.push(`✓${row.telemetry.successes || 0} / ✗${row.telemetry.failures || 0}`);
    if (Array.isArray(row.triggers) && row.triggers.length) pills.push('triggers: ' + row.triggers.join(', '));
    for (const p of pills) {
      const sp = document.createElement('span');
      sp.className = 'skills-pill';
      sp.textContent = p;
      meta.appendChild(sp);
    }
    card.appendChild(meta);

    const stepsBox = document.createElement('pre');
    stepsBox.className = 'skills-detail-steps';
    const stepsText = _skillStepsText(row);
    stepsBox.textContent = stepsText || 'Χωρίς αναλυτικά βήματα.';
    let showingMd = false;
    card.appendChild(stepsBox);

    const acts = document.createElement('div');
    acts.className = 'skills-detail-actions';
    const runBtn = document.createElement('button');
    runBtn.type = 'button';
    runBtn.className = 'btn primary';
    runBtn.style.width = 'auto';
    runBtn.textContent = '▶ Χρήση στο Chat';
    runBtn.onclick = () => { if (typeof runSkillInChat === 'function') runSkillInChat(row.name); };
    acts.appendChild(runBtn);

    const mdBtn = document.createElement('button');
    mdBtn.type = 'button';
    mdBtn.className = 'btn';
    mdBtn.style.width = 'auto';
    mdBtn.textContent = '📄 SKILL.md';
    mdBtn.onclick = () => {
      showingMd = !showingMd;
      stepsBox.textContent = showingMd ? _skillMarkdownPreview(row) : (stepsText || 'Χωρίς αναλυτικά βήματα.');
      mdBtn.textContent = showingMd ? '📋 Βήματα' : '📄 SKILL.md';
    };
    acts.appendChild(mdBtn);

    if (row.source !== 'builtin') {
      const edBtn = document.createElement('button');
      edBtn.type = 'button';
      edBtn.className = 'btn';
      edBtn.style.width = 'auto';
      edBtn.textContent = '✏️ Επεξεργασία';
      edBtn.onclick = () => { if (typeof editOwnerSkill === 'function') editOwnerSkill(row); };
      const delBtn = document.createElement('button');
      delBtn.type = 'button';
      delBtn.className = 'btn';
      delBtn.style.width = 'auto';
      delBtn.textContent = '🗑 Διαγραφή';
      delBtn.onclick = () => { if (typeof deleteOwnerSkill === 'function') deleteOwnerSkill(row.name); };
      acts.append(edBtn, delBtn);
    }
    card.appendChild(acts);
    return card;
  }

  function _appendSkillNavGroup(listCol, heading, rows) {
    if (!rows.length) return;
    const hdr = document.createElement('div');
    hdr.className = 'skills-group-hdr';
    hdr.textContent = heading + ' (' + rows.length + ')';
    listCol.appendChild(hdr);
    for (const row of rows) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'skill-nav-item' + (row.name === _skillsState.selected ? ' active' : '');
      const nm = document.createElement('span');
      nm.textContent = '/' + row.name;
      btn.appendChild(nm);
      if (row.category) {
        const ct = document.createElement('span');
        ct.className = 'skill-nav-cat';
        ct.textContent = row.category;
        btn.appendChild(ct);
      }
      btn.onclick = () => { _skillsState.selected = row.name; _paintSkillsMasterDetail(); };
      listCol.appendChild(btn);
    }
  }

  function _buildProposalsSection(proposals) {
    if (!proposals.length) return null;
    const wrap = document.createElement('div');
    wrap.className = 'skills-proposals-box';
    const hdr = document.createElement('div');
    hdr.className = 'skills-proposals-hdr';
    hdr.textContent = 'Προτάσεις συνταγών — πρώτα διάβασε όλα τα βήματα (' + proposals.length + ')';
    wrap.appendChild(hdr);
    for (const row of proposals) {
      const box = document.createElement('div');
      box.className = 'step';
      const title = document.createElement('div');
      title.style.fontWeight = '600';
      title.textContent = '/' + row.name + (row.category ? ' [' + row.category + ']' : '') + ' · ' + (row.description || '');
      const pre = document.createElement('pre');
      pre.className = 'skills-detail-steps';
      pre.textContent = String(row.body || '').replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n/, '');
      const bar = document.createElement('div');
      bar.className = 'skills-detail-actions';
      const okBtn = document.createElement('button');
      okBtn.type = 'button'; okBtn.className = 'btn primary'; okBtn.style.width = 'auto';
      okBtn.textContent = 'Έγκριση συνταγής';
      okBtn.onclick = () => { if (typeof learningAction === 'function') learningAction('skill_approve', row.id, undefined, row.signature); };
      const noBtn = document.createElement('button');
      noBtn.type = 'button'; noBtn.className = 'btn'; noBtn.style.width = 'auto';
      noBtn.textContent = 'Απόρριψη';
      noBtn.onclick = () => { if (typeof learningAction === 'function') learningAction('skill_reject', row.id, undefined, row.signature); };
      bar.append(okBtn, noBtn);
      box.append(title, pre, bar);
      wrap.appendChild(box);
    }
    return wrap;
  }

  function _paintSkillsMasterDetail() {
    const panel = _skillsState.panel;
    if (!panel) return;
    panel.replaceChildren();
    const q = _skillsState.query;
    const filtered = _skillsState.catalog.filter((r) => {
      if (!q) return true;
      const hay = [r.name, r.description, r.category, ...(r.triggers || [])].join(' ').toLowerCase();
      return hay.includes(q);
    });
    if (!filtered.some((r) => r.name === _skillsState.selected)) {
      _skillsState.selected = filtered.length ? filtered[0].name : '';
    }
    const split = document.createElement('div');
    split.className = 'skills-split';
    const listCol = document.createElement('div');
    listCol.className = 'skills-list-col';
    const custom = filtered.filter((r) => r.source !== 'builtin');
    const builtin = filtered.filter((r) => r.source === 'builtin');
    _appendSkillNavGroup(listCol, 'Δικά σου & AI', custom);
    _appendSkillNavGroup(listCol, 'Ενσωματωμένα', builtin);
    if (!filtered.length) {
      const none = document.createElement('p');
      none.className = 'hint';
      none.style.padding = '8px';
      none.textContent = 'Δεν βρέθηκαν skills.';
      listCol.appendChild(none);
    }
    const activeRow = filtered.find((r) => r.name === _skillsState.selected) || null;
    split.append(listCol, _makeSkillDetailCard(activeRow));
    panel.appendChild(split);
    const propsEl = _buildProposalsSection(_skillsState.proposals);
    if (propsEl) panel.appendChild(propsEl);
  }

  function renderSkillsMasterDetail(panel, skills) {
    if (!panel || !skills) return;
    const searchEl = typeof document !== 'undefined' ? document.getElementById('skill-search') : null;
    _skillsState = {
      panel,
      catalog: Array.isArray(skills.catalog) ? skills.catalog : [],
      proposals: Array.isArray(skills.proposals) ? skills.proposals : [],
      selected: _skillsState.selected || '',
      query: searchEl ? String(searchEl.value || '').trim().toLowerCase() : _skillsState.query,
    };
    _paintSkillsMasterDetail();
  }

  function filterSkillsMasterDetail(query) {
    _skillsState.query = String(query || '').trim().toLowerCase();
    _paintSkillsMasterDetail();
  }

  // ---- Categorized Slash Commands Menu (1-click `/` button & live filter) ----
  const SLASH_GROUPS = [
    {
      id: 'context',
      label: 'Συζήτηση & Context',
      items: [
        { name: 'compact', desc: 'Συμπίεση ιστορικού (εξοικονόμηση tokens)', instant: 'compact' },
        { name: 'branch', desc: 'Κλωνοποίηση συνεδρίας σε νέο κλάδο (0 tokens)', instant: 'send' },
        { name: 'export', desc: 'Αυτόνομη εξαγωγή συνομιλίας σε .html ή .md (0 tokens)', instant: 'send' },
        { name: 'context', desc: 'Αναλυτική κατανομή tokens στο context (0 tokens)', instant: 'send' },
        { name: 'usage', desc: 'Κόστος & χρήση: Σήμερα / 7 / 30 μέρες (0 tokens)', instant: 'send' },
        { name: 'pin', desc: 'Καρφίτσωμα αρχείου στο context (έως 3)', instant: '' },
        { name: 'unpin', desc: 'Ξεκαρφίτσωμα αρχείου (ή /unpin clear)', instant: '' },
        { name: 'pins', desc: 'Προβολή καρφιτσωμένων αρχείων (0 tokens)', instant: 'send' },
      ],
    },
    {
      id: 'code',
      label: 'Κώδικας, Git & Ensemble',
      items: [
        { name: 'moa', desc: 'Mixture-of-Agents (3 παράλληλοι φακοί ανάλυσης πριν την εκτέλεση)', instant: '' },
        { name: 'diff', desc: 'Αλλαγμένα αρχεία Git — status & diff (0 tokens)', instant: 'send' },
        { name: 'test', desc: 'Γρήγορη εκτέλεση tests του project (0 tokens)', instant: 'send' },
        { name: 'review', desc: 'Αυτόματο code review στις αλλαγές πριν το commit', instant: 'send' },
      ],
    },
    {
      id: 'skills',
      label: 'Συνταγές (Skills)',
      items: [
        { name: 'learn', desc: 'Αποθήκευση τρέχουσας διαδικασίας ως Skill', instant: '' },
      ],
    },
  ];

  function _runSlashItem(item, textarea, menu) {
    menu.style.display = 'none';
    if (item.instant === 'compact' && typeof ChatPro !== 'undefined' && ChatPro.runCompact) {
      textarea.value = '';
      if (typeof grow === 'function') grow(textarea);
      ChatPro.runCompact();
      return;
    }
    if (item.instant === 'send') {
      textarea.value = '/' + item.name;
      if (typeof grow === 'function') grow(textarea);
      if (typeof send === 'function') { send(); return; }
    }
    textarea.value = '/' + item.name + ' ';
    if (typeof textarea.focus === 'function') textarea.focus();
    if (typeof grow === 'function') grow(textarea);
  }

  function _matchesSlashQuery(item, groupLabel, q) {
    if (!q) return true;
    const hay = `${item.name || ''} ${item.desc || ''} ${groupLabel || ''}`.toLowerCase();
    return hay.includes(q);
  }

  function _buildSlashButton(item, textarea, menu) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'cmd-item slash-cmd-row';
    const cmdSpan = document.createElement('span');
    cmdSpan.className = 'slash-cmd-name';
    cmdSpan.textContent = '/' + item.name;
    const descSpan = document.createElement('span');
    descSpan.className = 'slash-cmd-desc';
    descSpan.textContent = item.desc || '';
    btn.append(cmdSpan, descSpan);
    if (item.instant) {
      const tag = document.createElement('span');
      tag.className = 'slash-cmd-tag';
      tag.textContent = '1-κλικ';
      btn.appendChild(tag);
    }
    btn.onclick = () => _runSlashItem(item, textarea, menu);
    return btn;
  }

  function renderSlashMenu(textarea, menu, skills, query) {
    if (!menu || !textarea) return false;
    const q = String(query || '').trim().toLowerCase();
    const skillRows = (Array.isArray(skills) ? skills : []).map((s) => ({
      name: String(s.name || ''),
      desc: String(s.description || ''),
      instant: '',
    })).filter((s) => s.name);
    menu.replaceChildren();
    let total = 0;
    for (const grp of SLASH_GROUPS) {
      const pool = grp.id === 'skills' ? grp.items.concat(skillRows) : grp.items;
      const matched = pool.filter((it) => _matchesSlashQuery(it, grp.label, q));
      if (!matched.length) continue;
      const hdr = document.createElement('div');
      hdr.className = 'slash-cat-hdr';
      hdr.textContent = grp.label;
      menu.appendChild(hdr);
      for (const it of matched.slice(0, q ? 8 : 12)) {
        menu.appendChild(_buildSlashButton(it, textarea, menu));
        total += 1;
      }
    }
    menu.style.display = total ? 'flex' : 'none';
    return total > 0;
  }

  function toggleSlashMenu() {
    if (typeof document === 'undefined') return false;
    const menu = document.getElementById('slash-menu');
    const textarea = document.getElementById('prompt');
    if (!menu || !textarea) return false;
    if (menu.style.display === 'flex') {
      menu.style.display = 'none';
      return false;
    }
    const skills = typeof cachedSkills !== 'undefined' && Array.isArray(cachedSkills) ? cachedSkills : [];
    return renderSlashMenu(textarea, menu, skills, '');
  }

  if (typeof document !== 'undefined' && document.addEventListener) {
    document.addEventListener('click', (e) => {
      const menu = document.getElementById('slash-menu');
      if (!menu || menu.style.display !== 'flex') return;
      const t = e && e.target;
      if (t && t.closest && (t.closest('#slash-menu') || t.closest('#slash-trigger-btn'))) return;
      menu.style.display = 'none';
    });
  }

  root.ChatUX = {
    LARGE_PASTE_THRESHOLD,
    SLASH_GROUPS,
    getSelectedText: _getSelectedText,
    quoteIntoPrompt: _quoteIntoPrompt,
    cleanMessageText: _cleanMessageText,
    updateSelectionBar,
    hideSelectionBar,
    showContextMenu,
    hideContextMenu,
    maybeAttachLargePaste,
    renderSkillsMasterDetail,
    filterSkillsMasterDetail,
    renderSlashMenu,
    toggleSlashMenu,
  };
})(typeof globalThis !== 'undefined' ? globalThis : window);
