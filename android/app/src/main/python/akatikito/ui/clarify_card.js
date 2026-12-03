// MEU-style Interactive Clarify Card (A/B/C/D + Other + Confirm/Skip + collapsed summary).
(function (root) {
  'use strict';

  const LETTERS = ['A', 'B', 'C', 'D', 'E', 'F'];
  let activeReqId = '';
  let selections = Object.create(null);
  let otherTexts = Object.create(null);

  function byId(id) {
    return document.getElementById(id);
  }

  function elNode(tag, attrs, text) {
    const n = document.createElement(tag);
    if (attrs) {
      for (const [k, v] of Object.entries(attrs)) {
        if (k === 'class') n.className = v;
        else if (k === 'style') n.setAttribute('style', v);
        else n.setAttribute(k, v);
      }
    }
    if (text != null) n.textContent = String(text);
    return n;
  }

  function ensureCardHost() {
    let host = byId('clarify-card-host');
    if (host) return host;
    const anchor = byId('msg-queue-bar') || byId('inputbar');
    if (!anchor || !anchor.parentNode) return null;
    host = elNode('div', {
      id: 'clarify-card-host',
      style: 'display:none;margin:0 12px 8px;padding:12px 14px;border:1px solid var(--border);'
        + 'border-radius:12px;background:var(--panel2);box-shadow:0 6px 20px rgba(0,0,0,.22)',
    });
    anchor.parentNode.insertBefore(host, anchor);
    return host;
  }

  function appendSummaryCard(req, answers, outcome) {
    const chat = byId('chat');
    if (!chat) return;
    const box = elNode('div', {
      class: 'clarify-summary',
      style: 'margin:6px 0;padding:8px 12px;border:1px solid var(--border);border-radius:10px;'
        + 'background:var(--panel2);font-size:12.5px',
    });
    for (const q of req.questions || []) {
      const qEl = elNode('div', { style: 'font-weight:600;margin-bottom:2px' }, q.question || '');
      const raw = answers[q.qid];
      const ansTxt = outcome === 'cancelled'
        ? '(Παραλείφθηκε)'
        : (Array.isArray(raw) ? raw.join(', ') : String(raw || '(Χωρίς απάντηση)'));
      const aEl = elNode('div', { style: 'color:var(--muted);margin-bottom:4px' }, '↳ ' + ansTxt);
      box.append(qEl, aEl);
    }
    chat.appendChild(box);
    chat.scrollTop = chat.scrollHeight;
  }

  function buildChoiceRow(q, choice, idx, rerender) {
    const qid = q.qid;
    const cur = selections[qid];
    const isSel = q.multi_select ? (Array.isArray(cur) && cur.includes(choice)) : (cur === choice);
    const btn = elNode('button', {
      type: 'button',
      class: 'btn',
      style: 'display:flex;align-items:center;gap:8px;width:100%;text-align:left;padding:7px 10px;'
        + 'border-radius:8px;font-size:12.5px;justify-content:flex-start;'
        + (isSel ? 'border-color:var(--accent);background:rgba(99,102,241,.18);font-weight:600' : ''),
    });
    const badge = elNode('span', {
      style: 'display:inline-flex;align-items:center;justify-content:center;width:20px;height:20px;'
        + 'border-radius:5px;border:1px solid var(--border);font-size:11px;flex:none;'
        + (isSel ? 'background:var(--accent);color:#fff;border-color:var(--accent)' : ''),
    }, LETTERS[idx] || String(idx + 1));
    const lbl = elNode('span', { style: 'flex:1;white-space:normal' }, choice);
    btn.append(badge, lbl);
    btn.onclick = () => {
      if (q.multi_select) {
        const arr = Array.isArray(selections[qid]) ? selections[qid].slice() : [];
        const pos = arr.indexOf(choice);
        if (pos >= 0) arr.splice(pos, 1);
        else arr.push(choice);
        selections[qid] = arr;
      } else {
        selections[qid] = choice;
        otherTexts[qid] = '';
      }
      rerender();
    };
    return btn;
  }

  function buildQuestionBlock(q, rerender) {
    const wrap = elNode('div', { style: 'display:flex;flex-direction:column;gap:6px;margin-bottom:10px' });
    const title = elNode('div', { style: 'font-weight:600;font-size:13px' }, q.question || '');
    wrap.appendChild(title);
    const choices = Array.isArray(q.choices) ? q.choices : [];
    choices.forEach((c, idx) => wrap.appendChild(buildChoiceRow(q, c, idx, rerender)));
    const otherInp = elNode('input', {
      type: 'text',
      placeholder: choices.length ? 'Άλλο (γράψε τη δική σου απάντηση...)' : 'Γράψε την απάντησή σου...',
      style: 'width:100%;padding:7px 10px;border-radius:8px;border:1px solid var(--border);'
        + 'background:var(--bg);color:var(--text);font-size:12.5px;box-sizing:border-box',
    });
    otherInp.value = otherTexts[q.qid] || '';
    otherInp.oninput = () => {
      otherTexts[q.qid] = otherInp.value;
      if (otherInp.value.trim() && !q.multi_select) selections[q.qid] = '';
    };
    wrap.appendChild(otherInp);
    return wrap;
  }

  function collectAnswers(req) {
    const out = Object.create(null);
    for (const q of req.questions || []) {
      const other = String(otherTexts[q.qid] || '').trim();
      const sel = selections[q.qid];
      if (q.multi_select) {
        const arr = Array.isArray(sel) ? sel.slice() : [];
        if (other) arr.push(other);
        if (arr.length) out[q.qid] = arr;
      } else if (other) {
        out[q.qid] = other;
      } else if (sel) {
        out[q.qid] = sel;
      }
    }
    return out;
  }

  async function submitClarify(req, outcome) {
    if (typeof root.api !== 'function') return;
    const answers = outcome === 'cancelled' ? {} : collectAnswers(req);
    const host = byId('clarify-card-host');
    if (host) { host.style.display = 'none'; host.replaceChildren(); }
    activeReqId = '';
    selections = Object.create(null);
    otherTexts = Object.create(null);
    await root.api('/api/clarify/respond', { id: req.id, answers, outcome });
    appendSummaryCard(req, answers, outcome);
  }

  function renderClarifyList(list) {
    const host = ensureCardHost();
    if (!host) return;
    const req = Array.isArray(list) && list.length ? list[0] : null;
    if (!req) {
      activeReqId = '';
      host.style.display = 'none';
      host.replaceChildren();
      return;
    }
    if (req.id !== activeReqId) {
      activeReqId = req.id;
      selections = Object.create(null);
      otherTexts = Object.create(null);
      for (const q of req.questions || []) {
        if (Array.isArray(q.choices) && q.choices.length && !q.multi_select) selections[q.qid] = q.choices[0];
      }
    }
    const draw = () => {
      host.replaceChildren();
      host.style.display = 'block';
      const qCount = (req.questions || []).length;
      const hdr = elNode('div', { style: 'font-size:11px;color:var(--muted);margin-bottom:6px' },
        qCount === 1 ? '1 ερώτηση' : `${qCount} ερωτήσεις`);
      host.appendChild(hdr);
      for (const q of req.questions || []) host.appendChild(buildQuestionBlock(q, draw));
      const footer = elNode('div', { style: 'display:flex;justify-content:flex-end;gap:8px;margin-top:6px' });
      const skipBtn = elNode('button', { type: 'button', class: 'btn', style: 'width:auto;padding:5px 12px;font-size:12px' }, 'Παράλειψη');
      skipBtn.onclick = () => submitClarify(req, 'cancelled');
      const okBtn = elNode('button', { type: 'button', class: 'btn primary', style: 'width:auto;padding:5px 14px;font-size:12px' }, 'Επιβεβαίωση & συνέχεια');
      okBtn.onclick = () => submitClarify(req, 'submitted');
      footer.append(skipBtn, okBtn);
      host.appendChild(footer);
    };
    draw();
  }

  function patchHooks() {
    if (typeof root.api === 'function' && !root._clarifyApiHooked) {
      root._clarifyApiHooked = true;
      const origApi = root.api;
      root.api = async function () {
        const r = await origApi.apply(this, arguments);
        if (r && Array.isArray(r.clarify)) renderClarifyList(r.clarify);
        return r;
      };
    }
  }

  root.ClarifyCardUI = { renderClarifyList, patchHooks, submitClarify };
  if (typeof document !== 'undefined' && document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', patchHooks, { once: true });
  } else {
    patchHooks();
  }
})(globalThis);
