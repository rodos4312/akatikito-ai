/**
 * Μπάρα εικονιδίων πάνω δεξιά: 📁 Αρχεία · 🌐 Άνοιγμα σελίδας · ± Αλλαγές · ⋯ Περισσότερα.
 *
 * Κάθε εικονίδιο ανοίγει/κλείνει κάτι που υπάρχει ήδη· η μπάρα δεν εξαφανίζεται ποτέ.
 * Χτίζει κόμβους με createElement, χωρίς έγχυση HTML και χωρίς polling.
 */
(function (root) {
  'use strict';

  var lastEntry = null;
  var lastCheckpoint = null;
  var menuOpen = false;

  function t(key, fallback) {
    return typeof root.i18nText === 'function' ? root.i18nText(key, fallback) : fallback;
  }

  function el(tag) {
    return document.createElement(tag);
  }

  function button(iconName, emoji, key, title) {
    var b = el('button');
    b.type = 'button';
    b.className = 'icon-bar-btn';
    b.setAttribute('data-icon', key);
    b.setAttribute('aria-label', title);
    b.setAttribute('title', title);
    var glyph = root.Icons ? root.Icons.use(iconName, 17) : null;
    if (glyph) b.appendChild(glyph);
    else b.textContent = emoji;
    return b;
  }

  function filesPanel() {
    return document.getElementById('files-panel');
  }

  function filesPanelOpen() {
    var panel = filesPanel();
    if (!panel) return false;
    if (panel.hidden || panel.style.display === 'none') return false;
    return !panel.classList.contains('collapsed');
  }

  function markActive(b, on) {
    if (!b) return;
    b.classList.toggle('active', Boolean(on));
    b.setAttribute('aria-pressed', on ? 'true' : 'false');
  }

  // Το πιο πρόσφατο .html της συνομιλίας, από το pill «▶ Preview · …» όταν δεν υπάρχει κάρτα.
  function entryFromPill() {
    if (root.LivePreviewUI && typeof root.LivePreviewUI.current === 'function') {
      var known = root.LivePreviewUI.current();
      if (isPage(known)) return known;
    }
    var pill = document.getElementById('live-preview-open-btn');
    if (!pill) return null;
    var match = /(\S+\.html?)\s*$/i.exec(String(pill.textContent || ''));
    return match ? match[1] : null;
  }

  function pageEntry() {
    return isPage(lastEntry) ? lastEntry : entryFromPill();
  }

  function sync() {
    var box = document.getElementById('icon-bar');
    if (!box) return;
    markActive(box.querySelector('[data-icon="files"]'), filesPanelOpen());
    var page = box.querySelector('[data-icon="page"]');
    var diff = box.querySelector('[data-icon="diff"]');
    if (page) page.disabled = false;
    if (diff) diff.disabled = !lastCheckpoint;
  }

  function isPage(path) {
    return /\.html?$/i.test(String(path || ''));
  }

  function toggleMenu(box, force) {
    var menu = document.getElementById('icon-bar-menu');
    if (!menu) return;
    menuOpen = typeof force === 'boolean' ? force : !menuOpen;
    menu.hidden = !menuOpen;
    var more = box.querySelector('[data-icon="more"]');
    if (more) more.setAttribute('aria-expanded', String(menuOpen));
  }

  function onFiles(box) {
    if (typeof root.toggleFiles === 'function') root.toggleFiles();
    root.ProjectTree && typeof root.ProjectTree.refresh === 'function' && root.ProjectTree.refresh();
    sync();
  }

  function embeddedPreview(path) {
    if (root.LivePreviewUI && typeof root.LivePreviewUI.openLivePreview === 'function') {
      root.LivePreviewUI.openLivePreview(path);
    }
  }

  // Η σελίδα ανοίγει στον πραγματικό browser (Chrome/Edge), όχι στο ενσωματωμένο preview.
  function openPage(path) {
    if (root.PageDock && typeof root.PageDock.open === 'function') {
      root.PageDock.open(path);
      return;
    }
    if (typeof root.api !== 'function') {
      embeddedPreview(path);
      return;
    }
    root.api('/api/open-external', { path: path }).then(function (result) {
      if (result && !result.error) return;
      embeddedPreview(path);
      if (!result || result.error) root.showNotice?.('err', (result && result.error) || t('no_browser', 'Δεν άνοιξε ο browser.'));
    });
  }

  function htmlEntries(listing) {
    var entries = (listing && Array.isArray(listing.entries)) ? listing.entries : [];
    return entries.filter(function (item) {
      return /\.html?$/i.test(String(item && (item.path || item.name) || ''));
    });
  }

  function firstPage(listing) {
    var pages = htmlEntries(listing);
    var index = pages.filter(function (item) {
      return /(^|\/)index\.html?$/i.test(String(item.path || item.name || ''));
    })[0];
    var chosen = index || pages[0];
    return chosen ? String(chosen.path || chosen.name) : null;
  }

  function subfolders(listing) {
    var entries = (listing && Array.isArray(listing.entries)) ? listing.entries : [];
    return entries.filter(function (item) {
      return item && item.type === 'dir' && item.path && item.path.indexOf('/') === -1;
    }).map(function (item) { return String(item.path); }).slice(0, 12);
  }

  // Σε ρίζα έργων δεν υπάρχει .html στο επίπεδο 0 — ψάχνουμε και έναν φάκελο βαθύτερα.
  async function findPages() {
    if (typeof root.api !== 'function') return [];
    var top = await root.api('/api/files/tree', { path: '.', offset: 0, limit: 200 });
    var direct = htmlEntries(top).map(function (i) { return String(i.path || i.name); });
    if (direct.length) return direct;
    var found = [];
    var folders = subfolders(top);
    for (var i = 0; i < folders.length && found.length < 8; i += 1) {
      var sub = await root.api('/api/files/tree', { path: folders[i], offset: 0, limit: 200 });
      htmlEntries(sub).forEach(function (item) {
        var rel = String(item.path || ((folders[i] || '') + '/' + (item.name || '')));
        if (found.indexOf(rel) === -1) found.push(rel);
      });
    }
    return found;
  }

  function pickerMenu(pages) {
    var old = document.getElementById('icon-bar-page-menu');
    if (old) old.remove();
    var menu = el('div');
    menu.id = 'icon-bar-page-menu';
    menu.className = 'icon-bar-menu';
    pages.slice(0, 8).forEach(function (page) {
      var item = el('button');
      item.type = 'button';
      item.className = 'icon-bar-menu-item';
      item.textContent = '🌐 ' + page;
      item.onclick = function () {
        menu.remove();
        openPage(page);
      };
      menu.appendChild(item);
    });
    var bar = document.getElementById('icon-bar');
    if (bar) bar.appendChild(menu);
  }

  function onPage() {
    var known = pageEntry();
    if (known) {
      openPage(known);
      return;
    }
    findPages().then(function (pages) {
      // Από τη μπάρα ανοίγει άδειο, με τη λίστα — ο χρήστης διαλέγει. Από το δέντρο ανοίγει αμέσως.
      if (pages.length && root.PageDock && typeof root.PageDock.open === 'function') {
        root.PageDock.open('', pages);
        return;
      }
      if (pages.length > 1) {
        pickerMenu(pages);
        return;
      }
      root.showNotice && root.showNotice('err', t('no_page', 'Δεν υπάρχει σελίδα .html σε αυτόν τον χώρο. Άνοιξε πρώτα ένα έργο.'));
    });
  }

  function onDiff() {
    if (lastCheckpoint && typeof root.viewCheckpoint === 'function') root.viewCheckpoint(lastCheckpoint);
  }

  function buildMenu() {
    var menu = el('div');
    menu.id = 'icon-bar-menu';
    menu.className = 'icon-bar-menu';
    menu.hidden = true;
    var exportBtn = el('button');
    exportBtn.type = 'button';
    exportBtn.className = 'icon-bar-menu-item';
    exportBtn.textContent = '📥 ' + t('btn_export', 'Εξαγωγή');
    exportBtn.onclick = function () {
      toggleMenu(document.getElementById('icon-bar'), false);
      if (typeof root.exportChatMarkdown === 'function') root.exportChatMarkdown();
    };
    menu.appendChild(exportBtn);
    return menu;
  }

  function mount(box) {
    var files = button('folder', '📁', 'files', t('icon_files', 'Αρχεία · Ctrl+B'));
    var page = button('globe', '🌐', 'page', t('icon_page', 'Άνοιγμα σελίδας'));
    var diff = button('diff', '±', 'diff', t('icon_diff', 'Αλλαγές τελευταίας δουλειάς'));
    var more = button('dots', '⋯', 'more', t('icon_more', 'Περισσότερα'));
    more.setAttribute('aria-haspopup', 'true');
    more.setAttribute('aria-expanded', 'false');
    files.onclick = function () { onFiles(box); };
    page.onclick = onPage;
    diff.onclick = onDiff;
    more.onclick = function () { toggleMenu(box, undefined); };
    box.replaceChildren(files, page, diff, more);
    box.appendChild(buildMenu());
    return box;
  }

  function init() {
    var box = document.getElementById('icon-bar');
    if (!box || box.getAttribute('data-ready') === 'true') return;
    mount(box);
    box.setAttribute('data-ready', 'true');
    sync();
  }

  function setEntry(path) {
    lastEntry = path || null;
    sync();
  }

  function setCheckpoint(id) {
    lastCheckpoint = id || null;
    sync();
  }

  root.IconBar = { init: init, sync: sync, setEntry: setEntry, setCheckpoint: setCheckpoint, open: openPage };
  if (document.readyState !== 'loading') init();
  else document.addEventListener('DOMContentLoaded', init);
})(typeof globalThis !== 'undefined' ? globalThis : window);
