const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function makeEl(tag, id) {
  const attrs = {};
  const node = {
    tagName: String(tag || 'DIV').toUpperCase(),
    id: id || '',
    value: '',
    checked: false,
    className: '',
    textContent: '',
    style: { cssText: '', display: '' },
    children: [],
    parentNode: null,
    onclick: null,
    onchange: null,
    setAttribute(k, v) {
      attrs[k] = String(v);
      if (k === 'id') this.id = String(v);
      if (k === 'value') this.value = String(v);
    },
    getAttribute(k) { return attrs[k]; },
    appendChild(child) {
      child.parentNode = this;
      this.children.push(child);
      if (child.id) byId.set(child.id, child);
      return child;
    },
    append(...items) { items.forEach(c => this.appendChild(c)); },
    querySelector(sel) {
      if (sel.startsWith('.')) {
        const cls = sel.slice(1);
        return this.children.find(c => (c.className || '').split(/\s+/).includes(cls)) || null;
      }
      return null;
    },
    get previousElementSibling() {
      if (!this.parentNode) return null;
      const idx = this.parentNode.children.indexOf(this);
      return idx > 0 ? this.parentNode.children[idx - 1] : null;
    },
  };
  if (id) byId.set(id, node);
  return node;
}

const byId = new Map();
const presetSel = makeEl('select', 'mcp-preset');
const nameEl = makeEl('input', 'mcp-name');
const trEl = makeEl('select', 'mcp-transport');
const cmdEl = makeEl('input', 'mcp-command');
const argsEl = makeEl('input', 'mcp-args');
const urlEl = makeEl('input', 'mcp-url');
const roEl = makeEl('input', 'mcp-readonly');
const envEl = makeEl('textarea', 'mcp-env');
const acEl = makeEl('input', 'mcp-autoconnect');
const httpFields = makeEl('div', 'mcp-http-fields');
httpFields.append(
  makeEl('label', ''),
  urlEl,
  makeEl('label', ''),
  makeEl('textarea', 'mcp-headers'),
);
const serversPanel = makeEl('div', 'mcp-servers');

const apiCalls = [];
const notices = [];
const sandbox = {
  console,
  setTimeout,
  queueMicrotask: fn => fn(),
  document: {
    readyState: 'complete',
    getElementById: id => byId.get(id) || null,
    createElement: tag => makeEl(tag, ''),
  },
  applyMcpPreset: () => {},
  editMcpServer: () => {},
  onMcpTransport: () => {},
  toggleMcpForm: () => {},
  parseMcpArgs: raw => raw.split(/\s+/).filter(Boolean),
  parseKeyValLines: (raw, sep) => {
    const out = {};
    for (const line of String(raw || '').split('\n')) {
      const i = line.indexOf(sep);
      if (i > 0) out[line.slice(0, i).trim()] = line.slice(i + sep.length).trim();
    }
    return out;
  },
  renderDynamicMcpList: () => {},
  api: async (ep, body) => { apiCalls.push({ ep, body }); return { ok: true }; },
  showNotice: (kind, text) => notices.push({ kind, text }),
  poll: async () => {},
  confirm: () => true,
};
sandbox.window = sandbox;
vm.createContext(sandbox);

const src = fs.readFileSync(path.resolve(__dirname, '..', 'akatikito', 'ui', 'mcp_oauth.js'), 'utf8');
vm.runInContext(src, sandbox, { filename: 'mcp_oauth.js' });

// 1. Presets & auth selector injected
assert.equal(presetSel.children.length, 4, 'Expected 4 OAuth presets');
assert.ok(byId.get('mcp-auth-mode'), 'Expected #mcp-auth-mode select');
assert.ok(byId.get('mcp-oauth-box'), 'Expected #mcp-oauth-box');
assert.ok(byId.get('mcp-headers-box'), 'Expected #mcp-headers-box');

// 2. Selecting Notion OAuth preset populates HTTP + OAuth mode cleanly
sandbox.applyMcpPreset('notion-oauth');
assert.equal(nameEl.value, 'notion-cloud');
assert.equal(trEl.value, 'http');
assert.equal(urlEl.value, 'https://mcp.notion.com/mcp');
assert.equal(byId.get('mcp-auth-mode').value, 'oauth');
assert.equal(byId.get('mcp-oauth-box').style.display, 'flex');
assert.equal(byId.get('mcp-headers-box').style.display, 'none');

// 3. Saving OAuth server posts authMode='oauth' + oauth config without headers
byId.get('mcp-oauth-client-id').value = 'my-client-1';
byId.get('mcp-oauth-scopes').value = 'read write';
byId.get('mcp-headers').value = 'Authorization: Bearer should-not-send';
acEl.checked = true;

(async () => {
  await sandbox.saveMcpServer();
  assert.equal(apiCalls.length, 1);
  assert.equal(apiCalls[0].ep, '/api/mcp/save');
  assert.equal(apiCalls[0].body.name, 'notion-cloud');
  assert.equal(apiCalls[0].body.config.authMode, 'oauth');
  assert.deepEqual(JSON.parse(JSON.stringify(apiCalls[0].body.config.oauth)), { clientId: 'my-client-1', scopes: 'read write' });
  assert.deepEqual(JSON.parse(JSON.stringify(apiCalls[0].body.config.headers)), {});

  // 4. Card enhancement renders OAuth badge + Login/Logout buttons
  const card1 = makeEl('div', '');
  const card2 = makeEl('div', '');
  serversPanel.append(card1, card2);
  const mcpState = {
    configured: ['notion-cloud', 'linear'],
    configs: {
      'notion-cloud': { authMode: 'oauth', oauthStatus: { authorized: true, expired: false, hasRefresh: true } },
      'linear': { authMode: 'oauth', oauthStatus: { authorized: false, expired: false, hasRefresh: false } },
    },
  };
  sandbox.renderDynamicMcpList(mcpState);
  const row1 = card1.querySelector('.mcp-oauth-row');
  const row2 = card2.querySelector('.mcp-oauth-row');
  assert.ok(row1 && row2, 'Both OAuth cards must be enhanced');
  assert.match(row1.children[0].textContent, /OAuth 2\.1 ενεργό/);
  assert.equal(row1.children.length, 3, 'Authorized card has badge + reconnect + logout');
  assert.match(row2.children[0].textContent, /απαιτείται σύνδεση/);
  assert.equal(row2.children.length, 2, 'Unauthorized card has badge + login');

  // Trigger login & logout buttons
  await row2.children[1].onclick();
  await row1.children[2].onclick();
  assert.equal(apiCalls[1].ep, '/api/mcp/oauth/login');
  assert.equal(apiCalls[1].body.name, 'linear');
  assert.equal(apiCalls[2].ep, '/api/mcp/oauth/logout');
  assert.equal(apiCalls[2].body.name, 'notion-cloud');

  // 5. Adversarial UI security check: zero innerHTML usage in mcp_oauth.js & safe textContent rendering
  assert.equal(/\binnerHTML\b/.test(src), false, 'mcp_oauth.js must never use innerHTML (XSS guard)');
  const xssCard = makeEl('div', '');
  serversPanel.children = [xssCard];
  sandbox.renderDynamicMcpList({
    configured: ['<img src=x onerror=alert(1)>'],
    configs: {
      '<img src=x onerror=alert(1)>': {
        authMode: 'oauth',
        oauthStatus: { authorized: true, expired: true, hasRefresh: false, issuer: '<script>evil()</script>' },
      },
    },
  });
  const xssRow = xssCard.querySelector('.mcp-oauth-row');
  assert.ok(xssRow, 'XSS test card enhanced cleanly');
  assert.equal(xssRow.innerHTML, undefined, 'No innerHTML property mutated');

  console.log('OK: test_mcp_oauth_ui.cjs passed');
})().catch(err => { console.error(err); process.exit(1); });
