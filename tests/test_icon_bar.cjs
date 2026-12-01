'use strict';
// Μπάρα εικονιδίων: 📁 δείχνει/κρύβει τη μπάρα Αρχείων και φωτίζεται, 🌐 τρέχει σελίδα,
// ± ανοίγει τις αλλαγές, ⋯ κρύβει την Εξαγωγή. Καμία χρήση innerHTML, κανένα polling.

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const src = fs.readFileSync(path.join(__dirname, '..', 'akatikito', 'ui', 'icon_bar.js'), 'utf8');
assert.strictEqual(/innerHTML/.test(src), false, 'icon_bar.js must not use innerHTML');
assert.strictEqual(/setInterval/.test(src), false, 'no polling in the icon bar');

function node(tag) {
  return {
    tagName: String(tag).toUpperCase(), className: '', textContent: '', type: '', disabled: false,
    attrs: {}, children: [], parentNode: null, listeners: {}, hidden: false, id: '', style: {},
    classList: {
      _set: new Set(),
      toggle(name, on) { on ? this._set.add(name) : this._set.delete(name); },
      contains(name) { return this._set.has(name); },
    },
    setAttribute(k, v) { this.attrs[k] = String(v); if (k === 'id') this.id = v; },
    getAttribute(k) { if (k === 'id' && this.id) return this.id; return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; },
    addEventListener(k, fn) { this.listeners[k] = fn; },
    appendChild(c) { if (c.parentNode) c.parentNode.children = c.parentNode.children.filter(x => x !== c); c.parentNode = this; this.children.push(c); return c; },
    append(...items) { items.forEach(i => this.appendChild(i)); },
    replaceChildren(...items) { this.children = []; items.forEach(i => this.appendChild(i)); },
    remove() { if (this.parentNode) this.parentNode.children = this.parentNode.children.filter(x => x !== this); this.parentNode = null; },
    querySelector(sel) {
      const m = /^\[data-icon="([^"]+)"\]$/.exec(sel);
      if (!m) return null;
      return this.children.find(c => c.getAttribute('data-icon') === m[1]) || null;
    },
  };
}

function findById(root, id) {
  if (!root) return null;
  if (root.getAttribute && root.getAttribute('id') === id) return root;
  for (const child of root.children || []) {
    const hit = findById(child, id);
    if (hit) return hit;
  }
  return null;
}

const box = node('div');
const panel = node('div');
panel.hidden = true;  // ξεκινά κλειστή, όπως μετά το ✕
const byId = { 'icon-bar': box, 'files-panel': panel };
let filesToggled = 0;
let previewed = null;
let viewed = null;
let exported = 0;

const win = {
  document: {
    readyState: 'complete',
    createElement: node,
    getElementById: id => byId[id] || findById(box, id),
    addEventListener() {},
  },
  toggleFiles() {
    filesToggled += 1;
    panel.hidden = !panel.hidden;
    win.IconBar.sync();
  },
  LivePreviewUI: { openLivePreview(p) { previewed = p; } },
  viewCheckpoint(id) { viewed = id; },
  exportChatMarkdown() { exported += 1; },
  ProjectTree: { refresh() {} },
};
win.globalThis = win;
vm.createContext(win);
vm.runInContext(src, win);

const IconBar = win.IconBar;
IconBar.init();

const filesBtn = box.querySelector('[data-icon="files"]');
const pageBtn = box.querySelector('[data-icon="page"]');
const diffBtn = box.querySelector('[data-icon="diff"]');
const moreBtn = box.querySelector('[data-icon="more"]');
assert.ok(filesBtn && pageBtn && diffBtn && moreBtn, 'four icons mounted');
assert.strictEqual(box.children.length, 5, 'four buttons + menu container');

// 📁 ανοίγει/κλείνει και φωτίζεται ανάλογα
assert.ok(!filesBtn.classList.contains('active'), 'inactive while closed');
filesBtn.onclick();
assert.strictEqual(filesToggled, 1, 'files toggle called');
assert.strictEqual(panel.hidden, false, 'panel reappears after the ✕');
assert.ok(filesBtn.classList.contains('active'), 'active while panel is open');
assert.strictEqual(filesBtn.getAttribute('aria-pressed'), 'true');
filesBtn.onclick();
assert.strictEqual(panel.hidden, true, 'closed again');
assert.ok(!filesBtn.classList.contains('active'), 'inactive when closed');

// 🌐 πάντα ενεργό: ανοίγει τη σελίδα (κάτω παράθυρο ή εξωτερικός browser)
const apiCalls = [];
win.api = async (url, payload) => {
  apiCalls.push([url, payload && payload.path]);
  if (url === '/api/files/tree') return { entries: [{ path: 'proj/style.css' }, { path: 'proj/index.html' }] };
  return { ok: true };
};
assert.strictEqual(pageBtn.disabled, false, 'globe is always usable');
IconBar.setEntry('game/index.html');
pageBtn.onclick();
assert.deepStrictEqual(apiCalls.pop(), ['/api/open-external', 'game/index.html'], 'opens the known page');

// χωρίς γνωστή σελίδα: ρωτά το έργο· ανοίγει άδειο παράθυρο με λίστα για να διαλέξει ο χρήστης
IconBar.setEntry('');
pageBtn.onclick();

setTimeout(() => {
  assert.ok(apiCalls.some(c => c[0] === '/api/files/tree'), 'asks the project for pages');

// ± ενεργό μόνο με checkpoint
assert.strictEqual(diffBtn.disabled, true);
IconBar.setCheckpoint('cp-1');
diffBtn.onclick();
assert.strictEqual(viewed, 'cp-1');

// ⋯ μενού με Εξαγωγή
const menu = byId['icon-bar-menu'] || box.children.find(c => c.className === 'icon-bar-menu');
assert.ok(menu, 'menu exists');
moreBtn.onclick();
assert.strictEqual(menu.hidden, false, 'menu opens');
const item = menu.children[0];
item.onclick();
assert.strictEqual(exported, 1, 'export called');
assert.strictEqual(menu.hidden, true, 'menu closes after action');

  console.log('ICON BAR OK');
}, 10);
