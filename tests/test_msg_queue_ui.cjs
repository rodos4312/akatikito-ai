'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const srcPath = path.join(__dirname, '..', 'akatikito', 'ui', 'msg_queue.js');
const src = fs.readFileSync(srcPath, 'utf8');

assert.strictEqual(/\binnerHTML\b/.test(src), false, 'msg_queue.js must not use innerHTML');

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

const chatWrap = makeNode('div');
const inputbar = makeNode('div');
inputbar.id = 'inputbar';
byId.set('inputbar', inputbar);
const promptEl = makeNode('textarea');
promptEl.id = 'prompt';
byId.set('prompt', promptEl);
const sendBtn = makeNode('button');
sendBtn.id = 'sendbtn';
byId.set('sendbtn', sendBtn);
inputbar.append(promptEl, sendBtn);
chatWrap.appendChild(inputbar);

const calls = [];
const sandbox = {
  console,
  window: {},
  busy: true,
  attachments: [],
  document: {
    readyState: 'complete',
    documentElement: { lang: 'el' },
    getElementById(id) { return byId.get(id) || null; },
    createElement(tag) { return makeNode(tag); },
    addEventListener() {},
  },
};
sandbox.window = sandbox;
sandbox.send = async () => { calls.push({ origSend: true }); };
sandbox.api = async (url, body) => {
  calls.push({ url, body: JSON.parse(JSON.stringify(body || {})) });
  if (url === '/api/send') {
    return { ok: true, queued: true, queued_messages: [{ id: 'q1', text: body.text }] };
  }
  if (url === '/api/queue/clear') {
    return { ok: true, cleared: 1, queued_messages: [] };
  }
  return { ok: true };
};

vm.runInNewContext(src, sandbox, { filename: 'msg_queue.js' });

(async () => {
  assert.ok(byId.get('msg-queue-bar'), 'Queue bar must mount');
  assert.ok(byId.get('steerbtn'), 'Steer button must mount');

  // While busy, send() queues instead of calling origSend
  promptEl.value = 'next task';
  await sandbox.send();
  assert.strictEqual(calls[0].url, '/api/send');
  assert.strictEqual(calls[0].body.text, 'next task');
  assert.strictEqual(promptEl.value, '');
  assert.strictEqual(byId.get('msg-queue-bar').style.display, 'flex');

  // Clear queue hides the bar
  await byId.get('msg-queue-clear').onclick();
  assert.strictEqual(calls[1].url, '/api/queue/clear');
  assert.strictEqual(byId.get('msg-queue-bar').style.display, 'none');

  console.log('OK: msg_queue UI tests passed');
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
