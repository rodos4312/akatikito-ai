// «Σχέδιο πρώτα»: όταν ο agent έγραψε σχέδιο και περιμένει έγκριση, δείχνει κουμπιά
// κάτω από την απάντηση. Μόνο αφού τελειώσει η απάντηση· χωρίς προεπιλογή και χωρίς timeout.
(function (root) {
  'use strict';
  var APPROVE = 'Εγκρίνω το σχέδιο. Προχώρα στην υλοποίηση όπως το περιέγραψες.';
  var CANCEL = 'Ακύρωση';
  var bar = null;

  function sendText(text) {
    var el = root.document.getElementById('prompt');
    if (!el || typeof root.send !== 'function') return;
    el.value = text;
    remove();
    root.send();
  }

  function button(label, cls, onClick) {
    var b = root.document.createElement('button');
    b.type = 'button';
    b.className = 'btn ' + cls;
    b.textContent = label;
    b.addEventListener('click', onClick);
    return b;
  }

  function build() {
    var doc = root.document;
    var node = doc.createElement('div');
    node.className = 'plan-gate-bar';
    node.setAttribute('role', 'group');
    node.setAttribute('aria-label', 'Έγκριση σχεδίου');
    var hint = doc.createElement('div');
    hint.className = 'plan-gate-hint';
    hint.textContent = 'Ο agent περιμένει την έγκρισή σου για το σχέδιο. Διάβασέ το με την ησυχία σου.';
    var actions = doc.createElement('div');
    actions.className = 'plan-gate-actions';
    actions.append(
      button('✅ Έγκριση — ξεκίνα', 'plan-gate-approve', function () { sendText(APPROVE); }),
      button('✏️ Θέλω αλλαγές', 'plan-gate-change', function () {
        var el = doc.getElementById('prompt');
        if (el) { el.placeholder = 'Γράψε τις αλλαγές που θέλεις στο σχέδιο…'; el.focus(); }
      }),
      button('✖ Ακύρωση', 'plan-gate-cancel', function () { sendText(CANCEL); })
    );
    node.append(hint, actions);
    return node;
  }

  function remove() {
    if (bar) bar.remove();
    bar = null;
  }

  function sync(state) {
    var chat = root.document.getElementById('chat');
    var show = Boolean(state && state.plan_pending && !state.busy && chat);
    if (!show) { remove(); return; }
    if (!bar) bar = build();
    if (chat.lastElementChild !== bar) chat.appendChild(bar);
  }

  // Κείμενο που γράφτηκε πριν από εργαλεία (π.χ. ένα σχέδιο) μένει ως μήνυμα αντί να σβήσει.
  // Ο server το γράφει και στο transcript (interim), οπότε η μέτρηση .msg του renderTranscript ταιριάζει.
  function keepStream(stream) {
    var text = stream ? String(stream.text || '').trim() : '';
    root.clearStream();
    if (!text) return;
    // Μην το ξαναδείξεις αν υπάρχει ήδη (π.χ. το έφερε το transcript ή replay γεγονότων).
    var chatEl = root.document.getElementById('chat');
    var shown = chatEl && chatEl.querySelectorAll ? Array.from(chatEl.querySelectorAll('.msg.assistant')) : [];
    if (shown.some(function (el) { return el.dataset && el.dataset.key === 'assistant|' + text; })) return;
    var div = root.addMsg('assistant', text, stream.model || '');
    if (div) div.classList.add('interim');
  }

  root.PlanGate = { sync: sync, keepStream: keepStream, APPROVE: APPROVE };
})(typeof window !== 'undefined' ? window : globalThis);
