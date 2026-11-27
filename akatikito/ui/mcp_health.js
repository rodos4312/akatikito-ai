/* MCP health badges, owner-initiated check / safe reconnect, and resources counter (textContent only). */
(function () {
  'use strict';

  const STATES = {
    healthy: { icon: '💚', text: 'Υγιής', color: 'var(--green, #22c55e)' },
    degraded: { icon: '🟠', text: 'Προβληματικός', color: 'var(--amber, #f59e0b)' },
    disconnected: { icon: '🔴', text: 'Αποσυνδεδεμένος', color: 'var(--red, #ef4444)' },
    auth_expired: { icon: '🔓', text: 'Απαιτείται νέα πιστοποίηση', color: 'var(--amber, #f59e0b)' },
    needs_reapproval: { icon: '🛑', text: 'Απαιτείται νέα έγκριση', color: 'var(--red, #ef4444)' },
  };

  function el(tag, props, text) {
    const node = document.createElement(tag);
    if (props) {
      for (const [k, v] of Object.entries(props)) {
        if (k === 'style' && typeof v === 'string') node.style.cssText = v;
        else if (k === 'className') node.className = v;
        else node.setAttribute(k, v);
      }
    }
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function healthBadge(health, connected) {
    const info = STATES[health && health.state];
    if (!info) {
      return connected
        ? { text: '🟢 Συνδεδεμένος', color: 'var(--green, #22c55e)' }
        : { text: '⚪ Αποσυνδεδεμένος', color: 'var(--dim, #94a3b8)' };
    }
    const latency = health.state === 'healthy' && Number.isFinite(health.latencyMs) ? ' · ' + health.latencyMs + ' ms' : '';
    return { text: info.icon + ' ' + info.text + latency, color: info.color };
  }

  async function checkServer(name, reconnect) {
    const r = await window.api('/api/mcp/health', { name, reconnect: !!reconnect });
    if (r.error) { window.showNotice('err', r.error); return; }
    const st = (r.health && r.health.state) || '';
    const ok = st === 'healthy';
    window.showNotice(ok ? 'ok' : 'err', 'MCP «' + name + '»: ' + (STATES[st] ? STATES[st].text : 'άγνωστη κατάσταση') + '.');
    if (typeof window.poll === 'function') await window.poll();
  }

  function buildRow(name, cfg, connected) {
    const badge = healthBadge(cfg.health, connected);
    const row = el('div', {
      className: 'mcp-health-row',
      style: 'display:flex;gap:6px;align-items:center;flex-wrap:wrap;margin-top:4px',
    });
    const extra = cfg.resourcesSupported ? ' · 📚 ' + (cfg.resourceCount || 0) + ' resources' : '';
    const pill = el('span', { className: 'hint', style: 'font-size:11px;flex:1;color:' + badge.color }, badge.text + extra);
    if (cfg.health && cfg.health.lastError) pill.setAttribute('title', String(cfg.health.lastError));
    row.appendChild(pill);
    if (connected) {
      const btn = el('button', { className: 'btn', style: 'width:auto;padding:4px 10px;font-size:11.5px' }, '🩺 Έλεγχος');
      btn.onclick = () => checkServer(name, true);
      row.appendChild(btn);
    } else if (cfg.approved) {
      const btn = el('button', { className: 'btn', style: 'width:auto;padding:4px 10px;font-size:11.5px' }, '🔄 Επανασύνδεση');
      btn.onclick = () => checkServer(name, true);
      row.appendChild(btn);
    }
    return row;
  }

  function enhanceHealthCards(mcp) {
    const panel = document.getElementById('mcp-servers');
    if (!panel || !mcp) return;
    const names = Array.isArray(mcp.configured) ? mcp.configured : [];
    const connected = Array.isArray(mcp.connected) ? mcp.connected : [];
    const cards = Array.from(panel.children || []);
    names.forEach((name, idx) => {
      const cfg = mcp.configs && mcp.configs[name];
      const card = cards[idx];
      if (!cfg || !card || card.querySelector('.mcp-health-row')) return;
      const isOn = connected.includes(name);
      if (!isOn && !(cfg.health && cfg.health.state)) return;
      card.appendChild(buildRow(name, cfg, isOn));
    });
  }

  function hookRenderer() {
    const orig = window.renderDynamicMcpList;
    if (typeof orig !== 'function') return;
    window.renderDynamicMcpList = function (mcp) {
      orig(mcp);
      if (typeof queueMicrotask === 'function') queueMicrotask(() => enhanceHealthCards(mcp));
      else setTimeout(() => enhanceHealthCards(mcp), 0);
    };
  }

  function boot() { hookRenderer(); }

  window.AkatikitoMcpHealth = { STATES, healthBadge, enhanceHealthCards, checkServer, boot };

  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
    else boot();
  }
})();
