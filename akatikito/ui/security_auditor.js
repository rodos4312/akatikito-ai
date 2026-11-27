/* Plugin Tool UI: 🛡️ Security & Secret Auditor (Code/Secrets, OSV CVEs, Local Ports, Passive Web TLS). */
(function () {
  const st = { tab: 'code', busy: false, results: {}, url: '' };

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

  async function postAudit(kind, extra) {
    const body = Object.assign({ kind }, extra || {});
    if (typeof window.api === 'function') return window.api('/api/security-audit', body);
    const res = await fetch('/api/security-audit', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    return res.json();
  }

  function mountNavAndPane() {
    const box = document.getElementById('md-plugin-tools-list') || document.getElementById('plugins-md-list');
    const detail = document.querySelector('#view-plugins .md-detail');
    if (!box || !detail || document.getElementById('plg-nav-security-auditor')) return;

    const btn = elNode('button', { class: 'md-item', id: 'plg-nav-security-auditor', type: 'button' });
    btn.append(elNode('span', null, '🛡️ Security Auditor'), elNode('span', { class: 'md-dot on', id: 'dot-security-auditor' }));
    btn.onclick = () => selectSecurityPane();
    box.appendChild(btn);

    const pane = elNode('div', { class: 'menu-card', id: 'plg-pane-security-auditor', style: 'display:none' });
    detail.appendChild(pane);
    renderPane();
  }

  function hideAllOthers() {
    for (const id of ['channels', 'gateway', 'python', 'mcp', 'pc-clean', 'akatikito-clean']) {
      const p = document.getElementById('plg-pane-' + id);
      const n = document.getElementById('plg-nav-' + id);
      if (p) p.style.display = 'none';
      if (n && n.classList) n.classList.remove('active');
    }
  }

  function hookSelectPluginPane() {
    const orig = window.selectPluginPane;
    if (typeof orig !== 'function' || orig._secAuditWrapped) return;
    const wrapped = function (which) {
      const pane = document.getElementById('plg-pane-security-auditor');
      const nav = document.getElementById('plg-nav-security-auditor');
      if (which === 'security-auditor') {
        hideAllOthers();
        if (pane) pane.style.display = '';
        if (nav && nav.classList) nav.classList.add('active');
        renderPane();
        return;
      }
      if (pane) pane.style.display = 'none';
      if (nav && nav.classList) nav.classList.remove('active');
      return orig.apply(this, arguments);
    };
    wrapped._secAuditWrapped = true;
    window.selectPluginPane = wrapped;
  }

  function selectSecurityPane() {
    if (typeof window.selectPluginPane === 'function') window.selectPluginPane('security-auditor');
    else {
      hideAllOthers();
      const pane = document.getElementById('plg-pane-security-auditor');
      if (pane) pane.style.display = '';
      renderPane();
    }
  }

  async function runAudit(kind) {
    if (st.busy) return;
    st.busy = true;
    renderPane();
    try {
      const extra = kind === 'web' ? { url: st.url } : {};
      st.results[kind] = await postAudit(kind, extra);
    } catch (err) {
      st.results[kind] = { ok: false, error: String(err && err.message ? err.message : err) };
    } finally {
      st.busy = false;
      renderPane();
    }
  }

  function sevColor(sev) {
    if (sev === 'critical') return 'var(--red,#e5534b)';
    if (sev === 'high') return 'var(--warn,#e2a03f)';
    return 'var(--accent,#4f8cff)';
  }

  function renderCodeResults(box, r) {
    const c = r.counts || {};
    box.appendChild(elNode('div', { style: 'font-size:12px;font-weight:600' },
      t('Αρχεία: ', 'Files: ') + (r.files_scanned || 0) + ' · ' + t('Ευρήματα: ', 'Findings: ') + (r.total || 0)
      + ' (Critical: ' + (c.critical || 0) + ', High: ' + (c.high || 0) + ', Med: ' + (c.medium || 0) + ')'));
    if (!(r.findings || []).length) {
      box.appendChild(elNode('div', { class: 'hint' }, t('✅ Δεν βρέθηκαν secrets ή κρίσιμα patterns!', '✅ No secrets or dangerous patterns found!')));
      return;
    }
    for (const f of r.findings.slice(0, 40)) {
      const row = elNode('div', { style: 'padding:6px 8px;border-radius:6px;background:var(--panel2);border-left:3px solid ' + sevColor(f.severity) });
      row.appendChild(elNode('div', { style: 'font-size:12px;font-weight:600' }, '[' + String(f.severity).toUpperCase() + '] ' + f.file + ':' + f.line + ' — ' + f.message));
      row.appendChild(elNode('div', { class: 'hint', style: 'font-family:Consolas,monospace;font-size:11px;word-break:break-all' }, f.rule + ' · ' + (f.snippet || '')));
      box.appendChild(row);
    }
  }

  function renderDepsResults(box, r) {
    box.appendChild(elNode('div', { style: 'font-size:12px;font-weight:600' }, t('Ελέγχθηκαν πακέτα: ', 'Packages checked: ') + (r.checked || 0)));
    if (r.note) box.appendChild(elNode('div', { class: 'hint' }, r.note));
    const vulns = r.vulnerabilities || [];
    if (!vulns.length && r.checked) {
      box.appendChild(elNode('div', { class: 'hint' }, t('✅ Κανένα γνωστό CVE στο Google OSV.dev!', '✅ No known CVEs in Google OSV.dev!')));
      return;
    }
    for (const v of vulns) {
      box.appendChild(elNode('div', { style: 'padding:6px 8px;border-radius:6px;background:var(--panel2);border-left:3px solid var(--red,#e5534b);font-size:12px' },
        v.package + '==' + v.version + ' (' + v.ecosystem + ') → ' + v.id));
    }
  }

  function renderPortsResults(box, r) {
    box.appendChild(elNode('div', { style: 'font-size:12px;font-weight:600' },
      t('Ανοιχτές θύρες PC: ', 'Listening PC ports: ') + (r.total || 0)
      + ' · ' + t('Εκτεθειμένες σε LAN (0.0.0.0): ', 'Exposed to LAN (0.0.0.0): ') + (r.exposed_lan_count || 0)));
    for (const p of (r.ports || []).slice(0, 40)) {
      const tag = p.exposed_lan ? '⚠️ LAN' : '🔒 Local';
      const svc = p.service ? (' · ' + p.service) : '';
      box.appendChild(elNode('div', {
        style: 'padding:5px 8px;border-radius:6px;background:var(--panel2);font-size:12px;border-left:3px solid ' + sevColor(p.risk),
      }, tag + ' ' + p.host + ':' + p.port + svc + ' (PID ' + p.pid + ')'));
    }
  }

  function renderWebResults(box, r) {
    box.appendChild(elNode('div', { style: 'font-size:13px;font-weight:700' },
      'Grade ' + r.grade + ' (' + r.score + '/100) · ' + r.url));
    if (r.tls) {
      const tlsTxt = r.tls.valid
        ? ('🔒 TLS OK (' + (r.tls.protocol || '') + (r.tls.days_left != null ? ', ' + r.tls.days_left + 'd' : '') + ')')
        : ('⚠️ TLS: ' + (r.tls.error || 'Invalid'));
      box.appendChild(elNode('div', { class: 'hint' }, tlsTxt));
    }
    for (const c of (r.checks || [])) {
      box.appendChild(elNode('div', { style: 'padding:5px 8px;border-radius:6px;background:var(--panel2);font-size:12px' },
        (c.ok ? '✅ ' : '⚠️ ') + c.name + (c.tip ? (' — ' + c.tip) : '')));
    }
  }

  function renderPane() {
    const pane = document.getElementById('plg-pane-security-auditor');
    if (!pane) return;
    pane.replaceChildren();
    pane.appendChild(elNode('h4', null, t('🛡️ Security & Secret Auditor (Αμυντικός Έλεγχος)', '🛡️ Security & Secret Auditor (Defensive)')));
    pane.appendChild(elNode('p', { class: 'hint' },
      t('100% παθητικός & αμυντικός έλεγχος (read-only): secrets & κώδικας, CVEs πακέτων (OSV.dev), τοπικές θύρες PC, και HTTPS/Headers ιστοσελίδας.',
        '100% passive & read-only defensive audit: code/secrets, package CVEs (OSV.dev), local PC ports, and passive web HTTPS/headers.')));

    const tabs = [
      ['code', t('🔑 Κώδικας & Secrets', '🔑 Code & Secrets')],
      ['deps', t('📦 Πακέτα (CVEs)', '📦 Packages (CVEs)')],
      ['ports', t('🔌 Θύρες PC', '🔌 PC Ports')],
      ['web', t('🌐 Ιστοσελίδα', '🌐 Web Posture')],
    ];
    const tabRow = elNode('div', { style: 'display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px' });
    for (const [id, lbl] of tabs) {
      const b = elNode('button', {
        id: 'sec-tab-' + id,
        class: st.tab === id ? 'btn primary' : 'btn',
        type: 'button',
        style: 'width:auto;font-size:12px;padding:5px 10px',
      }, lbl);
      b.onclick = () => { st.tab = id; renderPane(); };
      tabRow.appendChild(b);
    }
    pane.appendChild(tabRow);

    const ctrl = elNode('div', { style: 'display:flex;gap:8px;flex-wrap:wrap;align-items:center' });
    if (st.tab === 'web') {
      const inp = elNode('input', {
        id: 'sec-web-url',
        placeholder: 'https://example.com',
        style: 'flex:1;min-width:200px',
      });
      inp.value = st.url;
      inp.oninput = () => { st.url = inp.value; };
      ctrl.appendChild(inp);
    }
    const runBtn = elNode('button', {
      id: 'sec-run-btn',
      class: 'btn primary',
      type: 'button',
      style: 'width:auto',
    }, st.busy ? t('⏳ Έλεγχος…', '⏳ Auditing…') : t('🔍 Εκτέλεση Ελέγχου', '🔍 Run Audit'));
    runBtn.disabled = st.busy;
    runBtn.onclick = () => runAudit(st.tab);
    ctrl.appendChild(runBtn);
    pane.appendChild(ctrl);

    const res = st.results[st.tab];
    if (!res) return;
    const box = elNode('div', { id: 'sec-results', style: 'display:flex;flex-direction:column;gap:6px;margin-top:10px' });
    if (res.error || res.ok === false) {
      box.appendChild(elNode('div', { style: 'color:var(--red,#e5534b);font-size:12px' }, '⚠️ ' + (res.error || 'Audit failed')));
    } else if (st.tab === 'code') renderCodeResults(box, res);
    else if (st.tab === 'deps') renderDepsResults(box, res);
    else if (st.tab === 'ports') renderPortsResults(box, res);
    else if (st.tab === 'web') renderWebResults(box, res);
    pane.appendChild(box);
  }

  function boot() {
    mountNavAndPane();
    hookSelectPluginPane();
  }

  window.SecurityAuditorUI = { boot, runAudit, selectSecurityPane, _state: st };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
