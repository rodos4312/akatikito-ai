'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const srcPath = path.join(__dirname, '..', 'akatikito', 'ui', 'disk_cleanup.js');
const src = fs.readFileSync(srcPath, 'utf8');

// XSS guard: never use raw HTML string injection
assert.strictEqual(/\binnerHTML\b/.test(src), false, 'disk_cleanup.js must not use innerHTML');

function makeNode(tag) {
  const n = {
    tagName: String(tag || 'div').toUpperCase(),
    id: '',
    className: '',
    textContent: '',
    style: {},
    attrs: {},
    children: [],
    parentNode: null,
    checked: false,
    disabled: false,
    classList: {
      _set: new Set(),
      add(c) { this._set.add(c); },
      remove(c) { this._set.delete(c); },
      contains(c) { return this._set.has(c); },
    },
    setAttribute(k, v) {
      this.attrs[k] = String(v);
      if (k === 'id') { this.id = String(v); byId.set(this.id, this); }
    },
    appendChild(child) {
      child.parentNode = this;
      this.children.push(child);
      return child;
    },
    append(...items) {
      for (const it of items) this.appendChild(it);
    },
    insertBefore(child, ref) {
      child.parentNode = this;
      const idx = this.children.indexOf(ref);
      if (idx >= 0) this.children.splice(idx, 0, child);
      else this.children.push(child);
      return child;
    },
    replaceChildren(...items) {
      this.children = [];
      for (const it of items) this.appendChild(it);
    },
  };
  return n;
}

const byId = new Map();
const pluginsList = makeNode('div');
pluginsList.id = 'plugins-md-list';
byId.set('plugins-md-list', pluginsList);

const mcpSec = makeNode('div');
const mcpList = makeNode('div');
mcpList.id = 'md-mcp-list';
byId.set('md-mcp-list', mcpList);
pluginsList.append(mcpSec, mcpList);
mcpList.previousElementSibling = mcpSec;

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
sandbox.filterPluginsMasterList = () => {};
sandbox.api = async (url, body) => {
  calls.push({ url, body: JSON.parse(JSON.stringify(body || {})) });
  if (url === '/api/disk-cleanup/scan') {
    return {
      ok: true,
      total_cleanable_human: '12.5 MB',
      categories: [
        { id: 'win_temp', group: 'pc', title_el: 'Temp', title_en: 'Temp', desc_el: 'd', desc_en: 'd', files: 4, bytes: 10000, size_human: '9.8 KB', cleanable: true },
        { id: 'recycle_bin', group: 'pc', title_el: 'Bin', title_en: 'Bin', desc_el: 'd', desc_en: 'd', files: 2, bytes: 20000, size_human: '19.5 KB', cleanable: true, confirm_extra: true },
        { id: 'akatikito_temp', group: 'akatikito', title_el: 'ATemp', title_en: 'ATemp', desc_el: 'd', desc_en: 'd', files: 1, bytes: 500, size_human: '500 B', cleanable: true },
      ],
      large_files: [],
    };
  }
  if (url === '/api/disk-cleanup/clean') {
    return { ok: true, deleted_total: 5, freed_human: '10.3 KB', skipped_total: 0 };
  }
  return { ok: false };
};

vm.runInNewContext(src, sandbox, { filename: 'disk_cleanup.js' });

(async () => {
  assert.ok(byId.get('plg-sec-plugin-tools'), 'Plugin Tools section must mount');
  assert.ok(byId.get('plg-nav-disk-cleanup'), 'Disk Cleanup nav button must mount');
  assert.ok(byId.get('plg-pane-disk-cleanup'), 'Disk Cleanup detail pane must mount');

  // Clean button disabled before scan
  assert.strictEqual(byId.get('dc-clean-btn').disabled, true);

  // Trigger scan
  await sandbox.DiskCleanupUI.runScan();
  assert.strictEqual(calls[0].url, '/api/disk-cleanup/scan');
  // win_temp & akatikito_temp auto-selected, recycle_bin NOT auto-selected (confirm_extra)
  assert.strictEqual(sandbox.DiskCleanupUI._state.selected.has('win_temp'), true);
  assert.strictEqual(sandbox.DiskCleanupUI._state.selected.has('akatikito_temp'), true);
  assert.strictEqual(sandbox.DiskCleanupUI._state.selected.has('recycle_bin'), false);

  // Clicking Clean opens 2-step confirmation bar (does NOT call clean API yet)
  byId.get('dc-clean-btn').onclick();
  assert.strictEqual(calls.length, 1);
  assert.ok(byId.get('dc-confirm-bar'), '2-step confirmation bar must appear');

  // Confirming executes clean with confirm: true and re-scans
  await byId.get('dc-confirm-go').onclick();
  assert.strictEqual(calls[1].url, '/api/disk-cleanup/clean');
  assert.strictEqual(calls[1].body.confirm, true);
  assert.deepStrictEqual(calls[1].body.categories.sort(), ['akatikito_temp', 'win_temp']);
  assert.strictEqual(calls[2].url, '/api/disk-cleanup/scan');
  console.log('OK: disk_cleanup UI tests passed');
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
