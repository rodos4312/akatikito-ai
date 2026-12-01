'use strict';
// Κάτω παράθυρο σελίδας: ανοίγει με σωστό /preview/ URL, κλείνει καθαρά, και η λαβή αλλάζει ύψος.

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const src = fs.readFileSync(path.join(__dirname, '..', 'akatikito', 'ui', 'page_dock.js'), 'utf8');
assert.strictEqual(/innerHTML/.test(src), false, 'no HTML injection');

function node(tag) {
  return {
    tagName: String(tag).toUpperCase(), children: [], parentNode: null, attrs: {}, listeners: {},
    classList: { _s: new Set(), toggle(n, on) { const v = (on === undefined) ? !this._s.has(n) : !!on; v ? this._s.add(n) : this._s.delete(n); return v; }, add(n) { this._s.add(n); }, remove(n) { this._s.delete(n); }, contains(n) { return this._s.has(n); } },
    id: '', className: '', textContent: '', hidden: false, style: {}, clientHeight: 300,
    setAttribute(k, v) { this.attrs[k] = String(v); if (k === 'id') this.id = v; },
    getAttribute(k) { if (k === 'id' && this.id) return this.id; return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; },
    addEventListener(k, fn) { this.listeners[k] = fn; },
    appendChild(c) { c.parentNode = this; this.children.push(c); return c; },
    append(...items) { items.forEach(i => this.appendChild(i)); },
    replaceChildren(...items) { this.children = []; items.forEach(i => this.appendChild(i)); },
  };
}

const panel = node('aside');
panel.setAttribute('id', 'files-panel');
panel.clientHeight = 700;
const store = {};
const doc = {
  createElement: node,
  getElementById(id) { return find(panel, id); },
  addEventListener(k, fn) { doc.listeners[k] = fn; },
  removeEventListener(k) { delete doc.listeners[k]; },
  listeners: {},
};
function find(rootNode, id) {
  if (rootNode.getAttribute && rootNode.getAttribute('id') === id) return rootNode;
  for (const child of rootNode.children || []) {
    const hit = find(child, id);
    if (hit) return hit;
  }
  return null;
}

const win = {
  document: doc,
  localStorage: { getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } },
  api: async () => ({ ok: true }),
};
win.globalThis = win;
vm.createContext(win);
vm.runInContext(src, win);

win.PageDock.open('dada/index.html');
const dock = doc.getElementById('page-dock');
const frame = doc.getElementById('page-dock-frame');
assert.ok(dock, 'dock created inside the files panel');
assert.strictEqual(dock.hidden, false, 'dock visible');
assert.strictEqual(frame.getAttribute('src'), '/preview/dada/index.html');
assert.strictEqual(doc.getElementById('page-dock-path').textContent, 'dada/index.html');
assert.ok(parseInt(dock.style.height, 10) >= 140, 'has a height to drag');

// σύρσιμο λαβής: ανεβάζει το πάνω άκρο -> μεγαλώνει
const handle = doc.getElementById('page-dock-handle');
handle.listeners.pointerdown({ clientY: 500 });
const before = parseInt(dock.style.height, 10);
doc.listeners.pointermove({ clientY: 300 });
assert.ok(parseInt(dock.style.height, 10) > before, 'dragging up grows the dock');
doc.listeners.pointerup({});
assert.ok(store['akatikito_page_dock_h'], 'height remembered');

// κενό άνοιγμα με λίστα σελίδων + πλήρης οθόνη
win.PageDock.open('', ['dada/index.html', 'courier/index.html']);
const pick = doc.getElementById('page-dock-pick');
assert.strictEqual(pick.hidden, false, 'page list visible when nothing is loaded');
assert.ok(pick.children.length >= 2, 'options rendered');
const frame2 = doc.getElementById('page-dock-frame');
frame2.setAttribute('src', '');
pick.value = 'courier/index.html';
pick.onchange();
assert.strictEqual(frame2.getAttribute('src'), '/preview/courier/index.html', 'picking a page loads it');

win.PageDock.toggleFull();
assert.ok(dock.classList.contains('full'), 'full screen on');
win.PageDock.toggleFull();
assert.ok(!dock.classList.contains('full'), 'back to normal');

// πλήρης οθόνη -> κλείσιμο -> άνοιγμα: πρέπει να ξανάρθει μικρό
win.PageDock.toggleFull();
assert.ok(dock.classList.contains('full'), 'full again');
win.PageDock.close();
win.PageDock.open('dada/index.html');
assert.ok(!dock.classList.contains('full'), 'closing leaves full mode behind');
assert.ok(parseInt(dock.style.height, 10) >= 140, 'normal height restored');

win.PageDock.close();
assert.strictEqual(dock.hidden, true, 'dock hidden after close');
assert.strictEqual(frame.getAttribute('src'), 'about:blank');

console.log('PAGE DOCK OK');
