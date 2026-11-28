'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const JS_PATH = path.join(__dirname, '..', 'akatikito', 'ui', 'code_engine.js');
const SRC = fs.readFileSync(JS_PATH, 'utf8');

// 1. XSS guard: no innerHTML anywhere in code_engine.js
assert.ok(!SRC.includes('innerHTML'), 'code_engine.js must never use innerHTML');

function makeNode(tag, id) {
  const attrs = {};
  const listeners = {};
  const node = {
    tagName: String(tag || 'DIV').toUpperCase(),
    id: id || '',
    className: '',
    textContent: '',
    value: '',
    title: '',
    style: { cssText: '' },
    children: [],
    parentNode: null,
    classList: {
      toggle(cls, on) {
        const set = new Set((node.className || '').split(/\s+/).filter(Boolean));
        if (on) set.add(cls);
        else set.delete(cls);
        node.className = Array.from(set).join(' ');
      },
    },
    setAttribute(k, v) {
      attrs[k] = String(v);
      if (k === 'id') node.id = String(v);
      if (k === 'value') node.value = String(v);
    },
    getAttribute(k) { return attrs[k]; },
    addEventListener(ev, fn) { (listeners[ev] = listeners[ev] || []).push(fn); },
    click() { (listeners.click || []).forEach((fn) => fn({ target: node })); },
    appendChild(child) {
      child.parentNode = node;
      node.children.push(child);
      return child;
    },
    append(...items) { items.forEach((c) => node.appendChild(c)); },
    insertBefore(child, ref) {
      child.parentNode = node;
      const i = ref ? node.children.indexOf(ref) : -1;
      if (i >= 0) node.children.splice(i, 0, child);
      else node.children.push(child);
      return child;
    },
    replaceChildren(...items) {
      node.children = [];
      items.forEach((c) => node.appendChild(c));
    },
    replaceChild(newChild, oldChild) {
      const i = node.children.indexOf(oldChild);
      if (i >= 0) {
        newChild.parentNode = node;
        node.children[i] = newChild;
      }
      return oldChild;
    },
    get nextSibling() {
      if (!node.parentNode) return null;
      const i = node.parentNode.children.indexOf(node);
      return i >= 0 && i + 1 < node.parentNode.children.length ? node.parentNode.children[i + 1] : null;
    },
  };
  return node;
}

function findById(root, id) {
  if (!root) return null;
  if (root.id === id) return root;
  for (const ch of root.children || []) {
    const hit = findById(ch, id);
    if (hit) return hit;
  }
  return null;
}

const root = makeNode('BODY', 'body');
const topbar = makeNode('DIV', 'topbar');
const modelBadge = makeNode('SPAN', 'model-badge');
topbar.appendChild(modelBadge);
const uiLang = makeNode('SELECT', 'ui-lang');
uiLang.value = 'el';
topbar.appendChild(uiLang);

const navList = makeNode('DIV', 'settings-md-list');
const routingNav = makeNode('BUTTON', 'set-nav-routing');
navList.appendChild(routingNav);
const viewProviders = makeNode('DIV', 'view-providers');
const provDetail = makeNode('DIV', 'prov-detail');
provDetail.className = 'md-detail';
viewProviders.appendChild(provDetail);
viewProviders.querySelector = (sel) => (sel === '.md-detail' ? provDetail : null);

root.append(topbar, navList, viewProviders);

const apiCalls = [];
const notices = [];
const sandbox = {
  document: {
    readyState: 'complete',
    createElement: (tag) => makeNode(tag),
    createTextNode: (txt) => ({ nodeType: 3, textContent: String(txt) }),
    getElementById: (id) => findById(root, id),
    addEventListener: () => {},
  },
  window: {},
  console,
};
sandbox.window = sandbox;
sandbox.api = async (url, payload) => {
  apiCalls.push({ url, payload });
  if (url === '/api/models') {
    return { models: ['live-fast-1', 'live-fast-2'] };
  }
  return {
    code_engine: {
      mode: payload.code_engine_mode || 'classic',
      workers: payload.code_engine_workers || 2,
      pending_apply: false,
      architect_model: payload.smart_model || 'claude-sonnet-4-5',
      worker_model: payload.fast_model || 'gemini-2.5-flash',
      has_fast_model: Boolean(payload.fast_model),
    },
    smart_provider: payload.smart_provider || '',
    smart_model: payload.smart_model || '',
    fast_provider: payload.fast_provider || '',
    fast_model: payload.fast_model || '',
  };
};
sandbox.showNotice = (kind, msg) => notices.push({ kind, msg });
sandbox.selectSettingsPane = () => {};
sandbox.updateBadges = () => {};
sandbox.applyI18n = () => {};

vm.runInNewContext(SRC, sandbox);

(async () => {
  // 2. Mounted unified Code Engine & Routing card inside #view-providers, and duplicate #set-nav-routing hidden
  const pane = findById(root, 'set-pane-code-engine');
  const pill = findById(root, 'ce-chat-pill');
  assert.ok(pane, 'Unified Code Engine card must be mounted inside #view-providers');
  assert.strictEqual(pane.parentNode, provDetail, 'Code Engine card must live inside LLM Providers & Models');
  assert.strictEqual(routingNav.style.display, 'none', 'Duplicate Settings Routing tab must be hidden');
  assert.ok(pill, 'Topbar quick toggle pill must be mounted');
  assert.ok(pill.textContent.includes('Classic'));

  // 3. Architect, Workers, and Fallback model pickers & load buttons all exist in the unified panel
  assert.ok(findById(root, 'ce-fallback-model'), 'Fallback model input must exist in unified panel');
  assert.ok(findById(root, 'ce-load-fallback'), 'Fallback load models button must exist');

  // 4. Both smart (Architect) and fast (Workers) model pickers & load buttons exist
  assert.ok(findById(root, 'ce-smart-model'), 'Smart model input must exist');
  assert.ok(findById(root, 'ce-fast-model'), 'Fast model input must exist');
  assert.ok(findById(root, 'ce-load-smart'), 'Smart load models button must exist');
  assert.ok(findById(root, 'ce-load-fast'), 'Fast load models button must exist');

  // 4b. Loading models for Workers populates #ce-fast-pick dropdown from /api/models
  await sandbox.CodeEngineUI.loadModelsForRole('fast');
  const fastPick = findById(root, 'ce-fast-pick');
  assert.ok(fastPick, 'Fast model select must exist');
  const fastOpts = fastPick.children.map((o) => o.value);
  assert.ok(fastOpts.includes('live-fast-1') && fastOpts.includes('live-fast-2'), 'Loaded models must populate select');

  // 5. Clicking quick pill toggles Classic -> Advanced via /api/code_engine
  await sandbox.CodeEngineUI.toggleQuickMode();
  const ceCall = apiCalls.find((c) => c.url === '/api/code_engine');
  assert.ok(ceCall, 'Must call /api/code_engine');
  assert.strictEqual(ceCall.payload.code_engine_mode, 'advanced');
  assert.ok(findById(root, 'ce-chat-pill').textContent.includes('Advanced'));

  // 5b. Polling updateBadges with unchanged status MUST NOT rebuild/destroy the <select> DOM
  const fastPickBefore = findById(root, 'ce-fast-pick');
  sandbox.updateBadges({
    code_engine: { mode: 'advanced', workers: 2, pending_apply: false, has_fast_model: false, configured_providers: [] },
    smart_provider: '',
    smart_model: '',
    fast_provider: '',
    fast_model: '',
  });
  const fastPickAfter = findById(root, 'ce-fast-pick');
  assert.strictEqual(fastPickAfter, fastPickBefore, 'Polling status must not destroy open <select> dropdown');

  // 5c. Provider select shows only providers with saved API keys (+ Same as active & Ollama)
  sandbox.updateBadges({
    code_engine: { mode: 'advanced', workers: 2, configured_providers: ['DeepSeek', 'OpenRouter'] },
    provider: 'OpenRouter',
    smart_provider: '',
    smart_model: '',
    fast_provider: '',
    fast_model: '',
  });
  const smartProvOpts = findById(root, 'ce-smart-provider').children.map((o) => o.value);
  assert.deepStrictEqual(smartProvOpts, ['', 'DeepSeek', 'OpenRouter', 'Ollama (τοπικό)']);

  // 6. Dynamic i18n refresh across all 6 languages
  for (const lang of ['el', 'en', 'ru', 'de', 'es', 'fr']) {
    uiLang.value = lang;
    sandbox.applyI18n();
    assert.ok(findById(root, 'set-pane-code-engine').children.length > 0, `Pane rendered for ${lang}`);
  }

  console.log('OK: test_code_engine_ui.cjs passed');
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
