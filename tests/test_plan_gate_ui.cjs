'use strict';
// Μπάρα «Σχέδιο πρώτα»: εμφανίζεται μόνο όταν ο agent περιμένει έγκριση και δεν δουλεύει,
// δεν έχει timeout ή προεπιλογή, και το «Έγκριση» στέλνει το κείμενο που αναγνωρίζει ο server.

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const src = fs.readFileSync(path.join(__dirname, '..', 'akatikito', 'ui', 'plan_gate.js'), 'utf8');
assert.strictEqual(/\binnerHTML\b/.test(src), false, 'plan_gate.js must not use innerHTML');
assert.strictEqual(/setTimeout|setInterval/.test(src), false, 'the approval bar must never act on its own');

function node(tag) {
  return {
    tagName: tag.toUpperCase(), className: '', textContent: '', type: '', placeholder: '', attrs: {},
    children: [], parentNode: null, listeners: {},
    setAttribute(k, v) { this.attrs[k] = String(v); },
    addEventListener(k, fn) { this.listeners[k] = fn; },
    appendChild(c) {
      if (c.parentNode) c.parentNode.children = c.parentNode.children.filter(x => x !== c);
      c.parentNode = this; this.children.push(c); return c;
    },
    append(...items) { items.forEach(i => this.appendChild(i)); },
    remove() { if (this.parentNode) this.parentNode.children = this.parentNode.children.filter(x => x !== this); this.parentNode = null; },
    get lastElementChild() { return this.children[this.children.length - 1] || null; },
    focus() { this.focused = true; },
  };
}

const chat = node('div');
const prompt = node('textarea');
const sent = [];
const win = {
  document: {
    createElement: node,
    getElementById: id => ({ chat, prompt })[id] || null,
  },
  send() { sent.push(prompt.value); },
};
vm.runInNewContext(src, { window: win });
const PlanGate = win.PlanGate;

PlanGate.sync({ plan_pending: true, busy: true });
assert.strictEqual(chat.children.length, 0, 'no bar while the agent is still working');

PlanGate.sync({ plan_pending: true, busy: false });
assert.strictEqual(chat.children.length, 1, 'bar appears after the answer is complete');
const bar = chat.children[0];

const msg = node('div');
chat.appendChild(msg);
PlanGate.sync({ plan_pending: true, busy: false });
assert.strictEqual(chat.lastElementChild, bar, 'bar stays under the latest message');
assert.strictEqual(chat.children.length, 2);

const buttons = bar.children[1].children;
assert.strictEqual(buttons.length, 3);
buttons[1].listeners.click();
assert.ok(prompt.focused, '«Θέλω αλλαγές» focuses the prompt without sending');
assert.deepStrictEqual(sent, []);

buttons[0].listeners.click();
assert.deepStrictEqual(sent, [PlanGate.APPROVE]);
assert.strictEqual(chat.children.includes(bar), false, 'bar goes away once approved');

PlanGate.sync({ plan_pending: false, busy: false });
assert.strictEqual(chat.children.length, 1);
// keepStream: ένα ενδιάμεσο μήνυμα που υπάρχει ήδη στην οθόνη δεν ξαναπροστίθεται (replay/transcript)
chat.querySelectorAll = (sel) => chat.children.filter((c) => sel === '.msg.assistant' && /msg/.test(c.className) && /assistant/.test(c.className));
win.clearStream = () => {};
win.addMsg = (role, text) => { const d = node('div'); d.className = 'msg ' + role; d.dataset = { key: role + '|' + String(text).trim() }; d.classList = { add() {} }; chat.appendChild(d); return d; };
const before = chat.children.length;
PlanGate.keepStream({ text: 'Found it: the tabs', model: 'm' });
assert.strictEqual(chat.children.length, before + 1, 'first interim text is kept');
PlanGate.keepStream({ text: 'Found it: the tabs', model: 'm' });
assert.strictEqual(chat.children.length, before + 1, 'the same interim text is not shown twice');

console.log('test_plan_gate_ui: ok');
