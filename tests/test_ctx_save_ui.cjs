const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

function makeEl(id, initial = "") {
  const listeners = {};
  return {
    id,
    value: initial,
    dataset: {},
    className: "",
    type: "",
    textContent: "",
    parentNode: null,
    addEventListener(ev, fn) { (listeners[ev] = listeners[ev] || []).push(fn); },
    trigger(ev) { for (const fn of (listeners[ev] || [])) fn(); },
  };
}

const byId = {
  ctx_cap: makeEl("ctx_cap", "50"),
  max_steps: makeEl("max_steps", "50"),
  verify: makeEl("verify", ""),
};
const inserted = [];
const connectBtn = {
  parentNode: {
    insertBefore(node) {
      inserted.push(node);
      byId[node.id] = node;
    },
  },
};

const apiCalls = [];
const notices = [];
const ctx = {
  window: {},
  document: {
    readyState: "complete",
    getElementById(id) { return byId[id] || null; },
    querySelector(sel) { return sel.includes("connect()") ? connectBtn : null; },
    createElement() { return makeEl("", ""); },
  },
  api: async (url, payload) => {
    apiCalls.push({ url, payload });
    return { ok: true, auto_compact_threshold: payload.auto_compact_threshold };
  },
  showNotice: (kind, msg) => notices.push({ kind, msg }),
};
ctx.window = ctx;

const src = fs.readFileSync(path.join(__dirname, "..", "akatikito", "ui", "ctx_save.js"), "utf8");
vm.runInNewContext(src, ctx);

// 1. Button injected next to connect()
assert.strictEqual(inserted.length, 1);
assert.strictEqual(inserted[0].id, "btn-quick-save");
assert.ok(inserted[0].textContent.includes("Αποθήκευση"));

// 2. Typing sets dirty flag so async loadProviders won't overwrite
assert.strictEqual(ctx.ctxIsDirty("ctx_cap"), false);
byId.ctx_cap.value = "35";
byId.ctx_cap.trigger("input");
assert.strictEqual(ctx.ctxIsDirty("ctx_cap"), true);

// 3. Clicking save posts /api/settings/save with percentage (0.35), NOT bytes
(async () => {
  await ctx.saveQuickSettings();
  assert.strictEqual(apiCalls.length, 1);
  assert.strictEqual(apiCalls[0].url, "/api/settings/save");
  assert.strictEqual(apiCalls[0].payload.auto_compact_threshold, 0.35);
  assert.strictEqual("context_active_max_bytes" in apiCalls[0].payload, false);
  assert.strictEqual("max_steps" in apiCalls[0].payload, false);
  assert.strictEqual(byId.ctx_cap.value, 35);
  assert.strictEqual(ctx.ctxIsDirty("ctx_cap"), false);
  assert.strictEqual(notices[0].kind, "ok");

  // 4. Value 0 sends auto_compact_threshold: 0 (disabled)
  byId.ctx_cap.value = "0";
  await ctx.saveQuickSettings();
  assert.strictEqual(apiCalls[1].payload.auto_compact_threshold, 0);
  console.log("ctx_save UI test OK");
})().catch((err) => { console.error(err); process.exit(1); });
