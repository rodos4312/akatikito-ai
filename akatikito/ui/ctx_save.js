/* Quick Settings Save button + dirty-field guard (prevents async loadProviders overwrite). */
(function () {
  const TRACKED = ["ctx_cap", "max_steps", "verify"];
  const dirty = new Set();

  function ctxIsDirty(name) {
    return dirty.has(String(name || ""));
  }

  function ctxSetIfClean(id, val) {
    const el = document.getElementById(id);
    if (el && !dirty.has(id)) el.value = val;
  }

  function _bindDirty() {
    for (const id of TRACKED) {
      const el = document.getElementById(id);
      if (el && !el.dataset.ctxDirtyBound) {
        el.dataset.ctxDirtyBound = "1";
        el.addEventListener("input", () => dirty.add(id));
      }
    }
  }

  async function saveQuickSettings() {
    const ccEl = document.getElementById("ctx_cap");
    const msEl = document.getElementById("max_steps");
    const vfEl = document.getElementById("verify");
    const rawPct = ccEl ? String(ccEl.value).trim() : "";
    const pct = rawPct === "" ? 50 : (parseInt(rawPct, 10) || 0);
    const payload = {
      auto_compact_threshold: Math.max(0, Math.min(95, pct)) / 100,
      max_steps: parseInt((msEl && msEl.value) || "50", 10) || 50,
      verify_command: ((vfEl && vfEl.value) || "").trim(),
    };
    const r = await api("/api/settings/save", payload);
    if (r && r.error) {
      if (typeof showNotice === "function") showNotice("err", r.error);
      return r;
    }
    dirty.clear();
    if (ccEl && r && typeof r.auto_compact_threshold === "number") {
      ccEl.value = Math.round(r.auto_compact_threshold * 100);
    }
    if (typeof showNotice === "function") {
      showNotice("ok", "Οι ρυθμίσεις αποθηκεύτηκαν χωρίς επανασύνδεση.");
    }
    return r;
  }

  function _injectSaveButton() {
    if (document.getElementById("btn-quick-save")) return;
    const connectBtn = document.querySelector('button[onclick="connect()"]');
    if (!connectBtn || !connectBtn.parentNode) return;
    const btn = document.createElement("button");
    btn.id = "btn-quick-save";
    btn.type = "button";
    btn.className = "btn";
    btn.textContent = "💾 Αποθήκευση";
    btn.addEventListener("click", () => { saveQuickSettings(); });
    connectBtn.parentNode.insertBefore(btn, connectBtn);
  }

  function initCtxSave() {
    _bindDirty();
    _injectSaveButton();
  }

  window.ctxIsDirty = ctxIsDirty;
  window.ctxSetIfClean = ctxSetIfClean;
  window.saveQuickSettings = saveQuickSettings;
  window.initCtxSave = initCtxSave;

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", initCtxSave);
    } else {
      initCtxSave();
    }
  }
})();
