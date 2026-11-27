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
  return {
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
  if (url === '/api/disk-cleanup/scan' && body.scope === 'pc') {
    return {
      ok: true,
      total_cleanable_human: '12.5 MB',
      drives: [
        { drive: 'C:\\', pct: 80.5, free_human: '100 GB', total_human: '500 GB' },
        { drive: 'D:\\', pct: 45.0, free_human: '550 GB', total_human: '1 TB' },
      ],
      history: { runs: 2, total_freed_human: '2.1 GB' },
      categories: [
        { id: 'win_temp', group: 'pc', title_el: 'Temp', title_en: 'Temp', desc_el: 'd', desc_en: 'd', files: 4, bytes: 10000, size_human: '9.8 KB', cleanable: true, preview: ['C:\\Temp\\a.tmp'] },
        { id: 'recycle_bin', group: 'pc', title_el: 'Bin', title_en: 'Bin', desc_el: 'd', desc_en: 'd', files: 2, bytes: 20000, size_human: '19.5 KB', cleanable: true, confirm_extra: true },
      ],
      large_files: [],
    };
  }
  if (url === '/api/disk-cleanup/scan' && body.scope === 'akatikito') {
    return {
      ok: true,
      total_cleanable_human: '500 B',
      categories: [
        { id: 'akatikito_temp', group: 'akatikito', title_el: 'ATemp', title_en: 'ATemp', desc_el: 'd', desc_en: 'd', files: 1, bytes: 500, size_human: '500 B', cleanable: true },
      ],
      large_files: [],
    };
  }
  if (url === '/api/disk-cleanup/clean') {
    return { ok: true, deleted_total: 4, freed_human: '9.8 KB', skipped_total: 0 };
  }
  return { ok: false };
};

vm.runInNewContext(src, sandbox, { filename: 'disk_cleanup.js' });

(async () => {
  assert.ok(byId.get('plg-sec-plugin-tools'), 'Plugin Tools section must mount');
  assert.ok(byId.get('plg-nav-pc-clean'), 'PC Disk Clean nav button must mount');
  assert.ok(byId.get('plg-nav-akatikito-clean'), 'Akatikito Clean nav button must mount');
  assert.ok(byId.get('plg-pane-pc-clean'), 'PC Disk Clean pane must mount');
  assert.ok(byId.get('plg-pane-akatikito-clean'), 'Akatikito Clean pane must mount');

  // Clean buttons disabled before scan
  assert.strictEqual(byId.get('dc-clean-btn-pc-clean').disabled, true);
  assert.strictEqual(byId.get('dc-clean-btn-akatikito-clean').disabled, true);

  // Scan PC only
  await sandbox.DiskCleanupUI.runScan('pc-clean');
  assert.strictEqual(calls[0].url, '/api/disk-cleanup/scan');
  assert.strictEqual(calls[0].body.scope, 'pc');
  assert.ok(byId.get('dc-drives-grid'), 'Drive cards grid must render');
  assert.ok(byId.get('dc-history-pc-clean'), 'History badge must render');
  assert.strictEqual(sandbox.DiskCleanupUI._states['pc-clean'].selected.has('win_temp'), true);
  assert.strictEqual(sandbox.DiskCleanupUI._states['pc-clean'].selected.has('recycle_bin'), false);

  // Select none / select safe buttons
  byId.get('dc-sel-none-pc-clean').onclick();
  assert.strictEqual(sandbox.DiskCleanupUI._states['pc-clean'].selected.size, 0);
  byId.get('dc-sel-all-pc-clean').onclick();
  assert.strictEqual(sandbox.DiskCleanupUI._states['pc-clean'].selected.has('win_temp'), true);
  assert.strictEqual(sandbox.DiskCleanupUI._states['pc-clean'].selected.has('recycle_bin'), false);

  // 2-step confirmation for PC clean
  byId.get('dc-clean-btn-pc-clean').onclick();
  assert.strictEqual(calls.length, 1);
  assert.ok(byId.get('dc-confirm-bar-pc-clean'), '2-step confirmation bar must appear');
  await byId.get('dc-confirm-go-pc-clean').onclick();
  assert.strictEqual(calls[1].url, '/api/disk-cleanup/clean');
  assert.strictEqual(calls[1].body.confirm, true);
  assert.deepStrictEqual(calls[1].body.categories, ['win_temp']);

  // Scan Akatikito independently
  await sandbox.DiskCleanupUI.runScan('akatikito-clean');
  assert.strictEqual(calls[3].url, '/api/disk-cleanup/scan');
  assert.strictEqual(calls[3].body.scope, 'akatikito');
  assert.strictEqual(sandbox.DiskCleanupUI._states['akatikito-clean'].selected.has('akatikito_temp'), true);

  // Clicking D:\ drive card re-scans with drive: 'D:\'
  assert.ok(byId.get('dc-drive-d'), 'D:\\ drive button must mount');
  await byId.get('dc-drive-d').onclick();
  const lastDriveCall = calls[calls.length - 1];
  assert.strictEqual(lastDriveCall.url, '/api/disk-cleanup/scan');
  assert.strictEqual(lastDriveCall.body.drive, 'D:\\');

  console.log('OK: separate PC Disk Clean & Akatikito Clean UI tests passed');
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
