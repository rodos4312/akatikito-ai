// Contract tests for Akatikito Pro Studio (MEU/Cursor 2-row Composer, Topbar & 3-Tab Workbench).
'use strict';

const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const assert = require('node:assert/strict');

class ClassList {
  constructor() { this.set = new Set(); }
  add(c) { this.set.add(c); }
  remove(c) { this.set.delete(c); }
  toggle(c, force) {
    const on = typeof force === 'boolean' ? force : !this.set.has(c);
    if (on) this.set.add(c); else this.set.delete(c);
    return on;
  }
  contains(c) { return this.set.has(c); }
}

class El {
  constructor(tag = 'DIV', id = '') {
    this.tagName = tag.toUpperCase();
    this.id = id;
    this.children = [];
    this.style = {};
    this.dataset = {};
    this.classList = new ClassList();
    this.textContent = '';
    this.value = '';
    this.options = [];
    this.selectedIndex = -1;
  }
  setAttribute(k, v) { this[k] = String(v); }
  appendChild(c) {
    if (c.parentNode && Array.isArray(c.parentNode.children)) {
      const i = c.parentNode.children.indexOf(c);
      if (i >= 0) c.parentNode.children.splice(i, 1);
    }
    c.parentNode = this;
    this.children.push(c);
    return c;
  }
  append(...cs) { cs.forEach((c) => this.appendChild(c)); }
  replaceChildren(...cs) { this.children = []; this.append(...cs); }
  insertBefore(c, ref) {
    if (ref !== null && ref !== undefined && !this.children.includes(ref)) {
      throw new Error("Failed to execute 'insertBefore' on 'Node': The node before which the new node is to be inserted is not a child of this node.");
    }
    this.appendChild(c);
    if (ref === null || ref === undefined) return c;
    const cur = this.children.pop();
    const idx = this.children.indexOf(ref);
    this.children.splice(idx, 0, cur);
    return cur;
  }
  get nextSibling() {
    if (!this.parentNode) return null;
    const idx = this.parentNode.children.indexOf(this);
    return idx >= 0 && idx + 1 < this.parentNode.children.length ? this.parentNode.children[idx + 1] : null;
  }
  querySelector(sel) {
    if (sel === '.files-heading') return this.children.find((c) => c.classList.contains('files-heading')) || null;
    return null;
  }
}

const rootNodes = [];
function make(tag, id = '') {
  const e = new El(tag, id);
  rootNodes.push(e);
  return e;
}

const topbar = make('DIV', 'topbar');
const projLabel = make('SPAN', 'proj-label');
const modelBadge = make('SPAN', 'model-badge');
const busyBadge = make('SPAN', 'busy-badge');
topbar.append(projLabel, modelBadge, busyBadge, make('BUTTON', 'ce-chat-pill'));

const chatWs = make('DIV', 'chat-workspace');
const inputbar = make('DIV', 'inputbar');
const prompt = make('TEXTAREA', 'prompt');
const attachBtn = make('BUTTON', 'attach-btn');
const stopbtn = make('BUTTON', 'stopbtn');
const sendbtn = make('BUTTON', 'sendbtn');
inputbar.append(attachBtn, prompt, stopbtn, sendbtn);
chatWs.appendChild(inputbar);

const modeSel = make('SELECT', 'mode');
modeSel.options = [{ value: 'code', textContent: 'Κώδικας' }, { value: 'ask', textContent: 'Ερώτηση' }];
modeSel.selectedIndex = 0;
modeSel.value = 'code';

const modelSel = make('SELECT', 'model');
modelSel.options = [{ value: 'deepseek/deepseek-chat', textContent: 'deepseek-chat' }];
modelSel.selectedIndex = 0;
modelSel.value = 'deepseek/deepseek-chat';

const filesPanel = make('ASIDE', 'files-panel');
const heading = make('DIV', '');
heading.classList.add('files-heading');
const explorer = make('DIV', 'pro-explorer');
filesPanel.append(heading, explorer);

const document = {
  readyState: 'complete',
  body: make('BODY', ''),
  getElementById(id) {
    const scan = (list) => {
      for (const n of list) {
        if (n.id === id) return n;
        const sub = scan(n.children || []);
        if (sub) return sub;
      }
      return null;
    };
    return scan(rootNodes);
  },
  createElement(tag) { return make(tag); },
  createElementNS(_ns, tag) { return make(tag); },
  addEventListener() {},
};

const apiCalls = [];
const ctx = {
  document,
  currentUiLang: 'el',
  updateBadges: () => 'ok',
  api: async (url, body) => {
    apiCalls.push({ url, body });
    if (url === '/api/files/diff') return { lines: [{ text: '+const score = 42;' }] };
    return { ok: true };
  },
  showNotice: () => {},
  loadSessions: () => {},
};
ctx.globalThis = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(__dirname, '../akatikito/ui/chat_pro.js'), 'utf8'), ctx);
vm.runInContext(fs.readFileSync(path.join(__dirname, '../akatikito/ui/session_tabs.js'), 'utf8'), ctx);
vm.runInContext(fs.readFileSync(path.join(__dirname, '../akatikito/ui/pro_studio.js'), 'utf8'), ctx);

(async () => {
  // 1. 2-Row Composer mounts cleanly & ChatPro.syncStatus never throws insertBefore when #sendbtn is inside #composer-dock
  const dock = document.getElementById('composer-dock');
  assert(dock, '#composer-dock mounted inside #inputbar');
  assert(document.getElementById('pro-mode-btn'), 'mode pill mounted');
  assert(document.getElementById('pro-model-btn'), 'model pill mounted');
  assert(document.getElementById('pro-branch-btn'), '1-click branch button mounted');
  ctx.ChatPro.syncStatus({ busy: true, preferences: { autonomous: true }, context: {}, tokens: {} });
  assert.equal(document.getElementById('queue-btn').parentNode, sendbtn.parentNode, '#queue-btn inserted into sendbtn parent without insertBefore error');

  // 2. Live status sync updates short project name, short model slug, docks pills, and updates Workbench tab counts
  ctx.updateBadges({
    project: 'D:\\AKATIKITO FAKELOS ERGON2\\bunker-47',
    provider: 'OpenRouter',
    model: 'deepseek/deepseek-v3.2',
    mode_label: 'Κώδικας',
    reasoning_effort: 'medium',
    files: [{ path: 'bunker-47/index.html', action: 'δημιουργήθηκε' }],
  });
  assert.equal(document.getElementById('ce-chat-pill').style.display, 'none', 'legacy Classic/Advanced pill hidden in unified engine');
  assert.equal(document.getElementById('auto-pill').parentNode, dock.children[0], 'auto pill docked in composer');
  assert.equal(document.getElementById('reasoning-effort-pill').parentNode, dock.children[0], 'reasoning pill docked in composer');
  assert.equal(projLabel.textContent, 'bunker-47');
  assert.equal(document.getElementById('pro-model-btn-lbl').textContent, 'deepseek-v3.2');
  assert.equal(document.getElementById('wb-tab-diff').textContent, 'Αλλαγές (1)');
  assert.equal(document.getElementById('wb-tab-preview').textContent, 'Preview ●');

  // 3. 3-Tab Workbench switches between Files and Changes (Diff) cleanly
  ctx.ProStudio.applyWorkbenchTab('diff');
  assert.equal(explorer.style.display, 'none', 'explorer hidden while viewing Diff tab');
  assert.equal(document.getElementById('wb-diff-pane').style.display, 'flex', 'diff pane visible');
  await new Promise((r) => setTimeout(r, 15));
  assert(apiCalls.some((c) => c.url === '/api/files/diff'), 'auto-loaded diff for modified session file');

  ctx.ProStudio.applyWorkbenchTab('files');
  assert.equal(explorer.style.display, '', 'explorer restored on Files tab');

  // 4. CSS anti-overlap & thin scrollbar invariants
  const css = fs.readFileSync(path.join(__dirname, '../akatikito/ui/pro_studio.css'), 'utf8');
  assert(css.includes('flex-wrap: nowrap !important'), 'topbar wrap bug prevented');
  assert(css.includes('scrollbar-width: thin'), 'global thin scrollbars enforced');
})();
