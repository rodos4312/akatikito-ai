/* VS Code / MEU-style Right-Panel File Explorer Tree & Projects Hub (strict textContent only). */
(function () {
  'use strict';

  let activeProjectPath = '';
  let hubRootPath = '';
  let selectedRelPath = '';
  let wasBusy = false;
  const openDirs = new Set();
  const childrenCache = new Map();
  const changedMap = new Map();

  const EXT_ICONS = {
    py: '🐍', js: '📜', cjs: '📜', mjs: '📜', ts: '📘', tsx: '📘', jsx: '📜',
    html: '🌐', css: '🎨', json: '📋', md: '📝', txt: '📄', yml: '⚙️', yaml: '⚙️',
    toml: '⚙️', sh: '💻', cmd: '💻', ps1: '💻', sql: '🗄️', pdf: '📕',
    docx: '📘', xlsx: '📊', csv: '📊', png: '🖼️', jpg: '🖼️', jpeg: '🖼️', svg: '🖼️',
  };

  function isEl() {
    const lang = String(window.currentUiLang || document.getElementById('ui-lang')?.value || 'el').toLowerCase();
    return lang.startsWith('el');
  }

  function tr(elText, enText) {
    return isEl() ? elText : enText;
  }

  function el(tag, props, text) {
    const node = document.createElement(tag);
    if (props) {
      for (const [k, v] of Object.entries(props)) {
        if (k === 'style' && typeof v === 'string') node.style.cssText = v;
        else if (k === 'className') node.className = v;
        else node.setAttribute(k, v);
      }
    }
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function fileIcon(name, isDir, isOpen) {
    if (isDir) return isOpen ? '📂' : '📁';
    const dot = String(name || '').lastIndexOf('.');
    const ext = dot > 0 ? String(name).slice(dot + 1).toLowerCase() : '';
    return EXT_ICONS[ext] || '📄';
  }

  function joinProjectPath(base, rel) {
    const cleanBase = String(base || '').replace(/[\\/]+$/, '');
    const sep = cleanBase.includes('\\') ? '\\' : '/';
    return cleanBase + sep + String(rel || '').replace(/[\\/]+/g, sep);
  }

  function folderBasename(p) {
    const clean = String(p || '').replace(/[\\/]+$/, '');
    const parts = clean.split(/[\\/]/).filter(Boolean);
    return parts.length ? parts[parts.length - 1] : clean || tr('Έργο', 'Project');
  }

  function hideCtxMenu() {
    const menu = document.getElementById('pro-tree-ctx');
    if (menu) menu.style.display = 'none';
  }

  function insertPathToChat(relPath) {
    const promptEl = document.getElementById('prompt');
    if (!promptEl) return;
    const token = '@' + String(relPath || '');
    const cur = String(promptEl.value || '');
    promptEl.value = cur && !/\s$/.test(cur) ? cur + ' ' + token + ' ' : cur + token + ' ';
    if (typeof window.grow === 'function') window.grow(promptEl);
    if (typeof promptEl.focus === 'function') promptEl.focus();
  }

  function buildCtxItems(entry) {
    if (entry.type === 'dir') {
      return [
        { label: tr('↗ Άνοιγμα ως ενεργό έργο', '↗ Open as Active Project'), fn: () => window.switchProjectTo?.(joinProjectPath(activeProjectPath, entry.path)) },
        { label: tr('📂 Εμφάνιση στον Explorer', '📂 Reveal in Explorer'), fn: () => window.openFileInOs?.(entry.path, true) },
        { label: tr('📋 Αντιγραφή διαδρομής', '📋 Copy Path'), fn: () => window.copyText?.(entry.path) },
      ];
    }
    return [
      { label: tr('👁️ Προεπισκόπηση', '👁️ Preview File'), fn: () => window.openProjectFile?.(entry.path) },
      { label: tr('📎 Προσθήκη @αρχείου στο chat', '📎 Attach @file to Chat'), fn: () => insertPathToChat(entry.path) },
      { label: tr('📂 Άνοιγμα στα Windows', '📂 Open in Windows'), fn: () => window.openFileInOs?.(entry.path, false) },
      { label: tr('📁 Εμφάνιση στον Explorer', '📁 Reveal in Explorer'), fn: () => window.openFileInOs?.(entry.path, true) },
      { label: tr('📋 Αντιγραφή διαδρομής', '📋 Copy Path'), fn: () => window.copyText?.(entry.path) },
    ];
  }

  function openCtxMenu(event, entry) {
    if (event && typeof event.preventDefault === 'function') event.preventDefault();
    let menu = document.getElementById('pro-tree-ctx');
    if (!menu && document.body) {
      menu = el('div', { id: 'pro-tree-ctx', role: 'menu' });
      document.body.appendChild(menu);
    }
    if (!menu) return;
    menu.replaceChildren();
    for (const item of buildCtxItems(entry)) {
      const btn = el('button', { type: 'button' }, item.label);
      btn.onclick = () => { hideCtxMenu(); item.fn(); };
      menu.appendChild(btn);
    }
    const x = Math.min(event?.clientX || 120, Math.max(20, (window.innerWidth || 1280) - 200));
    const y = Math.min(event?.clientY || 120, Math.max(20, (window.innerHeight || 800) - 180));
    menu.style.left = x + 'px';
    menu.style.top = y + 'px';
    menu.style.display = 'flex';
  }

  function makeRowActions(entry) {
    const box = el('span', { className: 'pro-tree-actions' });
    if (entry.type === 'dir') {
      const openProj = el('button', {
        type: 'button', className: 'pro-tree-act',
        title: tr('Άνοιγμα ως ενεργό έργο', 'Open as active project'),
      }, '↗');
      openProj.onclick = (e) => {
        e?.stopPropagation?.();
        window.switchProjectTo?.(joinProjectPath(activeProjectPath, entry.path));
      };
      box.appendChild(openProj);
    } else {
      const att = el('button', {
        type: 'button', className: 'pro-tree-act',
        title: tr('Προσθήκη @αρχείου στο chat', 'Attach @file to chat'),
      }, '@');
      att.onclick = (e) => { e?.stopPropagation?.(); insertPathToChat(entry.path); };
      box.appendChild(att);
    }
    const rev = el('button', {
      type: 'button', className: 'pro-tree-act',
      title: tr('Εμφάνιση στον Explorer', 'Reveal in Explorer'),
    }, '📂');
    rev.onclick = (e) => { e?.stopPropagation?.(); window.openFileInOs?.(entry.path, true); };
    box.appendChild(rev);
    return box;
  }

  function changeKindFor(relPath) {
    const act = changedMap.get(String(relPath || '').replace(/\\/g, '/'));
    if (act === 'νέο') return 'added';
    if (act === 'αλλαγή') return 'modified';
    return '';
  }

  function renderTreeNode(container, entry, depth) {
    const isDir = entry.type === 'dir';
    const isOpen = isDir && openDirs.has(entry.path);
    const kind = isDir ? '' : changeKindFor(entry.path);
    const cls = ['pro-tree-row', selectedRelPath === entry.path ? 'selected' : '', kind].filter(Boolean).join(' ');
    const row = el('div', {
      className: cls,
      style: 'padding-left:' + (6 + depth * 13) + 'px',
      title: entry.path,
    });
    row.append(
      el('span', { className: 'pro-tree-chev' }, isDir ? (isOpen ? '▾' : '▸') : ''),
      el('span', { className: 'pro-tree-ico' }, fileIcon(entry.name, isDir, isOpen)),
      el('span', { className: 'pro-tree-name' }, entry.name),
    );
    if (kind) {
      row.appendChild(el('span', { className: 'pro-tree-badge' }, kind === 'added' ? 'U' : 'M'));
    }
    row.appendChild(makeRowActions(entry));
    row.onclick = () => onRowClick(entry);
    row.oncontextmenu = (e) => openCtxMenu(e, entry);
    container.appendChild(row);
    if (isDir && isOpen) {
      const kids = childrenCache.get(entry.path);
      if (kids === undefined) {
        container.appendChild(el('div', { className: 'pro-tree-empty', style: 'padding-left:' + (22 + depth * 13) + 'px' }, tr('Φόρτωση…', 'Loading…')));
      } else if (!kids.length) {
        container.appendChild(el('div', { className: 'pro-tree-empty', style: 'padding-left:' + (22 + depth * 13) + 'px' }, tr('(κενός φάκελος)', '(empty)')));
      } else {
        for (const child of kids) renderTreeNode(container, child, depth + 1);
      }
    }
  }

  function renderTree() {
    const tree = document.getElementById('pro-file-tree');
    const title = document.getElementById('pro-explorer-title');
    if (title) {
      const label = activeProjectPath ? folderBasename(activeProjectPath) : tr('Έργο', 'Explorer');
      title.textContent = label;
      title.setAttribute('title', activeProjectPath + (hubRootPath ? ' · Home: ' + hubRootPath : ''));
    }
    if (!tree) return;
    tree.replaceChildren();
    const rootEntries = childrenCache.get('.');
    if (rootEntries === undefined) {
      tree.appendChild(el('div', { className: 'pro-tree-empty' }, tr('Φόρτωση δέντρου…', 'Loading tree…')));
      return;
    }
    if (!rootEntries.length) {
      tree.appendChild(el('div', { className: 'pro-tree-empty' }, tr('Κενός φάκελος. Πάτησε «＋» για νέο έργο/φάκελο.', 'Empty folder. Click “＋” to create a new project.')));
      return;
    }
    for (const entry of rootEntries) renderTreeNode(tree, entry, 0);
  }

  async function loadDir(relPath) {
    if (typeof window.api !== 'function') return;
    const r = await window.api('/api/files/tree', { path: relPath || '.', offset: 0, limit: 200 });
    if (!r || r.error) return;
    if (r.project) activeProjectPath = r.project;
    childrenCache.set(relPath || '.', Array.isArray(r.entries) ? r.entries : []);
    renderTree();
  }

  async function onRowClick(entry) {
    selectedRelPath = entry.path;
    if (entry.type === 'dir') {
      if (openDirs.has(entry.path)) {
        openDirs.delete(entry.path);
        renderTree();
      } else {
        openDirs.add(entry.path);
        renderTree();
        if (!childrenCache.has(entry.path)) await loadDir(entry.path);
      }
      return;
    }
    renderTree();
    if (typeof window.openProjectFile === 'function') await window.openProjectFile(entry.path);
  }

  async function refreshTree() {
    childrenCache.clear();
    await loadDir('.');
    for (const dir of Array.from(openDirs)) {
      await loadDir(dir);
    }
  }

  function collapseAllDirs() {
    openDirs.clear();
    renderTree();
  }

  function toggleNewProjectForm(forceOpen) {
    const box = document.getElementById('new-project-box');
    if (!box) return;
    const open = typeof forceOpen === 'boolean' ? forceOpen : box.style.display === 'none';
    box.style.display = open ? 'flex' : 'none';
    if (open) {
      const inp = document.getElementById('new-project-name');
      if (inp && typeof inp.focus === 'function') inp.focus();
    }
  }

  async function submitNewProject() {
    const inp = document.getElementById('new-project-name');
    const name = (inp ? inp.value : '').trim();
    if (!name) { window.showNotice?.('err', tr('Γράψε όνομα για το νέο έργο (π.χ. invoice-app).', 'Enter a name for the new project.')); return; }
    const r = await window.api('/api/projects/create', { name });
    if (r.error) { window.showNotice?.('err', r.error); return; }
    if (inp) inp.value = '';
    toggleNewProjectForm(false);
    window.showNotice?.('ok', tr('Δημιουργήθηκε νέο έργο: ', 'Created new project: ') + name);
    if (r.created) activeProjectPath = r.created;
    if (r.projects_root) hubRootPath = r.projects_root;
    if (r.status && typeof window.updateBadges === 'function') window.updateBadges(r.status);
    openDirs.clear();
    await refreshTree();
    if (typeof window.loadSessions === 'function') await window.loadSessions();
  }

  async function changeProjectsRoot() {
    const picked = await window.api('/api/pick-folder', {});
    if (!picked || !picked.path) return;
    const r = await window.api('/api/projects/set-root', { root: picked.path });
    if (r.error) { window.showNotice?.('err', r.error); return; }
    hubRootPath = r.projects_root || picked.path;
    window.showNotice?.('ok', tr('Ο Home φάκελος έργων ορίστηκε σε: ', 'Projects Home set to: ') + hubRootPath);
    renderTree();
  }

  async function openActiveInExplorer() {
    const target = activeProjectPath || hubRootPath;
    if (!target) return;
    const r = await window.api('/api/projects/open-folder', { project: target });
    if (r && r.error) window.showNotice?.('err', r.error);
  }

  function buildExplorerPanel() {
    const wrap = el('section', { id: 'pro-explorer', className: 'pro-explorer', 'aria-label': 'Project Explorer' });
    const bar = el('div', { className: 'pro-explorer-bar' });
    bar.appendChild(el('span', { id: 'pro-explorer-title', className: 'pro-explorer-title' }, tr('Έργο', 'Explorer')));
    const btns = el('div', { className: 'pro-explorer-btns' });
    const mkBtn = (id, ico, tip, fn) => {
      const b = el('button', { id, type: 'button', className: 'pro-icon-btn', title: tip }, ico);
      b.onclick = fn;
      return b;
    };
    btns.append(
      mkBtn('btn-sidebar-new-proj', '＋', tr('Νέο έργο (ξεχωριστός φάκελος)', 'New Project (isolated folder)'), () => toggleNewProjectForm()),
      mkBtn('btn-tree-refresh', '↻', tr('Ανανέωση δέντρου', 'Refresh Explorer'), () => refreshTree()),
      mkBtn('btn-tree-collapse', '⊟', tr('Σύμπτυξη όλων', 'Collapse All Folders'), collapseAllDirs),
      mkBtn('btn-tree-explorer', '📂', tr('Άνοιγμα στον Explorer', 'Open in Explorer'), openActiveInExplorer),
      mkBtn('btn-projects-root', '⚙️', tr('Αλλαγή Home φακέλου έργων', 'Set Projects Home Folder'), changeProjectsRoot),
    );
    bar.appendChild(btns);

    const form = el('div', {
      id: 'new-project-box',
      style: 'display:none;flex-direction:column;gap:5px;padding:7px;border:1px solid var(--accent);border-radius:7px;background:var(--bg);min-width:0',
    });
    const inp = el('input', {
      id: 'new-project-name',
      placeholder: tr('Όνομα νέου έργου (π.χ. invoice-app)', 'New project name (e.g. invoice-app)'),
      style: 'width:100%;box-sizing:border-box;background:var(--panel2);border:1px solid var(--border);border-radius:6px;color:var(--text);padding:5px 7px;font-size:12px',
    });
    inp.onkeydown = (e) => { if (e && e.key === 'Enter') submitNewProject(); };
    const createBtn = el('button', { id: 'btn-create-project', className: 'btn primary', style: 'padding:5px;font-size:11.5px' }, tr('📁 Δημιουργία & Άνοιγμα', '📁 Create & Open'));
    createBtn.onclick = submitNewProject;
    form.append(inp, createBtn);

    const tree = el('div', { id: 'pro-file-tree', className: 'pro-tree', role: 'tree' });
    wrap.append(bar, form, tree);
    return wrap;
  }

  function compactLegacyControls(filesPanel) {
    if (document.getElementById('pro-more-tools')) return;
    const more = el('details', { id: 'pro-more-tools', className: 'pro-more-tools' });
    more.appendChild(el('summary', {}, tr('🧰 Εργαλεία (Αναζήτηση εγγράφων · Άνοιγμα · Αλλαγές)', '🧰 More Tools (Doc Search · Open · Changes)')));
    const body = el('div', { className: 'pro-more-body' });
    const moveIds = ['files-root', 'project-tree-box', 'doc-search-results', 'files-error', 'file-list'];
    const openBtn = document.getElementById('open-file');
    if (openBtn && openBtn.parentNode === filesPanel) body.appendChild(openBtn.parentNode);
    const openRow = openBtn ? openBtn.parentNode : null;
    if (openRow && openRow.parentNode === filesPanel) body.appendChild(openRow);
    const docInp = document.getElementById('doc-search-input');
    const docField = docInp?.parentNode?.parentNode;
    if (docField && docField.parentNode === filesPanel) body.appendChild(docField);
    const pathInp = document.getElementById('file-path');
    const pathField = pathInp?.parentNode?.parentNode;
    if (pathField && pathField.parentNode === filesPanel) body.appendChild(pathField);
    for (const id of moveIds) {
      const node = document.getElementById(id);
      if (node && node.parentNode === filesPanel) body.appendChild(node);
    }
    more.appendChild(body);
    const preview = document.getElementById('file-preview');
    if (preview && preview.parentNode === filesPanel) filesPanel.insertBefore(more, preview);
    else filesPanel.appendChild(more);
  }

  function injectTopbarButton() {
    const changeBtn = document.getElementById('proj-change-btn');
    if (!changeBtn || !changeBtn.parentNode || document.getElementById('proj-new-btn')) return;
    const btn = el('button', {
      id: 'proj-new-btn',
      className: 'btn primary',
      style: 'width:auto;padding:4px 9px;font-size:12px',
      title: tr('Δημιουργία νέου ξεχωριστού φακέλου έργου', 'Create a new isolated project folder'),
    }, tr('＋ Νέο Έργο', '＋ New Project'));
    btn.onclick = () => {
      if (typeof window.toggleFiles === 'function') window.toggleFiles(true);
      toggleNewProjectForm(true);
    };
    changeBtn.parentNode.insertBefore(btn, changeBtn.nextSibling);
  }

  function syncChangedFiles(files) {
    changedMap.clear();
    for (const row of Array.isArray(files) ? files : []) {
      if (row && row.path) changedMap.set(String(row.path).replace(/\\/g, '/'), row.action || '');
    }
  }

  function hookUpdates() {
    const origUpdate = window.updateBadges;
    if (typeof origUpdate === 'function') {
      window.updateBadges = function (s) {
        origUpdate(s);
        if (!s) return;
        syncChangedFiles(s.files);
        const proj = s.project || '';
        const justFinished = wasBusy && !s.busy;
        wasBusy = !!s.busy;
        if (proj && proj !== activeProjectPath) {
          activeProjectPath = proj;
          openDirs.clear();
          refreshTree();
        } else if (justFinished) {
          refreshTree();
        }
      };
    }
    if (typeof document.addEventListener === 'function') {
      document.addEventListener('click', hideCtxMenu);
    }
  }

  async function initHubMeta() {
    if (typeof window.api !== 'function') return;
    const r = await window.api('/api/projects/list', {});
    if (r && r.projects_root) hubRootPath = r.projects_root;
  }

  function boot() {
    injectTopbarButton();
    const filesPanel = document.getElementById('files-panel');
    if (filesPanel && !document.getElementById('pro-explorer')) {
      const heading = filesPanel.firstElementChild;
      const explorer = buildExplorerPanel();
      if (heading && heading.nextSibling) filesPanel.insertBefore(explorer, heading.nextSibling);
      else filesPanel.appendChild(explorer);
      compactLegacyControls(filesPanel);
    }
    hookUpdates();
    initHubMeta();
    loadDir('.');
  }

  window.AkatikitoProjectsHub = {
    toggleNewProjectForm,
    submitNewProject,
    changeProjectsRoot,
    refreshTree,
    collapseAllDirs,
    loadDir,
    boot,
  };

  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
    else boot();
  }
})();
