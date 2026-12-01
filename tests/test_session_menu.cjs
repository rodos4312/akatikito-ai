'use strict';
// Μενού «⋯» συνομιλίας: ανοίγει, δείχνει τις ενέργειες, καλεί τη σωστή, κλείνει με Esc
// ή κλικ έξω. Χωρίς innerHTML, χωρίς polling.

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ui = path.join(__dirname, '..', 'akatikito', 'ui');
const menuSrc = fs.readFileSync(path.join(ui, 'menu.js'), 'utf8');
const sessSrc = fs.readFileSync(path.join(ui, 'session_menu.js'), 'utf8');
for (const [name, src] of [['menu.js', menuSrc], ['session_menu.js', sessSrc]]) {
  assert.strictEqual(/\binnerHTML\s*=/.test(src), false, `${name} must not assign innerHTML`);
  assert.strictEqual(/setInterval\(/.test(src), false, `${name} must not poll`);
}

function node(tag) {
  const el = {
    tagName: String(tag).toUpperCase(), className: '', textContent: '', type: '', disabled: false,
    attrs: {}, children: [], parentNode: null, listeners: {}, id: '', style: {}, tabIndex: 0,
    classList: {
      _set: new Set(),
      add(...n) { n.forEach(x => this._set.add(x)); },
      remove(...n) { n.forEach(x => this._set.delete(x)); },
      contains(n) { return this._set.has(n) || (this._el.className || '').split(' ').includes(n); },
      toggle(n, on) { on ? this.add(n) : this.remove(n); },
    },
    setAttribute(k, v) { this.attrs[k] = String(v); if (k === 'id') this.id = v; },
    getAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; },
    addEventListener(k, fn) { (this.listeners[k] = this.listeners[k] || []).push(fn); },
    removeEventListener(k, fn) { this.listeners[k] = (this.listeners[k] || []).filter(f => f !== fn); },
    appendChild(c) { c.parentNode = this; this.children.push(c); return c; },
    append(...items) { items.forEach(i => this.appendChild(i)); },
    removeChild(c) { this.children = this.children.filter(x => x !== c); if (c) c.parentNode = null; return c; },
    remove() { if (this.parentNode) this.parentNode.children = this.parentNode.children.filter(x => x !== this); this.parentNode = null; },
    contains(other) {
      if (other === this) return true;
      return this.children.some(c => c.contains && c.contains(other));
    },
    focus() { doc.activeElement = this; },
    getBoundingClientRect() { return { left: 300, right: 460, top: 200, bottom: 224, width: 160, height: 24 }; },
    querySelectorAll(sel) {
      const out = [];
      const want = sel.replace('.', '');
      const walk = (n) => n.children.forEach((c) => {
        if ((c.classList && c.classList.contains(want)) || (c.className || '').split(' ').includes(want)) out.push(c);
        walk(c);
      });
      walk(this);
      return out;
    },
  };
  el.classList._el = el;
  return el;
}

const body = node('div');
const doc = {
  activeElement: null,
  body,
  createElement: node,
  addEventListener(k, fn) { (this._l = this._l || {})[k] = fn; },
  removeEventListener(k) { if (this._l) delete this._l[k]; },
};
const win = {
  document: doc,
  innerWidth: 1280,
  innerHeight: 800,
  Icons: { use: () => { const s = node('svg'); s.className = 'i'; return s; } },
  i18nText: (key, fallback) => fallback,
};
win.globalThis = win;
win.window = win;
vm.createContext(win);
vm.runInContext(menuSrc, win);
vm.runInContext(sessSrc, win);

const Menu = win.Menu;
const SessionMenu = win.SessionMenu;
assert.ok(Menu && SessionMenu, 'Menu + SessionMenu εκτεθειμένα');

// --- 1. Τα στοιχεία του μενού ---------------------------------------------
let calls = [];
const ctx = {
  onOpen: () => calls.push('open'),
  onRename: () => calls.push('rename'),
  onPin: () => calls.push('pin'),
  onDelete: () => calls.push('delete'),
};
const sess = { id: 's1', title: 'kalimera', project: 'p', pinned: false, source: { platform: 'desktop' } };
const items = SessionMenu.items(sess, ctx);
const labels = Array.from(items.filter(i => !i.sep).map(i => i.label));
assert.strictEqual(JSON.stringify(labels), JSON.stringify(['Άνοιγμα', 'Μετονομασία', 'Καρφίτσωμα στην κορυφή', 'Διαγραφή']), 'τέσσερις ενέργειες');
assert.strictEqual(items.filter(i => i.sep).length, 1, 'ένα διαχωριστικό');
assert.strictEqual(items.find(i => i.id === 'delete').danger, true, 'διαγραφή με danger χρώμα');

// καρφιτσωμένη -> «Ξεκαρφίτσωμα»
const pinned = SessionMenu.items(Object.assign({}, sess, { pinned: true }), ctx);
assert.ok(pinned.some(i => i.label === 'Ξεκαρφίτσωμα'), 'αλλάζει ετικέτα όταν είναι καρφιτσωμένη');

// κανάλι (όχι desktop) -> διαγραφή ανενεργή
const telegram = SessionMenu.items(Object.assign({}, sess, { source: { platform: 'telegram' } }), ctx);
assert.strictEqual(telegram.find(i => i.id === 'delete').disabled, true, 'διαγραφή κλειστή για κανάλι');

// --- 2. Το κουμπί ανοίγει το μενού ----------------------------------------
const btn = SessionMenu.button(sess, ctx);
assert.ok(btn.classList.contains('sess-more'), 'κουμπί ⋯ με κλάση sess-more');
btn.onclick({ stopPropagation() {} });
assert.strictEqual(Menu.isOpen(), true, 'το μενού άνοιξε');
const rows = Menu._el ? [] : [];
const menuEl = body.children[body.children.length - 1];
assert.ok((menuEl.className || '').includes('menu'), 'υπάρχει κόμβος .menu στο body');
const rendered = menuEl.querySelectorAll('.menu-item');
assert.strictEqual(rendered.length, 4, 'τέσσερις γραμμές στο μενού');
assert.strictEqual(menuEl.querySelectorAll('.menu-sep').length, 1, 'ένα διαχωριστικό στη DOM');

// --- 3. Κλικ σε γραμμή: καλεί και κλείνει ---------------------------------
const renameRow = rendered[1];
renameRow.listeners.click[0]({ stopPropagation() {} });
assert.strictEqual(JSON.stringify(calls), JSON.stringify(['rename']), 'κλήθηκε η μετονομασία');
assert.strictEqual(Menu.isOpen(), false, 'το μενού έκλεισε μετά την επιλογή');

// --- 4. Esc κλείνει -------------------------------------------------------
SessionMenu.openFor(btn, sess, ctx);
assert.strictEqual(Menu.isOpen(), true, 'άνοιξε ξανά');
const keyHandler = doc._l.keydown;
keyHandler({ key: 'Escape', preventDefault() {} });
assert.strictEqual(Menu.isOpen(), false, 'Esc έκλεισε το μενού');

// --- 5. Κλικ έξω κλείνει --------------------------------------------------
SessionMenu.openFor(btn, sess, ctx);
const outside = node('div');
doc._l.mousedown({ target: outside });
assert.strictEqual(Menu.isOpen(), false, 'κλικ έξω έκλεισε το μενού');

console.log('test_session_menu: 5 ομάδες ελέγχων OK');
