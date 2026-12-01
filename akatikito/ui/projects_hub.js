/* VS Code / MEU-style Right-Panel File Explorer Tree & Projects Hub (strict textContent only). */
(function () {
  'use strict';

  let activeProjectPath = '';
  let activeSessionId = '';
  let hubRootPath = '';
  let selectedRelPath = '';
  let focusedRelPath = '';
  let wasBusy = false;
  let contextGen = 0;

  const openDirs = new Set();
  const childrenCache = new Map(); // relPath -> { entries, next, version, partial, total }
  const dirErrors = new Map(); // relPath -> error string
  const dirReqSeq = new Map(); // relPath -> monotonic request counter
  const changedMap = new Map();

  const EXT_ICONS = {
    py: '🐍', js: '📜', cjs: '📜', mjs: '📜', ts: '📘', tsx: '📘', jsx: '📜',
    html: '🌐', css: '🎨', json: '📋', md: '📝', txt: '📄', yml: '⚙️', yaml: '⚙️',
    toml: '⚙️', sh: '💻', cmd: '💻', ps1: '💻', sql: '🗄️', pdf: '📕',
    docx: '📘', xlsx: '📊', csv: '📊', png: '🖼️', jpg: '🖼️', jpeg: '🖼️', svg: '🖼️',
  };

  const I18N = {
    el: {
      project: 'Έργο', openActive: '↗ Άνοιγμα ως ενεργό έργο', reveal: '📂 Εμφάνιση στον Explorer',
      copyPath: '📋 Αντιγραφή διαδρομής', preview: '👁️ Προεπισκόπηση', attach: '📎 Προσθήκη @αρχείου στο chat',
      openWin: '📂 Άνοιγμα στα Windows', loading: 'Φόρτωση…', emptySub: '(κενός φάκελος)',
      loadingTree: 'Φόρτωση δέντρου…', emptyRoot: 'Κενός φάκελος. Πάτησε «＋» για νέο έργο/φάκελο.',
      loadMore: '＋ Φόρτωση περισσότερων…', partialNote: 'Μερική σάρωση φακέλου', retry: '↻ Δοκιμή ξανά',
      newProjTip: 'Νέο έργο (ξεχωριστός φάκελος)', refreshTip: 'Ανανέωση δέντρου', collapseTip: 'Σύμπτυξη όλων',
      explorerTip: 'Άνοιγμα στον Explorer', homeTip: 'Αλλαγή Home φακέλου έργων',
      newProjPh: 'Όνομα νέου έργου (π.χ. invoice-app)', createOpen: '📁 Δημιουργία & Άνοιγμα',
      moreTools: '🧰 Εργαλεία (Αναζήτηση εγγράφων · Άνοιγμα · Αλλαγές)',
      needName: 'Γράψε όνομα για το νέο έργο (π.χ. invoice-app).', created: 'Δημιουργήθηκε νέο έργο: ',
      homeSet: 'Ο Home φάκελος έργων ορίστηκε σε: ',
    },
    en: {
      project: 'Explorer', openActive: '↗ Open as Active Project', reveal: '📂 Reveal in Explorer',
      copyPath: '📋 Copy Path', preview: '👁️ Preview File', attach: '📎 Attach @file to Chat',
      openWin: '📂 Open in Windows', loading: 'Loading…', emptySub: '(empty)',
      loadingTree: 'Loading tree…', emptyRoot: 'Empty folder. Click “＋” to create a new project.',
      loadMore: '＋ Load more…', partialNote: 'Partial folder scan', retry: '↻ Retry',
      newProjTip: 'New Project (isolated folder)', refreshTip: 'Refresh Explorer', collapseTip: 'Collapse All Folders',
      explorerTip: 'Open in Explorer', homeTip: 'Set Projects Home Folder',
      newProjPh: 'New project name (e.g. invoice-app)', createOpen: '📁 Create & Open',
      moreTools: '🧰 More Tools (Doc Search · Open · Changes)',
      needName: 'Enter a name for the new project.', created: 'Created new project: ',
      homeSet: 'Projects Home set to: ',
    },
    ru: {
      project: 'Проводник', openActive: '↗ Открыть как активный проект', reveal: '📂 Показать в проводнике',
      copyPath: '📋 Копировать путь', preview: '👁️ Просмотр файла', attach: '📎 Добавить @файл в чат',
      openWin: '📂 Открыть в системе', loading: 'Загрузка…', emptySub: '(пустая папка)',
      loadingTree: 'Загрузка дерева…', emptyRoot: 'Пустая папка. Нажмите «＋» для нового проекта.',
      loadMore: '＋ Загрузить ещё…', partialNote: 'Частичное сканирование', retry: '↻ Повторить',
      newProjTip: 'Новый проект (отдельная папка)', refreshTip: 'Обновить дерево', collapseTip: 'Свернуть всё',
      explorerTip: 'Открыть в проводнике', homeTip: 'Изменить папку проектов',
      newProjPh: 'Имя нового проекта (напр. invoice-app)', createOpen: '📁 Создать и открыть',
      moreTools: '🧰 Инструменты (Поиск · Открыть · Изменения)',
      needName: 'Введите имя нового проекта.', created: 'Создан проект: ',
      homeSet: 'Корневая папка проектов: ',
    },
    de: {
      project: 'Explorer', openActive: '↗ Als aktives Projekt öffnen', reveal: '📂 Im Explorer zeigen',
      copyPath: '📋 Pfad kopieren', preview: '👁️ Vorschau', attach: '📎 @Datei im Chat anhängen',
      openWin: '📂 Im System öffnen', loading: 'Laden…', emptySub: '(leer)',
      loadingTree: 'Baum wird geladen…', emptyRoot: 'Leerer Ordner. „＋“ für ein neues Projekt.',
      loadMore: '＋ Mehr laden…', partialNote: 'Teilweiser Ordner-Scan', retry: '↻ Erneut versuchen',
      newProjTip: 'Neues Projekt (eigener Ordner)', refreshTip: 'Aktualisieren', collapseTip: 'Alle einklappen',
      explorerTip: 'Im Explorer öffnen', homeTip: 'Projekt-Stammordner ändern',
      newProjPh: 'Projektname (z. B. invoice-app)', createOpen: '📁 Erstellen & öffnen',
      moreTools: '🧰 Weitere Werkzeuge (Suche · Öffnen · Änderungen)',
      needName: 'Bitte einen Projektnamen eingeben.', created: 'Projekt erstellt: ',
      homeSet: 'Projekt-Stammordner: ',
    },
    es: {
      project: 'Explorador', openActive: '↗ Abrir como proyecto activo', reveal: '📂 Mostrar en el explorador',
      copyPath: '📋 Copiar ruta', preview: '👁️ Vista previa', attach: '📎 Adjuntar @archivo al chat',
      openWin: '📂 Abrir en el sistema', loading: 'Cargando…', emptySub: '(vacío)',
      loadingTree: 'Cargando árbol…', emptyRoot: 'Carpeta vacía. Pulsa «＋» para crear un proyecto.',
      loadMore: '＋ Cargar más…', partialNote: 'Escaneo parcial', retry: '↻ Reintentar',
      newProjTip: 'Nuevo proyecto (carpeta propia)', refreshTip: 'Actualizar', collapseTip: 'Contraer todo',
      explorerTip: 'Abrir en el explorador', homeTip: 'Cambiar carpeta raíz',
      newProjPh: 'Nombre del proyecto (ej. invoice-app)', createOpen: '📁 Crear y abrir',
      moreTools: '🧰 Más herramientas (Buscar · Abrir · Cambios)',
      needName: 'Escribe un nombre para el nuevo proyecto.', created: 'Proyecto creado: ',
      homeSet: 'Carpeta raíz de proyectos: ',
    },
    fr: {
      project: 'Explorateur', openActive: '↗ Ouvrir comme projet actif', reveal: '📂 Afficher dans l’explorateur',
      copyPath: '📋 Copier le chemin', preview: '👁️ Aperçu', attach: '📎 Joindre @fichier au chat',
      openWin: '📂 Ouvrir dans le système', loading: 'Chargement…', emptySub: '(vide)',
      loadingTree: 'Chargement de l’arborescence…', emptyRoot: 'Dossier vide. Cliquez «＋» pour un nouveau projet.',
      loadMore: '＋ Charger plus…', partialNote: 'Analyse partielle', retry: '↻ Réessayer',
      newProjTip: 'Nouveau projet (dossier dédié)', refreshTip: 'Actualiser', collapseTip: 'Tout replier',
      explorerTip: 'Ouvrir dans l’explorateur', homeTip: 'Changer le dossier racine',
      newProjPh: 'Nom du projet (ex. invoice-app)', createOpen: '📁 Créer et ouvrir',
      moreTools: '🧰 Plus d’outils (Recherche · Ouvrir · Changements)',
      needName: 'Entrez un nom pour le nouveau projet.', created: 'Projet créé : ',
      homeSet: 'Dossier racine des projets : ',
    },
  };

  function uiLang() {
    const raw = String(window.currentUiLang || document.getElementById('ui-lang')?.value || 'el').toLowerCase().slice(0, 2);
    return I18N[raw] ? raw : 'en';
  }

  function msg(key) {
    const lang = uiLang();
    return (I18N[lang] && I18N[lang][key]) || I18N.en[key] || key;
  }

  function el(tag, props, text) {
    const node = document.createElement(tag);
    if (props) {
      for (const [k, v] of Object.entries(props)) {
        if (k === 'style' && typeof v === 'string') node.style.cssText = v;
        else if (k === 'className') node.className = v;
        else if (v !== undefined && v !== null) node.setAttribute(k, String(v));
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
    return parts.length ? parts[parts.length - 1] : clean || msg('project');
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
        { label: msg('openActive'), fn: () => window.switchProjectTo?.(joinProjectPath(activeProjectPath, entry.path)) },
        { label: msg('reveal'), fn: () => window.openFileInOs?.(entry.path, true) },
        { label: msg('copyPath'), fn: () => window.copyText?.(entry.path) },
      ];
    }
    return [
      { label: msg('preview'), fn: () => window.openProjectFile?.(entry.path) },
      { label: msg('attach'), fn: () => insertPathToChat(entry.path) },
      { label: msg('openWin'), fn: () => window.openFileInOs?.(entry.path, false) },
      { label: msg('reveal'), fn: () => window.openFileInOs?.(entry.path, true) },
      { label: msg('copyPath'), fn: () => window.copyText?.(entry.path) },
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

  /** Αντικαθιστά emoji με SVG όταν υπάρχει το sprite. */
  function paintGlyph(node, name, size) {
    const glyph = window.Icons ? window.Icons.use(name, size) : null;
    if (!glyph) return;
    node.textContent = '';
    node.appendChild(glyph);
  }

  function makeRowActions(entry) {
    const box = el('span', { className: 'pro-tree-actions' });
    if (entry.type === 'dir') {
      const openProj = el('button', { type: 'button', className: 'pro-tree-act', tabindex: '-1', title: msg('openActive') }, '↗');
      paintGlyph(openProj, 'external', 12);
      openProj.onclick = (e) => {
        e?.stopPropagation?.();
        window.switchProjectTo?.(joinProjectPath(activeProjectPath, entry.path));
      };
      box.appendChild(openProj);
    } else {
      const att = el('button', { type: 'button', className: 'pro-tree-act', tabindex: '-1', title: msg('attach') }, '@');
      paintGlyph(att, 'attach', 12);
      att.onclick = (e) => { e?.stopPropagation?.(); insertPathToChat(entry.path); };
      box.appendChild(att);
      if (/\.html?$/i.test(entry.name || '')) {
        const run = el('button', { type: 'button', className: 'pro-tree-act', tabindex: '-1', title: 'Άνοιγμα σελίδας' }, '🌐');
        paintGlyph(run, 'globe', 12);
        run.onclick = (e) => { e?.stopPropagation?.(); window.PageDock?.open?.(entry.path) || window.IconBar?.open?.(entry.path); };
        box.appendChild(run);
      }
    }
    const rev = el('button', { type: 'button', className: 'pro-tree-act', tabindex: '-1', title: msg('reveal') }, '📂');
    paintGlyph(rev, 'reveal', 12);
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

  function collectVisibleItems(root) {
    const out = [];
    const walk = (node) => {
      if (!node || !node.children) return;
      for (const ch of node.children) {
        if (ch.getAttribute?.('role') === 'treeitem') out.push(ch);
        else walk(ch);
      }
    };
    walk(root);
    return out;
  }

  function focusTreeItem(node) {
    if (!node) return;
    const p = node.getAttribute?.('data-path') || '';
    focusedRelPath = p;
    const tree = document.getElementById('pro-file-tree');
    if (tree) {
      for (const item of collectVisibleItems(tree)) {
        item.setAttribute('tabindex', item === node ? '0' : '-1');
      }
    }
    if (typeof node.focus === 'function') node.focus();
  }

  function parentDirOf(relPath) {
    const norm = String(relPath || '').replace(/\\/g, '/');
    const idx = norm.lastIndexOf('/');
    return idx > 0 ? norm.slice(0, idx) : '';
  }

  function handleArrowLeft(entry, items) {
    if (entry.type === 'dir' && openDirs.has(entry.path)) {
      openDirs.delete(entry.path);
      renderTree(true);
      return;
    }
    const parentPath = parentDirOf(entry.path);
    const parentNode = items.find((n) => n.getAttribute?.('data-path') === parentPath);
    if (parentNode) focusTreeItem(parentNode);
  }

  function handleArrowRight(entry, items, idx) {
    if (entry.type !== 'dir') return;
    if (!openDirs.has(entry.path)) onRowClick(entry, true);
    else if (idx >= 0 && idx + 1 < items.length) focusTreeItem(items[idx + 1]);
  }

  function onTreeKeyDown(e, entry, rowEl) {
    const key = e && e.key;
    const tree = document.getElementById('pro-file-tree');
    if (!tree || !key) return;
    const items = collectVisibleItems(tree);
    const idx = items.indexOf(rowEl);
    const actions = {
      ArrowDown: () => { if (idx >= 0 && idx + 1 < items.length) focusTreeItem(items[idx + 1]); },
      ArrowUp: () => { if (idx > 0) focusTreeItem(items[idx - 1]); },
      Home: () => { if (items.length) focusTreeItem(items[0]); },
      End: () => { if (items.length) focusTreeItem(items[items.length - 1]); },
      ArrowRight: () => handleArrowRight(entry, items, idx),
      ArrowLeft: () => handleArrowLeft(entry, items),
      Enter: () => onRowClick(entry, true),
      ' ': () => onRowClick(entry, true),
    };
    const fn = actions[key];
    if (!fn) return;
    e.preventDefault?.();
    fn();
  }

  function renderDirError(container, relPath, depth) {
    const errText = dirErrors.get(relPath);
    if (!errText) return;
    const row = el('div', {
      className: 'pro-tree-error',
      style: 'padding-left:' + (10 + depth * 13) + 'px;display:flex;align-items:center;gap:6px;color:var(--red,#e5534b);font-size:11.5px',
    });
    row.appendChild(el('span', {}, '⚠️ ' + errText));
    const retryBtn = el('button', { type: 'button', className: 'pro-icon-btn', title: msg('retry') }, msg('retry'));
    retryBtn.onclick = () => loadDir(relPath, { offset: 0 });
    row.appendChild(retryBtn);
    container.appendChild(row);
  }

  function renderDirFooter(container, relPath, page, depth) {
    if (!page) return;
    if (page.partial) {
      container.appendChild(el('div', {
        className: 'pro-tree-empty',
        style: 'padding-left:' + (14 + depth * 13) + 'px;font-size:11px',
      }, '⚠️ ' + msg('partialNote')));
    }
    if (page.next != null) {
      const moreBtn = el('button', {
        type: 'button',
        className: 'btn pro-tree-more',
        style: 'margin:4px 0 4px ' + (14 + depth * 13) + 'px;padding:3px 8px;font-size:11px;width:auto',
      }, msg('loadMore'));
      moreBtn.onclick = () => loadDir(relPath, { offset: page.next, version: page.version || '', append: true });
      container.appendChild(moreBtn);
    }
  }

  /** Εικονίδιο + όνομα γραμμής· SVG όταν υπάρχει το sprite, αλλιώς emoji. */
  function rowLabelParts(entry, isDir, isOpen) {
    const iconHolder = el('span', { className: 'pro-tree-ico' });
    const glyph = window.Icons ? window.Icons.use(isDir ? 'folder' : 'file', 15) : null;
    if (glyph) iconHolder.appendChild(glyph);
    else iconHolder.textContent = fileIcon(entry.name, isDir, isOpen);
    return [
      el('span', { className: 'pro-tree-chev' }, isDir ? (isOpen ? '▾' : '▸') : ''),
      iconHolder,
      el('span', { className: 'pro-tree-name' }, entry.name),
    ];
  }

  /** Σημάδι αλλαγής (U/M) όταν το αρχείο άλλαξε σε αυτή τη δουλειά. */
  function appendChangeBadge(row, kind) {
    if (!kind) return;
    row.appendChild(el('span', { className: 'pro-tree-badge' }, kind === 'added' ? 'U' : 'M'));
  }

  function renderTreeNode(container, entry, depth, focusTracker) {
    const isDir = entry.type === 'dir';
    const isOpen = isDir && openDirs.has(entry.path);
    const kind = isDir ? '' : changeKindFor(entry.path);
    const cls = ['pro-tree-row', selectedRelPath === entry.path ? 'selected' : '', kind].filter(Boolean).join(' ');
    const isFocused = focusedRelPath ? (focusedRelPath === entry.path) : !focusTracker.assigned;
    if (isFocused) focusTracker.assigned = true;

    const attrs = {
      className: cls,
      role: 'treeitem',
      'aria-level': depth + 1,
      'data-path': entry.path,
      tabindex: isFocused ? '0' : '-1',
      style: 'padding-left:' + (6 + depth * 13) + 'px',
      title: entry.path,
    };
    if (isDir) attrs['aria-expanded'] = isOpen ? 'true' : 'false';

    const row = el('div', attrs);
    row.append(...rowLabelParts(entry, isDir, isOpen));
    appendChangeBadge(row, kind);
    row.appendChild(makeRowActions(entry));
    row.onclick = () => onRowClick(entry, false);
    row.onkeydown = (e) => onTreeKeyDown(e, entry, row);
    row.oncontextmenu = (e) => openCtxMenu(e, entry);
    container.appendChild(row);
    if (isFocused) focusTracker.node = row;

    if (isDir && isOpen) {
      const group = el('div', { role: 'group' });
      renderDirError(group, entry.path, depth + 1);
      const page = childrenCache.get(entry.path);
      if (page === undefined) {
        if (!dirErrors.has(entry.path)) {
          group.appendChild(el('div', { className: 'pro-tree-empty', style: 'padding-left:' + (22 + depth * 13) + 'px' }, msg('loading')));
        }
      } else if (!page.entries.length) {
        group.appendChild(el('div', { className: 'pro-tree-empty', style: 'padding-left:' + (22 + depth * 13) + 'px' }, msg('emptySub')));
      } else {
        for (const child of page.entries) renderTreeNode(group, child, depth + 1, focusTracker);
        renderDirFooter(group, entry.path, page, depth + 1);
      }
      container.appendChild(group);
    }
  }

  function renderTree(restoreFocus) {
    const tree = document.getElementById('pro-file-tree');
    const title = document.getElementById('pro-explorer-title');
    if (title) {
      const label = activeProjectPath ? folderBasename(activeProjectPath) : msg('project');
      title.textContent = label;
      title.setAttribute('title', activeProjectPath + (hubRootPath ? ' · Home: ' + hubRootPath : ''));
    }
    if (!tree) return;
    tree.replaceChildren();
    renderDirError(tree, '.', 0);
    const rootPage = childrenCache.get('.');
    if (rootPage === undefined) {
      if (!dirErrors.has('.')) tree.appendChild(el('div', { className: 'pro-tree-empty' }, msg('loadingTree')));
      return;
    }
    if (!rootPage.entries.length) {
      tree.appendChild(el('div', { className: 'pro-tree-empty' }, msg('emptyRoot')));
      return;
    }
    const tracker = { assigned: false, node: null };
    for (const entry of rootPage.entries) renderTreeNode(tree, entry, 0, tracker);
    renderDirFooter(tree, '.', rootPage, 0);
    if (restoreFocus && tracker.node && typeof tracker.node.focus === 'function') {
      tracker.node.focus();
    }
  }

  function buildTreePayload(key, offset, version, expectedProj) {
    const payload = { path: key, offset, limit: 200 };
    if (version) payload.version = version;
    if (expectedProj) payload.project = expectedProj;
    if (activeSessionId) payload.session_id = activeSessionId;
    return payload;
  }

  async function applyDirResponse(key, r, expectedProj, append) {
    if (!r || r.error) {
      const errText = (r && r.error) || 'Folder unavailable';
      dirErrors.set(key, errText);
      window.showNotice?.('err', errText);
      renderTree(false);
      return;
    }
    dirErrors.delete(key);
    if (!expectedProj && r.project) activeProjectPath = r.project;
    const prev = childrenCache.get(key);
    const incoming = Array.isArray(r.entries) ? r.entries : [];
    const nextVersion = String(r.version || '');
    if (append && prev && prev.version && nextVersion && prev.version !== nextVersion) {
      await loadDir(key, { offset: 0 });
      return;
    }
    const merged = (append && prev) ? prev.entries.concat(incoming) : incoming;
    childrenCache.set(key, {
      entries: merged,
      next: r.next != null ? r.next : null,
      version: nextVersion,
      partial: Boolean(r.partial),
      total: r.total != null ? r.total : merged.length,
    });
    renderTree(false);
  }

  async function loadDir(relPath, opts) {
    if (typeof window.api !== 'function') return;
    const key = relPath || '.';
    const o = opts || {};
    const offset = Number(o.offset || 0);
    const append = Boolean(o.append && offset > 0);
    const gen = contextGen;
    const expectedProj = activeProjectPath;
    const reqId = (dirReqSeq.get(key) || 0) + 1;
    dirReqSeq.set(key, reqId);
    const payload = buildTreePayload(key, offset, String(o.version || ''), expectedProj);

    let r;
    try {
      r = await window.api('/api/files/tree', payload);
    } catch (err) {
      r = { error: String(err && err.message ? err.message : err) };
    }
    if (gen !== contextGen || dirReqSeq.get(key) !== reqId) return;
    if (expectedProj && r && r.project && r.project !== expectedProj) return;
    await applyDirResponse(key, r, expectedProj, append);
  }

  async function onRowClick(entry, keepFocus) {
    selectedRelPath = entry.path;
    focusedRelPath = entry.path;
    if (entry.type === 'dir') {
      if (openDirs.has(entry.path)) {
        openDirs.delete(entry.path);
        renderTree(keepFocus);
      } else {
        openDirs.add(entry.path);
        renderTree(keepFocus);
        if (!childrenCache.has(entry.path)) await loadDir(entry.path);
      }
      return;
    }
    renderTree(keepFocus);
    if (typeof window.openProjectFile === 'function') await window.openProjectFile(entry.path);
  }

  async function refreshTree() {
    contextGen += 1;
    childrenCache.clear();
    dirErrors.clear();
    await loadDir('.');
    for (const dir of Array.from(openDirs)) {
      await loadDir(dir);
    }
  }

  function collapseAllDirs() {
    openDirs.clear();
    renderTree(false);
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
    if (!name) { window.showNotice?.('err', msg('needName')); return; }
    const r = await window.api('/api/projects/create', { name });
    if (r.error) { window.showNotice?.('err', r.error); return; }
    if (inp) inp.value = '';
    toggleNewProjectForm(false);
    window.showNotice?.('ok', msg('created') + name);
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
    window.showNotice?.('ok', msg('homeSet') + hubRootPath);
    renderTree(false);
  }

  async function openActiveInExplorer() {
    const target = activeProjectPath || hubRootPath;
    if (!target) return;
    const r = await window.api('/api/projects/open-folder', { project: target });
    if (r && r.error) window.showNotice?.('err', r.error);
  }

  function refreshLabels() {
    const tips = {
      'btn-sidebar-new-proj': 'newProjTip',
      'btn-tree-refresh': 'refreshTip',
      'btn-tree-collapse': 'collapseTip',
      'btn-tree-explorer': 'explorerTip',
      'btn-projects-root': 'homeTip',
    };
    for (const [id, key] of Object.entries(tips)) {
      const node = document.getElementById(id);
      if (node) node.setAttribute('title', msg(key));
    }
    const inp = document.getElementById('new-project-name');
    if (inp) inp.setAttribute('placeholder', msg('newProjPh'));
    const createBtn = document.getElementById('btn-create-project');
    if (createBtn) createBtn.textContent = msg('createOpen');
    const sum = document.getElementById('pro-more-summary');
    if (sum) sum.textContent = msg('moreTools');
    renderTree(false);
  }

  function buildExplorerPanel() {
    const wrap = el('section', { id: 'pro-explorer', className: 'pro-explorer', 'aria-label': 'Project Explorer' });
    const bar = el('div', { className: 'pro-explorer-bar' });
    bar.appendChild(el('span', { id: 'pro-explorer-title', className: 'pro-explorer-title' }, msg('project')));
    const btns = el('div', { className: 'pro-explorer-btns' });
    const mkBtn = (id, ico, key, fn, iconName) => {
      const b = el('button', { id, type: 'button', className: 'pro-icon-btn', title: msg(key) }, ico);
      if (iconName) paintGlyph(b, iconName, 14);
      b.onclick = fn;
      return b;
    };
    btns.append(
      mkBtn('btn-sidebar-new-proj', '＋', 'newProjTip', () => toggleNewProjectForm(), 'folder'),
      mkBtn('btn-tree-refresh', '↻', 'refreshTip', () => refreshTree(), 'refresh'),
      mkBtn('btn-tree-collapse', '⊟', 'collapseTip', collapseAllDirs),
      mkBtn('btn-tree-explorer', '📂', 'explorerTip', openActiveInExplorer, 'external'),
      mkBtn('btn-projects-root', '⚙️', 'homeTip', changeProjectsRoot, 'gear'),
    );
    bar.appendChild(btns);

    const form = el('div', {
      id: 'new-project-box',
      style: 'display:none;flex-direction:column;gap:5px;padding:7px;border:1px solid var(--accent);border-radius:7px;background:var(--bg);min-width:0',
    });
    const inp = el('input', {
      id: 'new-project-name',
      placeholder: msg('newProjPh'),
      style: 'width:100%;box-sizing:border-box;background:var(--panel2);border:1px solid var(--border);border-radius:6px;color:var(--text);padding:5px 7px;font-size:12px',
    });
    inp.onkeydown = (e) => { if (e && e.key === 'Enter') submitNewProject(); };
    const createBtn = el('button', { id: 'btn-create-project', className: 'btn primary', style: 'padding:5px;font-size:11.5px' }, msg('createOpen'));
    createBtn.onclick = submitNewProject;
    form.append(inp, createBtn);

    const tree = el('div', { id: 'pro-file-tree', className: 'pro-tree', role: 'tree' });
    wrap.append(bar, form, tree);
    return wrap;
  }

  function compactLegacyControls(filesPanel) {
    if (document.getElementById('pro-more-tools')) return;
    const more = el('details', { id: 'pro-more-tools', className: 'pro-more-tools' });
    more.appendChild(el('summary', { id: 'pro-more-summary' }, msg('moreTools')));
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

  function syncChangedFiles(files) {
    changedMap.clear();
    for (const row of Array.isArray(files) ? files : []) {
      if (row && row.path) changedMap.set(String(row.path).replace(/\\/g, '/'), row.action || '');
    }
  }

  function hookUpdates() {
    const origUpdate = window.updateBadges;
    if (typeof origUpdate === 'function' && !origUpdate._projHubWrapped) {
      const wrapped = function (s) {
        origUpdate(s);
        if (!s) return;
        syncChangedFiles(s.files);
        const proj = s.project || '';
        const sess = s.session_id || '';
        const justFinished = wasBusy && !s.busy;
        wasBusy = !!s.busy;
        if ((proj && proj !== activeProjectPath) || (sess && sess !== activeSessionId)) {
          activeProjectPath = proj || activeProjectPath;
          activeSessionId = sess || activeSessionId;
          openDirs.clear();
          refreshTree();
        } else if (justFinished) {
          refreshTree();
        }
      };
      wrapped._projHubWrapped = true;
      window.updateBadges = wrapped;
    }
    const origApplyI18n = window.applyI18n;
    if (typeof origApplyI18n === 'function' && !origApplyI18n._projHubWrapped) {
      const wi = function () {
        const res = origApplyI18n.apply(this, arguments);
        refreshLabels();
        return res;
      };
      wi._projHubWrapped = true;
      window.applyI18n = wi;
    }
    const langSel = document.getElementById('ui-lang');
    if (langSel && typeof langSel.addEventListener === 'function') {
      langSel.addEventListener('change', refreshLabels);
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
    refreshLabels,
    collapseAllDirs,
    loadDir,
    boot,
  };

  // Δημόσια πρόσβαση για τη μπάρα εικονιδίων και για ανανέωση όταν ξαναπαίρνει focus το παράθυρο.
  window.ProjectTree = { refresh: refreshTree };
  if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
    let lastFocusAt = 0;
    window.addEventListener('focus', () => {
      const now = Date.now();
      if (now - lastFocusAt < 800) return;
      lastFocusAt = now;
      refreshTree();
    });
  }

  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
    else boot();
  }
})();
