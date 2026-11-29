const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

function makeEl(tag, id = "") {
  const listeners = {};
  const el = {
    tagName: tag.toUpperCase(),
    id,
    className: "",
    type: "",
    textContent: "",
    dataset: {},
    style: {},
    children: [],
    appendChild(child) {
      this.children.push(child);
      if (child.id) byId[child.id] = child;
      return child;
    },
    replaceChildren(...nodes) {
      this.children = [];
      for (const n of nodes) this.appendChild(n);
    },
    addEventListener(ev, fn) { (listeners[ev] = listeners[ev] || []).push(fn); },
    trigger(ev) { for (const fn of (listeners[ev] || [])) fn(); },
  };
  return el;
}

const byId = {
  "set-pane-security": makeEl("div", "set-pane-security"),
  "set-nav-security": makeEl("button", "set-nav-security"),
};

let serverItems = [
  { hash: "a1b2c3d4", command: "pytest -q", at: 1700000000 },
  { hash: "e5f6a7b8", command: "git status", at: 1700000100 },
];
const apiCalls = [];
const notices = [];

const ctx = {
  window: {},
  Date,
  document: {
    readyState: "complete",
    getElementById(id) { return byId[id] || null; },
    createElement(tag) { return makeEl(tag); },
  },
  api: async (url, payload) => {
    apiCalls.push({ url, payload });
    if (url === "/api/approvals/allowed") return { items: [...serverItems] };
    if (url === "/api/approvals/revoke") {
      serverItems = serverItems.filter((x) => !x.hash.startsWith(payload.hash));
      return { ok: true, remaining: serverItems.length };
    }
    if (url === "/api/approvals/revoke_all") {
      const removed = serverItems.length;
      serverItems = [];
      return { ok: true, removed };
    }
    return { error: "unknown" };
  },
  showNotice: (kind, msg) => notices.push({ kind, msg }),
};
ctx.window = ctx;

const src = fs.readFileSync(path.join(__dirname, "..", "akatikito", "ui", "approvals.js"), "utf8");
vm.runInNewContext(src, ctx);

(async () => {
  await ctx.loadAllowedApprovals();
  const list = byId["allowed-commands-list"];
  assert.strictEqual(list.children.length, 2);
  assert.strictEqual(list.children[0].children[0].children[0].textContent, "pytest -q");

  // Click revoke on first row
  const revokeBtn = list.children[0].children[1];
  assert.strictEqual(revokeBtn.textContent, "Ανάκληση");
  await ctx.revokeAllowedApproval("a1b2c3d4");
  assert.ok(apiCalls.some((c) => c.url === "/api/approvals/revoke" && c.payload.hash === "a1b2c3d4"));
  assert.strictEqual(list.children.length, 1);
  assert.strictEqual(notices[0].kind, "ok");

  // Revoke all -> empty state text
  await ctx.revokeAllApprovals();
  assert.strictEqual(list.children.length, 1);
  assert.strictEqual(list.children[0].textContent, "Καμία μόνιμη έγκριση");
  console.log("approvals UI test OK");
})().catch((err) => { console.error(err); process.exit(1); });
