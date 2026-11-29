/* Desktop Chat Message Queue & MEU-style Mid-Turn Steer UI. */
(function () {
  let queuedItems = [];

  function isEn() {
    const lang = (document.documentElement && document.documentElement.lang) || 'el';
    return String(lang).toLowerCase().startsWith('en');
  }

  function t(el, en) {
    return isEn() ? en : el;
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

  function ensureBar() {
    let bar = document.getElementById('msg-queue-bar');
    if (bar) return bar;
    const inputbar = document.getElementById('inputbar');
    if (!inputbar || !inputbar.parentNode) return null;
    bar = elNode('div', {
      id: 'msg-queue-bar',
      style: 'display:none;flex-direction:column;gap:4px;padding:6px 12px;margin:0 12px 4px;'
        + 'border:1px solid var(--border);border-radius:8px;background:var(--panel2);font-size:12px',
    });
    inputbar.parentNode.insertBefore(bar, inputbar);
    return bar;
  }

  function ensureQueueButton() {
    let btn = document.getElementById('queuebtn');
    if (btn) return btn;
    const sendBtn = document.getElementById('sendbtn');
    if (!sendBtn || !sendBtn.parentNode) return null;
    btn = elNode('button', {
      id: 'queuebtn',
      class: 'btn',
      type: 'button',
      title: t('Προσθήκη στην ουρά (θα τρέξει μετά την τρέχουσα εργασία)', 'Queue for after current task'),
      style: 'display:none;width:auto;flex:0 0 auto',
    }, '📥');
    btn.onclick = () => enqueueFromPrompt();
    sendBtn.parentNode.insertBefore(btn, sendBtn);
    return btn;
  }

  function isAgentBusy() {
    try {
      if (typeof busy !== 'undefined') return Boolean(busy);
    } catch (_) { /* ignore */ }
    return Boolean(window.busy);
  }

  function readAttachments() {
    try {
      if (typeof attachments !== 'undefined' && Array.isArray(attachments)) return attachments;
    } catch (_) { /* ignore */ }
    return Array.isArray(window.attachments) ? window.attachments : [];
  }

  function resetAttachments() {
    try {
      if (typeof attachments !== 'undefined' && Array.isArray(attachments)) {
        attachments.length = 0;
        if (typeof window.showAttachments === 'function') window.showAttachments();
        return;
      }
    } catch (_) { /* ignore */ }
    if (Array.isArray(window.attachments)) {
      window.attachments = [];
      if (typeof window.showAttachments === 'function') window.showAttachments();
    }
  }

  function updateBusyButtons() {
    const isBusy = isAgentBusy();
    const legacyQ = document.getElementById('queue-btn');
    if (legacyQ && legacyQ.style) legacyQ.style.display = 'none';
    const queueBtn = ensureQueueButton();
    if (queueBtn) queueBtn.style.display = isBusy ? '' : 'none';
    const sendBtn = document.getElementById('sendbtn');
    if (sendBtn && isBusy) {
      sendBtn.textContent = t('🧭 Steer', '🧭 Steer');
      sendBtn.title = t('Άμεση αποστολή στον agent που τρέχει (Enter)', 'Send directly to running agent (Enter)');
    } else if (sendBtn && !isBusy) {
      sendBtn.textContent = (typeof window.i18nText === 'function')
        ? window.i18nText('btn_send', t('Αποστολή ➤', 'Send ➤'))
        : t('Αποστολή ➤', 'Send ➤');
      sendBtn.title = '';
    }
  }

  function buildQueueRow(item) {
    const row = elNode('div', {
      style: 'display:flex;align-items:center;justify-content:space-between;gap:6px;'
        + 'padding:3px 6px;border-radius:6px;background:var(--bg)',
    });
    const txt = elNode('span', { style: 'overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1' }, item.text || '');
    const editBtn = elNode('button', {
      class: 'btn',
      type: 'button',
      title: t('Επεξεργασία στο πεδίο κειμένου', 'Edit in composer'),
      style: 'width:auto;padding:1px 6px;font-size:11px',
    }, '✏️');
    editBtn.onclick = () => editQueuedItem(item);
    const steerBtn = elNode('button', {
      class: 'btn',
      type: 'button',
      title: t('Στείλε το τώρα εν κινήσει (Steer)', 'Steer running agent now'),
      style: 'width:auto;padding:1px 6px;font-size:11px',
    }, '🧭');
    steerBtn.onclick = () => steerQueuedItem(item);
    const sendNowBtn = elNode('button', {
      class: 'btn',
      type: 'button',
      title: t('Σταμάτα το τρέχον & στείλε αυτό αμέσως', 'Stop current turn & send this now'),
      style: 'width:auto;padding:1px 6px;font-size:11px',
    }, '↵');
    sendNowBtn.onclick = () => sendQueuedNow(item);
    const rmBtn = elNode('button', {
      class: 'btn',
      type: 'button',
      'aria-label': t('Αφαίρεση από την ουρά', 'Remove from queue'),
      style: 'width:auto;padding:1px 6px;font-size:11px',
    }, '✕');
    rmBtn.onclick = () => removeQueued(item.id);
    row.append(txt, editBtn, steerBtn, sendNowBtn, rmBtn);
    return row;
  }

  function renderQueueBar(items) {
    if (Array.isArray(items)) queuedItems = items;
    const bar = ensureBar();
    updateBusyButtons();
    if (!bar) return;
    bar.replaceChildren();
    if (!queuedItems.length) {
      bar.style.display = 'none';
      return;
    }
    bar.style.display = 'flex';
    const hdr = elNode('div', { style: 'display:flex;justify-content:space-between;align-items:center;gap:8px' });
    hdr.appendChild(elNode(
      'strong',
      { style: 'font-size:11.5px' },
      t('📥 Μηνύματα στην ουρά (' + queuedItems.length + ')', '📥 Queued messages (' + queuedItems.length + ')')
    ));
    const clrBtn = elNode('button', {
      class: 'btn',
      id: 'msg-queue-clear',
      type: 'button',
      style: 'width:auto;padding:2px 7px;font-size:11px',
    }, t('Καθαρισμός', 'Clear'));
    clrBtn.onclick = () => clearQueue();
    hdr.appendChild(clrBtn);
    bar.appendChild(hdr);
    for (const item of queuedItems) bar.appendChild(buildQueueRow(item));
  }

  async function removeQueued(id) {
    if (typeof window.api !== 'function') return;
    const r = await window.api('/api/queue/remove', { id });
    if (r && Array.isArray(r.queued_messages)) renderQueueBar(r.queued_messages);
  }

  async function clearQueue() {
    if (typeof window.api !== 'function') return;
    const r = await window.api('/api/queue/clear', {});
    if (r && Array.isArray(r.queued_messages)) renderQueueBar(r.queued_messages);
  }

  async function editQueuedItem(item) {
    if (!item) return;
    const el = document.getElementById('prompt');
    if (el) {
      el.value = item.text || '';
      if (typeof window.grow === 'function') window.grow(el);
      if (typeof el.focus === 'function') el.focus();
    }
    await removeQueued(item.id);
  }

  async function sendQueuedNow(item) {
    if (!item || typeof window.api !== 'function') return;
    if (isAgentBusy()) {
      await window.api('/api/stop', {});
      if (typeof window.showNotice === 'function') {
        window.showNotice('ok', t('↵ Διακοπή τρέχοντος — θα σταλεί αμέσως το μήνυμα της ουράς.', '↵ Stopping current turn — queued message will run next.'));
      }
      return;
    }
    const el = document.getElementById('prompt');
    if (el) el.value = item.text || '';
    await removeQueued(item.id);
    if (typeof window.send === 'function') await window.send();
  }

  async function steerQueuedItem(item) {
    if (!item || !item.text || typeof window.api !== 'function') return;
    const r = await window.api('/api/steer', { text: item.text });
    if (r && r.error) {
      if (typeof window.showNotice === 'function') window.showNotice('err', r.error);
      return;
    }
    await removeQueued(item.id);
    if (typeof window.addMsg === 'function') window.addMsg('user', '🧭 ' + item.text);
    if (typeof window.showNotice === 'function') {
      window.showNotice('ok', t('🧭 Η οδηγία στάλθηκε άμεσα στον agent.', '🧭 Steer sent directly to the agent.'));
    }
  }

  async function sendSteerNow() {
    const el = document.getElementById('prompt');
    const text = el ? el.value.trim() : '';
    if (!text) {
      if (queuedItems.length) { await steerQueuedItem(queuedItems[0]); return; }
      if (typeof window.showNotice === 'function') {
        window.showNotice('err', t('Γράψε πρώτα ένα μήνυμα για να σταλεί εν κινήσει.', 'Type a message first to send mid-turn.'));
      }
      return;
    }
    if (typeof window.api !== 'function') return;
    const r = await window.api('/api/steer', { text });
    if (r && r.error) {
      if (typeof window.showNotice === 'function') window.showNotice('err', r.error);
      return;
    }
    el.value = '';
    if (typeof window.grow === 'function') window.grow(el);
    if (typeof window.addMsg === 'function') window.addMsg('user', '🧭 ' + text);
    if (typeof window.showNotice === 'function') {
      window.showNotice('ok', t('🧭 Η οδηγία στάλθηκε άμεσα στον agent.', '🧭 Steer sent directly to the agent.'));
    }
  }

  async function enqueueFromPrompt() {
    const el = document.getElementById('prompt');
    const text = el ? el.value.trim() : '';
    if (!text || typeof window.api !== 'function') return;
    const atts = readAttachments();
    const r = await window.api('/api/send', { text, attachments: atts });
    if (r && r.error) {
      if (typeof window.showNotice === 'function') window.showNotice('err', r.error);
      return;
    }
    el.value = '';
    if (typeof window.grow === 'function') window.grow(el);
    resetAttachments();
    if (r && Array.isArray(r.queued_messages)) renderQueueBar(r.queued_messages);
    if (typeof window.showNotice === 'function') {
      window.showNotice('ok', t('📥 Προστέθηκε στην ουρά — θα τρέξει μόλις τελειώσει το τρέχον.', '📥 Queued — will run automatically next.'));
    }
  }

  async function sendBtwQuestion(rawText) {
    const el = document.getElementById('prompt');
    if (el) { el.value = ''; if (typeof window.grow === 'function') window.grow(el); }
    if (typeof window.addMsg === 'function') window.addMsg('user', '💬 ' + rawText);
    if (typeof window.showNotice === 'function') {
      window.showNotice('ok', t('💬 Απαντάω στο /btw χωρίς να διακόψω την εργασία…', '💬 Answering /btw without interrupting…'));
    }
    const r = await window.api('/api/btw', { text: rawText });
    if (r && r.error) {
      if (typeof window.showNotice === 'function') window.showNotice('err', r.error);
      return;
    }
    if (typeof window.addMsg === 'function') {
      window.addMsg('assistant', '💬 **/btw:** ' + (r.answer || ''), r.model || '');
    }
  }

  function hookSendAndStatus() {
    const origSend = window.send;
    if (typeof origSend === 'function' && !origSend._msgQueueWrapped) {
      const wrappedSend = async function () {
        const el = document.getElementById('prompt');
        const txt = el ? el.value.trim() : '';
        if (/^\/btw(\s|$)/i.test(txt)) {
          await sendBtwQuestion(txt);
          return;
        }
        if (isAgentBusy()) {
          const atts = readAttachments();
          if (atts.length > 0) await enqueueFromPrompt();
          else await sendSteerNow();
          return;
        }
        return origSend.apply(this, arguments);
      };
      wrappedSend._msgQueueWrapped = true;
      window.send = wrappedSend;
    }

    const origPoll = window.poll;
    if (typeof origPoll === 'function' && !origPoll._msgQueueWrapped) {
      const wrappedPoll = async function () {
        const res = await origPoll.apply(this, arguments);
        updateBusyButtons();
        return res;
      };
      wrappedPoll._msgQueueWrapped = true;
      window.poll = wrappedPoll;
    }

    if (typeof window.api === 'function' && !window._msgQueueFetchHooked) {
      window._msgQueueFetchHooked = true;
      const origApi = window.api;
      window.api = async function (url, body) {
        const r = await origApi.apply(this, arguments);
        if (r && Array.isArray(r.queued_messages)) renderQueueBar(r.queued_messages);
        if (r && r.status && Array.isArray(r.status.queued_messages)) renderQueueBar(r.status.queued_messages);
        return r;
      };
    }
  }

  function boot() {
    ensureBar();
    ensureQueueButton();
    hookSendAndStatus();
    updateBusyButtons();
  }

  window.MsgQueueUI = { boot, renderQueueBar, enqueueFromPrompt, sendSteerNow, editQueuedItem, sendQueuedNow, removeQueued, clearQueue };
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
