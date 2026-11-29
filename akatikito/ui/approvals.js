/* Permanent command approvals panel + live approval prompt card renderer. */
let approvalSignature = '';
function _makeApprovalBtn(row, text, allow, always, auto, session) {
  const button = document.createElement('button');
  button.className = 'btn';
  button.style.width = 'auto';
  button.style.margin = '6px 6px 0 0';
  button.textContent = text;
  button.onclick = async () => {
    button.disabled = true;
    const body = { id: row.id, allow, always };
    if (session) body.session = true;
    if (auto) body.autonomous = true;
    await api('/api/approval', body);
  };
  return button;
}

function _renderApprovalCard(row) {
  const box = document.createElement('div');
  box.className = 'step ' + (row.risk === 'dangerous' ? 'bad' : '');
  box.style.margin = '10px 16px';
  const title = document.createElement('strong');
  title.textContent = row.risk === 'dangerous' ? 'Επικίνδυνη εντολή — χρειάζεται έγκριση' : 'Χρειάζεται η έγκρισή σου';
  const why = document.createElement('div');
  why.className = 'hint';
  why.textContent = 'Γιατί: ' + ((row.reason && String(row.reason).trim()) || 'Για να συνεχιστεί η εργασία');
  const details = document.createElement('pre');
  details.className = 'out';
  if (row.details && row.details.diff) colorDiff(details, row.details.diff);
  else details.textContent = (row.details && row.details.command) || JSON.stringify(row.details || {}, null, 2);
  const root = document.createElement('div');
  root.className = 'hint';
  root.textContent = row.project || '';
  box.append(title, why, details, root);
  const btns = [
    ['Να τρέξει / Εφαρμογή', true, false, false, false],
    ['Όχι', false, false, false, false],
    ['Για αυτή την εργασία', true, false, false, true],
    ['Πάντα αυτή η εντολή', true, true, false, false],
    ['⚡ Αυτόνομα (συνηθισμένες)', true, false, true, false],
  ];
  const isDanger = row.risk === 'dangerous';
  for (const [text, allow, always, auto, session] of btns) {
    if (session && isDanger) continue;
    if ((always || auto) && (isDanger || row.kind !== 'command')) continue;
    box.appendChild(_makeApprovalBtn(row, text, allow, always, auto, session));
  }
  const impact = document.createElement('div');
  impact.className = 'hint';
  impact.style.marginTop = '6px';
  impact.textContent = row.kind === 'command'
    ? 'Αν αρνηθείς, η εργασία θα σταματήσει εδώ.'
    : 'Αν αρνηθείς, η εργασία θα συνεχίσει χωρίς αυτή την ενέργεια.';
  box.appendChild(impact);
  return box;
}

function renderApprovals(list, breakerTripped = false) {
  const rows = Array.isArray(list) ? list : [];
  const signature = JSON.stringify({ rows, breakerTripped: !!breakerTripped });
  if (signature === approvalSignature) return;
  approvalSignature = signature;
  const panel = document.getElementById('permission-panel');
  panel.replaceChildren();
  if (breakerTripped) {
    const note = document.createElement('div');
    note.className = 'step bad';
    note.style.margin = '10px 16px';
    note.textContent = 'Σταμάτησα να ζητάω έγκριση για αυτή την εργασία';
    panel.appendChild(note);
  }
  for (const row of rows) panel.appendChild(_renderApprovalCard(row));
}

(function () {
  function _fmtDate(ts) {
    if (!ts || ts <= 0) return "—";
    try {
      return new Date(ts * 1000).toLocaleDateString();
    } catch (_e) {
      return "—";
    }
  }

  function _renderList(items) {
    const list = document.getElementById("allowed-commands-list");
    const clearBtn = document.getElementById("btn-revoke-all-approvals");
    if (!list) return;
    list.replaceChildren();
    if (!items || !items.length) {
      const empty = document.createElement("div");
      empty.className = "hint";
      empty.textContent = "Καμία μόνιμη έγκριση";
      list.appendChild(empty);
      if (clearBtn) clearBtn.style.display = "none";
      return;
    }
    if (clearBtn) clearBtn.style.display = "";
    for (const item of items) {
      const row = document.createElement("div");
      row.style.cssText = "display:flex;align-items:center;justify-content:space-between;gap:8px;padding:6px 8px;border:1px solid var(--border);border-radius:7px;background:var(--bg)";
      const left = document.createElement("div");
      left.style.cssText = "min-width:0;flex:1 1 auto;display:flex;flex-direction:column;gap:2px";
      const code = document.createElement("code");
      code.style.cssText = "white-space:pre-wrap;word-break:break-word;font-size:12px";
      code.textContent = item.command || ("(παλιά έγκριση " + item.hash + ")");
      const meta = document.createElement("span");
      meta.className = "hint";
      meta.textContent = "#" + item.hash + " · " + _fmtDate(item.at);
      left.appendChild(code);
      left.appendChild(meta);
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn";
      btn.style.cssText = "width:auto;flex:0 0 auto;padding:4px 8px;font-size:11.5px";
      btn.textContent = "Ανάκληση";
      btn.addEventListener("click", () => { revokeAllowedApproval(item.hash); });
      row.appendChild(left);
      row.appendChild(btn);
      list.appendChild(row);
    }
  }

  async function loadAllowedApprovals() {
    const r = await api("/api/approvals/allowed");
    if (r && !r.error) _renderList(r.items || []);
    return r;
  }

  async function revokeAllowedApproval(hash) {
    const r = await api("/api/approvals/revoke", { hash });
    if (r && r.error) {
      if (typeof showNotice === "function") showNotice("err", r.error);
      return r;
    }
    await loadAllowedApprovals();
    if (typeof showNotice === "function") showNotice("ok", "Η μόνιμη έγκριση ανακλήθηκε.");
    return r;
  }

  async function revokeAllApprovals() {
    const r = await api("/api/approvals/revoke_all", {});
    if (r && r.error) {
      if (typeof showNotice === "function") showNotice("err", r.error);
      return r;
    }
    await loadAllowedApprovals();
    if (typeof showNotice === "function") showNotice("ok", "Όλες οι μόνιμες εγκρίσεις καθαρίστηκαν.");
    return r;
  }

  function initApprovalsPanel() {
    const pane = document.getElementById("set-pane-security");
    if (!pane || document.getElementById("allowed-commands-card")) return;
    const card = document.createElement("div");
    card.id = "allowed-commands-card";
    card.style.cssText = "margin-top:10px;padding-top:10px;border-top:1px solid var(--border);display:flex;flex-direction:column;gap:8px";
    const hdr = document.createElement("div");
    hdr.style.cssText = "display:flex;justify-content:space-between;align-items:center;gap:8px";
    const title = document.createElement("strong");
    title.style.fontSize = "12.5px";
    title.textContent = "🔓 Μόνιμα εγκριμένες εντολές";
    const clearBtn = document.createElement("button");
    clearBtn.id = "btn-revoke-all-approvals";
    clearBtn.type = "button";
    clearBtn.className = "btn";
    clearBtn.style.cssText = "width:auto;padding:4px 9px;font-size:11.5px;display:none";
    clearBtn.textContent = "Καθαρισμός όλων";
    clearBtn.addEventListener("click", () => { revokeAllApprovals(); });
    hdr.appendChild(title);
    hdr.appendChild(clearBtn);
    const list = document.createElement("div");
    list.id = "allowed-commands-list";
    list.style.cssText = "display:flex;flex-direction:column;gap:6px";
    card.appendChild(hdr);
    card.appendChild(list);
    pane.appendChild(card);
    const nav = document.getElementById("set-nav-security");
    if (nav && !nav.dataset.approvalsBound) {
      nav.dataset.approvalsBound = "1";
      nav.addEventListener("click", () => { loadAllowedApprovals(); });
    }
    loadAllowedApprovals();
  }

  window.loadAllowedApprovals = loadAllowedApprovals;
  window.revokeAllowedApproval = revokeAllowedApproval;
  window.revokeAllApprovals = revokeAllApprovals;
  window.initApprovalsPanel = initApprovalsPanel;

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", initApprovalsPanel);
    } else {
      initApprovalsPanel();
    }
  }
})();
