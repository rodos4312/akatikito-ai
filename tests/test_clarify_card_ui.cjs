'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const srcPath = path.join(__dirname, '..', 'akatikito', 'ui', 'clarify_card.js');
const src = fs.readFileSync(srcPath, 'utf8');

assert.strictEqual(/\binnerHTML\b/.test(src), false, 'clarify_card.js must not use innerHTML');

const byId = new Map();
function makeNode(tag) {
  return {
    tagName: String(tag || 'div').toUpperCase(),
    id: '',
    value: '',
    textContent: '',
    style: {},
    attrs: {},
    children: [],
    parentNode: null,
    scrollTop: 0,
    scrollHeight: 0,
    setAttribute(k, v) {
      this.attrs[k] = String(v);
      if (k === 'id') { this.id = String(v); byId.set(this.id, this); }
    },
    appendChild(c) { c.parentNode = this; this.children.push(c); return c; },
    append(...items) { for (const it of items) this.appendChild(it); },
    insertBefore(c, ref) {
      c.parentNode = this;
      const idx = this.children.indexOf(ref);
      if (idx >= 0) this.children.splice(idx, 0, c);
      else this.children.push(c);
      return c;
    },
    replaceChildren(...items) { this.children = []; for (const it of items) this.appendChild(it); },
  };
}

const rootWrap = makeNode('div');
const chatEl = makeNode('div');
chatEl.id = 'chat';
byId.set('chat', chatEl);
const inputbar = makeNode('div');
inputbar.id = 'inputbar';
byId.set('inputbar', inputbar);
rootWrap.append(chatEl, inputbar);

const calls = [];
const sandbox = {
  console,
  document: {
    readyState: 'complete',
    getElementById(id) { return byId.get(id) || null; },
    createElement(tag) { return makeNode(tag); },
    addEventListener() {},
  },
  api: async (url, body) => {
    calls.push({ url, body: JSON.parse(JSON.stringify(body || {})) });
    return { ok: true };
  },
};
sandbox.globalThis = sandbox;

vm.runInNewContext(src, sandbox, { filename: 'clarify_card.js' });

(async () => {
  sandbox.ClarifyCardUI.renderClarifyList([{
    id: 'clr-1',
    questions: [{ qid: 'q0', question: 'Τι game θες;', choices: ['Arcade (Recommended)', 'Tycoon'], multi_select: false }],
  }]);
  const host = byId.get('clarify-card-host');
  assert.ok(host, 'Clarify card host must mount');
  assert.strictEqual(host.style.display, 'block');

  // Click second choice ("Tycoon") then Confirm
  const qBlock = host.children[1];
  const tycoonBtn = qBlock.children[2];
  tycoonBtn.onclick();
  const footer = host.children[2];
  const confirmBtn = footer.children[1];
  await confirmBtn.onclick();

  assert.strictEqual(calls[0].url, '/api/clarify/respond');
  assert.strictEqual(calls[0].body.id, 'clr-1');
  assert.strictEqual(calls[0].body.answers.q0, 'Tycoon');
  assert.strictEqual(host.style.display, 'none');
  assert.strictEqual(chatEl.children.length, 1, 'Summary card should append to chat');

  console.log('OK: clarify_card UI tests passed');
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
