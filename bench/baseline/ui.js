/* TENDA COURIER — UI layer (DOM + canvas). Καλεί μόνο το TendaCore. */
(function () {
  'use strict';

  var C = (typeof TendaCore !== 'undefined') ? TendaCore : (typeof require !== 'undefined' ? require('./core.js') : null);
  if (!C) return;

  var S = null;
  var tab = 'tenders';
  var speed = 1;
  var paused = false;
  var lastSpeed = 1;
  var pausedBySummary = false;
  var pausedBeforeSummary = false;
  var acc = 0;
  var lastT = 0;
  var tipTimer = null;
  var hoverRegion = null;
  var selectedOrder = null;
  var bidDraft = {};

  var MIN_PER_SEC = 12;   // 1x: 12 λεπτά παιχνιδιού / δευτερόλεπτο

  /* ---------------- helpers ---------------- */
  function $(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function fmt(n) {
    n = Math.round(n || 0);
    return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, '.');
  }
  function pct(v) { return Math.round((v || 0) * 100) + '%'; }
  function hhmm(min) {
    var h = C.START_HOUR + Math.floor(min / 60);
    var m = Math.floor(min % 60);
    return (h < 10 ? '0' : '') + h + ':' + (m < 10 ? '0' : '') + m;
  }
  function regionName(id) { return C.regionById(id).name; }
  function orderTypeName(t) { return (C.ORDER_TYPES[t] || {}).name || t; }
  function orderIcon(t) { return (C.ORDER_TYPES[t] || {}).icon || '📦'; }

  /* ---------------- save / load ---------------- */
  function save() {
    try {
      if (typeof localStorage !== 'undefined') localStorage.setItem(C.SAVE_KEY, C.serialize(S));
    } catch (e) { /* ignore */ }
  }
  function load() {
    try {
      if (typeof localStorage === 'undefined') return null;
      var raw = localStorage.getItem(C.SAVE_KEY);
      if (!raw) return null;
      return C.deserialize(raw);
    } catch (e) { return null; }
  }

  /* ---------------- header ---------------- */
  function renderHeader() {
    var d = $('hDay'); if (d) d.textContent = S.day;
    var t = $('hTime'); if (t) t.textContent = hhmm(S.time);
    var neg = S.cash < 0;
    var c = $('hCash');
    if (c) {
      c.textContent = fmt(S.cash);
      if (neg) c.classList.add('neg'); else c.classList.remove('neg');
    }
    var cb = $('hCashBox');
    if (cb && cb.classList) {
      if (neg) cb.classList.add('neg'); else cb.classList.remove('neg');
    }
    var dv = $('hDeliv'); if (dv) dv.textContent = S.dayDelivered || 0;
    var r = $('hRep'); if (r) r.textContent = Math.round(S.rep);
    var sh = $('hShare'); if (sh) sh.textContent = pct(C.avgShare(S));
    var ot = $('hOnTime'); if (ot) ot.textContent = C.onTimePct(S) + '%';
    var lv = $('hLevel'); if (lv) lv.textContent = S.level;
    var w = C.weatherOf(S);
    var wv = $('hWeatherVal'); if (wv) wv.textContent = w.icon;
    var wb = $('hWeather');
    if (wb) {
      wb.setAttribute('title', 'Καιρός: ' + w.name + (w.delay ? ' — ' + w.desc : ''));
      if (wb.classList) {
        wb.classList.remove('rain'); wb.classList.remove('snow');
        if (w.id !== 'clear') wb.classList.add(w.id);
      }
    }
    setPauseUI();
  }

  /* ---------------- παύση χρόνου ---------------- */
  function setPauseUI() {
    var b = $('btnPause');
    if (!b) return;
    b.textContent = paused ? 'Συνέχεια' : 'Παύση';
    if (b.classList) {
      if (paused) b.classList.add('on'); else b.classList.remove('on');
    }
    // το tooltip κρατά ΠΑΝΤΑ τη συντόμευση (όπως στο index.html), αλλιώς χάνεται
    // μόλις πατηθεί Space / 0 / P ή το ίδιο το κουμπί
    b.setAttribute('title', (paused ? 'Συνέχεια χρόνου' : 'Παύση χρόνου') + ' (Space, 0 ή P)');
  }

  function togglePause() {
    if (paused) setSpeed(lastSpeed || 1);
    else { lastSpeed = speed || 1; setSpeed(0); }
    setPauseUI();
    return paused;
  }

  /* πληκτρολόγιο: Space = Παύση / Συνέχεια */
  function isTypingTarget(t) {
    if (!t) return false;
    var tag = String(t.tagName || '').toUpperCase();
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return true;
    return t.isContentEditable === true;
  }

  /* κουμπί/σύνδεσμος με focus: το Space πρέπει να «πατάει» το στοιχείο, όχι να κάνει παύση */
  function isButtonTarget(t) {
    if (!t) return false;
    var tag = String(t.tagName || '').toUpperCase();
    return tag === 'BUTTON' || tag === 'A' || tag === 'SUMMARY';
  }

  function focusedEl() {
    if (typeof document !== 'undefined' && document && document.activeElement) return document.activeElement;
    return null;
  }

  /* ανοιχτό παράθυρο (σύνοψη ημέρας / οδηγός / game over) */
  function overlayOpen() {
    var ov = $('overlay');
    return !!(ov && ov.classList && ov.classList.contains('show'));
  }

  /* ανήκει το στοιχείο στο ανοιχτό παράθυρο; (κουμπιά του overlay πρέπει να πατιούνται) */
  function inOverlay(t) {
    var ov = $('overlay');
    if (!ov || !t) return false;
    if (t === ov) return true;
    if (ov.contains) return !!ov.contains(t);
    var p = t.parentNode;
    while (p) { if (p === ov) return true; p = p.parentNode; }
    return false;
  }

  /* Μερικά πληκτρολόγια Android (WebView / IME) στέλνουν keydown με
     e.key === 'Unidentified' (ή 'Process' / 'Dead'). Ένα τέτοιο key δεν λέει
     ΤΙΠΟΤΑ για το πλήκτρο: αν το κρατήσουμε, το 0 / P / 1 / 2 / 3 δεν
     αναγνωρίζονται ποτέ. Σε αυτή την περίπτωση πέφτουμε στο e.code και στο
     e.keyCode, που τα στέλνει σωστά το Android. */
  var UNKNOWN_KEYS = { 'Unidentified': 1, 'Process': 1, 'Dead': 1 };

  function keyName(e) {
    if (!e) return '';
    var k = (typeof e.key === 'string') ? e.key : '';
    if (!k) return '';
    if (Object.prototype.hasOwnProperty.call(UNKNOWN_KEYS, k)) return '';
    return k;
  }

  /* πλήκτρα 1 / 2 / 3 = τα κουμπιά ταχύτητας 1x / 2x / 4x (ίδια σειρά με το header) */
  var SPEED_KEYS = { '1': 1, '2': 2, '3': 4 };

  function speedForKey(e) {
    if (!e) return null;
    var k = keyName(e);
    if (k) {
      if (Object.prototype.hasOwnProperty.call(SPEED_KEYS, k)) return SPEED_KEYS[k];
      return null;                       // υπάρχει key και δεν είναι 1/2/3
    }
    var code = e.code || '';
    if (code === 'Digit1' || code === 'Numpad1') return 1;
    if (code === 'Digit2' || code === 'Numpad2') return 2;
    if (code === 'Digit3' || code === 'Numpad3') return 4;
    var kc = e.keyCode || e.which || 0;  // παλιά browsers
    if (kc === 49 || kc === 97) return 1;
    if (kc === 50 || kc === 98) return 2;
    if (kc === 51 || kc === 99) return 4;
    return null;
  }

  /* πλήκτρα παύσης: Space, 0 (μηδέν) και P κάνουν το ίδιο — Παύση / Συνέχεια */
  function isPauseKey(e) {
    if (!e) return false;
    var k = keyName(e);
    if (k) return k === ' ' || k === 'Spacebar' || k === '0' || k === 'p' || k === 'P';
    if (e.code === 'Space' || e.code === 'Digit0' || e.code === 'Numpad0' || e.code === 'KeyP') return true;
    var kc = e.keyCode || e.which || 0;   // παλιά browsers
    return kc === 32 || kc === 48 || kc === 96 || kc === 80;
  }

  function handleKey(e) {
    if (!e || !S || S.gameOver) return;
    var tgt = e.target || focusedEl();
    var act = focusedEl();
    // πεδίο κειμένου: γράφει ο χρήστης — άφησε το πλήκτρο στο πεδίο
    if (isTypingTarget(tgt) || isTypingTarget(act)) return;

    // 1 / 2 / 3 = ταχύτητα (όχι όταν είναι ανοιχτό παράθυρο: σύνοψη ημέρας / οδηγός / τέλος)
    var spKey = speedForKey(e);
    if (spKey !== null) {
      if (overlayOpen()) return;
      if (e.preventDefault) e.preventDefault();
      if (e.repeat) return;            // κρατημένο πλήκτρο = μία αλλαγή
      setSpeed(spKey);
      return;
    }

    // Space, 0 ή P = Παύση / Συνέχεια
    if (!isPauseKey(e)) return;
    // το Space «πατάει» το κουμπί που έχει focus (native click)· το 0 και το P δεν
    // έχουν native ενέργεια σε κουμπί, οπότε κάνουν πάντα παύση
    var isSpaceKey = e.code === 'Space' || keyName(e) === ' ' || keyName(e) === 'Spacebar' ||
      e.keyCode === 32 || e.which === 32;

    // ανοιχτό παράθυρο: ΜΟΝΟ τα δικά του κουμπιά επιτρέπονται (native click).
    // Ο έλεγχος γίνεται ΠΡΙΝ από τον έλεγχο κουμπιού, αλλιώς ένα κουμπί με focus
    // εκτός overlay (#btnPause / #btnEndDay) θα ενεργούσε πίσω από το παράθυρο.
    if (overlayOpen()) {
      if (inOverlay(tgt) || inOverlay(act)) return;
      if (e.preventDefault) e.preventDefault();
      // η σύνοψη ημέρας παγώνει τον χρόνο: το Space δεν τον ξεκινά από πίσω
      if (pausedBySummary) return;
      if (e.repeat) return;
      togglePause();
      return;
    }

    // κουμπί με focus: άφησε τον browser να το πατήσει (native click), χωρίς preventDefault
    if (isSpaceKey && (isButtonTarget(tgt) || isButtonTarget(act))) return;
    if (e.preventDefault) e.preventDefault();
    if (e.repeat) return;              // κρατημένο πλήκτρο = μία εναλλαγή
    togglePause();
  }

  function renderTicker() {
    var el = $('tickerText');
    if (!el) return;
    var last = S.log.length ? S.log[S.log.length - 1] : null;
    if (!last) { el.textContent = 'Καλώς ήρθες στην TENDA COURIER.'; return; }
    el.textContent = 'Ημ. ' + last.d + ' · ' + last.m;
    el.className = last.k === 'good' ? 'good' : (last.k === 'bad' ? 'bad' : (last.k === 'warn' ? 'warn' : ''));
  }

  function renderAlerts() {
    var box = $('alerts');
    if (!box) return;
    var list = C.alerts(S);
    var html = '';
    for (var i = 0; i < list.length; i++) {
      html += '<div class="alert' + (list[i].k === 'tender' ? ' warn' : '') + '">' + esc(list[i].m) + '</div>';
    }
    box.innerHTML = html;
  }

  /* ---------------- canvas map ---------------- */
  var PAD = 0.10;
  function mapSize() {
    var cv = $('map');
    if (!cv) return { w: 600, h: 400 };
    var w = cv.clientWidth || cv.width || 600;
    var h = cv.clientHeight || cv.height || 400;
    return { w: w, h: h };
  }
  function PX(x, w) { return (PAD + (x / 100) * (1 - 2 * PAD)) * w; }
  function PY(y, h) { return (PAD + (y / 100) * (1 - 2 * PAD)) * h; }

  function draw() {
    var cv = $('map');
    if (!cv || !cv.getContext) return;
    var ctx = cv.getContext('2d');
    if (!ctx) return;
    var sz = mapSize();
    var dpr = (typeof window !== 'undefined' && window.devicePixelRatio) || 1;
    if (cv.width !== Math.round(sz.w * dpr) || cv.height !== Math.round(sz.h * dpr)) {
      cv.width = Math.round(sz.w * dpr);
      cv.height = Math.round(sz.h * dpr);
    }
    if (ctx.setTransform) ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    var w = sz.w, h = sz.h;

    ctx.clearRect(0, 0, w, h);

    // δρόμοι (links)
    ctx.lineWidth = 1.4;
    for (var i = 0; i < C.REGIONS.length; i++) {
      var a = C.REGIONS[i];
      for (var j = 0; j < a.links.length; j++) {
        var b = C.regionById(a.links[j]);
        if (!b || b.id < a.id) continue;
        var unlocked = a.unlock <= S.level && b.unlock <= S.level;
        ctx.strokeStyle = unlocked ? 'rgba(78,161,255,.22)' : 'rgba(120,140,170,.10)';
        ctx.beginPath();
        ctx.moveTo(PX(a.x, w), PY(a.y, h));
        ctx.lineTo(PX(b.x, w), PY(b.y, h));
        ctx.stroke();
      }
    }

    // περιοχές
    for (var k = 0; k < C.REGIONS.length; k++) {
      var r = C.REGIONS[k];
      var x = PX(r.x, w), y = PY(r.y, h);
      var locked = r.unlock > S.level;
      var share = locked ? 0 : C.marketShare(S, r.id);
      var hasH = C.hasHub(S, r.id);
      var rad = hasH ? 15 : 11;

      // heat overlay ζήτησης
      if (!locked) {
        var heat = Math.min(1, r.demand * (1 + C.campaignBoost(S, r.id)));
        ctx.beginPath();
        ctx.arc(x, y, rad + 12 + heat * 8, 0, Math.PI * 2);
        ctx.fillStyle = 'rgba(78,161,255,' + (0.05 + heat * 0.07).toFixed(3) + ')';
        ctx.fill();
      }

      // δακτύλιος μεριδίου
      if (!locked) {
        ctx.beginPath();
        ctx.arc(x, y, rad + 5, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * share);
        ctx.strokeStyle = share >= 0.6 ? '#3ddc84' : (share >= 0.35 ? '#ffc857' : '#ff6b6b');
        ctx.lineWidth = 2.6;
        ctx.stroke();
      }

      // κόμβος
      ctx.beginPath();
      ctx.arc(x, y, rad, 0, Math.PI * 2);
      ctx.fillStyle = locked ? '#1a2436' : r.color;
      ctx.globalAlpha = locked ? 0.45 : 0.9;
      ctx.fill();
      ctx.globalAlpha = 1;
      ctx.strokeStyle = hasH ? '#ffffff' : 'rgba(255,255,255,.25)';
      ctx.lineWidth = hasH ? 2 : 1;
      ctx.stroke();

      // hub icon
      if (hasH) {
        ctx.fillStyle = '#04101f';
        ctx.font = 'bold 11px system-ui, sans-serif';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText('H', x, y + 0.5);
      }

      // όνομα
      ctx.fillStyle = locked ? 'rgba(143,163,191,.5)' : '#cfe0f5';
      ctx.font = '9.5px system-ui, sans-serif';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'top';
      ctx.fillText(locked ? '🔒 ' + r.name : r.name, x, y + rad + 4);

      if (!locked) {
        ctx.fillStyle = 'rgba(143,163,191,.85)';
        ctx.font = '8.5px system-ui, sans-serif';
        ctx.fillText(pct(share), x, y + rad + 15);
      }
    }

    // κινούμενοι διανομείς
    var now = C.absOf(S);
    for (var m = 0; m < S.orders.length; m++) {
      var o = S.orders[m];
      if (!o.assignedTo || !o.eta) continue;
      var from = C.regionById(o.from), to = C.regionById(o.to);
      var start = o.eta - 60;
      var prog = Math.max(0, Math.min(1, (now - start) / Math.max(1, o.eta - start)));
      var cx = PX(from.x + (to.x - from.x) * prog, w);
      var cy = PY(from.y + (to.y - from.y) * prog, h);
      var late = now > o.deadline;
      ctx.beginPath();
      ctx.arc(cx, cy, 3.2, 0, Math.PI * 2);
      ctx.fillStyle = late ? '#ff6b6b' : '#3ddc84';
      ctx.fill();
    }

    // hover highlight
    if (hoverRegion) {
      var hr = C.regionById(hoverRegion);
      ctx.beginPath();
      ctx.arc(PX(hr.x, w), PY(hr.y, h), 20, 0, Math.PI * 2);
      ctx.strokeStyle = 'rgba(255,255,255,.55)';
      ctx.lineWidth = 1.5;
      ctx.stroke();
    }
  }

  function regionAt(clientX, clientY) {
    var cv = $('map');
    if (!cv || !cv.getBoundingClientRect) return null;
    var rect = cv.getBoundingClientRect();
    var sz = mapSize();
    var mx = clientX - rect.left;
    var my = clientY - rect.top;
    var best = null, bestD = 1e9;
    for (var i = 0; i < C.REGIONS.length; i++) {
      var r = C.REGIONS[i];
      var dx = mx - PX(r.x, sz.w);
      var dy = my - PY(r.y, sz.h);
      var d = Math.sqrt(dx * dx + dy * dy);
      if (d < 26 && d < bestD) { bestD = d; best = r; }
    }
    return best;
  }

  function showTip(r, clientX, clientY) {
    var tip = $('tip');
    if (!tip || !r) return;
    var locked = r.unlock > S.level;
    var html = '<b>' + esc(r.name) + '</b><br>';
    if (locked) {
      html += '🔒 Ξεκλειδώνει στο επίπεδο ' + r.unlock;
    } else {
      var share = C.marketShare(S, r.id);
      html += 'Μερίδιο: <b>' + pct(share) + '</b><br>';
      html += 'Ζήτηση: ' + Math.round(r.demand * 100) + '% · Traffic: ' + Math.round(r.traffic * 100) + '%<br>';
      html += 'Τιμές: ×' + r.price.toFixed(2) + '<br>';
      html += C.hasHub(S, r.id) ? '🏢 Hub: ' + C.HUB_TYPES[C.hubOf(S, r.id).type].name : '⚠️ Χωρίς hub (+40% χρόνος)';
    }
    tip.innerHTML = html;
    tip.classList.add('show');
    var wrap = $('mapWrap');
    if (wrap && wrap.getBoundingClientRect) {
      var wr = wrap.getBoundingClientRect();
      var lx = clientX - wr.left + 14;
      var ly = clientY - wr.top + 14;
      if (lx > wr.width - 200) lx = wr.width - 200;
      if (ly > wr.height - 110) ly = wr.height - 110;
      tip.style.left = Math.max(4, lx) + 'px';
      tip.style.top = Math.max(4, ly) + 'px';
    }
  }
  function hideTip() {
    var tip = $('tip');
    if (tip) tip.classList.remove('show');
  }

  /* ---------------- views ---------------- */
  function card(title, sub, body, cls) {
    return '<div class="card ' + (cls || '') + '">' +
      '<div class="card-head"><span class="card-title">' + title + '</span>' +
      (sub ? '<span class="card-sub">' + sub + '</span>' : '') + '</div>' +
      body + '</div>';
  }

  function viewTenders() {
    var open = S.tenders.filter(function (t) { return t.status === 'open'; });
    var html = '<div class="sect-title">Ανοιχτοί διαγωνισμοί (' + open.length + ')</div>';
    if (!open.length) {
      html += '<div class="empty">Κανένας ανοιχτός διαγωνισμός.<br>Νέοι έρχονται κάθε πρωί.</div>';
    }
    for (var i = 0; i < open.length; i++) {
      var t = open[i];
      var d = bidDraft[t.id] || (bidDraft[t.id] = {
        price: Math.round(t.budget * 0.95 * 100) / 100,
        sla: Math.min(99, Math.round(C.achievableSla(S, t))),
        extras: []
      });
      var fit = C.achievableSla(S, t);
      var risk = d.sla - fit;
      var riskCls = risk > 6 ? 'bad' : (risk > 0 ? 'warn' : 'good');
      var riskTxt = risk > 6 ? 'Υψηλό ρίσκο ρήτρας' : (risk > 0 ? 'Οριακό' : 'Ασφαλές');
      var minsLeft = Math.max(0, t.expires - C.absOf(S));

      var body = '<div class="chips">';
      for (var j = 0; j < t.regions.length; j++) body += '<span class="chip acc">' + esc(regionName(t.regions[j])) + '</span>';
      body += '<span class="chip">' + t.volume + ' δέματα/ημ.</span>';
      body += '<span class="chip">' + t.days + ' ημέρες</span>';
      body += '<span class="chip">' + esc(orderTypeName(t.type)) + '</span>';
      body += '<span class="chip">min SLA ' + t.minSla + '%</span>';
      body += '<span class="chip bad">ρήτρα ' + fmt(t.penalty) + '</span>';
      if (t.public) body += '<span class="chip warn">ΔΗΜΟΣΙΟΣ</span>';
      body += '</div>';

      body += '<div class="row between" style="margin:4px 0">' +
        '<span class="card-sub">Προϋπολογισμός <b>' + t.budget.toFixed(2) + '</b>/δέμα</span>' +
        '<span class="card-sub">Λήγει σε ' + Math.round(minsLeft) + '′</span></div>';

      body += '<div class="row" style="margin:6px 0">' +
        '<label class="card-sub">Τιμή</label>' +
        '<input type="number" step="0.05" min="0.5" data-bid-price="' + t.id + '" value="' + d.price + '">' +
        '<label class="card-sub">SLA %</label>' +
        '<input type="number" step="1" min="50" max="100" data-bid-sla="' + t.id + '" value="' + d.sla + '">' +
        '</div>';

      body += '<div class="chips">';
      var exKeys = Object.keys(C.EXTRAS);
      for (var e = 0; e < exKeys.length; e++) {
        var ek = exKeys[e];
        var on = d.extras.indexOf(ek) >= 0;
        body += '<button class="btn sm ' + (on ? 'primary' : '') + '" data-bid-extra="' + t.id + '|' + ek + '">' +
          esc(C.EXTRAS[ek].name) + ' +' + C.EXTRAS[ek].cost + '</button>';
      }
      body += '</div>';

      body += '<div class="row between" style="margin-top:6px">' +
        '<span class="chip ' + riskCls + '">' + riskTxt + ' (δυνατότητα ' + Math.round(fit) + '%)</span>' +
        '<span class="row">' +
        '<button class="btn sm" data-skip="' + t.id + '">Παράλειψη</button>' +
        '<button class="btn primary" data-bid="' + t.id + '">Δώσε προσφορά</button>' +
        '</span></div>';

      html += card(esc(t.client), 'τέλος ημ. ' + (S.day + Math.ceil(minsLeft / C.DAY_MIN)), body, 'hot');
    }

    // ενεργά συμβόλαια
    if (S.contracts.length) {
      html += '<div class="sect-title">Ενεργά συμβόλαια (' + S.contracts.length + ')</div>';
      for (var c = 0; c < S.contracts.length; c++) {
        var ct = S.contracts[c];
        var onTime = ct.dayDelivered > 0 ? (ct.dayDelivered - ct.dayLate) / ct.dayDelivered : 1;
        var barCls = onTime * 100 >= ct.minSla ? 'good' : 'bad';
        var b = '<div class="chips">' +
          '<span class="chip acc">' + ct.price.toFixed(2) + '/δέμα</span>' +
          '<span class="chip">' + ct.volume + '/ημ.</span>' +
          '<span class="chip">' + ct.daysLeft + '/' + ct.totalDays + ' ημ.</span>' +
          '<span class="chip ' + (onTime * 100 >= ct.minSla ? 'good' : 'bad') + '">on-time ' + Math.round(onTime * 100) + '%</span>' +
          '</div>' +
          '<div class="bar ' + barCls + '"><i style="width:' + Math.round(onTime * 100) + '%"></i></div>' +
          '<div class="card-sub">Παραδόθηκαν ' + ct.delivered + ' · έσοδα ' + fmt(ct.revenue) + ' · ρήτρες ' + fmt(ct.penalties) + '</div>';
        html += card(esc(ct.client), 'min SLA ' + ct.minSla + '%', b, 'won');
      }
    }
    return html;
  }

  function viewOrders() {
    var queued = S.orders.filter(function (o) { return !o.assignedTo; });
    var transit = S.orders.filter(function (o) { return o.assignedTo; });
    var now = C.absOf(S);
    var html = '<div class="row between"><span class="sect-title">Ουρά (' + queued.length + ')</span>' +
      '<button class="btn sm primary" data-auto="1">Αυτόματη ανάθεση</button></div>';

    if (!queued.length) html += '<div class="empty">Καμία παραγγελία σε αναμονή.</div>';
    for (var i = 0; i < queued.length && i < 40; i++) {
      var o = queued[i];
      var left = o.deadline - now;
      var cls = left < 60 ? 'bad' : (left < 180 ? 'warn' : 'good');
      var sel = selectedOrder === o.id ? 'hot' : '';
      var body = '<div class="chips">' +
        '<span class="chip">' + orderIcon(o.type) + ' ' + esc(orderTypeName(o.type)) + '</span>' +
        '<span class="chip">' + esc(regionName(o.from)) + ' → ' + esc(regionName(o.to)) + '</span>' +
        '<span class="chip">β. ' + o.weight + '</span>' +
        '<span class="chip good">' + fmt(o.reward) + '</span>' +
        '<span class="chip ' + cls + '">' + Math.round(left) + '′</span>' +
        (o.spot ? '<span class="chip warn">SPOT</span>' : '') +
        '</div>';
      body += '<div class="row"><button class="btn sm" data-pick="' + o.id + '">Επιλογή</button>' +
        '<button class="btn sm primary" data-quick="' + o.id + '">Ανάθεση σε διαθέσιμο</button></div>';
      html += card('Παραγγελία #' + o.id, '', body, sel);
    }

    if (transit.length) {
      html += '<div class="sect-title">Σε δρόμο (' + transit.length + ')</div>';
      for (var j = 0; j < transit.length && j < 30; j++) {
        var t = transit[j];
        var c = C.getCourier(S, t.assignedTo);
        var eta = Math.max(0, t.eta - now);
        var late = now > t.deadline;
        var b2 = '<div class="chips">' +
          '<span class="chip">' + orderIcon(t.type) + ' ' + esc(orderTypeName(t.type)) + '</span>' +
          '<span class="chip">' + esc(regionName(t.from)) + ' → ' + esc(regionName(t.to)) + '</span>' +
          '<span class="chip ' + (late ? 'bad' : 'good') + '">' + (late ? 'ΚΑΘΥΣΤΕΡΕΙ' : 'ETA ' + Math.round(eta) + '′') + '</span>' +
          '<span class="chip acc">' + esc(c ? c.name : '—') + '</span>' +
          '</div>' +
          '<div class="row"><button class="btn sm bad" data-unassign="' + t.id + '">Ακύρωση ανάθεσης</button></div>';
        html += card('#' + t.id, fmt(t.reward), b2);
      }
    }
    return html;
  }

  function viewHubs() {
    var html = '<div class="sect-title">Κέντρα διανομής (' + S.hubs.length + ')</div>';
    for (var i = 0; i < S.hubs.length; i++) {
      var h = S.hubs[i];
      var d = C.HUB_TYPES[h.type];
      var cap = C.hubCapacity(S, h);
      var body = '<div class="chips">' +
        '<span class="chip acc">' + d.icon + ' ' + esc(d.name) + '</span>' +
        '<span class="chip">' + esc(regionName(h.region)) + '</span>' +
        '<span class="chip">χωρ. ' + cap + '</span>' +
        '<span class="chip">διαλογή ×' + d.sort + '</span>' +
        '<span class="chip">ενοίκιο ' + d.rent + '/ημ.</span>' +
        '<span class="chip">upg ' + h.upgrades + '/3</span>' +
        '</div>' +
        '<div class="row"><button class="btn sm" data-hubup="' + h.region + '">Αναβάθμιση</button></div>';
      html += card(esc(regionName(h.region)), '', body);
    }

    html += '<div class="sect-title">Νέο κέντρο</div>';
    var regs = C.unlockedRegions(S);
    for (var r = 0; r < regs.length; r++) {
      var reg = regs[r];
      if (C.hasHub(S, reg.id)) continue;
      var body2 = '<div class="chips">';
      var keys = Object.keys(C.HUB_TYPES);
      for (var k = 0; k < keys.length; k++) {
        var hk = keys[k], hd = C.HUB_TYPES[hk];
        if (hd.unlock > S.level) continue;
        if (hd.ferryOnly && !reg.ferry) continue;
        body2 += '<button class="btn sm" data-hubbuild="' + reg.id + '|' + hk + '">' +
          hd.icon + ' ' + esc(hd.name) + ' · ' + fmt(hd.cost) + '</button>';
      }
      body2 += '</div>';
      html += card(esc(reg.name), 'ζήτηση ' + Math.round(reg.demand * 100) + '%', body2);
    }
    return html;
  }

  function viewFleet() {
    var html = '<div class="sect-title">Στόλος (' + S.fleet.length + ' · χωρ. ' + C.totalCapacity(S) + ')</div>';
    for (var i = 0; i < S.fleet.length; i++) {
      var v = S.fleet[i];
      var d = C.VEHICLES[v.type];
      var owner = null;
      for (var s = 0; s < S.staff.length; s++) if (S.staff[s].vehicleId === v.id) owner = S.staff[s];
      var condCls = v.condition < 30 ? 'bad' : (v.condition < 60 ? 'warn' : 'good');
      var svc = C.needsService(v);
      var body = '<div class="chips">' +
        '<span class="chip acc">' + d.icon + ' ' + esc(d.name) + '</span>' +
        '<span class="chip">χωρ. ' + C.capacityOf(S, v) + '</span>' +
        '<span class="chip">ταχ. ×' + d.speed.toFixed(2) + '</span>' +
        '<span class="chip ' + condCls + '">κατάσταση ' + Math.round(v.condition) + '%</span>' +
        '<span class="chip">lv ' + v.level + '/3</span>' +
        (v.leased ? '<span class="chip warn">LEASING</span>' : '') +
        (v.broken ? '<span class="chip bad">ΒΛΑΒΗ</span>' : '') +
        (svc ? '<span class="chip svc">Χρειάζεται service</span>' : '') +
        (owner ? '<span class="chip">' + esc(owner.name) + '</span>' : '<span class="chip bad">χωρίς οδηγό</span>') +
        '</div>' +
        '<div class="row">' +
        '<button class="btn sm" data-vsvc="' + v.id + '">Service</button>' +
        '<button class="btn sm" data-vup="' + v.id + '">Αναβάθμιση</button>' +
        '<button class="btn sm bad" data-vsell="' + v.id + '">Πώληση</button>' +
        '</div>';
      html += card('#' + v.id, 'upkeep ' + d.upkeep + '/ημ.', body, svc ? 'svc' : '');
    }

    html += '<div class="sect-title">Αγορά οχήματος</div>';
    var keys = Object.keys(C.VEHICLES);
    var body2 = '<div class="chips">';
    for (var k = 0; k < keys.length; k++) {
      var vk = keys[k], vd = C.VEHICLES[vk];
      var locked = vd.unlock > S.level || (vk === 'drone' && !C.has(S, 'dronelane'));
      body2 += '<button class="btn sm" ' + (locked ? 'disabled' : '') + ' data-vbuy="' + vk + '|0">' +
        vd.icon + ' ' + esc(vd.name) + ' · ' + fmt(vd.price) + '</button>';
      body2 += '<button class="btn sm" ' + (locked ? 'disabled' : '') + ' data-vbuy="' + vk + '|1">' +
        'lease ' + fmt(Math.round(vd.price * 0.25)) + '</button>';
    }
    body2 += '</div>';
    html += card('Αγορά / Leasing', '', body2);
    return html;
  }

  function viewStaff() {
    var html = '<div class="sect-title">Προσωπικό (' + S.staff.length + ')</div>';
    for (var i = 0; i < S.staff.length; i++) {
      var c = S.staff[i];
      var v = c.vehicleId ? C.getVehicle(S, c.vehicleId) : null;
      var load = C.courierLoad(S, c);
      var cap = v ? C.capacityOf(S, v) : 0;
      var morCls = c.morale < 35 ? 'bad' : (c.morale < 60 ? 'warn' : 'good');
      var body = '<div class="chips">' +
        '<span class="chip">ταχ. ' + c.speed + '</span>' +
        '<span class="chip">φροντίδα ' + c.care + '</span>' +
        '<span class="chip">αξιοπ. ' + c.reliability + '</span>' +
        '<span class="chip">μισθός ' + c.salary + '</span>' +
        '<span class="chip ' + morCls + '">ηθικό ' + Math.round(c.morale) + '</span>' +
        '<span class="chip">εκπ. ' + c.training + '/3</span>' +
        '<span class="chip ' + (v ? 'acc' : 'bad') + '">' + (v ? v.icon + ' ' + esc(v.name) : 'χωρίς όχημα') + '</span>' +
        (v ? '<span class="chip">φόρτος ' + load + '/' + cap + '</span>' : '') +
        '</div>' +
        '<div class="row">' +
        '<button class="btn sm" data-ctrain="' + c.id + '">Εκπαίδευση</button>' +
        '<button class="btn sm" data-craise="' + c.id + '">Αύξηση</button>' +
        '<button class="btn sm bad" data-cfire="' + c.id + '">Απόλυση</button>' +
        '</div>';
      html += card(esc(c.name), 'από ημ. ' + c.hired, body);
    }

    html += '<div class="sect-title">Πρόσληψη</div>';
    var free = S.fleet.filter(function (v) {
      for (var s = 0; s < S.staff.length; s++) if (S.staff[s].vehicleId === v.id) return false;
      return true;
    });
    var body2 = '<div class="row"><button class="btn primary" data-hire="0">Πρόσληψη (300)</button></div>';
    if (free.length) {
      body2 += '<div class="chips">';
      for (var f = 0; f < free.length; f++) {
        body2 += '<button class="btn sm" data-hire="' + free[f].id + '">+ με ' + free[f].icon + ' ' + esc(free[f].name) + '</button>';
      }
      body2 += '</div>';
    }
    html += card('Νέος διανομέας', '', body2);

    // ανάθεση οχήματος
    if (S.staff.length && S.fleet.length) {
      html += '<div class="sect-title">Ανάθεση οχήματος</div>';
      var body3 = '';
      for (var s2 = 0; s2 < S.staff.length; s2++) {
        var cc = S.staff[s2];
        body3 += '<div class="row" style="margin:3px 0"><span class="card-sub" style="min-width:70px">' + esc(cc.name) + '</span>';
        for (var vv = 0; vv < S.fleet.length; vv++) {
          var fv = S.fleet[vv];
          var isMine = cc.vehicleId === fv.id;
          body3 += '<button class="btn sm ' + (isMine ? 'primary' : '') + '" data-cveh="' + cc.id + '|' + fv.id + '">' + fv.icon + '</button>';
        }
        body3 += '</div>';
      }
      html += card('', '', body3);
    }
    return html;
  }

  function viewUpgrades() {
    var html = '';
    var branches = { A: 'Υποδομή', B: 'Τεχνολογία', C: 'Εμπορικό' };
    var keys = Object.keys(branches);
    for (var b = 0; b < keys.length; b++) {
      var br = keys[b];
      html += '<div class="sect-title">' + branches[br] + '</div>';
      for (var i = 0; i < C.UPGRADES.length; i++) {
        var u = C.UPGRADES[i];
        if (u.branch !== br) continue;
        var st = S.upgrades[u.id];
        var done = st && st.status === 'done';
        var building = st && st.status === 'building';
        var reqOk = !u.req || C.has(S, u.req);
        var body = '<div class="card-sub">' + esc(u.desc) + '</div>' +
          '<div class="row between" style="margin-top:5px">' +
          '<span class="chip ' + (done ? 'good' : (building ? 'warn' : (reqOk ? 'acc' : 'bad'))) + '">' +
          (done ? 'ΕΝΕΡΓΗ' : (building ? 'ΣΕ ΚΑΤΑΣΚΕΥΗ ' + st.left + 'ημ.' : (reqOk ? fmt(u.cost) : 'απαιτεί ' + u.req))) +
          '</span>' +
          (done || building ? '' : '<button class="btn sm ' + (reqOk ? 'primary' : '') + '" ' + (reqOk ? '' : 'disabled') + ' data-upg="' + u.id + '">Αγορά</button>') +
          '</div>';
        html += card(esc(u.name), u.days + 'ημ.', body, done ? 'won' : '');
      }
    }
    return html;
  }

  function viewRivals() {
    var html = '<div class="sect-title">Μερίδιο αγοράς ανά περιοχή</div>';
    var regs = C.unlockedRegions(S);
    for (var i = 0; i < regs.length; i++) {
      var r = regs[i];
      var share = C.marketShare(S, r.id);
      var cls = share >= 0.6 ? 'good' : (share >= 0.35 ? 'warn' : 'bad');
      var body = '<div class="bar ' + cls + '"><i style="width:' + Math.round(share * 100) + '%"></i></div>' +
        '<div class="card-sub">Εσύ ' + pct(share) + ' · ' + (C.hasHub(S, r.id) ? 'hub ✓' : 'χωρίς hub') + '</div>';
      html += card(esc(r.name), '', body);
    }

    html += '<div class="sect-title">Αντίπαλοι (' + S.rivals.length + ')</div>';
    for (var j = 0; j < S.rivals.length; j++) {
      var rv = S.rivals[j];
      var chk = C.canAcquire(S, rv.id);
      var body2 = '<div class="chips">' +
        '<span class="chip">φήμη ' + Math.round(rv.rep) + '</span>' +
        '<span class="chip">τιμή ×' + rv.price.toFixed(2) + '</span>' +
        '<span class="chip">επιθετικότητα ' + rv.aggr.toFixed(2) + '</span>' +
        '<span class="chip">δύναμη ' + rv.strength.toFixed(2) + '</span>' +
        '<span class="chip acc">έδρα ' + esc(regionName(rv.home)) + '</span>' +
        '</div>' +
        '<div class="row"><button class="btn sm ' + (chk.ok ? 'good' : '') + '" ' + (chk.ok ? '' : 'disabled') +
        ' data-acq="' + rv.id + '">Εξαγορά · ' + fmt(C.acquireCost(S, rv.id)) + '</button>' +
        (chk.ok ? '' : '<span class="card-sub">' + esc(chk.reason) + '</span>') +
        '</div>';
      html += card(esc(rv.name), '', body2);
    }

    html += '<div class="sect-title">Marketing</div>';
    var body3 = '<div class="chips">';
    for (var k = 0; k < regs.length; k++) {
      body3 += '<button class="btn sm" data-camp="' + regs[k].id + '">📣 ' + esc(regs[k].name) + ' · 1.200</button>';
    }
    body3 += '</div>';
    html += card('Campaign περιοχής', '+35% μερίδιο, 5 ημέρες', body3);
    return html;
  }

  function viewMoney() {
    var rep = S.lastDayReport;
    var html = '<div class="sect-title">Χθεσινή ημέρα</div>';
    if (!rep) {
      html += '<div class="empty">Δεν έχει κλείσει ακόμη ημέρα.</div>';
    } else {
      var rows = [
        ['Έσοδα παραδόσεων', rep.revenue || 0],
        ['Μισθοί', -rep.salaries],
        ['Συντήρηση οχημάτων', -rep.upkeep],
        ['Ενοίκια hubs', -rep.rent],
        ['Καύσιμα', -rep.fuel],
        ['Τόκοι δανείου', -rep.interest],
        ['Ρήτρες', -rep.penalties],
        ['Παθητικό εισόδημα', rep.passive]
      ];
      var body = '';
      for (var i = 0; i < rows.length; i++) {
        if (!rows[i][1]) continue;
        body += '<div class="row between"><span class="card-sub">' + rows[i][0] + '</span>' +
          '<b style="color:' + (rows[i][1] < 0 ? 'var(--bad)' : 'var(--good)') + '">' + fmt(rows[i][1]) + '</b></div>';
      }
      body += '<div class="row between"><span class="card-sub">Σύνολο εξόδων</span>' +
        '<b style="color:var(--bad)">' + fmt(-(rep.expenses || 0)) + '</b></div>' +
        '<div class="bar ' + (rep.net >= 0 ? 'good' : 'bad') + '"><i style="width:100%"></i></div>' +
        '<div class="row between"><b>Καθαρό</b><b style="color:' + (rep.net >= 0 ? 'var(--good)' : 'var(--bad)') + '">' + fmt(rep.net) + '</b></div>';
      html += card('Ημέρα ' + rep.day, '', body);
    }

    html += '<div class="sect-title">Τιμολόγηση υπηρεσιών</div>';
    var keys = Object.keys(C.ORDER_TYPES);
    var body2 = '';
    for (var k = 0; k < keys.length; k++) {
      var kk = keys[k];
      var val = S.pricing[kk] || 1;
      body2 += '<div class="row between" style="margin:4px 0">' +
        '<span class="card-sub" style="min-width:96px">' + C.ORDER_TYPES[kk].icon + ' ' + esc(C.ORDER_TYPES[kk].name) + '</span>' +
        '<input type="range" min="0.7" max="1.5" step="0.05" value="' + val + '" data-price="' + kk + '" style="flex:1">' +
        '<b style="min-width:38px;text-align:right">×' + val.toFixed(2) + '</b></div>';
    }
    html += card('Τιμές', 'υψηλή τιμή = περισσότερο περιθώριο, λιγότερη ζήτηση', body2);

    html += '<div class="sect-title">Δάνειο</div>';
    var body3 = '<div class="chips">' +
      '<span class="chip">υπόλοιπο ' + fmt(S.loan) + '</span>' +
      '<span class="chip">επιτόκιο ' + (S.loanRate * 100).toFixed(1) + '%/ημ.</span>' +
      '</div><div class="row">' +
      '<button class="btn sm" data-loan="5000">+5.000</button>' +
      '<button class="btn sm" data-loan="10000">+10.000</button>' +
      '<button class="btn sm good" data-repay="5000">−5.000</button>' +
      '</div>';
    html += card('Τράπεζα', '', body3);

    html += '<div class="sect-title">Στατιστικά</div>';
    var body4 = '<div class="chips">' +
      '<span class="chip">παραδόσεις ' + S.stats.delivered + '</span>' +
      '<span class="chip">καθυστερήσεις ' + S.stats.late + '</span>' +
      '<span class="chip good">έσοδα ' + fmt(S.stats.revenue) + '</span>' +
      '<span class="chip bad">κόστη ' + fmt(S.stats.cost) + '</span>' +
      '<span class="chip acc">tenders ' + S.stats.tendersWon + '/' + (S.stats.tendersWon + S.stats.tendersLost) + '</span>' +
      '<span class="chip">αποτίμηση ' + fmt(C.valuation(S)) + '</span>' +
      '</div>';
    html += card('Σύνολα', '', body4);

    html += '<div class="row" style="margin-top:6px">' +
      '<button class="btn sm" data-export="1">Export save</button>' +
      '<button class="btn sm bad" data-reset="1">Νέο παιχνίδι</button></div>';
    return html;
  }

  var VIEWS = {
    tenders: viewTenders, orders: viewOrders, hubs: viewHubs, fleet: viewFleet,
    staff: viewStaff, upgrades: viewUpgrades, rivals: viewRivals, money: viewMoney
  };

  function renderView() {
    var v = $('view');
    if (!v) return;
    var fn = VIEWS[tab] || viewTenders;
    v.innerHTML = fn();
  }

  function renderAll() {
    renderHeader();
    renderTicker();
    renderAlerts();
    renderView();
    draw();
  }

  /* ---------------- actions ---------------- */
  function toast(msg, kind) {
    C.log(S, msg, kind || 'info');
    renderTicker();
  }

  function doBid(tenderId) {
    var d = bidDraft[tenderId];
    if (!d) return;
    var r = C.submitBid(S, tenderId, { price: d.price, sla: d.sla, extras: d.extras });
    if (!r.ok) { toast('⚠️ ' + r.reason, 'bad'); return; }
    delete bidDraft[tenderId];
    save();
    renderAll();
  }

  function endDayNow() {
    if (!S || S.gameOver) return;
    var left = C.DAY_MIN - S.time;
    if (left > 0) C.tick(S, left);
    else C.endDay(S);
    save();
    renderAll();
    if (S.gameOver) endGame();
    else showDaySummary(S.lastDayReport);
  }

  /* ---------------- σύνοψη ημέρας ---------------- */
  function daySummaryHtml(rep) {
    if (!rep) return '<div class="empty">Δεν υπάρχει σύνοψη.</div>';
    var rows = [
      ['Μισθοί', -rep.salaries],
      ['Συντήρηση οχημάτων', -rep.upkeep],
      ['Ενοίκια hubs', -rep.rent],
      ['Καύσιμα', -rep.fuel],
      ['Τόκοι δανείου', -rep.interest],
      ['Ρήτρες', -rep.penalties]
    ];
    var html = '<h3>Έσοδα</h3><ul>' +
      '<li>Παραδόσεις: <b>' + (rep.delivered || 0) + '</b></li>' +
      '<li>Έσοδα παραδόσεων: <b style="color:var(--good)">' + fmt(rep.revenue || 0) + '</b></li>' +
      (rep.passive ? '<li>Παθητικό εισόδημα: <b style="color:var(--good)">' + fmt(rep.passive) + '</b></li>' : '') +
      '</ul><h3>Έξοδα</h3><ul>';
    for (var i = 0; i < rows.length; i++) {
      if (!rows[i][1]) continue;
      html += '<li>' + rows[i][0] + ': <b style="color:var(--bad)">' + fmt(rows[i][1]) + '</b></li>';
    }
    html += '</ul>';
    if (rep.notes && rep.notes.length) {
      html += '<h3>Ειδοποιήσεις</h3><ul>';
      for (var n = 0; n < rep.notes.length; n++) {
        html += '<li style="color:var(--bad)">' + esc(rep.notes[n].m) + '</li>';
      }
      html += '</ul>';
    }
    var totalIn = (rep.revenue || 0) + (rep.passive || 0);
    var totalOut = rep.expenses || 0;
    var dayNet = totalIn - totalOut;
    html += '<h3>Αποτέλεσμα ημέρας</h3><ul>' +
      '<li>Σύνολο εσόδων: <b style="color:var(--good)">' + fmt(totalIn) + '</b></li>' +
      '<li>Σύνολο εξόδων: <b style="color:var(--bad)">' + fmt(-totalOut) + '</b></li>' +
      '<li>Καθαρό: <b style="color:' + (dayNet >= 0 ? 'var(--good)' : 'var(--bad)') + '">' + fmt(dayNet) + '</b></li>' +
      '<li>Ταμείο τώρα: <b>' + fmt(S.cash) + '</b></li>' +
      '</ul>';
    return html;
  }

  function showDaySummary(rep) {
    if (!rep) return;
    // πάντα σημαδεύουμε ότι η παύση προέρχεται από τη σύνοψη — αλλιώς, αν ο χρήστης
    // είχε παγώσει χειροκίνητα, το Space θα ξεκινούσε τον χρόνο πίσω από το παράθυρο
    if (!pausedBySummary) { pausedBySummary = true; pausedBeforeSummary = paused; paused = true; }
    openOverlay('Σύνοψη ημέρας ' + rep.day, daySummaryHtml(rep),
      '<button class="btn primary" id="oSum">Συνέχεια</button>');
    var b = $('oSum');
    if (b && b.addEventListener) b.addEventListener('click', closeOverlay);
    setPauseUI();
  }

  function quickAssign(orderId) {
    var cands = C.assignCandidates(S, orderId);
    if (!cands.length) { toast('⚠️ Κανένα διαθέσιμο όχημα για αυτή την παραγγελία', 'bad'); return; }
    var r = C.assignOrder(S, orderId, cands[0].courier.id);
    if (!r.ok) { toast('⚠️ ' + r.reason, 'bad'); return; }
    selectedOrder = null;
    save();
    renderAll();
  }

  function handleClick(e) {
    if (!e || e.__tendaHandled) return;   // ένα κλικ = μία ενέργεια, ό,τι κι αν κάνει bubble
    e.__tendaHandled = true;
    var t = e.target;
    if (!t || !t.getAttribute) return;
    // κλικ σε εσωτερικό κόμβο (span/emoji) του κουμπιού: ανέβα στον πρόγονο που έχει
    // data-tab/data-speed — αλλά ΠΟΤΕ πάνω από το root όπου είναι δεμένος ο handler.
    var root = e.currentTarget || null;
    if (!t.getAttribute('data-tab') && !t.getAttribute('data-speed') && !t.getAttribute('data-endday') && !t.getAttribute('data-pause')) {
      var p = t.parentNode;
      while (p && p.getAttribute && p !== root) {
        if (p.getAttribute('data-tab') || p.getAttribute('data-speed') || p.getAttribute('data-endday') || p.getAttribute('data-pause')) { t = p; break; }
        p = p.parentNode;
      }
    }
    var g = function (a) { return t.getAttribute(a); };

    var bid = g('data-bid');
    if (bid) { doBid(Number(bid)); return; }

    var skip = g('data-skip');
    if (skip) { C.skipTender(S, Number(skip)); delete bidDraft[Number(skip)]; save(); renderAll(); return; }

    var extra = g('data-bid-extra');
    if (extra) {
      var parts = extra.split('|');
      var tid = Number(parts[0]), ek = parts[1];
      var d = bidDraft[tid];
      if (d) {
        var idx = d.extras.indexOf(ek);
        if (idx >= 0) d.extras.splice(idx, 1); else d.extras.push(ek);
        renderView();
      }
      return;
    }

    var pick = g('data-pick');
    if (pick) { selectedOrder = Number(pick); renderView(); return; }

    var quick = g('data-quick');
    if (quick) { quickAssign(Number(quick)); return; }

    var auto = g('data-auto');
    if (auto) {
      var n = C.autoAssign(S);
      toast(n ? '✅ Ανατέθηκαν ' + n + ' παραγγελίες' : '⚠️ Καμία διαθέσιμη ανάθεση', n ? 'good' : 'warn');
      save(); renderAll(); return;
    }

    var un = g('data-unassign');
    if (un) { C.unassignOrder(S, Number(un)); save(); renderAll(); return; }

    var hubup = g('data-hubup');
    if (hubup) {
      var r1 = C.upgradeHub(S, hubup);
      toast(r1.ok ? '✅ Αναβάθμιση hub' : '⚠️ ' + r1.reason, r1.ok ? 'good' : 'bad');
      save(); renderAll(); return;
    }

    var hb = g('data-hubbuild');
    if (hb) {
      var p = hb.split('|');
      var r2 = C.buildHub(S, p[0], p[1]);
      toast(r2.ok ? '🏢 Νέο κέντρο διανομής' : '⚠️ ' + r2.reason, r2.ok ? 'good' : 'bad');
      save(); renderAll(); return;
    }

    var vsvc = g('data-vsvc');
    if (vsvc) {
      var r3 = C.serviceVehicle(S, Number(vsvc));
      toast(r3.ok ? '🔧 Service ολοκληρώθηκε' : '⚠️ ' + r3.reason, r3.ok ? 'good' : 'bad');
      save(); renderAll(); return;
    }

    var vup = g('data-vup');
    if (vup) {
      var r4 = C.upgradeVehicle(S, Number(vup));
      toast(r4.ok ? '⬆️ Αναβάθμιση οχήματος' : '⚠️ ' + r4.reason, r4.ok ? 'good' : 'bad');
      save(); renderAll(); return;
    }

    var vsell = g('data-vsell');
    if (vsell) {
      var r5 = C.sellVehicle(S, Number(vsell));
      toast(r5.ok ? '💸 Πώληση ' + fmt(r5.price) : '⚠️ ' + r5.reason, r5.ok ? 'info' : 'bad');
      save(); renderAll(); return;
    }

    var vbuy = g('data-vbuy');
    if (vbuy) {
      var pp = vbuy.split('|');
      var r6 = C.buyVehicle(S, pp[0], pp[1] === '1');
      toast(r6.ok ? '🚚 Νέο όχημα' : '⚠️ ' + r6.reason, r6.ok ? 'good' : 'bad');
      save(); renderAll(); return;
    }

    var hire = g('data-hire');
    if (hire !== null && hire !== undefined && hire !== '') {
      var vid = Number(hire) || null;
      var r7 = C.hireCourier(S, vid);
      toast(r7.ok ? '👤 Προσλήφθηκε ' + r7.courier.name : '⚠️ ' + r7.reason, r7.ok ? 'good' : 'bad');
      save(); renderAll(); return;
    }

    var ct = g('data-ctrain');
    if (ct) {
      var r8 = C.trainCourier(S, Number(ct));
      toast(r8.ok ? '🎓 Εκπαίδευση lv' + r8.training : '⚠️ ' + r8.reason, r8.ok ? 'good' : 'bad');
      save(); renderAll(); return;
    }

    var cr = g('data-craise');
    if (cr) {
      var r9 = C.raiseCourier(S, Number(cr));
      toast(r9.ok ? '💰 Αύξηση μισθού' : '⚠️ ' + r9.reason, r9.ok ? 'good' : 'bad');
      save(); renderAll(); return;
    }

    var cf = g('data-cfire');
    if (cf) {
      var r10 = C.fireCourier(S, Number(cf));
      toast(r10.ok ? '👋 Απόλυση' : '⚠️ ' + r10.reason, r10.ok ? 'info' : 'bad');
      save(); renderAll(); return;
    }

    var cveh = g('data-cveh');
    if (cveh) {
      var cp = cveh.split('|');
      C.assignVehicleToCourier(S, Number(cp[0]), Number(cp[1]));
      save(); renderAll(); return;
    }

    var upg = g('data-upg');
    if (upg) {
      var r11 = C.buyUpgrade(S, upg);
      toast(r11.ok ? '⚙️ Ξεκίνησε κατασκευή' : '⚠️ ' + r11.reason, r11.ok ? 'good' : 'bad');
      save(); renderAll(); return;
    }

    var acq = g('data-acq');
    if (acq) {
      var r12 = C.acquireRival(S, acq);
      toast(r12.ok ? '🤝 Εξαγορά ολοκληρώθηκε' : '⚠️ ' + r12.reason, r12.ok ? 'good' : 'bad');
      save(); renderAll(); return;
    }

    var camp = g('data-camp');
    if (camp) {
      var r13 = C.runCampaign(S, camp);
      toast(r13.ok ? '📣 Campaign ξεκίνησε' : '⚠️ ' + r13.reason, r13.ok ? 'good' : 'bad');
      save(); renderAll(); return;
    }

    var loan = g('data-loan');
    if (loan) {
      var r14 = C.takeLoan(S, Number(loan));
      toast(r14.ok ? '🏦 Δάνειο ' + fmt(r14.amount) : '⚠️ ' + r14.reason, r14.ok ? 'warn' : 'bad');
      save(); renderAll(); return;
    }

    var repay = g('data-repay');
    if (repay) {
      var r15 = C.repayLoan(S, Number(repay));
      toast(r15.ok ? '🏦 Αποπληρωμή ' + fmt(r15.amount) : '⚠️ ' + r15.reason, r15.ok ? 'good' : 'bad');
      save(); renderAll(); return;
    }

    var exp = g('data-export');
    if (exp) {
      var txt = C.serialize(S);
      if (typeof window !== 'undefined' && window.prompt) window.prompt('Save JSON (αντίγραψε):', txt);
      return;
    }

    var reset = g('data-reset');
    if (reset) {
      if (typeof window !== 'undefined' && window.confirm && !window.confirm('Νέο παιχνίδι; Θα χαθεί η πρόοδος.')) return;
      S = C.newGame(Date.now() % 100000);
      bidDraft = {};
      save(); renderAll(); return;
    }

    var endday = g('data-endday');
    if (endday) { endDayNow(); return; }

    var pauseBtn = g('data-pause');
    if (pauseBtn) { togglePause(); return; }

    var tabBtn = g('data-tab');
    if (tabBtn) { goTab(tabBtn); return; }

    var sp = g('data-speed');
    if (sp !== null && sp !== undefined && sp !== '') { setSpeed(Number(sp)); return; }
  }

  function handleInput(e) {
    var t = e.target;
    if (!t || !t.getAttribute) return;
    var bp = t.getAttribute('data-bid-price');
    if (bp) {
      var d = bidDraft[Number(bp)];
      if (d) d.price = Math.max(0.5, Number(t.value) || 0.5);
      return;
    }
    var bs = t.getAttribute('data-bid-sla');
    if (bs) {
      var d2 = bidDraft[Number(bs)];
      if (d2) d2.sla = Math.max(50, Math.min(100, Number(t.value) || 90));
      return;
    }
    var pr = t.getAttribute('data-price');
    if (pr) {
      C.setPricing(S, pr, Number(t.value));
      save();
      renderHeader();
      return;
    }
  }

  function goTab(name) {
    tab = name;
    var tabs = document.querySelectorAll ? document.querySelectorAll('.tab') : [];
    for (var i = 0; i < tabs.length; i++) {
      var el = tabs[i];
      if (!el.getAttribute) continue;
      if (el.getAttribute('data-tab') === name) el.classList.add('on');
      else el.classList.remove('on');
    }
    renderView();
  }

  function setSpeed(n) {
    speed = n;
    if (n > 0) lastSpeed = n;
    paused = (n === 0);
    setPauseUI();
    var btns = document.querySelectorAll ? document.querySelectorAll('.sp[data-speed]') : [];
    for (var i = 0; i < btns.length; i++) {
      var b = btns[i];
      if (!b.getAttribute) continue;
      if (Number(b.getAttribute('data-speed')) === n) b.classList.add('on');
      else b.classList.remove('on');
    }
  }

  /* ---------------- guide / overlay ---------------- */
  function openOverlay(title, body, foot) {
    var ov = $('overlay');
    if (!ov) return;
    var t = $('oTitle'); if (t) t.textContent = title;
    var b = $('oBody'); if (b) b.innerHTML = body;
    var f = $('oFoot'); if (f) f.innerHTML = foot || '';
    ov.classList.add('show');
  }
  function closeOverlay() {
    var ov = $('overlay');
    if (ov) ov.classList.remove('show');
    if (pausedBySummary) {
      pausedBySummary = false;
      paused = pausedBeforeSummary;   // επανάφερε την κατάσταση που είχε ο χρήστης
      pausedBeforeSummary = false;
      setPauseUI();
    }
  }

  function guideHtml() {
    return '<h3>Ο στόχος</h3>' +
      '<p>Διοικείς εταιρεία courier. Κερδίζεις <b>διαγωνισμούς (tenders)</b>, ' +
      'τους εκτελείς με κέντρα διανομής, στόλο και προσωπικό, και φτάνεις ' +
      '<span class="k">60% μερίδιο</span> σε όλες τις περιοχές με αποτίμηση ' +
      '<span class="k">250.000</span>.</p>' +
      '<h3>Ο κύκλος της ημέρας</h3>' +
      '<ul>' +
      '<li><b>Προσφορές</b> — διάλεξε τιμή/δέμα και SLA. Αν υποσχεθείς πάνω από ' +
      'τις δυνατότητές σου, πληρώνεις ρήτρα.</li>' +
      '<li><b>Παραγγελίες</b> — ανάθεσε σε διανομέα με κατάλληλο όχημα πριν λήξει το SLA.</li>' +
      '<li><b>Κέντρα</b> — χωρίς hub σε περιοχή: +40% χρόνος παράδοσης.</li>' +
      '<li><b>Στόλος / Προσωπικό</b> — φθορά, ηθικό, εκπαίδευση.</li>' +
      '<li><b>Αναβαθμίσεις</b> — χτίζονται σε ημέρες, όχι άμεσα.</li>' +
      '</ul>' +
      '<h3>Καιρός</h3>' +
      '<ul>' +
      '<li>Κάθε ημέρα ο καιρός αλλάζει τυχαία: <b>☀️ καθαρός</b>, <b>🌧️ βροχή</b> ή <b>❄️ χιόνι</b>.</li>' +
      '<li>Η <b>βροχή</b> καθυστερεί τις παραδόσεις <b>+20%</b>, το <b>χιόνι</b> <b>+40%</b>.</li>' +
      '<li>Ο καιρός της ημέρας φαίνεται πάνω δεξιά στο header με εικονίδιο.</li>' +
      '</ul>' +
      '<h3>Οθόνη</h3>' +
      '<ul>' +
      '<li><b>Παύση</b> — σταματάει τον χρόνο του παιχνιδιού (ξανά κλικ = συνέχεια). Συντόμευση: <b>Space</b>, <b>0</b> ή <b>P</b>.</li>' +
      '<li><b>Τέλος ημέρας</b> — κλείνει αμέσως την ημέρα (οι παραγγελίες σε δρόμο ολοκληρώνονται πρώτα).</li>' +
      '<li><b>Σύνοψη ημέρας</b> — στο κλείσιμο κάθε ημέρας βλέπεις έσοδα και έξοδα της ημέρας.</li>' +
      '<li><b>Σήμερα</b> — πόσες παραδόσεις έγιναν στην τρέχουσα ημέρα.</li>' +
      '<li>Αρνητικό ταμείο εμφανίζεται με <b style="color:#ff6b6b">κόκκινο</b>.</li>' +
      '</ul>' +
      '<h3>Κρίσιμοι κανόνες</h3>' +
      '<ul>' +
      '<li>Το <b>bid fee</b> πληρώνεται πάντα, κερδίσεις ή όχι.</li>' +
      '<li>Οι αντίπαλοι δίνουν κι αυτοί προσφορά — δες το «δυνατότητα %» πριν υποσχεθείς.</li>' +
      '<li>Ταμείο αρνητικό 3 ημέρες = πτώχευση. Φήμη &lt;15 για 10 ημέρες = τέλος.</li>' +
      '<li>Εξαγορά αντιπάλου: ≥55% μερίδιο στην έδρα του + cash.</li>' +
      '</ul>' +
      '<h3>Χειριστήρια</h3>' +
      '<ul><li>Παύση / 1x / 2x / 4x — ταχύτητα χρόνου (πλήκτρο <b>Space</b>, <b>0</b> ή <b>P</b> = Παύση/Συνέχεια, <b>1</b> / <b>2</b> / <b>3</b> = 1x / 2x / 4x)</li>' +
      '<li>Όχημα με βλάβη εμφανίζει μήνυμα και σταματά τις αναθέσεις μέχρι το service</li>' +
      '<li>Οχήματα με πορτοκαλί πλαίσιο χρειάζονται service</li>' +
      '<li>Πάτησε περιοχή στον χάρτη για λεπτομέρειες</li>' +
      '<li>Το save γίνεται αυτόματα</li></ul>';
  }

  /* ---------------- game loop ---------------- */
  function frame(ts) {
    if (!lastT) lastT = ts || 0;
    var dt = Math.min(0.25, ((ts || 0) - lastT) / 1000);
    lastT = ts || 0;

    if (!paused && S && !S.gameOver) {
      acc += dt * MIN_PER_SEC * speed;
      if (acc >= 1) {
        var mins = Math.floor(acc);
        acc -= mins;
        var before = S.day;
        C.tick(S, mins);
        if (S.day !== before) {
          save();
          renderAll();
          if (!S.gameOver) showDaySummary(S.lastDayReport);
        } else {
          renderHeader();
          renderAlerts();
          draw();
        }
        if (S.gameOver) endGame();
      }
    }
    if (typeof requestAnimationFrame !== 'undefined') requestAnimationFrame(frame);
  }

  function endGame() {
    var won = S.won;
    var body = '<h3>' + (won ? '🏆 ΝΙΚΗ' : '💀 ΤΕΛΟΣ') + '</h3>' +
      '<p>' + (won ? 'Κυριάρχησες την αγορά!' : 'Αιτία: ' + esc(S.loseReason || '—')) + '</p>' +
      '<ul>' +
      '<li>Ημέρες: <b>' + S.day + '</b></li>' +
      '<li>Ταμείο: <b>' + fmt(S.cash) + '</b></li>' +
      '<li>Φήμη: <b>' + Math.round(S.rep) + '</b></li>' +
      '<li>On-time: <b>' + C.onTimePct(S) + '%</b></li>' +
      '<li>Tenders: <b>' + S.stats.tendersWon + '</b> κερδισμένα</li>' +
      '<li>Αποτίμηση: <b>' + fmt(C.valuation(S)) + '</b></li>' +
      '<li>Score: <b>' + fmt(C.finalScore(S)) + '</b></li>' +
      '</ul>';
    openOverlay(won ? 'Νίκη!' : 'Game Over', body,
      '<button class="btn primary" id="oNew">Νέο παιχνίδι</button>');
    var nb = $('oNew');
    if (nb && nb.addEventListener) {
      nb.addEventListener('click', function () {
        S = C.newGame(Date.now() % 100000);
        bidDraft = {};
        closeOverlay();
        save();
        renderAll();
      });
    }
  }

  /* ---------------- boot ---------------- */
  function boot() {
    S = load();
    if (!S) S = C.newGame(1);

    var view = $('view');
    if (view && view.addEventListener) {
      view.addEventListener('click', handleClick);
      view.addEventListener('input', handleInput);
      view.addEventListener('change', handleInput);
    }

    var hdr = $('hdr');
    if (hdr && hdr.addEventListener) hdr.addEventListener('click', handleClick);

    // τα tabs ζουν στο #tabs (έξω από #view/#hdr) — χρειάζονται δικό τους handler
    var tabsNav = $('tabs');
    if (tabsNav && tabsNav.addEventListener) tabsNav.addEventListener('click', handleClick);

    var cv = $('map');
    if (cv && cv.addEventListener) {
      cv.addEventListener('mousemove', function (e) {
        var r = regionAt(e.clientX, e.clientY);
        hoverRegion = r ? r.id : null;
        if (r) showTip(r, e.clientX, e.clientY); else hideTip();
      });
      cv.addEventListener('mouseleave', function () { hoverRegion = null; hideTip(); });
      cv.addEventListener('click', function (e) {
        var r = regionAt(e.clientX, e.clientY);
        if (!r) return;
        if (r.unlock > S.level) { toast('🔒 ' + r.name + ' — επίπεδο ' + r.unlock, 'warn'); return; }
        goTab('rivals');
      });
      cv.addEventListener('touchstart', function (e) {
        if (!e.touches || !e.touches.length) return;
        var t0 = e.touches[0];
        var r = regionAt(t0.clientX, t0.clientY);
        hoverRegion = r ? r.id : null;
        if (r) {
          showTip(r, t0.clientX, t0.clientY);
          if (tipTimer && typeof clearTimeout !== 'undefined') clearTimeout(tipTimer);
          tipTimer = setTimeout(function () { hideTip(); hoverRegion = null; }, 2600);
        }
      }, { passive: true });
    }

    var gb = $('btnGuide');
    if (gb && gb.addEventListener) {
      gb.addEventListener('click', function () {
        openOverlay('Οδηγός TENDA COURIER', guideHtml(), '<button class="btn primary" id="oOk">Κατάλαβα</button>');
        var ok = $('oOk');
        if (ok && ok.addEventListener) ok.addEventListener('click', closeOverlay);
      });
    }
    var oc = $('oClose');
    if (oc && oc.addEventListener) oc.addEventListener('click', closeOverlay);
    var ov = $('overlay');
    if (ov && ov.addEventListener) {
      ov.addEventListener('click', function (e) { if (e.target === ov) closeOverlay(); });
    }

    if (typeof window !== 'undefined' && window.addEventListener) {
      window.addEventListener('resize', function () { draw(); });
      window.addEventListener('beforeunload', save);
      window.addEventListener('keydown', handleKey);
    }

    setSpeed(1);
    renderAll();
    if (typeof requestAnimationFrame !== 'undefined') requestAnimationFrame(frame);
  }

  if (typeof document !== 'undefined' && document.addEventListener) {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
    else boot();
  }

  // για tests
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = {
      boot: boot, draw: draw, renderAll: renderAll, renderView: renderView,
      handleClick: handleClick, handleInput: handleInput, goTab: goTab,
      setSpeed: setSpeed, regionAt: regionAt, guideHtml: guideHtml, endDayNow: endDayNow,
      togglePause: togglePause, handleKey: handleKey, isPaused: function () { return paused; },
      speedForKey: speedForKey, isPauseKey: isPauseKey, getSpeed: function () { return speed; },
      daySummaryHtml: daySummaryHtml, showDaySummary: showDaySummary,
      getState: function () { return S; }, setState: function (s) { S = s; },
      getTab: function () { return tab; }, fmt: fmt, pct: pct, hhmm: hhmm
    };
  }
})();
