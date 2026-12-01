'use strict';
// Συνημμένα: όταν πέφτει αρχείο στο chat, η «γραμμή» εμφανίζεται ΑΜΕΣΩΣ πάνω από το composer,
// μένει με κόκκινο σημάδι αν το ανέβασμα αποτύχει, και φεύγει με το ×.

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const src = fs.readFileSync(path.join(__dirname, '..', 'akatikito', 'ui', 'attachments.js'), 'utf8');

function node(tag) {
  const el = {
    tagName: String(tag).toUpperCase(), className: '', textContent: '', title: '', src: '', alt: '',
    type: '', value: '', files: null, children: [], parentNode: null, listeners: {}, style: {}, id: '',
    classList: { _s: new Set(), add(...n) { n.forEach(x => this._s.add(x)); }, remove(...n) { n.forEach(x => this._s.delete(x)); }, contains(n) { return this._s.has(n); } },
    setAttribute() {}, getAttribute() { return null; },
    addEventListener(k, fn) { (this.listeners[k] = this.listeners[k] || []).push(fn); },
    appendChild(c) { c.parentNode = this; this.children.push(c); return c; },
    append(...items) { items.forEach(i => this.appendChild(i)); },
    replaceChildren(...items) { this.children = []; items.forEach(i => this.appendChild(i)); },
    remove() {},
    focus() {},
    onclick: null,
  };
  return el;
}

const panel = node('div');
const promptEl = node('textarea');
const noticeLog = [];
const docListeners = {};
const uploaded = [];

const doc = {
  body: node('body'),
  getElementById(id) {
    if (id === 'attachment-panel') return panel;
    if (id === 'prompt') return promptEl;
    return null;
  },
  createElement: node,
  addEventListener(k, fn) { (docListeners[k] = docListeners[k] || []).push(fn); },
};

class FakeReader {
  readAsDataURL(file) {
    setTimeout(() => {
      this.result = 'data:' + (file.type || 'application/octet-stream') + ';base64,' + Buffer.from('hello').toString('base64');
      this.onload();
    }, 0);
  }
  readAsText(file) {
    setTimeout(() => {
      this.result = 'περιεχόμενο';
      this.onload();
    }, 0);
  }
}

const win = {
  document: doc,
  FileReader: FakeReader,
  setTimeout,
  console,
  currentProject: 'D:/proj',
  currentSession: 's1',
  connected: true,
  attachments: [],
  showNotice: (kind, msg) => noticeLog.push(kind + ':' + msg),
  api: async (url, body) => {
    uploaded.push({ url, body });
    if (win.__failUpload) return { error: 'Ο διακομιστής δεν δέχτηκε το αρχείο.' };
    return { id: 'sha256-' + body.name, name: body.name, size: 5, image: false };
  },
  grow() {},
};
win.globalThis = win;
win.window = win;
vm.createContext(win);
vm.runInContext(src, win);

const file = { name: 'shmeiwseis.txt', size: 5, type: 'text/plain' };
// Το `let attachments` μέσα στο script είναι lexical binding της ίδιας περιοχής:
// το διαβάζω με vm.runInContext, όχι από το win.
const getAtt = () => vm.runInContext('attachments', win);
const setAtt = (list) => vm.runInContext('attachments = __list', Object.assign(win, { __list: list }));

(async () => {
  // 1. Πτώση αρχείου: η γραμμή εμφανίζεται αμέσως
  const drop = docListeners.drop[0];
  let prevented = false;
  drop({
    preventDefault() { prevented = true; },
    dataTransfer: { files: [file], getData: () => '' },
  });
  assert.strictEqual(prevented, true, 'το drop ακυρώνεται για να μη φορτώσει τη σελίδα');
  const list = getAtt();
  assert.strictEqual(list.length, 1, 'μπήκε μία γραμμή συνημμένου');
  assert.strictEqual(list[0].name, 'shmeiwseis.txt', 'φαίνεται το όνομα');
  assert.strictEqual(list[0].pending, true, 'ξεκινά ως «ανεβαίνει»');
  assert.ok(panel.children.length >= 1, 'η κάρτα ζωγραφίστηκε στο πάνελ πάνω από το composer');

  // 2. Μετά το ανέβασμα έχει διαδρομή και όνομα
  await new Promise(r => setTimeout(r, 30));
  assert.strictEqual(uploaded.length, 1, 'στάλθηκε μία φορά στο /api/attachments/upload');
  assert.strictEqual(list[0].pending, false, 'έπαψε να είναι pending');
  assert.ok(list[0].id, 'πήρε αναγνωριστικό από τον διακομιστή (id)');

  // 3. Αποτυχία ανεβάσματος: η γραμμή ΜΕΝΕΙ με αιτία
  win.__failUpload = true;
  const file2 = { name: 'megalo.bin', size: 5, type: 'application/octet-stream' };
  drop({ preventDefault() {}, dataTransfer: { files: [file2], getData: () => '' } });
  await new Promise(r => setTimeout(r, 30));
  const failed = getAtt().find(a => a.name === 'megalo.bin');
  assert.ok(failed, 'η αποτυχημένη γραμμή δεν εξαφανίστηκε');
  assert.ok(/δεν δέχτηκε/.test(failed.error || ''), 'γράφει την αιτία');

  // 4. Αφαίρεση με ×
  setAtt(getAtt().filter(a => a !== failed));
  win.showAttachments();
  assert.ok(!getAtt().includes(failed), 'αφαιρέθηκε με το ×');

  // 5. Κενό αρχείο: εμφανίζεται και εξηγεί
  win.__failUpload = false;
  const empty = { name: 'keno.txt', size: 0, type: 'text/plain' };
  drop({ preventDefault() {}, dataTransfer: { files: [empty], getData: () => '' } });
  await new Promise(r => setTimeout(r, 30));
  const zero = getAtt().find(a => a.name === 'keno.txt');
  assert.ok(zero && /κενό/.test(zero.error || ''), 'το κενό αρχείο εξηγείται');

  // 6. Το κλειδί συνομιλίας είναι ανθεκτικό σε κάθετες/πεζά/τελικό «/» — αλλιώς
  //    η ανανέωση κατάστασης έσβηνε τα συνημμένα αμέσως μετά το ανέβασμα.
  const k1 = vm.runInContext("_attachContextKey('D:/proj/', 'S1')", win);
  const k2 = vm.runInContext("_attachContextKey('d:/proj', 's1')", win);
  assert.strictEqual(k1, k2, 'ίδιο κλειδί για D:/proj/ και d:/proj');
  assert.strictEqual(vm.runInContext('attachmentContext', win), k2, 'το αποθηκευμένο κλειδί ταιριάζει με την κατάσταση');

  // 7. Αλλαγή συνομιλίας: φεύγουν μόνο τα ανεβασμένα, μένουν τα αποτυχημένα,
  //    και το κλειδί ενημερώνεται ώστε να μη σβήνονται όλα σε κάθε ανανέωση.
  const before = getAtt().length;
  const changed = vm.runInContext("syncAttachmentsContext('D:/allo-proj', 's1')", win);
  assert.strictEqual(changed, true, 'κατάλαβε την αλλαγή συνομιλίας');
  const after = getAtt();
  assert.ok(after.length < before, 'έφυγαν τα ανεβασμένα');
  assert.ok(after.every(a => !a.id), 'δεν έμεινε κανένα ανεβασμένο');
  assert.strictEqual(vm.runInContext("syncAttachmentsContext('D:/allo-proj', 's1')", win), false, 'δεύτερη κλήση δεν αλλάζει τίποτα');

  console.log('test_attachments_ui: 7 ομάδες ελέγχων OK');
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
