'use strict';
// Κάρτα «Έτοιμο»: το «▶ Άνοιγμα» τρέχει τη σελίδα για .html και δείχνει αρχείο για .py

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const src = fs.readFileSync(path.join(__dirname, '..', 'akatikito', 'ui', 'file_cards.js'), 'utf8');

function node(tag) {
  return {
    tagName: String(tag).toUpperCase(), className: '', textContent: '', type: '', disabled: false,
    attrs: {}, children: [], parentNode: null, id: '',
    setAttribute(k, v) { this.attrs[k] = String(v); },
    addEventListener() {},
    appendChild(c) { if (c.parentNode) c.parentNode.children = c.parentNode.children.filter(x => x !== c); c.parentNode = this; this.children.push(c); return c; },
    append(...items) { items.forEach(i => this.appendChild(i)); },
  };
}

function makeRoot() {
  const calls = { preview: [], file: [] };
  const root = {
    document: { createElement: node },
    LivePreviewUI: { openLivePreview(p) { calls.preview.push(p); } },
    openProjectFile(p) { calls.file.push(p); },
    openFileInOs() {},
  };
  root.globalThis = root;
  vm.createContext(root);
  vm.runInContext(src, root);
  return { FileCards: root.FileCards, calls };
}

function readyCardElement(files, calls, withDock) {
  const { FileCards } = makeRoot();
  const msg = node('div');
  const ctxRoot = {
    LivePreviewUI: { openLivePreview: p => calls.preview.push(p) },
    PageDock: withDock ? { open: p => calls.dock.push(p) } : undefined,
    openProjectFile: p => {
      calls.file.push(p);
    },
    openFileInOs() {},
  };
  FileCards.attach(msg, { files, extBadge: () => 'HTML', root: ctxRoot });
  const ready = msg.children.find(c => c.className === 'ready-card');
  assert.ok(ready, 'ready card rendered');
  const actions = ready.children.find(c => c.className === 'ready-actions');
  return actions.children[0];
}

const calls = { preview: [], file: [], dock: [] };
const runHtml = readyCardElement([
  { path: 'dada/index.html', action: 'δημιουργία' },
  { path: 'dada/style.css', action: 'δημιουργία' },
  { path: 'dada/app.js', action: 'δημιουργία' },
], calls, true);
runHtml.onclick();
assert.deepStrictEqual(calls.dock, ['dada/index.html'], 'html entry opens the page dock');
assert.deepStrictEqual(calls.file, [], 'does not open the code viewer');

// Χωρίς κάτω παράθυρο (παλιό περιβάλλον) πέφτει στο ενσωματωμένο preview
const calls0 = { preview: [], file: [], dock: [] };
const runFallback = readyCardElement([
  { path: 'dada/index.html', action: 'δημιουργία' },
  { path: 'dada/style.css', action: 'δημιουργία' },
  { path: 'dada/app.js', action: 'δημιουργία' },
], calls0, false);
runFallback.onclick();
assert.deepStrictEqual(calls0.preview, ['dada/index.html'], 'falls back to embedded preview');

const calls2 = { preview: [], file: [], dock: [] };
const runPy = readyCardElement([
  { path: 'tool/main.py', action: 'δημιουργία' },
  { path: 'tool/util.py', action: 'δημιουργία' },
  { path: 'tool/README.md', action: 'δημιουργία' },
], calls2);
runPy.onclick();
assert.deepStrictEqual(calls2.file, ['tool/main.py'], 'python entry keeps file view');
assert.deepStrictEqual(calls2.preview, []);

console.log('FILE CARDS PREVIEW OK');
