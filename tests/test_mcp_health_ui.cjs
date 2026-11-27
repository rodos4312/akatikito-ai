const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const byId = new Map();
function makeEl(tag, id) {
  const attrs = {};
  const node = {
    tagName: String(tag || 'DIV').toUpperCase(), id: id || '', value: '', className: '', textContent: '',
    style: { cssText: '' }, children: [], parentNode: null, onclick: null,
    setAttribute(k, v) { attrs[k] = String(v); },
    getAttribute(k) { return attrs[k]; },
    appendChild(c) { c.parentNode = this; this.children.push(c); return c; },
    append(...items) { items.forEach(c => this.appendChild(c)); },
    querySelector(sel) {
      const cls = sel.startsWith('.') ? sel.slice(1) : '';
      return this.children.find(c => (c.className || '').split(/\s+/).includes(cls)) || null;
    },
  };
  if (id) byId.set(id, node);
  return node;
}

const panel = makeEl('div', 'mcp-servers');
const apiCalls = [];
const notices = [];
const sandbox = {
  console, setTimeout, queueMicrotask: fn => fn(),
  document: { readyState: 'complete', getElementById: id => byId.get(id) || null, createElement: t => makeEl(t, '') },
  renderDynamicMcpList: () => {},
  api: async (ep, body) => { apiCalls.push({ ep, body }); return { ok: true, health: { state: 'healthy' } }; },
  showNotice: (k, t) => notices.push({ k, t }),
  poll: async () => {},
};
sandbox.window = sandbox;
vm.createContext(sandbox);
const src = fs.readFileSync(path.resolve(__dirname, '..', 'akatikito', 'ui', 'mcp_health.js'), 'utf8');
vm.runInContext(src, sandbox, { filename: 'mcp_health.js' });

assert.equal(/\binnerHTML\b/.test(src), false, 'mcp_health.js must never use innerHTML (XSS guard)');

const H = sandbox.AkatikitoMcpHealth;
assert.match(H.healthBadge({ state: 'healthy', latencyMs: 12 }, true).text, /Υγιής · 12 ms/);
assert.match(H.healthBadge({ state: 'needs_reapproval' }, false).text, /νέα έγκριση/);
assert.match(H.healthBadge({ state: 'auth_expired' }, true).text, /πιστοποίηση/);
assert.match(H.healthBadge(null, true).text, /Συνδεδεμένος/);
assert.match(H.healthBadge(null, false).text, /Αποσυνδεδεμένος/);

const cardA = makeEl('div', ''), cardB = makeEl('div', ''), cardC = makeEl('div', ''), cardD = makeEl('div', '');
panel.append(cardA, cardB, cardC, cardD);
const evil = '<img src=x onerror=alert(1)>';
sandbox.renderDynamicMcpList({
  configured: ['live', 'dead', 'idle', evil],
  connected: ['live'],
  configs: {
    live: { approved: true, resourcesSupported: true, resourceCount: 3, health: { state: 'healthy', latencyMs: 7 } },
    dead: { approved: true, health: { state: 'disconnected', lastError: 'boom' } },
    idle: { approved: true },
    [evil]: { approved: false, health: { state: 'needs_reapproval', lastError: '<script>x()</script>' } },
  },
});

const rowA = cardA.querySelector('.mcp-health-row'), rowB = cardB.querySelector('.mcp-health-row');
assert.ok(rowA && rowB, 'connected and unhealthy servers get a health row');
assert.equal(cardC.querySelector('.mcp-health-row'), null, 'idle never-checked servers get no row');
assert.match(rowA.children[0].textContent, /💚 Υγιής · 7 ms · 📚 3 resources/);
assert.equal(rowA.children[1].textContent, '🩺 Έλεγχος');
assert.equal(rowB.children[1].textContent, '🔄 Επανασύνδεση');
assert.equal(rowB.children[0].getAttribute('title'), 'boom');
const rowD = cardD.querySelector('.mcp-health-row');
assert.ok(rowD && rowD.children.length === 1, 'unapproved server has no reconnect button (needs owner approval)');
assert.equal(rowD.children[0].getAttribute('title'), '<script>x()</script>');
assert.equal(rowD.innerHTML, undefined);

(async () => {
  await rowA.children[1].onclick();
  await rowB.children[1].onclick();
  assert.deepEqual(JSON.parse(JSON.stringify(apiCalls[0])), { ep: '/api/mcp/health', body: { name: 'live', reconnect: true } });
  assert.equal(apiCalls[1].body.name, 'dead');
  assert.equal(notices.length, 2);
  console.log('OK: test_mcp_health_ui.cjs passed');
})().catch(err => { console.error(err); process.exit(1); });
