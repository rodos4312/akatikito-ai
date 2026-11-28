'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const srcPath = path.join(__dirname, '..', 'akatikito', 'ui', 'live_preview.js');
const src = fs.readFileSync(srcPath, 'utf8');

assert.strictEqual(/\binnerHTML\b/.test(src), false, 'live_preview.js must not use innerHTML');

const byId = new Map();
function makeNode(tag) {
  return {
    tagName: String(tag || 'div').toUpperCase(),
    id: '',
    className: '',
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
    remove() { if (this.id) byId.delete(this.id); },
  };
}

const bodyEl = makeNode('body');
const inputbar = makeNode('div');
inputbar.id = 'inputbar';
byId.set('inputbar', inputbar);
bodyEl.appendChild(inputbar);

const sandbox = {
  console,
  document: {
    readyState: 'complete',
    body: bodyEl,
    getElementById(id) { return byId.get(id) || null; },
    createElement(tag) { return makeNode(tag); },
    addEventListener() {},
  },
  updateBadges() {},
  addMsg(_role, text) {
    const n = makeNode('div');
    n.textContent = text;
    return n;
  },
};
sandbox.globalThis = sandbox;

vm.runInNewContext(src, sandbox, { filename: 'live_preview.js' });

// 1. Preview pill appears for index.html and opens Desktop/Mobile overlay
sandbox.updateBadges({ files: [{ path: 'souvlatzidiko/index.html', action: 'νέο' }] });
const openBtn = byId.get('live-preview-open-btn');
assert.ok(openBtn, 'Preview pill must appear when index.html is in files');
openBtn.onclick();

const frame = byId.get('live-preview-frame');
assert.ok(frame, 'Live preview iframe must open');
assert.ok(frame.attrs.src.startsWith('/preview/souvlatzidiko/index.html'));
assert.strictEqual(frame.style.width, '100%');

// Toggle to Mobile 390x844
const hdr = byId.get('live-preview-overlay').children[0];
const mobBtn = hdr.children[2];
mobBtn.onclick();
assert.strictEqual(frame.style.width, '390px');
assert.strictEqual(frame.style.height, '844px');

// 2. Inline screenshot card attaches to assistant messages referencing local PNG
const msgNode = sandbox.addMsg('assistant', 'Έτοιμο! Δες το screenshot: `souvlatzidiko/preview.png`');
assert.strictEqual(msgNode.children.length, 1, 'Inline screenshot gallery should attach');
assert.strictEqual(msgNode.children[0].children[0].children[0].attrs.src, '/preview/souvlatzidiko/preview.png');

console.log('OK: live_preview UI tests passed');
