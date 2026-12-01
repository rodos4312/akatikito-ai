/* TENDA COURIER — UI wiring tests (node _tenda_ui_test.js) — χειροποίητο DOM stub, χωρίς jsdom */
'use strict';

var pass = 0, fail = 0, fails = [];
function ok(cond, name, extra) {
  if (cond) pass++;
  else { fail++; fails.push(name + (extra ? ' :: ' + extra : '')); }
}

/* ---------- ελάχιστο DOM stub ---------- */
function makeEl(id, attrs) {
  var el = {
    id: id || '',
    _attrs: attrs || {},
    textContent: '',
    innerHTML: '',
    style: {},
    children: [],
    _handlers: {},
    classList: {
      _s: {},
      add: function (c) { this._s[c] = 1; },
      remove: function (c) { delete this._s[c]; },
      contains: function (c) { return !!this._s[c]; },
      toggle: function (c) { if (this._s[c]) delete this._s[c]; else this._s[c] = 1; }
    },
    getAttribute: function (a) {
      return Object.prototype.hasOwnProperty.call(this._attrs, a) ? this._attrs[a] : null;
    },
    setAttribute: function (a, v) { this._attrs[a] = v; },
    addEventListener: function (type, fn) {
      (this._handlers[type] = this._handlers[type] || []).push(fn);
    },
    removeEventListener: function () {},
    appendChild: function (c) { this.children.push(c); if (c) c.parentNode = this; return c; },
    removeChild: function () {},
    contains: function (n) {
      var p = n;
      while (p) { if (p === this) return true; p = p.parentNode; }
      return false;
    },
    querySelector: function () { return null; },
    querySelectorAll: function () { return []; },
    getBoundingClientRect: function () { return { left: 0, top: 0, width: 600, height: 400 }; },
    focus: function () {},
    click: function () { this.fire('click', { target: this }); },
    fire: function (type, ev) {
      var hs = this._handlers[type] || [];
      var e = ev || { target: this };
      if (!e.currentTarget) e.currentTarget = this;
      for (var i = 0; i < hs.length; i++) hs[i](e);
    }
  };
  return el;
}

var els = {};
function reg(id, attrs) { var e = makeEl(id, attrs); els[id] = e; return e; }

['hDay', 'hTime', 'hCash', 'hCashBox', 'hRep', 'hShare', 'hOnTime', 'hLevel', 'hWeather', 'hWeatherVal',
  'hDeliv', 'hDelivBox', 'btnEndDay', 'btnPause', 'tickerText',
  'alerts', 'view', 'hdr', 'tabs', 'btnGuide', 'oClose', 'oTitle', 'oBody', 'oFoot',
  'overlay', 'tip', 'mapWrap'].forEach(function (id) { reg(id); });
// όπως στο index.html: το κουμπί Παύση φέρει data-pause="1"
els.btnPause.setAttribute('data-pause', '1');

var tabEls = [
  makeEl('', { 'data-tab': 'tenders' }),
  makeEl('', { 'data-tab': 'orders' }),
  makeEl('', { 'data-tab': 'hubs' }),
  makeEl('', { 'data-tab': 'fleet' }),
  makeEl('', { 'data-tab': 'staff' }),
  makeEl('', { 'data-tab': 'upgrades' }),
  makeEl('', { 'data-tab': 'rivals' }),
  makeEl('', { 'data-tab': 'money' })
];
var speedEls = [
  makeEl('', { 'data-speed': '0' }),
  makeEl('', { 'data-speed': '1' }),
  makeEl('', { 'data-speed': '2' }),
  makeEl('', { 'data-speed': '4' })
];

var document = {
  readyState: 'complete',
  getElementById: function (id) { return els[id] || null; },
  querySelectorAll: function (sel) {
    if (sel === '.tab') return tabEls;
    if (sel === '.sp[data-speed]') return speedEls;
    return [];
  },
  querySelector: function () { return null; },
  createElement: function () { return makeEl(); },
  addEventListener: function () {},
  body: makeEl('body')
};

var rafQueue = [];
var window = {
  devicePixelRatio: 1,
  addEventListener: function () {},
  requestAnimationFrame: function (fn) { rafQueue.push(fn); return rafQueue.length; },
  prompt: function () {},
  confirm: function () { return true; }
};
var localStorage = {
  _d: {},
  getItem: function (k) { return this._d[k] === undefined ? null : this._d[k]; },
  setItem: function (k, v) { this._d[k] = String(v); },
  removeItem: function (k) { delete this._d[k]; }
};
var requestAnimationFrame = window.requestAnimationFrame;

/* ---------- φόρτωση ui.js με το stub ---------- */
var path = require('path');
var fs = require('fs');
var vm = require('vm');

var sandbox = {
  document: document,
  window: window,
  localStorage: localStorage,
  requestAnimationFrame: requestAnimationFrame,
  setTimeout: setTimeout,
  clearTimeout: clearTimeout,
  console: console,
  module: { exports: {} },
  require: function (p) { return require(path.join(__dirname, p)); }
};
sandbox.global = sandbox;
vm.createContext(sandbox);
var src = fs.readFileSync(path.join(__dirname, 'ui.js'), 'utf8');
vm.runInContext(src, sandbox, { filename: 'ui.js' });
var UI = sandbox.module.exports;
var C13 = require('./core.js');   // για τα tests της σύνοψης ημέρας

/* ---------- 1. boot ---------- */
UI.boot();
ok(!!UI.getState(), 'boot: state υπάρχει');
ok(UI.getTab() === 'tenders', 'boot: default tab tenders', UI.getTab());
ok(els.view.innerHTML.length > 0, 'boot: το #view γεμίζει');

/* ---------- 2. ΤΑ TABS: το κλικ στο #tabs πρέπει να αλλάζει tab ---------- */
ok((els.tabs._handlers.click || []).length > 0, 'tabs: υπάρχει click handler στο #tabs');

var expected = ['orders', 'hubs', 'fleet', 'staff', 'upgrades', 'rivals', 'money', 'tenders'];
for (var i = 0; i < tabEls.length; i++) {
  var name = tabEls[i].getAttribute('data-tab');
  els.tabs.fire('click', { target: tabEls[i] });
  ok(UI.getTab() === name, 'tabs: κλικ στο "' + name + '" αλλάζει tab', UI.getTab());
  ok(tabEls[i].classList.contains('on'), 'tabs: "' + name + '" παίρνει .on');
  var others = tabEls.filter(function (e) { return e !== tabEls[i]; });
  var anyOn = others.some(function (e) { return e.classList.contains('on'); });
  ok(!anyOn, 'tabs: μόνο ένα .on μετά το "' + name + '"');
  ok(els.view.innerHTML.length > 0, 'tabs: το #view ξαναγεμίζει για "' + name + '"');
}

/* ---------- 3. κλικ σε εσωτερικό στοιχείο του tab (span/emoji) ---------- */
UI.goTab('tenders');
var inner = makeEl('', {});
inner.parentNode = tabEls[1];
els.tabs.fire('click', { target: inner });
ok(UI.getTab() === 'orders', 'tabs: κλικ σε child (span) αλλάζει tab', UI.getTab());

/* ---------- 3b. κλικ σε κενό χώρο του #tabs δεν σπάει ---------- */
var before3b = UI.getTab();
var threw3b = null;
try { els.tabs.fire('click', { target: els.tabs }); } catch (e3b) { threw3b = e3b; }
ok(!threw3b, 'tabs: κλικ στο κενό του #tabs χωρίς exception', threw3b && threw3b.message);
ok(UI.getTab() === before3b, 'tabs: κλικ στο κενό δεν αλλάζει tab', UI.getTab());

/* ---------- 3c. walk-up σταματά στο root (δεν ανεβαίνει απεριόριστα) ---------- */
var decoy = makeEl('', {});
decoy.setAttribute('data-tab', 'money');   // δόλωμα ΠΑΝΩ από το root
els.tabs.parentNode = decoy;
var deep = makeEl('', {});
deep.parentNode = els.tabs;                // root: ΔΕΝ έχει data-tab
var before3c = UI.getTab();
els.tabs.fire('click', { target: deep });
ok(UI.getTab() === before3c, 'tabs: το walk-up δεν περνά το root', UI.getTab());
els.tabs.parentNode = null;

/* ---------- 3d. ένα κλικ = μία ενέργεια (guard διπλού firing) ---------- */
UI.goTab('tenders');
var sharedEv = { target: tabEls[1] };
els.tabs.fire('click', sharedEv);
ok(UI.getTab() === 'orders', 'tabs: πρώτο fire αλλάζει σε orders', UI.getTab());
sharedEv.target = tabEls[2];
els.tabs.fire('click', sharedEv);   // ίδιο event object → πρέπει να αγνοηθεί
ok(UI.getTab() === 'orders', 'tabs: δεύτερο fire του ίδιου event αγνοείται', UI.getTab());

/* ---------- 4. speed buttons μέσω #hdr ---------- */
ok((els.hdr._handlers.click || []).length > 0, 'hdr: click handler υπάρχει');
els.hdr.fire('click', { target: speedEls[2] });
ok(speedEls[2].classList.contains('on'), 'hdr: 2x ενεργό μετά το κλικ');
ok(!speedEls[1].classList.contains('on'), 'hdr: 1x ανενεργό μετά το κλικ');

/* ---------- 5. ενέργειες μέσα στο #view (bid / auto) ---------- */
var S = UI.getState();
var openTender = S.tenders.filter(function (t) { return t.status === 'open'; })[0];
if (openTender) {
  var cashBefore = S.cash;
  var bidBtn = makeEl('', { 'data-bid': String(openTender.id) });
  els.view.fire('click', { target: bidBtn });
  ok(S.cash !== cashBefore || openTender.status !== 'open', 'view: το κλικ σε προσφορά εκτελεί doBid');
} else {
  ok(true, 'view: δεν υπάρχει ανοιχτός διαγωνισμός (skip)');
}

var autoBtn = makeEl('', { 'data-auto': '1' });
els.view.fire('click', { target: autoBtn });
ok(true, 'view: data-auto δεν πετάει exception');

/* ---------- 6. guide overlay ---------- */
els.btnGuide.fire('click', {});
ok(els.overlay.classList.contains('show'), 'guide: το overlay ανοίγει');
els.oClose.fire('click', {});
ok(!els.overlay.classList.contains('show'), 'guide: το overlay κλείνει');

/* ---------- 7. renderView για κάθε tab δεν πετάει ---------- */
var tabsAll = ['tenders', 'orders', 'hubs', 'fleet', 'staff', 'upgrades', 'rivals', 'money'];
for (var k = 0; k < tabsAll.length; k++) {
  var threw = null;
  try { UI.goTab(tabsAll[k]); } catch (e) { threw = e; }
  ok(!threw, 'render: ' + tabsAll[k] + ' χωρίς exception', threw && threw.message);
}

/* ---------- 8. καιρός στο header ---------- */
var S8 = UI.getState();
S8.dayWeather = 'rain';
UI.renderAll();
ok(els.hWeatherVal.textContent === '🌧️', 'weather: εικονίδιο βροχής στο header', els.hWeatherVal.textContent);
ok(els.hWeather.classList.contains('rain'), 'weather: class rain στο header');
ok(String(els.hWeather.getAttribute('title')).indexOf('Βροχή') >= 0, 'weather: tooltip με το όνομα', els.hWeather.getAttribute('title'));
S8.dayWeather = 'snow';
UI.renderAll();
ok(els.hWeatherVal.textContent === '❄️', 'weather: εικονίδιο χιονιού', els.hWeatherVal.textContent);
ok(els.hWeather.classList.contains('snow') && !els.hWeather.classList.contains('rain'), 'weather: class snow χωρίς rain');
S8.dayWeather = 'clear';
UI.renderAll();
ok(els.hWeatherVal.textContent === '☀️', 'weather: εικονίδιο καθαρού καιρού', els.hWeatherVal.textContent);
ok(!els.hWeather.classList.contains('snow') && !els.hWeather.classList.contains('rain'), 'weather: καθαρός → χωρίς weather classes');
ok(UI.guideHtml().indexOf('Καιρός') >= 0, 'weather: ο οδηγός εξηγεί τον καιρό');

/* ---------- 9. κουμπί «Τέλος ημέρας» ---------- */
var S9 = UI.getState();
var dayBefore = S9.day;
var endBtn = makeEl('', { 'data-endday': '1' });
els.hdr.fire('click', { target: endBtn });
ok(UI.getState().day === dayBefore + 1, 'endday: το κουμπί κλείνει την ημέρα', dayBefore + ' -> ' + UI.getState().day);
ok(UI.getState().time === 0, 'endday: η ώρα μηδενίζεται', String(UI.getState().time));
ok(els.hDay.textContent === UI.getState().day, 'endday: το header δείχνει τη νέα ημέρα', String(els.hDay.textContent));

// κλικ σε εσωτερικό span του κουμπιού
var innerEnd = makeEl('', {});
innerEnd.parentNode = endBtn;
var dayBefore2 = UI.getState().day;
els.hdr.fire('click', { target: innerEnd });
ok(UI.getState().day === dayBefore2 + 1, 'endday: κλικ σε child του κουμπιού δουλεύει', dayBefore2 + ' -> ' + UI.getState().day);

/* ---------- 10. αρνητικό ταμείο με κόκκινο ---------- */
var S10 = UI.getState();
S10.cash = -2500;
UI.renderAll();
ok(els.hCash.classList.contains('neg'), 'cash: b.neg όταν cash < 0');
ok(els.hCashBox.classList.contains('neg'), 'cash: το κουτί γίνεται neg όταν cash < 0');
ok(els.hCash.textContent.indexOf('2.500') >= 0, 'cash: εμφανίζει το ποσό', els.hCash.textContent);
S10.cash = 5000;
UI.renderAll();
ok(!els.hCash.classList.contains('neg'), 'cash: χωρίς neg όταν cash > 0');
ok(!els.hCashBox.classList.contains('neg'), 'cash: κουτί χωρίς neg όταν cash > 0');

/* ---------- 11. μετρητής παραδόσεων ημέρας ---------- */
var S11 = UI.getState();
S11.dayDelivered = 0;
UI.renderAll();
ok(els.hDeliv.textContent === 0 || els.hDeliv.textContent === '0', 'deliv: ξεκινά από 0', String(els.hDeliv.textContent));
S11.dayDelivered = 7;
UI.renderAll();
ok(String(els.hDeliv.textContent) === '7', 'deliv: δείχνει τις παραδόσεις της ημέρας', String(els.hDeliv.textContent));

/* ---------- 12. κουμπί «Παύση» ---------- */
// η ενότητα 9 άνοιξε τη σύνοψη ημέρας (παγώνει τον χρόνο) — κλείσε την πρώτα
els.oClose.fire('click', {});
var S12 = UI.getState();
ok(UI.isPaused() === false, 'pause: ξεκινά χωρίς παύση');
var pauseBtn = makeEl('btnPause', { 'data-pause': '1' });
els.hdr.fire('click', { target: pauseBtn });
ok(UI.isPaused() === true, 'pause: το κουμπί σταματάει τον χρόνο');
ok(els.btnPause.textContent === 'Συνέχεια', 'pause: το κουμπί δείχνει «Συνέχεια»', els.btnPause.textContent);
ok(els.btnPause.classList.contains('on'), 'pause: το κουμπί παίρνει .on');

// ο χρόνος ΔΕΝ προχωρά όσο είναι σε παύση
var timeBefore = S12.time;
var dayBefore12 = S12.day;
var rafBefore = rafQueue.length;
if (rafQueue.length) { var f12 = rafQueue[rafQueue.length - 1]; f12(1000); f12(3000); }
ok(S12.time === timeBefore && S12.day === dayBefore12, 'pause: ο χρόνος μένει σταθερός', timeBefore + ' -> ' + S12.time);
ok(rafQueue.length > rafBefore, 'pause: το loop συνεχίζει να τρέχει (rAF)');

// δεύτερο κλικ = συνέχεια
els.hdr.fire('click', { target: pauseBtn });
ok(UI.isPaused() === false, 'pause: δεύτερο κλικ συνεχίζει τον χρόνο');
ok(els.btnPause.textContent === 'Παύση', 'pause: το κουμπί ξαναγράφει «Παύση»', els.btnPause.textContent);
ok(!els.btnPause.classList.contains('on'), 'pause: χωρίς .on όταν τρέχει');

// κλικ σε εσωτερικό span του κουμπιού
var innerPause = makeEl('', {});
innerPause.parentNode = pauseBtn;
els.hdr.fire('click', { target: innerPause });
ok(UI.isPaused() === true, 'pause: κλικ σε child του κουμπιού δουλεύει');
els.hdr.fire('click', { target: pauseBtn });
ok(UI.isPaused() === false, 'pause: επιστροφή σε κανονική ροή');

/* ---------- 13. σύνοψη ημέρας στο τέλος της ημέρας ---------- */
var S13 = UI.getState();
S13.dayRevenue = 0;
S13.dayDelivered = 0;
var o13 = C13.makeOrder(S13, 'center', 'suburbs', 'standard', null);
S13.orders.push(o13);
var c13 = S13.staff[0];
C13.assignOrder(S13, o13.id, c13.id);
S13.time = 30;
o13.eta = C13.absOf(S13);
C13.processDeliveries(S13);
var rev13 = S13.dayRevenue;
ok(rev13 > 0, 'summary: υπάρχουν έσοδα ημέρας πριν το κλείσιμο', String(rev13));

var dayBefore13 = S13.day;
els.hdr.fire('click', { target: makeEl('', { 'data-endday': '1' }) });
ok(UI.getState().day === dayBefore13 + 1, 'summary: η ημέρα έκλεισε', dayBefore13 + ' -> ' + UI.getState().day);
ok(els.overlay.classList.contains('show'), 'summary: η σύνοψη ανοίγει σε overlay');
ok(String(els.oTitle.textContent).indexOf('Σύνοψη ημέρας') === 0, 'summary: τίτλος «Σύνοψη ημέρας»', els.oTitle.textContent);
ok(String(els.oTitle.textContent).indexOf(String(dayBefore13)) >= 0, 'summary: ο τίτλος δείχνει την ημέρα', els.oTitle.textContent);
ok(els.oBody.innerHTML.indexOf('Έσοδα') >= 0, 'summary: δείχνει ενότητα εσόδων');
ok(els.oBody.innerHTML.indexOf('Έξοδα') >= 0, 'summary: δείχνει ενότητα εξόδων');
ok(els.oBody.innerHTML.indexOf('Μισθοί') >= 0, 'summary: δείχνει τους μισθούς');
ok(els.oBody.innerHTML.indexOf('Καθαρό') >= 0, 'summary: δείχνει το καθαρό αποτέλεσμα');
ok(els.oBody.innerHTML.indexOf(UI.fmt(rev13)) >= 0, 'summary: εμφανίζει τα έσοδα της ημέρας', UI.fmt(rev13));
ok(UI.isPaused() === true, 'summary: ο χρόνος παγώνει όσο βλέπεις τη σύνοψη');

// κλείσιμο → ο χρόνος ξανατρέχει
els.oClose.fire('click', {});
ok(!els.overlay.classList.contains('show'), 'summary: η σύνοψη κλείνει');
ok(UI.isPaused() === false, 'summary: μετά το κλείσιμο ο χρόνος ξανατρέχει');

// το report μένει διαθέσιμο και στο tab «Οικονομικά»
UI.goTab('money');
ok(els.view.innerHTML.indexOf('Έσοδα παραδόσεων') >= 0, 'summary: το tab Οικονομικά δείχνει τα έσοδα της ημέρας');
ok(els.view.innerHTML.indexOf('Σύνολο εξόδων') >= 0, 'summary: το tab Οικονομικά δείχνει το σύνολο εξόδων');

// χωρίς report δεν σκάει
var threw13 = null;
try { UI.showDaySummary(null); } catch (e13) { threw13 = e13; }
ok(!threw13, 'summary: showDaySummary(null) χωρίς exception', threw13 && threw13.message);
ok(UI.daySummaryHtml(null).indexOf('Δεν υπάρχει σύνοψη') >= 0, 'summary: κενή σύνοψη έχει μήνυμα');

/* ---------- 14. πορτοκαλί πλαίσιο σε όχημα που χρειάζεται service ---------- */
var S14 = UI.getState();
S14.fleet[0].condition = 20;
S14.fleet[1].condition = 100;
S14.fleet[1].broken = false;
UI.goTab('fleet');
ok(els.view.innerHTML.indexOf('card svc') >= 0, 'service: το όχημα με φθορά παίρνει class svc');
ok(els.view.innerHTML.indexOf('Χρειάζεται service') >= 0, 'service: εμφανίζεται σήμανση service');
var svcCount = (els.view.innerHTML.match(/card svc/g) || []).length;
ok(svcCount === 1, 'service: μόνο το όχημα που το χρειάζεται', 'count=' + svcCount);
S14.fleet[0].condition = 100;
UI.goTab('fleet');
ok(els.view.innerHTML.indexOf('card svc') < 0, 'service: χωρίς svc όταν όλα είναι εντάξει');

/* ---------- 15. η σύνοψη εμφανίζεται και από τον χρονικό βρόχο ---------- */
var S15 = UI.getState();
S15.time = C13.DAY_MIN - 1;      // ένα λεπτό πριν το τέλος
S15.gameOver = false;
var dayBefore15 = S15.day;
var f15 = rafQueue[rafQueue.length - 1];
if (f15) { f15(10000); f15(20000); }
ok(UI.getState().day === dayBefore15 + 1, 'summary: ο βρόχος κλείνει την ημέρα', dayBefore15 + ' -> ' + UI.getState().day);
ok(els.overlay.classList.contains('show'), 'summary: ο βρόχος ανοίγει τη σύνοψη');
ok(String(els.oTitle.textContent).indexOf('Σύνοψη ημέρας') === 0, 'summary: τίτλος από τον βρόχο', els.oTitle.textContent);
ok(UI.isPaused() === true, 'summary: ο βρόχος παγώνει τον χρόνο');
els.oClose.fire('click', {});
ok(UI.isPaused() === false, 'summary: μετά το κλείσιμο συνεχίζει');

/* ---------- 16. πλήκτρο Space = Παύση / Συνέχεια ---------- */
(function () {
  var S16 = UI.getState();
  S16.gameOver = false;
  if (UI.isPaused()) UI.togglePause();
  ok(UI.isPaused() === false, 'space: ξεκινά χωρίς παύση');

  var prevented = 0;
  var ev = { code: 'Space', key: ' ', target: makeEl('body'), preventDefault: function () { prevented++; } };
  UI.handleKey(ev);
  ok(UI.isPaused() === true, 'space: το Space βάζει παύση');
  ok(prevented === 1, 'space: preventDefault καλείται (δεν κάνει scroll)', String(prevented));
  ok(els.btnPause.textContent === 'Συνέχεια', 'space: το κουμπί δείχνει «Συνέχεια»', els.btnPause.textContent);

  UI.handleKey({ code: 'Space', key: ' ', target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === false, 'space: δεύτερο Space συνεχίζει τον χρόνο');
  ok(els.btnPause.textContent === 'Παύση', 'space: το κουμπί ξαναγράφει «Παύση»', els.btnPause.textContent);

  // κρατημένο πλήκτρο (repeat) δεν αλλάζει κατάσταση
  UI.handleKey({ code: 'Space', key: ' ', repeat: true, target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === false, 'space: το repeat δεν αλλάζει κατάσταση');

  // άλλα πλήκτρα αγνοούνται
  UI.handleKey({ code: 'KeyA', key: 'a', target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === false, 'space: άλλο πλήκτρο δεν κάνει παύση');

  // πληκτρολόγηση σε input δεν κάνει παύση
  var inp = makeEl('input');
  inp.tagName = 'INPUT';
  UI.handleKey({ code: 'Space', key: ' ', target: inp, preventDefault: function () {} });
  ok(UI.isPaused() === false, 'space: Space μέσα σε input δεν κάνει παύση');

  // keyCode fallback (παλιά browsers)
  UI.handleKey({ keyCode: 32, target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === true, 'space: keyCode 32 δουλεύει επίσης');
  UI.togglePause();
  ok(UI.isPaused() === false, 'space: επιστροφή σε κανονική ροή');
})();

/* ---------- 16b. Space με focus σε κουμπί: ΔΕΝ κάνει παύση (πατιέται το κουμπί) ---------- */
(function () {
  var S16b = UI.getState();
  S16b.gameOver = false;
  if (UI.isPaused()) UI.togglePause();
  ok(UI.isPaused() === false, 'space+button: ξεκινά χωρίς παύση');

  var btn = makeEl('btnTest');
  btn.tagName = 'BUTTON';
  var prevented = 0;
  UI.handleKey({ code: 'Space', key: ' ', target: btn, preventDefault: function () { prevented++; } });
  ok(UI.isPaused() === false, 'space+button: Space σε κουμπί με focus δεν κάνει παύση');
  ok(prevented === 0, 'space+button: δεν ακυρώνεται το native click του κουμπιού', String(prevented));

  // ίδιο και όταν το focus είναι στο κουμπί αλλά το event στοχεύει αλλού (document.body)
  document.activeElement = btn;
  UI.handleKey({ code: 'Space', key: ' ', target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === false, 'space+button: focus σε κουμπί (activeElement) δεν κάνει παύση');
  delete document.activeElement;   // καθαρό stub για τα επόμενα tests
  ok(document.activeElement === undefined, 'space+button: το activeElement καθαρίζεται μετά το test');

  // χωρίς focus σε κουμπί/πεδίο το Space ξαναδουλεύει
  UI.handleKey({ code: 'Space', key: ' ', target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === true, 'space+button: χωρίς focus το Space κάνει παύση');
  UI.togglePause();
  ok(UI.isPaused() === false, 'space+button: επιστροφή σε κανονική ροή');
})();

/* ---------- 16c. Space με ανοιχτή σύνοψη ημέρας: δεν κάνει τίποτα ---------- */
(function () {
  var S16c = UI.getState();
  S16c.gameOver = false;
  if (UI.isPaused()) UI.togglePause();

  var rep = { day: 4, revenue: 0, expenses: 0, delivered: 0, salaries: 0, upkeep: 0, rent: 0, fuel: 0, interest: 0, penalties: 0, passive: 0, net: 0, notes: [] };
  UI.showDaySummary(rep);
  ok(els.overlay.classList.contains('show'), 'space+summary: η σύνοψη είναι ανοιχτή');
  ok(UI.isPaused() === true, 'space+summary: η σύνοψη παγώνει τον χρόνο');

  var prevented = 0;
  UI.handleKey({ code: 'Space', key: ' ', target: makeEl('body'), preventDefault: function () { prevented++; } });
  ok(UI.isPaused() === true, 'space+summary: το Space ΔΕΝ ξεκινά τον χρόνο πίσω από τη σύνοψη');
  ok(prevented === 1, 'space+summary: preventDefault ώστε να μη σκρολάρει η σελίδα', String(prevented));

  // δεύτερο πάτημα: πάλι καμία αλλαγή
  UI.handleKey({ code: 'Space', key: ' ', target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === true, 'space+summary: επαναλαμβανόμενο Space μένει χωρίς αποτέλεσμα');

  // focus σε κουμπί ΕΚΤΟΣ overlay (#btnPause): δεν πρέπει να ξεκινήσει τον χρόνο πίσω από τη σύνοψη
  var pauseBtn16c = makeEl('btnPause', { 'data-pause': '1' });
  pauseBtn16c.tagName = 'BUTTON';
  var preventedPause = 0;
  UI.handleKey({ code: 'Space', key: ' ', target: pauseBtn16c, preventDefault: function () { preventedPause++; } });
  ok(UI.isPaused() === true, 'space+summary: focus σε κουμπί εκτός overlay δεν ξεκινά τον χρόνο');
  ok(preventedPause === 1, 'space+summary: το κουμπί εκτός overlay δεν πατιέται', String(preventedPause));

  // ίδιο μέσω activeElement (το event στοχεύει αλλού)
  document.activeElement = pauseBtn16c;
  UI.handleKey({ code: 'Space', key: ' ', target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === true, 'space+summary: focus (activeElement) σε κουμπί εκτός overlay δεν ξεκινά τον χρόνο');
  delete document.activeElement;

  // focus σε κουμπί «Τέλος ημέρας»: δεν πρέπει να χαθεί μέρα πίσω από τη σύνοψη
  var endBtn16c = makeEl('btnEndDay', { 'data-endday': '1' });
  endBtn16c.tagName = 'BUTTON';
  var dayBefore16c = UI.getState().day;
  UI.handleKey({ code: 'Space', key: ' ', target: endBtn16c, preventDefault: function () {} });
  ok(UI.getState().day === dayBefore16c, 'space+summary: focus σε «Τέλος ημέρας» δεν κλείνει μέρα πίσω από τη σύνοψη', dayBefore16c + ' -> ' + UI.getState().day);
  ok(UI.isPaused() === true, 'space+summary: μετά το «Τέλος ημέρας» ο χρόνος μένει παγωμένος');

  // κουμπί ΜΕΣΑ στο overlay: το Space το πατάει (native click), χωρίς preventDefault
  var sumBtn = makeEl('oSum', {});
  sumBtn.tagName = 'BUTTON';
  sumBtn.parentNode = els.overlay;
  var preventedSum = 0;
  UI.handleKey({ code: 'Space', key: ' ', target: sumBtn, preventDefault: function () { preventedSum++; } });
  ok(preventedSum === 0, 'space+summary: το κουμπί μέσα στο overlay πατιέται κανονικά', String(preventedSum));
  ok(UI.isPaused() === true, 'space+summary: το κουμπί του overlay δεν αλλάζει την παύση');

  // μετά το κλείσιμο το Space ξαναδουλεύει
  els.oClose.fire('click', {});
  ok(UI.isPaused() === false, 'space+summary: μετά το κλείσιμο συνεχίζει ο χρόνος');
  UI.handleKey({ code: 'Space', key: ' ', target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === true, 'space+summary: μετά το κλείσιμο το Space κάνει παύση');
  UI.togglePause();
  ok(UI.isPaused() === false, 'space+summary: επιστροφή σε κανονική ροή');
})();

/* ---------- 16d. Οδηγός (overlay χωρίς πάγωμα χρόνου): το Space παγώνει ---------- */
(function () {
  var S16d = UI.getState();
  S16d.gameOver = false;
  if (UI.isPaused()) UI.togglePause();
  ok(UI.isPaused() === false, 'space+guide: ξεκινά χωρίς παύση');

  els.btnGuide.fire('click', {});
  ok(els.overlay.classList.contains('show'), 'space+guide: ο οδηγός είναι ανοιχτός');
  ok(UI.isPaused() === false, 'space+guide: ο οδηγός δεν παγώνει τον χρόνο από μόνος του');

  var prevented = 0;
  UI.handleKey({ code: 'Space', key: ' ', target: makeEl('body'), preventDefault: function () { prevented++; } });
  ok(UI.isPaused() === true, 'space+guide: το Space παγώνει τον χρόνο με ανοιχτό οδηγό');
  ok(prevented === 1, 'space+guide: preventDefault ώστε να μη σκρολάρει η σελίδα', String(prevented));

  UI.handleKey({ code: 'Space', key: ' ', target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === false, 'space+guide: δεύτερο Space συνεχίζει τον χρόνο');

  els.oClose.fire('click', {});
  ok(!els.overlay.classList.contains('show'), 'space+guide: ο οδηγός κλείνει');
  ok(UI.isPaused() === false, 'space+guide: μετά το κλείσιμο ο χρόνος τρέχει');
})();

/* ---------- 16e. χειροκίνητη παύση + σύνοψη: το κλείσιμο δεν ξεκινά τον χρόνο ---------- */
(function () {
  var S16e = UI.getState();
  S16e.gameOver = false;
  if (UI.isPaused()) UI.togglePause();
  UI.togglePause();
  ok(UI.isPaused() === true, 'space+summary: ο χρήστης πάτησε Παύση πριν τη σύνοψη');

  var rep = { day: 5, revenue: 0, expenses: 0, delivered: 0, salaries: 0, upkeep: 0, rent: 0, fuel: 0, interest: 0, penalties: 0, passive: 0, net: 0, notes: [] };
  UI.showDaySummary(rep);
  ok(els.overlay.classList.contains('show'), 'space+summary: η σύνοψη ανοίγει πάνω σε χειροκίνητη παύση');

  UI.handleKey({ code: 'Space', key: ' ', target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === true, 'space+summary: το Space δεν ξεκινά τον χρόνο πίσω από τη σύνοψη');

  els.oClose.fire('click', {});
  ok(UI.isPaused() === true, 'space+summary: μετά το κλείσιμο μένει η χειροκίνητη παύση');
  UI.togglePause();
  ok(UI.isPaused() === false, 'space+summary: επιστροφή σε κανονική ροή');
})();

/* ---------- 16f. πλήκτρο 0 = Παύση / Συνέχεια (όπως το Space) ---------- */
(function () {
  var S16f = UI.getState();
  S16f.gameOver = false;
  if (els.overlay.classList.contains('show')) els.oClose.fire('click', {});
  if (UI.isPaused()) UI.togglePause();
  ok(UI.isPaused() === false, 'key0: ξεκινά χωρίς παύση');

  // 16f-1. αντιστοίχιση πλήκτρου
  ok(UI.isPauseKey({ key: '0' }) === true, 'key0: το «0» είναι πλήκτρο παύσης');
  ok(UI.isPauseKey({ code: 'Digit0' }) === true, 'key0: code Digit0 είναι πλήκτρο παύσης');
  ok(UI.isPauseKey({ code: 'Numpad0' }) === true, 'key0: Numpad0 είναι πλήκτρο παύσης');
  ok(UI.isPauseKey({ keyCode: 48 }) === true, 'key0: keyCode 48 είναι πλήκτρο παύσης');
  ok(UI.isPauseKey({ keyCode: 96 }) === true, 'key0: keyCode 96 (numpad) είναι πλήκτρο παύσης');
  ok(UI.isPauseKey({ code: 'Space', key: ' ' }) === true, 'key0: το Space παραμένει πλήκτρο παύσης');
  ok(UI.isPauseKey({ key: '1' }) === false, 'key0: το «1» δεν είναι πλήκτρο παύσης');
  ok(UI.isPauseKey({ key: 'o' }) === false, 'key0: το γράμμα «o» δεν είναι πλήκτρο παύσης');
  ok(UI.isPauseKey({}) === false, 'key0: κενό event δεν είναι πλήκτρο παύσης');
  ok(UI.isPauseKey(null) === false, 'key0: null δεν είναι πλήκτρο παύσης');

  // 16f-2. το «0» κάνει παύση και συνέχεια, με preventDefault
  var prevented0 = 0;
  UI.handleKey({ key: '0', code: 'Digit0', target: makeEl('body'), preventDefault: function () { prevented0++; } });
  ok(UI.isPaused() === true, 'key0: το «0» βάζει παύση');
  ok(prevented0 === 1, 'key0: preventDefault καλείται (δεν γράφεται 0 στη σελίδα)', String(prevented0));
  ok(els.btnPause.textContent === 'Συνέχεια', 'key0: το κουμπί δείχνει «Συνέχεια»', els.btnPause.textContent);

  UI.handleKey({ key: '0', code: 'Digit0', target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === false, 'key0: δεύτερο «0» συνεχίζει τον χρόνο');
  ok(els.btnPause.textContent === 'Παύση', 'key0: το κουμπί ξαναγράφει «Παύση»', els.btnPause.textContent);

  // 16f-3. numpad 0 και keyCode fallback
  UI.handleKey({ code: 'Numpad0', target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === true, 'key0: Numpad0 κάνει παύση');
  UI.handleKey({ keyCode: 48, target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === false, 'key0: keyCode 48 συνεχίζει τον χρόνο');

  // 16f-4. κρατημένο «0» = μία εναλλαγή
  UI.handleKey({ key: '0', code: 'Digit0', repeat: true, target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === false, 'key0: το repeat δεν αλλάζει κατάσταση');

  // 16f-5. το «0» δεν είναι πλήκτρο ταχύτητας (δεν δίνει 1x/2x/4x)
  ok(UI.speedForKey({ key: '0' }) === null, 'key0: το «0» δεν είναι πλήκτρο ταχύτητας', String(UI.speedForKey({ key: '0' })));
  UI.setSpeed(1);
  UI.handleKey({ key: '0', code: 'Digit0', target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === true, 'key0: το «0» έκανε παύση αντί για αλλαγή ταχύτητας');
  UI.togglePause();
  ok(UI.isPaused() === false, 'key0: επιστροφή σε κανονική ροή');
  ok(UI.getSpeed() === 1, 'key0: μετά τη συνέχεια η ταχύτητα επιστρέφει σε 1x', String(UI.getSpeed()));

  // 16f-6. πληκτρολόγηση σε πεδίο: το «0» γράφεται κανονικά
  var inp0 = makeEl('bidPrice');
  inp0.tagName = 'INPUT';
  var preventedInp0 = 0;
  UI.handleKey({ key: '0', code: 'Digit0', target: inp0, preventDefault: function () { preventedInp0++; } });
  ok(UI.isPaused() === false, 'key0: «0» μέσα σε input δεν κάνει παύση');
  ok(preventedInp0 === 0, 'key0: το input κρατά το πλήκτρο (χωρίς preventDefault)', String(preventedInp0));

  // 16f-7. focus σε κουμπί: το «0» δεν πατάει το κουμπί, κάνει παύση
  var btn0 = makeEl('btnTest0', {});
  btn0.tagName = 'BUTTON';
  var preventedBtn0 = 0;
  UI.handleKey({ key: '0', code: 'Digit0', target: btn0, preventDefault: function () { preventedBtn0++; } });
  ok(UI.isPaused() === true, 'key0: «0» με focus σε κουμπί κάνει παύση');
  ok(preventedBtn0 === 1, 'key0: το «0» δεν αφήνει το κουμπί να «πατηθεί»', String(preventedBtn0));
  UI.togglePause();

  // 16f-8. ανοιχτή σύνοψη ημέρας: το «0» δεν ξεκινά τον χρόνο πίσω από το παράθυρο
  var rep0 = { day: 7, revenue: 0, expenses: 0, delivered: 0, salaries: 0, upkeep: 0, rent: 0, fuel: 0, interest: 0, penalties: 0, passive: 0, net: 0, notes: [] };
  UI.showDaySummary(rep0);
  ok(els.overlay.classList.contains('show'), 'key0: η σύνοψη είναι ανοιχτή');
  var preventedSum0 = 0;
  UI.handleKey({ key: '0', code: 'Digit0', target: makeEl('body'), preventDefault: function () { preventedSum0++; } });
  ok(UI.isPaused() === true, 'key0: «0» με ανοιχτή σύνοψη δεν ξεκινά τον χρόνο');
  ok(preventedSum0 === 1, 'key0: preventDefault ώστε να μη γραφτεί 0 πίσω από τη σύνοψη', String(preventedSum0));
  els.oClose.fire('click', {});
  ok(UI.isPaused() === false, 'key0: μετά το κλείσιμο συνεχίζει ο χρόνος');

  // 16f-9. game over: καμία ενέργεια
  S16f.gameOver = true;
  UI.handleKey({ key: '0', code: 'Digit0', target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === false, 'key0: με game over το «0» δεν κάνει παύση');
  S16f.gameOver = false;

  // 16f-10. ο οδηγός αναφέρει το «0»
  var guide0 = UI.guideHtml();
  ok(guide0.indexOf('<b>0</b>') >= 0, 'key0: ο οδηγός αναφέρει το πλήκτρο 0');
})();

/* ---------- 16g. πλήκτρο P = Παύση / Συνέχεια (όπως το Space) ---------- */
(function () {
  var S16g = UI.getState();
  S16g.gameOver = false;
  if (els.overlay.classList.contains('show')) els.oClose.fire('click', {});
  if (UI.isPaused()) UI.togglePause();
  ok(UI.isPaused() === false, 'keyP: ξεκινά χωρίς παύση');

  // 16g-1. αντιστοίχιση πλήκτρου
  ok(UI.isPauseKey({ key: 'p' }) === true, 'keyP: το πεζό «p» είναι πλήκτρο παύσης');
  ok(UI.isPauseKey({ key: 'P' }) === true, 'keyP: το κεφαλαίο «P» είναι πλήκτρο παύσης');
  ok(UI.isPauseKey({ code: 'KeyP' }) === true, 'keyP: code KeyP είναι πλήκτρο παύσης');
  ok(UI.isPauseKey({ keyCode: 80 }) === true, 'keyP: keyCode 80 είναι πλήκτρο παύσης');
  ok(UI.isPauseKey({ key: 'o' }) === false, 'keyP: το «o» δεν είναι πλήκτρο παύσης');
  ok(UI.isPauseKey({ key: 'q' }) === false, 'keyP: το «q» δεν είναι πλήκτρο παύσης');
  ok(UI.speedForKey({ key: 'p' }) === null, 'keyP: το «p» δεν είναι πλήκτρο ταχύτητας', String(UI.speedForKey({ key: 'p' })));

  // 16g-2. το «p» κάνει παύση και συνέχεια, με preventDefault
  var preventedP = 0;
  UI.handleKey({ key: 'p', code: 'KeyP', target: makeEl('body'), preventDefault: function () { preventedP++; } });
  ok(UI.isPaused() === true, 'keyP: το «p» βάζει παύση');
  ok(preventedP === 1, 'keyP: preventDefault καλείται', String(preventedP));
  ok(els.btnPause.textContent === 'Συνέχεια', 'keyP: το κουμπί δείχνει «Συνέχεια»', els.btnPause.textContent);

  UI.handleKey({ key: 'p', code: 'KeyP', target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === false, 'keyP: δεύτερο «p» συνεχίζει τον χρόνο');
  ok(els.btnPause.textContent === 'Παύση', 'keyP: το κουμπί ξαναγράφει «Παύση»', els.btnPause.textContent);

  // 16g-3. κεφαλαίο P και keyCode fallback
  UI.handleKey({ key: 'P', code: 'KeyP', target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === true, 'keyP: το κεφαλαίο «P» κάνει παύση');
  UI.handleKey({ keyCode: 80, target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === false, 'keyP: keyCode 80 συνεχίζει τον χρόνο');

  // 16g-4. κρατημένο «p» = μία εναλλαγή
  UI.handleKey({ key: 'p', code: 'KeyP', repeat: true, target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === false, 'keyP: το repeat δεν αλλάζει κατάσταση');

  // 16g-5. πληκτρολόγηση σε πεδίο: το «p» γράφεται κανονικά
  var inpP = makeEl('bidPrice');
  inpP.tagName = 'INPUT';
  var preventedInpP = 0;
  UI.handleKey({ key: 'p', code: 'KeyP', target: inpP, preventDefault: function () { preventedInpP++; } });
  ok(UI.isPaused() === false, 'keyP: «p» μέσα σε input δεν κάνει παύση');
  ok(preventedInpP === 0, 'keyP: το input κρατά το πλήκτρο (χωρίς preventDefault)', String(preventedInpP));

  // 16g-6. focus σε κουμπί: το «p» δεν πατάει το κουμπί, κάνει παύση
  var btnP = makeEl('btnTestP', {});
  btnP.tagName = 'BUTTON';
  var preventedBtnP = 0;
  UI.handleKey({ key: 'p', code: 'KeyP', target: btnP, preventDefault: function () { preventedBtnP++; } });
  ok(UI.isPaused() === true, 'keyP: «p» με focus σε κουμπί κάνει παύση');
  ok(preventedBtnP === 1, 'keyP: το «p» δεν αφήνει το κουμπί να «πατηθεί»', String(preventedBtnP));
  UI.togglePause();

  // 16g-7. ανοιχτή σύνοψη ημέρας: το «p» δεν ξεκινά τον χρόνο πίσω από το παράθυρο
  var repP = { day: 8, revenue: 0, expenses: 0, delivered: 0, salaries: 0, upkeep: 0, rent: 0, fuel: 0, interest: 0, penalties: 0, passive: 0, net: 0, notes: [] };
  UI.showDaySummary(repP);
  ok(els.overlay.classList.contains('show'), 'keyP: η σύνοψη είναι ανοιχτή');
  var preventedSumP = 0;
  UI.handleKey({ key: 'p', code: 'KeyP', target: makeEl('body'), preventDefault: function () { preventedSumP++; } });
  ok(UI.isPaused() === true, 'keyP: «p» με ανοιχτή σύνοψη δεν ξεκινά τον χρόνο');
  ok(preventedSumP === 1, 'keyP: preventDefault πίσω από τη σύνοψη', String(preventedSumP));
  els.oClose.fire('click', {});
  ok(UI.isPaused() === false, 'keyP: μετά το κλείσιμο συνεχίζει ο χρόνος');

  // 16g-8. game over: καμία ενέργεια
  S16g.gameOver = true;
  UI.handleKey({ key: 'p', code: 'KeyP', target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === false, 'keyP: με game over το «p» δεν κάνει παύση');
  S16g.gameOver = false;

  // 16g-9. ο οδηγός αναφέρει το «P»
  var guideP = UI.guideHtml();
  ok(guideP.indexOf('<b>P</b>') >= 0, 'keyP: ο οδηγός αναφέρει το πλήκτρο P');
})();

/* ---------- 16i. το tooltip του κουμπιού Παύση κρατά τη συντόμευση (Space, 0 ή P) ---------- */
(function () {
  var S16i = UI.getState();
  S16i.gameOver = false;
  if (els.overlay.classList.contains('show')) els.oClose.fire('click', {});
  if (UI.isPaused()) UI.togglePause();
  ok(UI.isPaused() === false, 'pauseTitle: ξεκινά χωρίς παύση');

  var HINT = '(Space, 0 ή P)';
  function title() { return String(els.btnPause.getAttribute('title') || ''); }

  // 16i-1. κατάσταση «Παύση» (όπως μετά το boot)
  UI.renderAll();
  ok(title().indexOf('Παύση') >= 0, 'pauseTitle: το tooltip λέει «Παύση»', title());
  ok(title().indexOf(HINT) >= 0, 'pauseTitle: το tooltip κρατά «(Space, 0 ή P)» σε κατάσταση Παύση', title());

  // 16i-2. Space -> «Συνέχεια»: η συντόμευση δεν χάνεται
  UI.handleKey({ code: 'Space', key: ' ', target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === true, 'pauseTitle: το Space έβαλε παύση');
  ok(title().indexOf('Συνέχεια') >= 0, 'pauseTitle: το tooltip λέει «Συνέχεια»', title());
  ok(title().indexOf(HINT) >= 0, 'pauseTitle: μετά το Space το tooltip κρατά «(Space, 0 ή P)»', title());

  // 16i-3. δεύτερο Space -> πίσω σε «Παύση», πάλι με συντόμευση
  UI.handleKey({ code: 'Space', key: ' ', target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === false, 'pauseTitle: το δεύτερο Space συνεχίζει');
  ok(title().indexOf(HINT) >= 0, 'pauseTitle: μετά τη συνέχεια το tooltip κρατά «(Space, 0 ή P)»', title());

  // 16i-4. πλήκτρο P
  UI.handleKey({ key: 'p', code: 'KeyP', target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === true, 'pauseTitle: το «p» έβαλε παύση');
  ok(title().indexOf(HINT) >= 0, 'pauseTitle: μετά το «P» το tooltip κρατά «(Space, 0 ή P)»', title());
  UI.handleKey({ key: 'p', code: 'KeyP', target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === false, 'pauseTitle: το δεύτερο «p» συνεχίζει');
  ok(title().indexOf(HINT) >= 0, 'pauseTitle: μετά το «P» (συνέχεια) το tooltip κρατά «(Space, 0 ή P)»', title());

  // 16i-5. πλήκτρο 0
  UI.handleKey({ key: '0', code: 'Digit0', target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === true, 'pauseTitle: το «0» έβαλε παύση');
  ok(title().indexOf(HINT) >= 0, 'pauseTitle: μετά το «0» το tooltip κρατά «(Space, 0 ή P)»', title());
  UI.handleKey({ key: '0', code: 'Digit0', target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === false, 'pauseTitle: το δεύτερο «0» συνεχίζει');
  ok(title().indexOf(HINT) >= 0, 'pauseTitle: μετά το «0» (συνέχεια) το tooltip κρατά «(Space, 0 ή P)»', title());

  // 16i-6. το κουμπί του header (κλικ) αλλάζει κείμενο αλλά όχι τη συντόμευση
  els.hdr.fire('click', { target: els.btnPause });
  ok(UI.isPaused() === true, 'pauseTitle: το κλικ στο κουμπί έβαλε παύση');
  ok(title().indexOf(HINT) >= 0, 'pauseTitle: μετά το κλικ το tooltip κρατά «(Space, 0 ή P)»', title());
  els.hdr.fire('click', { target: els.btnPause });
  ok(UI.isPaused() === false, 'pauseTitle: δεύτερο κλικ συνεχίζει');
  ok(title().indexOf(HINT) >= 0, 'pauseTitle: μετά το δεύτερο κλικ το tooltip κρατά «(Space, 0 ή P)»', title());

  // 16i-7. το κείμενο του κουμπιού μένει σκέτο «Παύση» / «Συνέχεια»
  ok(els.btnPause.textContent === 'Παύση', 'pauseTitle: το κείμενο του κουμπιού μένει «Παύση»', els.btnPause.textContent);
})();

/* ---------- 17. μήνυμα βλάβης οχήματος στον παίκτη ---------- */
(function () {
  var S17 = UI.getState();
  S17.fleet[0].broken = true;
  UI.renderAll();
  ok(els.alerts.innerHTML.indexOf('Βλάβη') >= 0, 'breakdown: το μήνυμα βλάβης φαίνεται στις ειδοποιήσεις', els.alerts.innerHTML);
  ok(els.alerts.innerHTML.indexOf(S17.fleet[0].name) >= 0, 'breakdown: το μήνυμα αναφέρει το όχημα', els.alerts.innerHTML);
  S17.fleet[0].broken = false;
  UI.renderAll();
  ok(els.alerts.innerHTML.indexOf('Βλάβη') < 0, 'breakdown: το μήνυμα φεύγει μετά το service');

  // η σύνοψη ημέρας δείχνει τις βλάβες της ημέρας
  var rep = { day: 3, revenue: 0, expenses: 0, delivered: 0, salaries: 0, upkeep: 0, rent: 0, fuel: 0, interest: 0, penalties: 0, passive: 0, net: 0, notes: [{ k: 'bad', m: '🔧 Βλάβη: Van #7 εκτός υπηρεσίας' }] };
  var html = UI.daySummaryHtml(rep);
  ok(html.indexOf('Ειδοποιήσεις') >= 0, 'breakdown: η σύνοψη έχει ενότητα ειδοποιήσεων');
  ok(html.indexOf('Van #7') >= 0, 'breakdown: η σύνοψη αναφέρει το όχημα με βλάβη');
  ok(UI.daySummaryHtml({ day: 1, notes: [] }).indexOf('Ειδοποιήσεις') < 0, 'breakdown: χωρίς βλάβες δεν υπάρχει ενότητα');
})();

/* ---------- 18. πλήκτρα 1 / 2 / 3 = ταχύτητα 1x / 2x / 4x ---------- */
(function () {
  var S18 = UI.getState();
  S18.gameOver = false;
  if (els.overlay.classList.contains('show')) els.oClose.fire('click', {});
  ok(!els.overlay.classList.contains('show'), 'speedkeys: το overlay είναι κλειστό πριν το test');

  // 18a. αντιστοίχιση πλήκτρων
  ok(UI.speedForKey({ key: '1' }) === 1, 'speedkeys: το «1» δίνει 1x', String(UI.speedForKey({ key: '1' })));
  ok(UI.speedForKey({ key: '2' }) === 2, 'speedkeys: το «2» δίνει 2x', String(UI.speedForKey({ key: '2' })));
  ok(UI.speedForKey({ key: '3' }) === 4, 'speedkeys: το «3» δίνει 4x (τρίτο κουμπί)', String(UI.speedForKey({ key: '3' })));
  ok(UI.speedForKey({ key: '4' }) === null, 'speedkeys: το «4» δεν αλλάζει ταχύτητα');
  ok(UI.speedForKey({ key: 'a' }) === null, 'speedkeys: γράμμα δεν αλλάζει ταχύτητα');
  ok(UI.speedForKey({ code: 'Digit2' }) === 2, 'speedkeys: code Digit2 δουλεύει χωρίς key');
  ok(UI.speedForKey({ code: 'Numpad3' }) === 4, 'speedkeys: Numpad3 δουλεύει');
  ok(UI.speedForKey({ keyCode: 49 }) === 1, 'speedkeys: keyCode 49 = 1x');
  ok(UI.speedForKey({ keyCode: 51 }) === 4, 'speedkeys: keyCode 51 = 4x');
  ok(UI.speedForKey({}) === null, 'speedkeys: κενό event δεν αλλάζει ταχύτητα');

  // 18b. το «2» ενεργοποιεί το κουμπί 2x και ξε-ενεργοποιεί τα άλλα
  UI.setSpeed(1);
  var prevented18 = 0;
  UI.handleKey({ key: '2', code: 'Digit2', target: makeEl('body'), preventDefault: function () { prevented18++; } });
  ok(UI.getSpeed() === 2, 'speedkeys: το «2» βάζει 2x', String(UI.getSpeed()));
  ok(speedEls[2].classList.contains('on'), 'speedkeys: το κουμπί 2x παίρνει .on');
  ok(!speedEls[1].classList.contains('on'), 'speedkeys: το κουμπί 1x χάνει .on');
  ok(!speedEls[3].classList.contains('on'), 'speedkeys: το κουμπί 4x μένει ανενεργό');
  ok(prevented18 === 1, 'speedkeys: preventDefault καλείται', String(prevented18));
  ok(UI.isPaused() === false, 'speedkeys: η αλλαγή ταχύτητας δεν παγώνει τον χρόνο');

  // 18c. «1» και «3»
  UI.handleKey({ key: '1', code: 'Digit1', target: makeEl('body'), preventDefault: function () {} });
  ok(UI.getSpeed() === 1, 'speedkeys: το «1» βάζει 1x', String(UI.getSpeed()));
  ok(speedEls[1].classList.contains('on'), 'speedkeys: το κουμπί 1x παίρνει .on');

  UI.handleKey({ key: '3', code: 'Digit3', target: makeEl('body'), preventDefault: function () {} });
  ok(UI.getSpeed() === 4, 'speedkeys: το «3» βάζει 4x', String(UI.getSpeed()));
  ok(speedEls[3].classList.contains('on'), 'speedkeys: το κουμπί 4x παίρνει .on');
  ok(!speedEls[2].classList.contains('on'), 'speedkeys: το κουμπί 2x χάνει .on');

  // 18d. κρατημένο πλήκτρο (repeat) δεν ξαναλλάζει
  UI.setSpeed(1);
  UI.handleKey({ key: '3', code: 'Digit3', repeat: true, target: makeEl('body'), preventDefault: function () {} });
  ok(UI.getSpeed() === 1, 'speedkeys: το repeat αγνοείται', String(UI.getSpeed()));

  // 18e. πληκτρολόγηση σε πεδίο κειμένου: καμία αλλαγή ταχύτητας
  var inp18 = makeEl('bidPrice');
  inp18.tagName = 'INPUT';
  var preventedInp = 0;
  UI.handleKey({ key: '3', code: 'Digit3', target: inp18, preventDefault: function () { preventedInp++; } });
  ok(UI.getSpeed() === 1, 'speedkeys: «3» μέσα σε input δεν αλλάζει ταχύτητα', String(UI.getSpeed()));
  ok(preventedInp === 0, 'speedkeys: το input κρατά το πλήκτρο (χωρίς preventDefault)', String(preventedInp));

  var ta18 = makeEl('note');
  ta18.tagName = 'TEXTAREA';
  UI.handleKey({ key: '2', code: 'Digit2', target: ta18, preventDefault: function () {} });
  ok(UI.getSpeed() === 1, 'speedkeys: «2» μέσα σε textarea δεν αλλάζει ταχύτητα', String(UI.getSpeed()));

  // focus σε input μέσω activeElement (το event στοχεύει αλλού)
  document.activeElement = inp18;
  UI.handleKey({ key: '2', code: 'Digit2', target: makeEl('body'), preventDefault: function () {} });
  ok(UI.getSpeed() === 1, 'speedkeys: focus (activeElement) σε input δεν αλλάζει ταχύτητα', String(UI.getSpeed()));
  delete document.activeElement;

  // 18f. ανοιχτή σύνοψη ημέρας: καμία αλλαγή ταχύτητας
  var rep18 = { day: 6, revenue: 0, expenses: 0, delivered: 0, salaries: 0, upkeep: 0, rent: 0, fuel: 0, interest: 0, penalties: 0, passive: 0, net: 0, notes: [] };
  UI.showDaySummary(rep18);
  ok(els.overlay.classList.contains('show'), 'speedkeys: η σύνοψη είναι ανοιχτή');
  var preventedSum18 = 0;
  UI.handleKey({ key: '3', code: 'Digit3', target: makeEl('body'), preventDefault: function () { preventedSum18++; } });
  ok(UI.getSpeed() === 1, 'speedkeys: «3» με ανοιχτή σύνοψη δεν αλλάζει ταχύτητα', String(UI.getSpeed()));
  ok(!speedEls[3].classList.contains('on'), 'speedkeys: το κουμπί 4x μένει ανενεργό πίσω από τη σύνοψη');
  ok(UI.isPaused() === true, 'speedkeys: η σύνοψη κρατά τον χρόνο παγωμένο');
  ok(preventedSum18 === 0, 'speedkeys: με ανοιχτή σύνοψη δεν ακυρώνεται το πλήκτρο', String(preventedSum18));

  // και με focus σε κουμπί εκτός overlay
  var pauseBtn18 = makeEl('btnPause', { 'data-pause': '1' });
  pauseBtn18.tagName = 'BUTTON';
  UI.handleKey({ key: '2', code: 'Digit2', target: pauseBtn18, preventDefault: function () {} });
  ok(UI.getSpeed() === 1, 'speedkeys: «2» με focus σε κουμπί εκτός overlay δεν αλλάζει ταχύτητα', String(UI.getSpeed()));

  els.oClose.fire('click', {});
  ok(!els.overlay.classList.contains('show'), 'speedkeys: η σύνοψη κλείνει');

  // 18g. μετά το κλείσιμο τα πλήκτρα ξαναδουλεύουν
  UI.handleKey({ key: '2', code: 'Digit2', target: makeEl('body'), preventDefault: function () {} });
  ok(UI.getSpeed() === 2, 'speedkeys: μετά το κλείσιμο το «2» δουλεύει', String(UI.getSpeed()));

  // 18h. game over: καμία αλλαγή
  S18.gameOver = true;
  UI.handleKey({ key: '3', code: 'Digit3', target: makeEl('body'), preventDefault: function () {} });
  ok(UI.getSpeed() === 2, 'speedkeys: με game over δεν αλλάζει ταχύτητα', String(UI.getSpeed()));
  S18.gameOver = false;

  // 18i. το Space δεν επηρεάζεται (regression)
  UI.setSpeed(1);
  UI.handleKey({ code: 'Space', key: ' ', target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === true, 'speedkeys: το Space κάνει ακόμα παύση');
  UI.togglePause();
  ok(UI.isPaused() === false, 'speedkeys: επιστροφή σε κανονική ροή');
  ok(UI.getSpeed() === 1, 'speedkeys: η ταχύτητα μένει 1x μετά την παύση', String(UI.getSpeed()));
})();

/* ---------- 19. πληκτρολόγια Android με key="Unidentified" ---------- */
/* Κάποια Android πληκτρολόγια στέλνουν keydown με e.key === 'Unidentified' (ή 'Process').
   Ο παλιός κώδικας έβλεπε «υπάρχει key» και ΔΕΝ κοιτούσε ποτέ το e.code / e.keyCode,
   οπότε το 0 και το P δεν έκαναν παύση. Εδώ ελέγχουμε ότι πέφτουμε στο code/keyCode. */
(function () {
  var S19 = UI.getState();
  S19.gameOver = false;
  if (els.overlay.classList.contains('show')) els.oClose.fire('click', {});
  if (UI.isPaused()) UI.togglePause();
  ok(UI.isPaused() === false, 'unidentified: ξεκινά χωρίς παύση');

  // 19a. isPauseKey με key 'Unidentified' + code
  ok(UI.isPauseKey({ key: 'Unidentified', code: 'Digit0' }) === true, 'unidentified: «0» (Digit0) είναι πλήκτρο παύσης');
  ok(UI.isPauseKey({ key: 'Unidentified', code: 'Numpad0' }) === true, 'unidentified: Numpad0 είναι πλήκτρο παύσης');
  ok(UI.isPauseKey({ key: 'Unidentified', code: 'KeyP' }) === true, 'unidentified: «P» (KeyP) είναι πλήκτρο παύσης');
  ok(UI.isPauseKey({ key: 'Unidentified', code: 'Space' }) === true, 'unidentified: Space είναι πλήκτρο παύσης');
  ok(UI.isPauseKey({ key: 'Unidentified', keyCode: 48 }) === true, 'unidentified: keyCode 48 είναι πλήκτρο παύσης');
  ok(UI.isPauseKey({ key: 'Unidentified', keyCode: 96 }) === true, 'unidentified: keyCode 96 (numpad) είναι πλήκτρο παύσης');
  ok(UI.isPauseKey({ key: 'Unidentified', keyCode: 80 }) === true, 'unidentified: keyCode 80 είναι πλήκτρο παύσης');
  ok(UI.isPauseKey({ key: 'Unidentified', keyCode: 32 }) === true, 'unidentified: keyCode 32 είναι πλήκτρο παύσης');
  ok(UI.isPauseKey({ key: 'Unidentified', code: 'KeyA' }) === false, 'unidentified: το «A» δεν είναι πλήκτρο παύσης');
  ok(UI.isPauseKey({ key: 'Unidentified' }) === false, 'unidentified: σκέτο Unidentified δεν είναι πλήκτρο παύσης');
  ok(UI.isPauseKey({ key: 'Process', code: 'Digit0' }) === true, 'unidentified: και το «Process» (IME) πέφτει στο code');

  // 19b. handleKey: το «0» με Unidentified κάνει παύση και συνέχεια
  var preventedU0 = 0;
  UI.handleKey({ key: 'Unidentified', code: 'Digit0', target: makeEl('body'), preventDefault: function () { preventedU0++; } });
  ok(UI.isPaused() === true, 'unidentified: το «0» βάζει παύση', String(UI.isPaused()));
  ok(preventedU0 === 1, 'unidentified: preventDefault καλείται για το «0»', String(preventedU0));
  ok(els.btnPause.textContent === 'Συνέχεια', 'unidentified: το κουμπί δείχνει «Συνέχεια»', els.btnPause.textContent);

  UI.handleKey({ key: 'Unidentified', code: 'Digit0', target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === false, 'unidentified: δεύτερο «0» συνεχίζει τον χρόνο');

  // 19c. handleKey: το «P» με Unidentified κάνει παύση και συνέχεια
  var preventedUP = 0;
  UI.handleKey({ key: 'Unidentified', code: 'KeyP', target: makeEl('body'), preventDefault: function () { preventedUP++; } });
  ok(UI.isPaused() === true, 'unidentified: το «P» βάζει παύση', String(UI.isPaused()));
  ok(preventedUP === 1, 'unidentified: preventDefault καλείται για το «P»', String(preventedUP));
  UI.handleKey({ key: 'Unidentified', code: 'KeyP', target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === false, 'unidentified: δεύτερο «P» συνεχίζει τον χρόνο');

  // 19d. μόνο keyCode (χωρίς code) — παλιά Android WebView
  UI.handleKey({ key: 'Unidentified', keyCode: 48, target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === true, 'unidentified: keyCode 48 κάνει παύση');
  UI.handleKey({ key: 'Unidentified', keyCode: 80, target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === false, 'unidentified: keyCode 80 συνεχίζει τον χρόνο');

  // 19e. κρατημένο πλήκτρο με Unidentified = μία εναλλαγή
  UI.handleKey({ key: 'Unidentified', code: 'Digit0', repeat: true, target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === false, 'unidentified: το repeat δεν αλλάζει κατάσταση');

  // 19g. focus σε κουμπί: το «0»/«P» κάνουν παύση, το Space αφήνει το native click
  var btnU = makeEl('btnTestU', {});
  btnU.tagName = 'BUTTON';
  var preventedUBtn = 0;
  UI.handleKey({ key: 'Unidentified', code: 'Digit0', target: btnU, preventDefault: function () { preventedUBtn++; } });
  ok(UI.isPaused() === true, 'unidentified: «0» με focus σε κουμπί κάνει παύση');
  ok(preventedUBtn === 1, 'unidentified: το «0» δεν αφήνει το κουμπί να «πατηθεί»', String(preventedUBtn));
  UI.togglePause();

  var preventedUSpace = 0;
  UI.handleKey({ key: 'Unidentified', code: 'Space', target: btnU, preventDefault: function () { preventedUSpace++; } });
  ok(UI.isPaused() === false, 'unidentified: Space σε κουμπί με focus δεν κάνει παύση');
  ok(preventedUSpace === 0, 'unidentified: το Space αφήνει το native click του κουμπιού', String(preventedUSpace));

  // 19h. ανοιχτή σύνοψη ημέρας: το «0» με Unidentified δεν ξεκινά τον χρόνο
  var repU = { day: 9, revenue: 0, expenses: 0, delivered: 0, salaries: 0, upkeep: 0, rent: 0, fuel: 0, interest: 0, penalties: 0, passive: 0, net: 0, notes: [] };
  UI.showDaySummary(repU);
  ok(els.overlay.classList.contains('show'), 'unidentified: η σύνοψη είναι ανοιχτή');
  var preventedUSum = 0;
  UI.handleKey({ key: 'Unidentified', code: 'Digit0', target: makeEl('body'), preventDefault: function () { preventedUSum++; } });
  ok(UI.isPaused() === true, 'unidentified: «0» με ανοιχτή σύνοψη δεν ξεκινά τον χρόνο');
  ok(preventedUSum === 1, 'unidentified: preventDefault πίσω από τη σύνοψη', String(preventedUSum));
  els.oClose.fire('click', {});
  ok(UI.isPaused() === false, 'unidentified: μετά το κλείσιμο συνεχίζει ο χρόνος');

  // 19i. game over: καμία ενέργεια
  S19.gameOver = true;
  UI.handleKey({ key: 'Unidentified', code: 'Digit0', target: makeEl('body'), preventDefault: function () {} });
  ok(UI.isPaused() === false, 'unidentified: με game over το «0» δεν κάνει παύση');
  S19.gameOver = false;

  // 19j. ίδιο bug στα πλήκτρα ταχύτητας 1/2/3
  ok(UI.speedForKey({ key: 'Unidentified', code: 'Digit1' }) === 1, 'unidentified: «1» δίνει 1x', String(UI.speedForKey({ key: 'Unidentified', code: 'Digit1' })));
  ok(UI.speedForKey({ key: 'Unidentified', code: 'Digit2' }) === 2, 'unidentified: «2» δίνει 2x', String(UI.speedForKey({ key: 'Unidentified', code: 'Digit2' })));
  ok(UI.speedForKey({ key: 'Unidentified', code: 'Numpad3' }) === 4, 'unidentified: Numpad3 δίνει 4x', String(UI.speedForKey({ key: 'Unidentified', code: 'Numpad3' })));
  ok(UI.speedForKey({ key: 'Unidentified', keyCode: 50 }) === 2, 'unidentified: keyCode 50 δίνει 2x', String(UI.speedForKey({ key: 'Unidentified', keyCode: 50 })));
  ok(UI.speedForKey({ key: 'Unidentified', code: 'KeyA' }) === null, 'unidentified: το «A» δεν αλλάζει ταχύτητα');

  UI.setSpeed(1);
  UI.handleKey({ key: 'Unidentified', code: 'Digit3', target: makeEl('body'), preventDefault: function () {} });
  ok(UI.getSpeed() === 4, 'unidentified: το «3» βάζει 4x', String(UI.getSpeed()));
  UI.setSpeed(1);
  ok(UI.getSpeed() === 1, 'unidentified: επιστροφή σε 1x');
})();

/* ---------- αποτέλεσμα ---------- */
console.log('\nTENDA UI: ' + pass + ' pass, ' + fail + ' fail');
if (fail) {
  console.log('Αποτυχίες:');
  fails.forEach(function (f) { console.log('  ✗ ' + f); });
  process.exit(1);
}
