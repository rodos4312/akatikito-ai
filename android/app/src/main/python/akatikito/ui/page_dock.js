/**
 * Μικρό παράθυρο σελίδας κάτω από τους φακέλους, με λαβή που το μεγαλώνει.
 *
 * Δεν ανοίγει νέο browser: φορτώνει τη σελίδα του έργου στο /preview/ μέσα σε iframe.
 * Το ύψος θυμάται (localStorage) και σύρεται από την πάνω άκρη.
 */
(function (root) {
  'use strict';

  var STORAGE_KEY = 'akatikito_page_dock_h';
  var MIN_H = 140;

  function el(tag, attrs, text) {
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) { node.setAttribute(k, attrs[k]); });
    if (text != null) node.textContent = text;
    return node;
  }

  function panel() {
    return document.getElementById('files-panel');
  }

  /** Αντικαθιστά το emoji με SVG, όταν υπάρχει το sprite. */
  function paintIcon(node, name) {
    var glyph = root.Icons ? root.Icons.use(name, 15) : null;
    if (!glyph) return;
    node.textContent = '';
    node.appendChild(glyph);
  }

  function dockHeight(limit) {
    var saved = 0;
    try { saved = parseInt(root.localStorage?.getItem(STORAGE_KEY) || '0', 10) || 0; } catch (e) { saved = 0; }
    var fallback = Math.round(limit * 0.38);
    return Math.max(MIN_H, Math.min(saved || fallback, limit - 120));
  }

  function build() {
    var host = panel();
    if (!host) return null;
    var dock = el('section', { id: 'page-dock', 'aria-label': 'Προβολή σελίδας' });
    var handle = el('div', { id: 'page-dock-handle', role: 'separator', 'aria-orientation': 'horizontal', tabindex: '0', title: 'Σύρε για μεγέθυνση' });
    var head = el('div', { id: 'page-dock-head' });
    var label = el('span', { id: 'page-dock-path' }, '');
    var pick = el('select', { id: 'page-dock-pick', title: 'Διάλεξε σελίδα έργου' });
    pick.hidden = true;
    var max = el('button', { type: 'button', class: 'btn', id: 'page-dock-max', title: 'Πλήρης οθόνη' }, '⛶');
    paintIcon(max, 'maximize');
    var chrome = el('button', { type: 'button', class: 'btn', id: 'page-dock-chrome', title: 'Άνοιγμα στον Chrome', disabled: '' }, '↗');
    paintIcon(chrome, 'external');
    var close = el('button', { type: 'button', class: 'btn', id: 'page-dock-close', title: 'Κλείσιμο' }, '✕');
    paintIcon(close, 'close');
    head.append(label, pick, max, chrome, close);
    var frame = el('iframe', { id: 'page-dock-frame', title: 'Σελίδα έργου', sandbox: 'allow-scripts allow-same-origin allow-forms allow-modals allow-popups' });
    dock.append(handle, head, frame);
    // Αμέσως μετά το δέντρο: πριν από τις πτυσσόμενες ενότητες, αλλιώς πέφτει κάτω από την ορατή περιοχή.
    var anchor = document.getElementById('organization-panel');
    if (anchor && anchor.parentNode === host) host.insertBefore(dock, anchor);
    else host.appendChild(dock);
    bindDrag(handle, dock);
    close.onclick = function () { closeDock(); };
    max.onclick = function () { toggleFull(); };
    pick.onchange = function () { if (pick.value) load(pick.value); };
    chrome.onclick = function () {
      var path = frame.getAttribute('data-path') || '';
      if (!path) {
        root.showNotice?.('err', 'Διάλεξε πρώτα σελίδα από τη λίστα.');
        return;
      }
      Promise.resolve(root.api?.('/api/open-external', { path: path })).then(function (result) {
        if (result && result.error) root.showNotice?.('err', result.error);
        else root.showNotice?.('ok', 'Άνοιξε στον browser: ' + path);
      });
    };
    dock.hidden = true;
    return dock;
  }

  function bindDrag(handle, dock) {
    var startY = 0;
    var startH = 0;
    function onMove(event) {
      var limit = (panel()?.clientHeight || 600) - 120;
      var next = startH + (startY - (event.clientY || 0));
      dock.style.height = Math.max(MIN_H, Math.min(next, limit)) + 'px';
    }
    function onUp() {
      document.removeEventListener('pointermove', onMove);
      document.removeEventListener('pointerup', onUp);
      try { root.localStorage?.setItem(STORAGE_KEY, String(parseInt(dock.style.height, 10) || 0)); } catch (e) { /* το ύψος μένει προεπιλογή */ }
    }
    handle.addEventListener('pointerdown', function (event) {
      startY = event.clientY || 0;
      startH = parseInt(dock.style.height, 10) || dock.clientHeight || MIN_H;
      document.addEventListener('pointermove', onMove);
      document.addEventListener('pointerup', onUp);
    });
  }

  function load(path) {
    var frame = document.getElementById('page-dock-frame');
    var label = document.getElementById('page-dock-path');
    if (!frame) return;
    frame.setAttribute('data-path', path);
    var chromeBtn = document.getElementById('page-dock-chrome');
    if (chromeBtn) chromeBtn.disabled = false;
    frame.setAttribute('src', '/preview/' + String(path).split('/').map(encodeURIComponent).join('/'));
    if (label) label.textContent = path;
    var pick = document.getElementById('page-dock-pick');
    if (pick) pick.value = path;
  }

  function fillPicker(pages) {
    var pick = document.getElementById('page-dock-pick');
    if (!pick) return;
    pick.replaceChildren();
    var first = el('option', { value: '' }, '— διάλεξε σελίδα —');
    pick.appendChild(first);
    (pages || []).forEach(function (page) {
      pick.appendChild(el('option', { value: page }, page));
    });
    pick.hidden = !(pages && pages.length);
  }

  function open(path, pages) {
    var host = panel();
    if (host && host.classList && host.classList.contains('collapsed') && typeof root.toggleFiles === 'function') {
      root.toggleFiles(true);
    }
    var dock = document.getElementById('page-dock') || build();
    if (!dock) return;
    dock.hidden = false;
    dock.style.display = '';
    if (dock.classList.contains('full')) dock.classList.remove('full');
    var limit = (panel()?.clientHeight || 600) - 120;
    dock.style.height = dockHeight(limit) + 'px';
    fillPicker(pages);
    if (path) load(path);
  }

  // Πλήρης οθόνη: το παράθυρο καλύπτει όλη την εφαρμογή· ξανά κλικ το επαναφέρει.
  function toggleFull() {
    var dock = document.getElementById('page-dock');
    if (!dock) return;
    var max = document.getElementById('page-dock-max');
    var full = dock.classList.toggle('full');
    if (max) max.title = full ? 'Επαναφορά' : 'Πλήρης οθόνη';
    if (full) return;
    var limit = (panel()?.clientHeight || 600) - 120;
    dock.style.height = dockHeight(limit) + 'px';
  }

  function closeDock() {
    var dock = document.getElementById('page-dock');
    if (!dock) return;
    // Το κλείσιμο βγαίνει πάντα από την πλήρη οθόνη, αλλιώς η επόμενη φορά ανοίγει μεγάλη.
    if (dock.classList.contains('full')) {
      dock.classList.remove('full');
      var max = document.getElementById('page-dock-max');
      if (max) max.title = 'Πλήρης οθόνη';
    }
    dock.hidden = true;
    var frame = document.getElementById('page-dock-frame');
    if (frame) frame.setAttribute('src', 'about:blank');
  }

  root.PageDock = { open: open, load: load, close: closeDock, toggleFull: toggleFull };
})(typeof globalThis !== 'undefined' ? globalThis : window);
