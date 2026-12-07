// Contract tests for Antigravity 2.0 UI Shell, Live Steps, Parallel Tool Accordions,
// @ Context Mentions, Visual Preview Inspector, and 4th Agents & Terminal Auxiliary Tab.
'use strict';

const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const assert = require('node:assert/strict');

const AG_SRC = fs.readFileSync(path.join(__dirname, '../akatikito/ui/antigravity_studio.js'), 'utf8');
assert(!AG_SRC.includes('innerHTML'), 'antigravity_studio.js must never use innerHTML (XSS guard)');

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
    this.attrs = {};
    this.listeners = {};
    this.classList = new ClassList();
    this.textContent = '';
    this.value = '';
    this.options = [];
    this.selectedIndex = -1;
  }
  set className(v) {
    this._cls = String(v || '');
    this.classList.set = new Set(this._cls.split(/\s+/).filter(Boolean));
  }
  get className() { return Array.from(this.classList.set).join(' '); }
  setAttribute(k, v) { this.attrs[k] = String(v); if (k === 'id') this.id = String(v); }
  getAttribute(k) { return this.attrs[k] || ''; }
  addEventListener(ev, fn) { (this.listeners[ev] = this.listeners[ev] || []).push(fn); }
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
  remove() {
    if (this.parentNode) {
      const i = this.parentNode.children.indexOf(this);
      if (i >= 0) this.parentNode.children.splice(i, 1);
    }
  }
  insertBefore(c, ref) {
    if (ref !== null && ref !== undefined && !this.children.includes(ref)) {
      throw new Error("insertBefore: ref is not a child of this node");
    }
    this.appendChild(c);
    if (ref === null || ref === undefined) return c;
    const cur = this.children.pop();
    const idx = this.children.indexOf(ref);
    this.children.splice(idx, 0, cur);
    return cur;
  }
  querySelector(sel) {
    if (sel === '.files-heading') return this.children.find((c) => c.classList.contains('files-heading')) || null;
    return null;
  }
}

const nodes = [];
function make(tag, id = '') {
  const e = new El(tag, id);
  nodes.push(e);
  return e;
}

const sidebar = make('NAV', 'sidebar');
const topbar = make('DIV', 'topbar');
topbar.append(make('SPAN', 'proj-label'), make('SPAN', 'busy-badge'));

const chatWs = make('DIV', 'chat-workspace');
const chat = make('DIV', 'chat');
const inputbar = make('DIV', 'inputbar');
const prompt = make('TEXTAREA', 'prompt');
const sendbtn = make('BUTTON', 'sendbtn');
const stopbtn = make('BUTTON', 'stopbtn');
inputbar.append(prompt, stopbtn, sendbtn);
chatWs.append(chat, inputbar);

const filesPanel = make('ASIDE', 'files-panel');
const heading = make('DIV', '');
heading.classList.add('files-heading');
filesPanel.appendChild(heading);

const pageDockHead = make('DIV', 'page-dock-head');
const pageDockMax = make('BUTTON', 'page-dock-max');
pageDockHead.appendChild(pageDockMax);
const pageDockFrame = make('IFRAME', 'page-dock-frame');
pageDockFrame.setAttribute('src', '/preview/index.html');
pageDockFrame.contentWindow = { _frameWin: true };
filesPanel.append(pageDockHead, pageDockFrame);

const msgListeners = [];
const document = {
  readyState: 'complete',
  body: make('BODY', ''),
  getElementById(id) {
    const find = (list) => {
      for (const n of list) {
        if (n.id === id) return n;
        const sub = find(n.children || []);
        if (sub) return sub;
      }
      return null;
    };
    return find(nodes);
  },
  createElement: (t) => make(t),
  createElementNS: (_ns, t) => make(t),
  addEventListener() {},
};

const ctx = {
  document,
  currentUiLang: 'el',
  updateBadges: () => 'ok',
  addEventListener: (ev, fn) => { if (ev === 'message') msgListeners.push(fn); },
  api: async (url) => {
    if (url === '/api/ag/context-suggest') {
      return { items: [{ token: '@git-diff', kind: 'builtin', desc: 'Git diff' }, { token: '@agent.py', kind: 'file', desc: 'File' }] };
    }
    if (url === '/api/ag/agents-state') {
      return {
        coding_tasks: [{ task_id: 'ct-99', stage: 'awaiting_apply', description: 'Refactor core', changed_files: ['a.py'], fingerprint: 'abcd' }],
        bg_processes: [{ proc_id: 'bg-1', label: 'repl', status: 'running', running: true, tail: 'READY' }],
        rules: [{ name: 'py_style' }],
        hooks: [{ glob: '*.py', command: 'ruff' }],
      };
    }
    return { ok: true };
  },
  showNotice: () => {},
};
ctx.globalThis = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(__dirname, '../akatikito/ui/pro_studio.js'), 'utf8'), ctx);
vm.runInContext(AG_SRC, ctx);

(async () => {
  // 1. Sidebar left vertical rail preserved untouched; Focus pill, @ Context button, and 4th Agents tab mounted
  assert.equal(document.getElementById('ag-new-chat-btn'), null, 'Sidebar vertical icon rail and single New Chat button preserved untouched');
  assert.equal(sidebar.children.length, 0, 'No extra children injected into #sidebar grid');
  assert(document.getElementById('ag-focus-pill'), 'Live Focus pill mounted in topbar');
  assert(document.getElementById('ag-at-btn'), '@ Context button mounted in composer dock');
  assert(document.getElementById('wb-tab-agents'), '4th Agents tab mounted in Auxiliary Pane');
  assert(document.getElementById('ag-inspect-btn'), 'Visual Preview Inspector button mounted in PageDock');

  // 2. Live Steps Checklist & Tool Group Accordion
  for (let i = 0; i < 3; i++) {
    const tNode = make('DIV', '');
    tNode.classList.add('tool-msg');
    chat.appendChild(tNode);
  }
  ctx.updateBadges({
    busy: true,
    activity: 'Running parallel wave…',
    todos: [{ content: 'Read RepoMap', status: 'done' }, { content: 'Apply patch', status: 'in_progress' }],
  });
  assert(document.getElementById('ag-focus-pill').classList.contains('active'), 'Focus pill activates when busy');
  assert.equal(document.getElementById('ag-steps-count').textContent, '1/2', 'Live Steps card tracks 1/2 completed');
  assert(chat.children[0].classList.contains('ag-tool-group'), '3 consecutive tool messages grouped into collapsible accordion');

  // 3. @ Context Mention chip insertion
  ctx.AntigravityStudio.addContextChip('@git-diff');
  assert(prompt.value.includes('@git-diff'), '@git-diff inserted into prompt');
  assert.equal(document.getElementById('ag-context-chips').children.length, 1, 'Removable @git-diff chip rendered');

  // 4. Visual Preview Inspector postMessage captures clicked selector into Composer
  msgListeners.forEach((fn) => fn({
    source: pageDockFrame.contentWindow,
    data: { type: 'akatikito_preview_pick', selector: 'button#play', text: 'Start Game' },
  }));
  assert(prompt.value.includes('[Preview button#play: "Start Game"]'), 'Clicked preview element inserted into Composer');

  // 5. Switching to 4th Agents Auxiliary tab renders Worktree Approval card & Live stdin Terminal
  ctx.ProStudio.applyWorkbenchTab('agents');
  await new Promise((r) => setTimeout(r, 15));
  const agPane = document.getElementById('wb-agents-pane');
  assert.equal(agPane.style.display, 'flex', 'Agents pane visible');
  assert(agPane.children.length >= 3, 'Renders Terminal launcher, Isolated Worktree card, and Running Process card');

  console.log('OK: test_antigravity_studio_ui passed');
})();
