/* MCP OAuth 2.1 UI enhancement: auth mode selector, remote OAuth presets & login/logout controls. */
(function () {
  'use strict';

  const OAUTH_PRESETS = {
    'notion-oauth': {
      label: '🔐 Notion Cloud (OAuth 2.1)',
      name: 'notion-cloud',
      url: 'https://mcp.notion.com/mcp',
      readonly: 'notion-search, notion-fetch',
    },
    'linear-oauth': {
      label: '🔐 Linear (OAuth 2.1)',
      name: 'linear',
      url: 'https://mcp.linear.app/mcp',
      readonly: 'list_issues, get_issue, list_projects',
    },
    'sentry-oauth': {
      label: '🔐 Sentry (OAuth 2.1)',
      name: 'sentry',
      url: 'https://mcp.sentry.dev/mcp',
      readonly: 'find_issues, get_issue_details',
    },
    'cloudflare-oauth': {
      label: '🔐 Cloudflare Docs (OAuth 2.1)',
      name: 'cloudflare',
      url: 'https://docs.mcp.cloudflare.com/mcp',
      readonly: 'search_cloudflare_documentation',
    },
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

  function onMcpAuthMode() {
    const mode = document.getElementById('mcp-auth-mode')?.value || 'none';
    const hdrBox = document.getElementById('mcp-headers-box');
    const oauthBox = document.getElementById('mcp-oauth-box');
    if (hdrBox) hdrBox.style.display = mode === 'headers' ? 'flex' : 'none';
    if (oauthBox) oauthBox.style.display = mode === 'oauth' ? 'flex' : 'none';
  }

  function buildAuthControls(httpFields) {
    const authLabel = el('label', { for: 'mcp-auth-mode' }, 'Μέθοδος πιστοποίησης (Auth)');
    const authSel = el('select', { id: 'mcp-auth-mode' });
    authSel.append(
      el('option', { value: 'none' }, 'Χωρίς πιστοποίηση (Ανοιχτό / Τοπικό)'),
      el('option', { value: 'headers' }, 'API Key / HTTP Headers'),
      el('option', { value: 'oauth' }, '🔐 OAuth 2.1 (Σύνδεση με Browser)'),
    );
    authSel.onchange = onMcpAuthMode;

    const hdrBox = el('div', { id: 'mcp-headers-box', className: 'field', style: 'display:none' });
    const hdrEl = document.getElementById('mcp-headers');
    const hdrLabel = hdrEl ? hdrEl.previousElementSibling : null;
    if (hdrLabel && hdrLabel.tagName === 'LABEL') hdrBox.appendChild(hdrLabel);
    if (hdrEl) hdrBox.appendChild(hdrEl);

    const oauthBox = el('div', {
      id: 'mcp-oauth-box',
      className: 'field',
      style: 'display:none;gap:6px;padding:8px;border:1px dashed var(--accent);border-radius:6px',
    });
    oauthBox.appendChild(
      el(
        'div',
        { className: 'hint' },
        'Ασφαλής σύνδεση OAuth 2.1 (PKCE S256) στον browser. Τα tokens κρυπτογραφούνται τοπικά με Windows DPAPI και ανανεώνονται αυτόματα.',
      ),
    );
    const det = el('details', { id: 'mcp-oauth-adv' });
    det.appendChild(el('summary', { className: 'hint', style: 'cursor:pointer' }, 'Προαιρετικά: Client ID & Scopes (για servers χωρίς auto-registration)'));
    const inner = el('div', { className: 'field', style: 'margin-top:6px;gap:6px' });
    inner.append(
      el('label', { for: 'mcp-oauth-client-id' }, 'OAuth Client ID (προαιρετικό)'),
      el('input', { id: 'mcp-oauth-client-id', placeholder: 'Κενό για αυτόματο Dynamic Client Registration' }),
      el('label', { for: 'mcp-oauth-scopes' }, 'Scopes (προαιρετικά, με κενό)'),
      el('input', { id: 'mcp-oauth-scopes', placeholder: 'π.χ. read write' }),
    );
    det.appendChild(inner);
    oauthBox.appendChild(det);

    httpFields.append(authLabel, authSel, hdrBox, oauthBox);
  }

  function injectPresets() {
    const sel = document.getElementById('mcp-preset');
    if (!sel || sel.getAttribute('data-oauth-presets')) return;
    sel.setAttribute('data-oauth-presets', '1');
    for (const [key, item] of Object.entries(OAUTH_PRESETS)) {
      sel.appendChild(el('option', { value: key }, item.label));
    }
  }

  function initMcpOAuthForm() {
    injectPresets();
    const httpFields = document.getElementById('mcp-http-fields');
    if (!httpFields || document.getElementById('mcp-auth-mode')) return;
    buildAuthControls(httpFields);
    onMcpAuthMode();
  }

  function clearOAuthInputs() {
    const cid = document.getElementById('mcp-oauth-client-id');
    const scp = document.getElementById('mcp-oauth-scopes');
    if (cid) cid.value = '';
    if (scp) scp.value = '';
  }

  function setFieldVal(id, v) {
    const n = document.getElementById(id);
    if (n) n.value = v;
  }

  function getFieldVal(id) {
    return (document.getElementById(id)?.value || '').trim();
  }

  function applyOAuthPreset(p) {
    setFieldVal('mcp-name', p.name);
    setFieldVal('mcp-transport', 'http');
    setFieldVal('mcp-url', p.url);
    setFieldVal('mcp-readonly', p.readonly);
    setFieldVal('mcp-env', '');
    setFieldVal('mcp-headers', '');
    setFieldVal('mcp-auth-mode', 'oauth');
    clearOAuthInputs();
    if (typeof window.onMcpTransport === 'function') window.onMcpTransport();
    onMcpAuthMode();
  }

  function syncEditOAuthFields(cfg) {
    if (!cfg) return;
    const hasHdrs = Array.isArray(cfg.headerKeys) && cfg.headerKeys.length > 0;
    setFieldVal('mcp-auth-mode', cfg.authMode || (hasHdrs ? 'headers' : 'none'));
    setFieldVal('mcp-oauth-client-id', cfg.oauth?.clientId || '');
    setFieldVal('mcp-oauth-scopes', cfg.oauth?.scopes || '');
    onMcpAuthMode();
  }

  function collectMcpFormPayload() {
    const transport = document.getElementById('mcp-transport')?.value || 'stdio';
    const rawArgs = getFieldVal('mcp-args');
    const parseArgs = typeof window.parseMcpArgs === 'function' ? window.parseMcpArgs : () => [];
    const parseKv = typeof window.parseKeyValLines === 'function' ? window.parseKeyValLines : () => ({});
    const authMode = transport === 'http' ? (document.getElementById('mcp-auth-mode')?.value || 'none') : 'none';
    const config = {
      transport,
      command: getFieldVal('mcp-command'),
      args: rawArgs ? parseArgs(rawArgs) : [],
      url: getFieldVal('mcp-url'),
      env: parseKv(document.getElementById('mcp-env')?.value || '', '='),
      headers: authMode === 'headers' ? parseKv(document.getElementById('mcp-headers')?.value || '', ':') : {},
      readOnlyTools: getFieldVal('mcp-readonly').split(',').map(x => x.trim()).filter(Boolean),
      autoConnect: !!document.getElementById('mcp-autoconnect')?.checked,
    };
    if (transport === 'http') {
      config.authMode = authMode;
      if (authMode === 'oauth') {
        config.oauth = { clientId: getFieldVal('mcp-oauth-client-id'), scopes: getFieldVal('mcp-oauth-scopes') };
      }
    }
    return { name: getFieldVal('mcp-name'), config, authMode };
  }

  async function saveMcpServerWithOAuth() {
    const { name, config, authMode } = collectMcpFormPayload();
    const r = await window.api('/api/mcp/save', { name, config });
    if (r.error) { window.showNotice('err', r.error); return; }
    const suffix = authMode === 'oauth'
      ? ' Πάτησε «🔐 Σύνδεση OAuth» για login στον browser.'
      : ' Μπορείς τώρα να πατήσεις Σύνδεση.';
    window.showNotice('ok', 'Αποθηκεύτηκε ο MCP server «' + name + '».' + suffix);
    if (typeof window.toggleMcpForm === 'function') window.toggleMcpForm(false);
    if (typeof window.poll === 'function') await window.poll();
  }

  function wrapFormHandlers() {
    const origApply = window.applyMcpPreset;
    window.applyMcpPreset = function (preset) {
      if (preset && Object.prototype.hasOwnProperty.call(OAUTH_PRESETS, preset)) {
        applyOAuthPreset(OAUTH_PRESETS[preset]);
        return;
      }
      if (typeof origApply === 'function') origApply(preset);
      setFieldVal('mcp-auth-mode', preset === 'http-local' ? 'none' : 'headers');
      clearOAuthInputs();
      onMcpAuthMode();
    };
    const origEdit = window.editMcpServer;
    window.editMcpServer = function (name, cfg) {
      if (typeof origEdit === 'function') origEdit(name, cfg);
      syncEditOAuthFields(cfg);
    };
    window.saveMcpServer = saveMcpServerWithOAuth;
  }

  async function oauthLogin(name) {
    const r = await window.api('/api/mcp/oauth/login', { name });
    if (r.error) {
      window.showNotice('err', r.error);
    } else {
      window.showNotice('ok', 'Ελέγξτε την έγκριση OAuth για «' + name + '» και ολοκληρώστε τη σύνδεση στον browser.');
    }
  }

  async function oauthLogout(name) {
    if (typeof window.confirm === 'function' && !window.confirm('Να διαγραφεί το OAuth token για «' + name + '»;')) return;
    const r = await window.api('/api/mcp/oauth/logout', { name });
    if (r.error) window.showNotice('err', r.error);
    else {
      window.showNotice('ok', 'Διαγράφηκε η σύνδεση OAuth για «' + name + '».');
      if (typeof window.poll === 'function') await window.poll();
    }
  }

  function oauthBadgeText(status) {
    if (!status || !status.authorized) return { text: '🔓 OAuth: απαιτείται σύνδεση στον browser', color: 'var(--amber, #f59e0b)' };
    if (status.expired) {
      const note = status.hasRefresh ? ' (θα ανανεωθεί αυτόματα)' : ' — απαιτείται νέα σύνδεση';
      return { text: '⚠️ OAuth: ληγμένο token' + note, color: 'var(--amber, #f59e0b)' };
    }
    const refreshNote = status.hasRefresh ? ' · auto-refresh' : '';
    return { text: '🔐 OAuth 2.1 ενεργό' + refreshNote, color: 'var(--green, #22c55e)' };
  }

  function enhanceMcpCards(mcp) {
    const panel = document.getElementById('mcp-servers');
    if (!panel || !mcp) return;
    const names = Array.isArray(mcp.configured) ? mcp.configured : [];
    const cards = Array.from(panel.children || []);
    names.forEach((name, idx) => {
      const cfg = mcp.configs?.[name];
      const card = cards[idx];
      if (!cfg || !card || cfg.authMode !== 'oauth' || card.querySelector('.mcp-oauth-row')) return;
      const st = cfg.oauthStatus || {};
      const badge = oauthBadgeText(st);
      const row = el('div', {
        className: 'mcp-oauth-row',
        style: 'display:flex;gap:6px;align-items:center;flex-wrap:wrap;margin-top:4px',
      });
      const pill = el('span', { className: 'hint', style: 'font-size:11px;flex:1;color:' + badge.color }, badge.text);
      const loginBtn = el('button', { className: 'btn', style: 'width:auto;padding:4px 10px;font-size:11.5px' }, st.authorized ? '🔄 Επανασύνδεση OAuth' : '🔐 Σύνδεση OAuth');
      loginBtn.onclick = () => oauthLogin(name);
      row.append(pill, loginBtn);
      if (st.authorized) {
        const outBtn = el('button', { className: 'btn danger', style: 'width:auto;padding:4px 10px;font-size:11.5px' }, 'Αποσύνδεση OAuth');
        outBtn.onclick = () => oauthLogout(name);
        row.appendChild(outBtn);
      }
      card.appendChild(row);
    });
  }

  function hookDynamicRenderer() {
    const orig = window.renderDynamicMcpList;
    if (typeof orig !== 'function') return;
    window.renderDynamicMcpList = function (mcp) {
      orig(mcp);
      if (typeof queueMicrotask === 'function') queueMicrotask(() => enhanceMcpCards(mcp));
      else setTimeout(() => enhanceMcpCards(mcp), 0);
    };
  }

  function boot() {
    initMcpOAuthForm();
    wrapFormHandlers();
    hookDynamicRenderer();
  }

  window.onMcpAuthMode = onMcpAuthMode;
  window.AkatikitoMcpOAuth = {
    OAUTH_PRESETS,
    initMcpOAuthForm,
    onMcpAuthMode,
    enhanceMcpCards,
    oauthBadgeText,
    oauthLogin,
    oauthLogout,
    boot,
  };

  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
    else boot();
  }
})();
