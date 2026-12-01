// Ζωντανό chat — πρόσθετο στρώμα (demo αντίγραφο, δεν αγγίζει τα υπάρχοντα αρχεία λογικής).
// Προσθέτει: ρολόι ανά εργαλείο, λωρίδα «τι τρέχει τώρα» πάνω από το composer,
// κουκκίδες πληκτρολόγησης πριν το πρώτο token, και μικρές μεταβάσεις εισόδου.
// Φορτώνεται μετά το chat_pro.js. Αν κάτι λείπει, απενεργοποιείται σιωπηλά.
(function (root, doc) {
  'use strict';
  if (!root.ChatPro || typeof root.ChatPro.appendTrailStep !== 'function') return;

  var TICK_MS = 150;
  var ticker = null;
  var strip = null;
  var stripText = null;
  var stripClock = null;
  var stripSince = 0;
  var hideTimer = null;

  function fmt(sec) {
    if (!isFinite(sec) || sec < 0) sec = 0;
    if (sec < 10) return sec.toFixed(1) + 's';
    var s = Math.round(sec);
    if (s < 60) return s + 's';
    return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
  }

  function now() { return Date.now(); }

  // ---------- λωρίδα ζωής ----------
  function ensureStrip() {
    if (strip && strip.isConnected) return strip;
    var bar = doc.getElementById('inputbar');
    if (!bar || !bar.parentNode) return null;
    strip = doc.createElement('div');
    strip.id = 'live-strip';
    strip.hidden = true;
    strip.setAttribute('role', 'status');
    strip.setAttribute('aria-live', 'polite');

    var dot = doc.createElement('span'); dot.className = 'ls-dot';
    stripText = doc.createElement('span'); stripText.className = 'ls-text';
    stripClock = doc.createElement('span'); stripClock.className = 'ls-clock';
    var stop = doc.createElement('button');
    stop.type = 'button'; stop.className = 'ls-stop'; stop.textContent = '■ Σταμάτα';
    stop.onclick = function () {
      if (typeof root.stopAgent === 'function') root.stopAgent();
      hideStrip(0);
    };

    strip.append(dot, stripText, stripClock, stop);
    bar.parentNode.insertBefore(strip, bar);
    return strip;
  }

  function showStrip(text, since) {
    var el = ensureStrip();
    if (!el) return;
    if (hideTimer) { clearTimeout(hideTimer); hideTimer = null; }
    stripSince = since || stripSince || now();
    stripText.textContent = text;
    el.hidden = false;
    el.dataset.state = 'running';
    startTicker();
  }

  function hideStrip(delay) {
    if (!strip) return;
    if (hideTimer) clearTimeout(hideTimer);
    hideTimer = setTimeout(function () {
      if (!strip || strip.dataset.state === 'running') return;
      strip.hidden = true;
      stripSince = 0;
      maybeStopTicker();
    }, delay == null ? 700 : delay);
    if (strip) strip.dataset.state = 'idle';
  }

  // ---------- ρολόι ανά γραμμή εργαλείου ----------
  function rows() {
    var chat = doc.getElementById('chat');
    return chat ? chat.querySelectorAll('.trail-row[data-lc-running]') : [];
  }

  function startTicker() {
    if (ticker || typeof setInterval !== 'function') return;
    ticker = setInterval(paint, TICK_MS);
  }

  function maybeStopTicker() {
    if (rows().length === 0 && (!strip || strip.hidden)) {
      if (ticker) clearInterval(ticker);
      ticker = null;
    }
  }

  function paint() {
    var list = rows();
    for (var i = 0; i < list.length; i++) {
      var row = list[i];
      var el = row.querySelector('.trail-elapsed');
      if (!el) continue;
      var started = Number(row.dataset.lcStarted) || 0;
      if (started) el.textContent = fmt((now() - started) / 1000);
    }
    if (strip && !strip.hidden && stripSince) {
      stripClock.textContent = fmt((now() - stripSince) / 1000);
    }
    if (!list.length) maybeStopTicker();
  }

  function lastRow() {
    var chat = doc.getElementById('chat');
    if (!chat) return null;
    var all = chat.querySelectorAll('.trail-row');
    return all.length ? all[all.length - 1] : null;
  }

  function markRunning() {
    var row = lastRow();
    if (!row || row.dataset.lcRunning === '1') return row;
    row.dataset.lcRunning = '1';
    row.dataset.lcStarted = String(now());
    var line = row.querySelector('.trail-line') || row;
    var el = doc.createElement('span');
    el.className = 'trail-elapsed';
    el.textContent = '0.0s';
    line.appendChild(el);
    var label = (line.textContent || '').replace(/\d+(\.\d+)?s$/, '').trim();
    showStrip('Εκτελεί ' + label.slice(0, 90), Number(row.dataset.lcStarted));
    return row;
  }

  function markDone(failed) {
    var list = rows();
    for (var i = 0; i < list.length; i++) {
      var row = list[i];
      delete row.dataset.lcRunning;
      var el = row.querySelector('.trail-elapsed');
      if (el) {
        var started = Number(row.dataset.lcStarted) || 0;
        el.textContent = started ? fmt((now() - started) / 1000) : '';
        el.classList.add(failed ? 'bad' : 'ok');
      }
    }
    if (!rows().length) hideStrip(900);
  }

  // ---------- τύλιγμα της υπάρχουσας ροής ----------
  var originalStep = root.ChatPro.appendTrailStep;
  root.ChatPro.appendTrailStep = function (chatEl, kind, data) {
    var result = originalStep.apply(this, arguments);
    try {
      if (!result) return result;
      if (kind === 'tool_call') markRunning();
      else if (kind === 'tool_result') {
        var text = String((data && data.result) || '');
        markDone(/^(\[OWNER_DENIED\]|ΣΦΑΛΜΑ|ERROR|returncode=[1-9])/i.test(text));
      } else if (kind === 'reasoning') {
        showStrip('Σκέφτεται…', now());
      } else if (kind === 'verify') {
        showStrip(data && data.ok ? 'Ο έλεγχος πέρασε' : 'Ο έλεγχος απέτυχε', now());
        if (data && data.ok) hideStrip(1200);
      }
    } catch (e) { /* διακοσμητικό: ποτέ δεν σπάει τη ροή */ }
    return result;
  };

  var originalSeal = root.ChatPro.sealActiveTrail;
  if (typeof originalSeal === 'function') {
    root.ChatPro.sealActiveTrail = function () {
      var out = originalSeal.apply(this, arguments);
      try { markDone(false); } catch (e) {}
      return out;
    };
  }

  // κουκκίδες πληκτρολόγησης στο stream-preview
  var originalStream = root.streamEvent;
  if (typeof originalStream === 'function') {
    root.streamEvent = function (kind, data) {
      var out = originalStream.apply(this, arguments);
      try {
        if (kind === 'stream_start') {
          var label = doc.querySelector('.stream-preview .hint');
          if (label && !label.querySelector('.typing-dots')) {
            var dots = doc.createElement('span');
            dots.className = 'typing-dots';
            dots.append(doc.createElement('i'), doc.createElement('i'), doc.createElement('i'));
            label.appendChild(dots);
          }
          showStrip('Σκέφτεται…', now());
        } else if (kind === 'stream_delta') {
          showStrip('Γράφει…', now());
        } else if (kind === 'stream_end') {
          hideStrip(500);
        }
      } catch (e) {}
      return out;
    };
  }

  root.LiveChat = { show: showStrip, hide: hideStrip, tick: paint };
})(typeof globalThis !== 'undefined' ? globalThis : window, document);
