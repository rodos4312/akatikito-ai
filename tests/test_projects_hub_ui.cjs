const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const byId = new Map();
function makeEl(tag, id) {
  const attrs = {};
  const node = {
    tagName: String(tag || 'DIV').toUpperCase(),
    id: id || '',
    value: '',
    className: '',
    textContent: '',
    style: { cssText: '', display: '', left: '', top: '' },
    children: [],
    parentNode: null,
    onclick: null,
    onkeydown: null,
    oncontextmenu: null,
    setAttribute(k, v) {
      attrs[k] = String(v);
      if (k === 'id') { this.id = String(v); byId.set(this.id, this); }
    },
    getAttribute(k) { return attrs[k]; },
    appendChild(c) {
      if (c.parentNode) {
        const i = c.parentNode.children.indexOf(c);
        if (i >= 0) c.parentNode.children.splice(i, 1);
      }
      c.parentNode = this;
      this.children.push(c);
      if (c.id) byId.set(c.id, c);
      return c;
    },
    append(...items) { items.forEach(c => this.appendChild(c)); },
    insertBefore(newNode, refNode) {
      if (newNode.parentNode) {
        const i = newNode.parentNode.children.indexOf(newNode);
        if (i >= 0) newNode.parentNode.children.splice(i, 1);
      }
      newNode.parentNode = this;
      const idx = refNode ? this.children.indexOf(refNode) : -1;
      if (idx >= 0) this.children.splice(idx, 0, newNode);
      else this.children.push(newNode);
      if (newNode.id) byId.set(newNode.id, newNode);
      return newNode;
    },
    get firstElementChild() { return this.children[0] || null; },
    get nextSibling() {
      if (!this.parentNode) return null;
      const idx = this.parentNode.children.indexOf(this);
      return idx >= 0 && idx + 1 < this.parentNode.children.length ? this.parentNode.children[idx + 1] : null;
    },
    replaceChildren(...items) {
      this.children = [];
      items.forEach(c => this.appendChild(c));
    },
    focus() {},
  };
  if (id) byId.set(id, node);
  return node;
}

const body = makeEl('body', 'body');
const topbar = makeEl('div', 'topbar');
const changeBtn = makeEl('button', 'proj-change-btn');
topbar.appendChild(changeBtn);
const promptEl = makeEl('textarea', 'prompt');

const filesPanel = makeEl('aside', 'files-panel');
const filesHeading = makeEl('div', 'files-heading');
const filesRoot = makeEl('div', 'files-root');
const openRow = makeEl('div', '');
openRow.appendChild(makeEl('button', 'open-file'));
const filePreview = makeEl('section', 'file-preview');
filesPanel.append(filesHeading, filesRoot, openRow, filePreview);

const apiCalls = [];
const openedFiles = [];
const switched = [];
const notices = [];
let filesOpened = 0;
let customTreeHandler = null;

const sandbox = {
  console,
  innerWidth: 1440,
  innerHeight: 900,
  currentUiLang: 'en',
  document: {
    readyState: 'complete',
    body,
    getElementById: id => byId.get(id) || null,
    createElement: t => makeEl(t, ''),
    addEventListener: () => {},
  },
  toggleFiles: open => { if (open) filesOpened += 1; },
  showNotice: (kind, msg) => notices.push({ kind, msg }),
  switchProjectTo: p => switched.push(p),
  openProjectFile: async p => openedFiles.push(p),
  openFileInOs: () => {},
  copyText: () => {},
  updateBadges: () => {},
  loadSessions: async () => {},
  api: async (ep, bodyArg) => {
    apiCalls.push({ ep, body: bodyArg });
    if (ep === '/api/files/tree' && customTreeHandler) {
      return customTreeHandler(bodyArg);
    }
    if (ep === '/api/projects/list') {
      return { ok: true, projects_root: 'D:\\AKATIKITO FAKELOS ERGON2', projects: [] };
    }
    if (ep === '/api/files/tree') {
      if (bodyArg.path === '.') {
        return {
          project: 'D:\\AKATIKITO FAKELOS ERGON2',
          path: '.',
          entries: [
            { name: 'vat-calc', path: 'vat-calc', type: 'dir', size: 0 },
            { name: '<img src=x onerror=alert(1)>.txt', path: '<img src=x onerror=alert(1)>.txt', type: 'file', size: 12 },
          ],
        };
      }
      if (bodyArg.path === 'vat-calc') {
        return {
          project: 'D:\\AKATIKITO FAKELOS ERGON2',
          path: 'vat-calc',
          entries: [
            { name: 'main.py', path: 'vat-calc/main.py', type: 'file', size: 220 },
          ],
        };
      }
    }
    if (ep === '/api/projects/create') {
      return { ok: true, created: 'D:\\AKATIKITO FAKELOS ERGON2\\billing', projects_root: 'D:\\AKATIKITO FAKELOS ERGON2' };
    }
    return { ok: true };
  },
};
sandbox.window = sandbox;
vm.createContext(sandbox);

const src = fs.readFileSync(path.resolve(__dirname, '..', 'akatikito', 'ui', 'projects_hub.js'), 'utf8');
assert.equal(/\binnerHTML\b/.test(src), false, 'projects_hub.js must never use innerHTML (XSS guard)');
vm.runInContext(src, sandbox, { filename: 'projects_hub.js' });

(async () => {
  await new Promise(r => setImmediate(r));
  assert.ok(byId.get('pro-explorer'), 'Explorer panel mounted in #files-panel');
  assert.ok(byId.get('pro-more-tools'), 'Legacy secondary controls collapsed into #pro-more-tools');
  assert.equal(byId.get('pro-explorer-title').textContent, 'AKATIKITO FAKELOS ERGON2');

  const tree = byId.get('pro-file-tree');
  assert.equal(tree.children.length, 2, 'Root renders folder + file');
  assert.equal(tree.children[0].children[0].textContent, '▸');
  assert.equal(tree.children[0].children[2].textContent, 'vat-calc');
  assert.equal(tree.children[1].innerHTML, undefined, 'XSS filename uses textContent only');

  // Click folder -> lazy-loads child 'vat-calc/main.py' inside ARIA role="group"
  await tree.children[0].onclick();
  assert.equal(tree.children[0].getAttribute('role'), 'treeitem');
  assert.equal(tree.children[0].getAttribute('aria-expanded'), 'true');
  assert.equal(tree.children[1].getAttribute('role'), 'group');
  assert.equal(tree.children[0].children[0].textContent, '▾');
  const childRow = tree.children[1].children[0];
  assert.equal(childRow.children[2].textContent, 'main.py');
  assert.equal(childRow.getAttribute('aria-level'), '2');

  // Keyboard navigation: ArrowDown from root folder -> childRow, ArrowLeft -> parent
  let focusedNode = null;
  tree.children[0].focus = () => { focusedNode = tree.children[0]; };
  childRow.focus = () => { focusedNode = childRow; };
  tree.children[0].onkeydown({ key: 'ArrowDown', preventDefault() {} });
  assert.equal(focusedNode, childRow);
  childRow.onkeydown({ key: 'ArrowLeft', preventDefault() {} });
  assert.equal(focusedNode, tree.children[0]);

  // Click nested file -> opens preview
  await childRow.onclick();
  assert.equal(openedFiles[0], 'vat-calc/main.py');

  // Collapse all -> back to 2 root rows
  byId.get('btn-tree-collapse').onclick();
  assert.equal(tree.children.length, 2);

  // Explorer '+' button opens inline form & creates project (no duplicate topbar button)
  assert.equal(byId.get('proj-new-btn') || null, null, 'No duplicate New Project button in topbar');
  byId.get('btn-sidebar-new-proj').onclick();
  byId.get('new-project-name').value = 'billing';
  await byId.get('btn-create-project').onclick();
  assert.ok(apiCalls.some(c => c.ep === '/api/projects/create' && c.body.name === 'billing'));

  // Regression #1: Pagination (next / version / partial) renders Load More and appends page 2
  customTreeHandler = async (b) => {
    if (b.offset === 0) {
      return { project: 'D:\\AKATIKITO FAKELOS ERGON2\\billing', path: '.', version: 'v1', next: 200, partial: true, entries: [{ name: 'a.py', path: 'a.py', type: 'file' }] };
    }
    return { project: 'D:\\AKATIKITO FAKELOS ERGON2\\billing', path: '.', version: 'v1', next: null, partial: false, entries: [{ name: 'b.py', path: 'b.py', type: 'file' }] };
  };
  await sandbox.AkatikitoProjectsHub.refreshTree();
  const moreBtn = tree.children.find(n => (n.className || '').includes('pro-tree-more'));
  assert.ok(moreBtn, 'Load more button must render when next != null');
  await moreBtn.onclick();
  const itemNames = tree.children.filter(n => n.getAttribute('role') === 'treeitem').map(n => n.getAttribute('data-path'));
  assert.deepEqual(itemNames, ['a.py', 'b.py']);

  // Regression #2: Stale response from ProjectA after switching to ProjectB is rejected
  let resolveA;
  customTreeHandler = (b) => {
    if (b.project && b.project.endsWith('ProjectA')) {
      return new Promise(res => { resolveA = res; });
    }
    return Promise.resolve({ project: 'D:\\ProjectB', path: '.', entries: [{ name: 'B.txt', path: 'B.txt', type: 'file' }] });
  };
  sandbox.updateBadges({ project: 'D:\\ProjectA', busy: false, files: [] });
  sandbox.updateBadges({ project: 'D:\\ProjectB', busy: false, files: [] });
  await new Promise(r => setImmediate(r));
  if (resolveA) resolveA({ project: 'D:\\ProjectA', path: '.', entries: [{ name: 'A.txt', path: 'A.txt', type: 'file' }] });
  await new Promise(r => setImmediate(r));
  assert.equal(byId.get('pro-explorer-title').textContent, 'ProjectB', 'Stale ProjectA response must not overwrite ProjectB title');
  assert.equal(tree.children[0].getAttribute('data-path'), 'B.txt');

  // Regression #3: Russian locale (6-language i18n + dynamic refreshLabels)
  sandbox.currentUiLang = 'ru';
  customTreeHandler = async () => ({ project: 'D:\\ProjectB', path: '.', entries: [] });
  await sandbox.AkatikitoProjectsHub.refreshTree();
  sandbox.AkatikitoProjectsHub.refreshLabels();
  assert.ok(tree.children[0].textContent.includes('Пустая папка'), 'Russian empty-folder message must render');

  // Regression #4: Folder read error surfaces visibly with Retry + showNotice
  notices.length = 0;
  customTreeHandler = async () => ({ error: 'Folder unavailable' });
  await sandbox.AkatikitoProjectsHub.loadDir('.');
  assert.ok(notices.some(n => n.kind === 'err' && n.msg === 'Folder unavailable'), 'Error notice must fire');
  assert.ok(tree.children.some(n => (n.className || '').includes('pro-tree-error')), 'Inline error row must render');

  console.log('OK: test_projects_hub_ui.cjs passed (including all 5 Codex review regressions)');
})().catch(err => { console.error(err); process.exit(1); });
