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
    style: { cssText: '', display: '' },
    children: [],
    parentNode: null,
    onclick: null,
    onkeydown: null,
    setAttribute(k, v) {
      attrs[k] = String(v);
      if (k === 'id') { this.id = String(v); byId.set(this.id, this); }
    },
    getAttribute(k) { return attrs[k]; },
    appendChild(c) {
      c.parentNode = this;
      this.children.push(c);
      if (c.id) byId.set(c.id, c);
      return c;
    },
    append(...items) { items.forEach(c => this.appendChild(c)); },
    insertBefore(newNode, refNode) {
      newNode.parentNode = this;
      const idx = refNode ? this.children.indexOf(refNode) : -1;
      if (idx >= 0) this.children.splice(idx, 0, newNode);
      else this.children.push(newNode);
      if (newNode.id) byId.set(newNode.id, newNode);
      return newNode;
    },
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

const topbar = makeEl('div', 'topbar');
const changeBtn = makeEl('button', 'proj-change-btn');
topbar.appendChild(changeBtn);

const filesPanel = makeEl('aside', 'files-panel');
const filesHeading = makeEl('div', 'files-heading');
const filesRoot = makeEl('div', 'files-root');
filesPanel.append(filesHeading, filesRoot);

const apiCalls = [];
const switched = [];
const notices = [];
let sessionsLoaded = 0;
let badgesUpdated = 0;
let filesOpened = 0;

const sandbox = {
  console,
  document: {
    readyState: 'complete',
    getElementById: id => byId.get(id) || null,
    createElement: t => makeEl(t, ''),
  },
  toggleFiles: (open) => { if (open) filesOpened += 1; },
  showNotice: (k, t) => notices.push({ k, t }),
  switchProjectTo: p => switched.push(p),
  updateBadges: () => { badgesUpdated += 1; },
  loadSessions: async () => { sessionsLoaded += 1; },
  api: async (ep, body) => {
    apiCalls.push({ ep, body });
    if (ep === '/api/projects/list') {
      return {
        ok: true,
        projects_root: 'D:\\AKATIKITO FAKELOS ERGON2',
        projects: [
          { path: 'D:\\AKATIKITO FAKELOS ERGON2', name: 'AKATIKITO FAKELOS ERGON2', active: true, in_hub: false, sessions_count: 0 },
          { path: 'D:\\AKATIKITO FAKELOS ERGON2\\app-1', name: 'app-1', active: true, in_hub: true, sessions_count: 3 },
          { path: 'D:\\External\\<img src=x onerror=alert(1)>', name: '<img src=x onerror=alert(1)>', active: false, in_hub: false, sessions_count: 1 },
        ],
      };
    }
    if (ep === '/api/projects/create') {
      return {
        ok: true,
        created: 'D:\\AKATIKITO FAKELOS ERGON2\\billing',
        status: { project: 'D:\\AKATIKITO FAKELOS ERGON2\\billing' },
        projects_root: 'D:\\AKATIKITO FAKELOS ERGON2',
        projects: [
          { path: 'D:\\AKATIKITO FAKELOS ERGON2\\billing', name: 'billing', active: true, in_hub: true, sessions_count: 0 },
        ],
      };
    }
    if (ep === '/api/projects/hide') {
      return { ok: true, projects_root: 'D:\\AKATIKITO FAKELOS ERGON2', projects: [] };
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
  assert.ok(byId.get('proj-new-btn'), 'Topbar New Project button injected');
  assert.ok(byId.get('projects-hub-card'), 'Right-panel Projects Hub card injected');
  assert.equal(filesPanel.children[1].id, 'projects-hub-card', 'Projects card sits inside right-hand #files-panel before #files-root');

  const list = byId.get('projects-hub-list');
  assert.equal(list.children.length, 2, 'Home root itself must be filtered out; only actual projects shown');
  assert.match(list.children[0].children[0].textContent, /🟢 app-1 \(3\)/);
  // External non-active project has switch + explorer + hide buttons, and XSS name uses textContent only
  const extRow = list.children[1];
  assert.equal(extRow.children.length, 3);
  assert.equal(extRow.innerHTML, undefined);

  // Clicking switch, explorer, and hide triggers exact API calls
  extRow.children[0].onclick();
  assert.equal(switched[0], 'D:\\External\\<img src=x onerror=alert(1)>');
  await extRow.children[1].onclick();
  assert.equal(apiCalls.at(-1).ep, '/api/projects/open-folder');
  await extRow.children[2].onclick();
  assert.equal(apiCalls.at(-1).ep, '/api/projects/hide');

  // Create new project flow opens right-hand #files-panel cleanly
  byId.get('proj-new-btn').onclick();
  assert.equal(filesOpened, 1);
  assert.equal(byId.get('new-project-box').style.display, 'flex');
  byId.get('new-project-name').value = 'billing';
  await byId.get('btn-create-project').onclick();
  assert.equal(apiCalls.at(-1).ep, '/api/projects/create');
  assert.equal(apiCalls.at(-1).body.name, 'billing');
  assert.equal(badgesUpdated, 1);
  assert.equal(sessionsLoaded, 1);
  assert.equal(byId.get('new-project-box').style.display, 'none');

  console.log('OK: test_projects_hub_ui.cjs passed');
})().catch(err => { console.error(err); process.exit(1); });
