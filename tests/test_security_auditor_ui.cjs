'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const srcPath = path.join(__dirname, '..', 'akatikito', 'ui', 'security_auditor.js');
const src = fs.readFileSync(srcPath, 'utf8');

assert.strictEqual(/\binnerHTML\b/.test(src), false, 'security_auditor.js must not use innerHTML');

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
    disabled: false,
    classList: { _s: new Set(), add(c) { this._s.add(c); }, remove(c) { this._s.delete(c); } },
    setAttribute(k, v) { this.attrs[k] = String(v); if (k === 'id') { this.id = String(v); byId.set(this.id, this); } },
    appendChild(c) { c.parentNode = this; this.children.push(c); return c; },
    append(...items) { for (const it of items) this.appendChild(it); },
    replaceChildren(...items) { this.children = []; for (const it of items) this.appendChild(it); },
  };
}

const toolsList = makeNode('div');
toolsList.id = 'md-plugin-tools-list';
byId.set('md-plugin-tools-list', toolsList);
const mdDetail = makeNode('div');
const calls = [];

const sandbox = {
  console,
  window: {},
  document: {
    readyState: 'complete',
    documentElement: { lang: 'el' },
    getElementById(id) { return byId.get(id) || null; },
    querySelector(sel) { return sel === '#view-plugins .md-detail' ? mdDetail : null; },
    createElement(tag) { return makeNode(tag); },
    addEventListener() {},
  },
};
sandbox.window = sandbox;
sandbox.selectPluginPane = () => {};
sandbox.api = async (url, body) => {
  calls.push({ url, body: JSON.parse(JSON.stringify(body || {})) });
  return { ok: true, files_scanned: 5, total: 0, counts: {}, findings: [] };
};

vm.runInNewContext(src, sandbox, { filename: 'security_auditor.js' });

(async () => {
  assert.ok(byId.get('plg-nav-security-auditor'), 'Security Auditor nav button must mount');
  assert.ok(byId.get('plg-pane-security-auditor'), 'Security Auditor pane must mount');
  await sandbox.SecurityAuditorUI.runAudit('code');
  assert.strictEqual(calls[0].url, '/api/security-audit');
  assert.strictEqual(calls[0].body.kind, 'code');
  assert.ok(byId.get('sec-results'), 'Results box must render');
  console.log('OK: security_auditor UI tests passed');
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
