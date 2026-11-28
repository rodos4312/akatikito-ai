(function () {
  'use strict';

  const PROVIDERS = [
    '',
    'DeepSeek',
    'Google Gemini',
    'Anthropic (Claude)',
    'OpenAI',
    'Z.ai (GLM)',
    'OpenRouter',
    'NanoGPT (συνδρομή)',
    'NanoGPT (credits)',
    'Ollama (τοπικό)',
  ];

  const SUGGESTED_SMART = [
    'deepseek-reasoner',
    'gemini-2.5-pro',
    'claude-sonnet-4-5',
    'gpt-5',
    'gpt-4.1',
    'glm-4.6',
  ];

  const SUGGESTED_FAST = [
    'deepseek-chat',
    'gemini-2.5-flash',
    'claude-haiku-4-5',
    'gpt-4.1-mini',
    'gpt-4o-mini',
    'glm-4.5-air',
  ];

  const I18N = {
    el: {
      tab: '⚙️ Code Engine',
      title: '⚙️ Βήμα 2 — Επιλογή Μοντέλων & Code Engine',
      desc: 'Διάλεξε Classic (1 μοντέλο) ή Advanced (Μεγάλο Architect + 2–3 Μικροί/Φθηνοί Workers) μόνο από τους παρόχους που έχουν αποθηκευμένο API key.',
      classic: 'Classic',
      classicSub: 'Ένα κύριο μοντέλο · απλή, άμεση ροή',
      advanced: 'Advanced',
      advancedSub: 'Architect (Μεγάλο) + Fast Workers (Φθηνό)',
      workersLbl: 'Παράλληλοι βοηθοί (Workers)',
      w2: '2 βοηθοί (Προτεινόμενο)',
      w3: '3 βοηθοί (Μέγιστο)',
      modelsTitle: 'Μοντέλα Agent (από αποθηκευμένους παρόχους)',
      smartProv: '🧠 Πάροχος Κύριου / Μεγάλου Μοντέλου',
      smartMod: '🧠 Κύριο / Μεγάλο Μοντέλο',
      fastProv: '⚡ Πάροχος Μικρού / Φθηνού (Workers)',
      fastMod: '⚡ Μικρό / Φθηνό Μοντέλο (Workers)',
      fbProv: '🛟 Εφεδρικός Πάροχος (Fallback, προαιρετικό)',
      fbMod: '🛟 Εφεδρικό Μοντέλο (σε 429/5xx)',
      noFb: '(Χωρίς εφεδρικό)',
      sameProv: '(Ίδιος με ενεργό)',
      saveBtn: '⚡ Εφαρμογή & Σύνδεση',
      saveKeyBtn: '🔑 Δοκιμή & Αποθήκευση Κλειδιού',
      keySavedFmt: 'Αποθηκεύτηκε το κλειδί για {p} ({n} μοντέλα).',
      loadBtn: '⟳ Φόρτωση μοντέλων',
      loadingBtn: '⏳ Φόρτωση…',
      pickPh: '— Διάλεξε μοντέλο από λίστα —',
      loadedFmt: 'Βρέθηκαν {n} μοντέλα.',
      saved: 'Αποθηκεύτηκε το Code Engine.',
      pendingNote: 'Θα εφαρμοστεί αυτόματα από το επόμενο μήνυμα.',
      noFastWarn: 'Συμβουλή: όρισε Γρήγορο/Φθηνό μοντέλο για να τρέχουν οι βοηθοί με χαμηλότερο κόστος (αλλιώς τρέχουν με το βασικό).',
      missingKeyWarn: '⚠ Ο πάροχος «{p}» δεν έχει αποθηκευμένο API key — θα γίνει αυτόματο fallback στον ενεργό πάροχο. Άλλαξέ τον σε «(Ίδιος με ενεργό)» ή αποθήκευσε κλειδί από τους Παρόχους.',
      pillClassic: '⚙️ Classic',
      pillAdv: '⚡ Advanced',
      pillTip: 'Εναλλαγή Code Engine (Classic ↔ Advanced)',
    },
    en: {
      tab: '⚙️ Code Engine',
      title: '⚙️ Step 2 — Models & Code Engine',
      desc: 'Pick Classic (1 model) or Advanced (Smart Architect + 2–3 Fast/Cheap Workers) using only providers with saved API keys.',
      classic: 'Classic',
      classicSub: 'Single main model · direct workflow',
      advanced: 'Advanced',
      advancedSub: 'Architect (Smart) + Fast Workers (Cheap)',
      workersLbl: 'Parallel workers',
      w2: '2 workers (Recommended)',
      w3: '3 workers (Maximum)',
      modelsTitle: 'Agent Models (from saved providers)',
      smartProv: '🧠 Main / Smart Model Provider',
      smartMod: '🧠 Main / Smart Model',
      fastProv: '⚡ Fast / Cheap Provider (Workers)',
      fastMod: '⚡ Fast / Cheap Model (Workers)',
      fbProv: '🛟 Fallback Provider (Optional)',
      fbMod: '🛟 Fallback Model (on 429/5xx)',
      noFb: '(No fallback)',
      sameProv: '(Same as active)',
      saveBtn: '⚡ Apply & Connect',
      saveKeyBtn: '🔑 Test & Save API Key',
      keySavedFmt: 'Saved API key for {p} ({n} models).',
      loadBtn: '⟳ Load models',
      loadingBtn: '⏳ Loading…',
      pickPh: '— Pick model from list —',
      loadedFmt: 'Loaded {n} models.',
      saved: 'Code Engine settings saved.',
      pendingNote: 'Will apply automatically on the next message.',
      noFastWarn: 'Tip: pick a Fast/Cheap model so workers run at lower cost (otherwise they use your default model).',
      missingKeyWarn: '⚠ Provider "{p}" has no saved API key — it will fall back to your active provider. Switch it to "(Same as active)" or save a key in Providers.',
      pillClassic: '⚙️ Classic',
      pillAdv: '⚡ Advanced',
      pillTip: 'Toggle Code Engine (Classic ↔ Advanced)',
    },
    ru: {
      tab: '⚙️ Code Engine',
      title: '⚙️ Code Engine — Classic и Advanced',
      desc: 'В Classic агент работает как обычно. В Advanced сильная модель (Architect) планирует и проверяет, а 2–3 быстрых воркера пишут код параллельно.',
      classic: 'Classic',
      classicSub: 'Одна модель · прямой режим',
      advanced: 'Advanced',
      advancedSub: 'Architect (сильная) + Fast Workers (дешёвая)',
      workersLbl: 'Параллельные воркеры',
      w2: '2 воркера (Рекомендуется)',
      w3: '3 воркера (Максимум)',
      modelsTitle: 'Модели агента (Сильная и Быстрая)',
      smartProv: '🧠 Провайдер сильной модели (Architect)',
      smartMod: '🧠 Сильная модель (План и проверка)',
      fastProv: '⚡ Провайдер быстрой модели (Workers)',
      fastMod: '⚡ Быстрая / дешёвая модель (Воркеры)',
      sameProv: '(Как активный)',
      saveBtn: '💾 Сохранить Code Engine',
      loadBtn: '⟳ Загрузить модели',
      loadingBtn: '⏳ Загрузка…',
      pickPh: '— Выберите модель из списка —',
      loadedFmt: 'Найдено моделей: {n}.',
      saved: 'Настройки Code Engine сохранены.',
      pendingNote: 'Применится со следующего сообщения.',
      noFastWarn: 'Совет: выберите быструю модель для воркеров (иначе используется основная).',
      pillClassic: '⚙️ Classic',
      pillAdv: '⚡ Advanced',
      pillTip: 'Переключить Code Engine (Classic ↔ Advanced)',
    },
    de: {
      tab: '⚙️ Code Engine',
      title: '⚙️ Code Engine — Classic & Advanced',
      desc: 'Im Classic-Modus arbeitet der Agent wie gewohnt. Im Advanced-Modus plant und prüft das große Modell (Architect), während 2–3 schnelle Worker parallel coden.',
      classic: 'Classic',
      classicSub: 'Ein Modell · direkter Ablauf',
      advanced: 'Advanced',
      advancedSub: 'Architect (Groß) + Fast Workers (Günstig)',
      workersLbl: 'Parallele Worker',
      w2: '2 Worker (Empfohlen)',
      w3: '3 Worker (Maximum)',
      modelsTitle: 'Agent-Modelle (Groß & Schnell/Günstig)',
      smartProv: '🧠 Anbieter Großes Modell (Architect)',
      smartMod: '🧠 Großes Modell (Planung & Review)',
      fastProv: '⚡ Anbieter Schnelles Modell (Workers)',
      fastMod: '⚡ Schnelles / günstiges Modell (Worker)',
      sameProv: '(Wie aktiv)',
      saveBtn: '💾 Code Engine speichern',
      loadBtn: '⟳ Modelle laden',
      loadingBtn: '⏳ Lädt…',
      pickPh: '— Modell aus Liste wählen —',
      loadedFmt: '{n} Modelle geladen.',
      saved: 'Code Engine gespeichert.',
      pendingNote: 'Wird ab der nächsten Nachricht aktiv.',
      noFastWarn: 'Tipp: Wähle ein schnelles/günstiges Modell für Worker (sonst Standardmodell).',
      pillClassic: '⚙️ Classic',
      pillAdv: '⚡ Advanced',
      pillTip: 'Code Engine umschalten (Classic ↔ Advanced)',
    },
    es: {
      tab: '⚙️ Code Engine',
      title: '⚙️ Code Engine — Classic y Advanced',
      desc: 'En Classic el agente funciona como siempre. En Advanced el modelo grande (Architect) planifica y revisa mientras 2–3 workers rápidos programan en paralelo.',
      classic: 'Classic',
      classicSub: 'Un modelo · flujo directo',
      advanced: 'Advanced',
      advancedSub: 'Architect (Grande) + Fast Workers (Económico)',
      workersLbl: 'Workers en paralelo',
      w2: '2 workers (Recomendado)',
      w3: '3 workers (Máximo)',
      modelsTitle: 'Modelos del Agente (Grande y Rápido)',
      smartProv: '🧠 Proveedor Modelo Grande (Architect)',
      smartMod: '🧠 Modelo Grande (Plan y Revisión)',
      fastProv: '⚡ Proveedor Modelo Rápido (Workers)',
      fastMod: '⚡ Modelo Rápido / Económico (Workers)',
      sameProv: '(Igual al activo)',
      saveBtn: '💾 Guardar Code Engine',
      loadBtn: '⟳ Cargar modelos',
      loadingBtn: '⏳ Cargando…',
      pickPh: '— Elige un modelo —',
      loadedFmt: 'Se cargaron {n} modelos.',
      saved: 'Code Engine guardado.',
      pendingNote: 'Se aplicará en el próximo mensaje.',
      noFastWarn: 'Consejo: elige un modelo rápido/económico para los workers (si no, usan el principal).',
      pillClassic: '⚙️ Classic',
      pillAdv: '⚡ Advanced',
      pillTip: 'Cambiar Code Engine (Classic ↔ Advanced)',
    },
    fr: {
      tab: '⚙️ Code Engine',
      title: '⚙️ Code Engine — Classic & Advanced',
      desc: 'En mode Classic l’agent fonctionne comme d’habitude. En mode Advanced le grand modèle (Architect) planifie et vérifie tandis que 2–3 workers rapides codent en parallèle.',
      classic: 'Classic',
      classicSub: 'Un seul modèle · flux direct',
      advanced: 'Advanced',
      advancedSub: 'Architect (Grand) + Fast Workers (Éco)',
      workersLbl: 'Workers en parallèle',
      w2: '2 workers (Recommandé)',
      w3: '3 workers (Maximum)',
      modelsTitle: 'Modèles de l’Agent (Grand & Rapide)',
      smartProv: '🧠 Fournisseur Grand Modèle (Architect)',
      smartMod: '🧠 Grand Modèle (Plan & Revue)',
      fastProv: '⚡ Fournisseur Modèle Rapide (Workers)',
      fastMod: '⚡ Modèle Rapide / Éco (Workers)',
      sameProv: '(Identique à l’actif)',
      saveBtn: '💾 Enregistrer Code Engine',
      loadBtn: '⟳ Charger les modèles',
      loadingBtn: '⏳ Chargement…',
      pickPh: '— Choisir un modèle —',
      loadedFmt: '{n} modèles chargés.',
      saved: 'Code Engine enregistré.',
      pendingNote: 'S’appliquera au prochain message.',
      noFastWarn: 'Astuce : choisissez un modèle rapide/éco pour les workers (sinon modèle principal).',
      pillClassic: '⚙️ Classic',
      pillAdv: '⚡ Advanced',
      pillTip: 'Basculer Code Engine (Classic ↔ Advanced)',
    },
  };

  let state = {
    mode: 'classic',
    workers: 2,
    pending_apply: false,
    active_provider: '',
    architect_model: '',
    worker_model: '',
    has_fast_model: false,
    smart_missing_key: false,
    fast_missing_key: false,
    fallback_missing_key: false,
    configured_providers: [],
    smart_provider: '',
    smart_model: '',
    fast_provider: '',
    fast_model: '',
    fallback_provider: '',
    fallback_model: '',
  };
  const modelsCache = {};
  let lastPaneSig = '';

  function computePaneSig() {
    return JSON.stringify([
      getLang(),
      state.mode,
      state.workers,
      state.has_fast_model,
      state.smart_missing_key,
      state.fast_missing_key,
      state.fallback_missing_key,
      state.configured_providers,
      state.smart_provider,
      state.smart_model,
      state.fast_provider,
      state.fast_model,
      state.fallback_provider,
      state.fallback_model,
    ]);
  }

  function isPaneFocused(pane) {
    const active = typeof document !== 'undefined' ? document.activeElement : null;
    if (!active || !pane) return false;
    if (typeof pane.contains === 'function') return pane.contains(active);
    return false;
  }

  function getLang() {
    const sel = document.getElementById('ui-lang');
    const raw = (sel && sel.value) || (typeof window !== 'undefined' && window.currentLang) || 'el';
    return I18N[raw] ? raw : 'el';
  }

  function t(key) {
    const pack = I18N[getLang()] || I18N.el;
    return pack[key] || I18N.el[key] || key;
  }

  function el(tag, props, children) {
    const node = document.createElement(tag);
    if (props) {
      for (const [k, v] of Object.entries(props)) {
        if (k === 'className') node.className = v;
        else if (k === 'style' && typeof v === 'string') node.style.cssText = v;
        else if (k.startsWith('on') && typeof v === 'function') node.addEventListener(k.slice(2).toLowerCase(), v);
        else if (v !== undefined && v !== null) node.setAttribute(k, String(v));
      }
    }
    if (Array.isArray(children)) {
      for (const ch of children) {
        if (ch == null) continue;
        node.appendChild(typeof ch === 'string' ? document.createTextNode(ch) : ch);
      }
    }
    return node;
  }

  function buildProviderSelect(id, value, emptyLabel) {
    const sel = el('select', { id });
    const list = [''];
    const seen = new Set(['']);
    const configured = Array.isArray(state.configured_providers) && state.configured_providers.length
      ? [...state.configured_providers, 'Ollama (τοπικό)']
      : (state.active_provider ? [state.active_provider, 'Ollama (τοπικό)'] : PROVIDERS.slice(1));
    for (const p of configured) {
      if (!p || seen.has(p)) continue;
      seen.add(p);
      list.push(p);
    }
    const missingVal = Boolean(value && !seen.has(value));
    if (missingVal) list.push(value);
    for (const p of list) {
      const lbl = !p ? (emptyLabel || t('sameProv')) : (missingVal && p === value ? `⚠ ${p}` : p);
      const opt = el('option', { value: p }, [lbl]);
      if (p === value) opt.selected = true;
      sel.appendChild(opt);
    }
    return sel;
  }

  function buildDatalist(id, items) {
    const dl = el('datalist', { id });
    const seen = new Set();
    for (const m of items) {
      if (!m || seen.has(m)) continue;
      seen.add(m);
      dl.appendChild(el('option', { value: m }));
    }
    return dl;
  }

  function collectModelChoices(extra) {
    const list = [...extra];
    const pm = typeof window !== 'undefined' ? window.providerModels : null;
    if (pm && typeof pm === 'object') {
      for (const val of Object.values(pm)) {
        if (typeof val === 'string' && val.trim()) list.push(val.trim());
      }
    }
    return list;
  }

  function buildModelSelect(role, currentVal, fallbackList) {
    const provSel = document.getElementById(`ce-${role}-provider`);
    const prov = (provSel && provSel.value) || state[`${role}_provider`] || state.active_provider || '';
    const cached = Array.isArray(modelsCache[prov]) ? modelsCache[prov] : [];
    const options = [];
    const seen = new Set();
    const push = (m) => {
      const clean = String(m || '').trim();
      if (!clean || seen.has(clean)) return;
      seen.add(clean);
      options.push(clean);
    };
    if (currentVal) push(currentVal);
    for (const m of cached) push(m);
    for (const m of collectModelChoices(fallbackList)) push(m);

    const sel = el('select', {
      id: `ce-${role}-pick`,
      onChange: (ev) => {
        const inp = document.getElementById(`ce-${role}-model`);
        if (inp && ev.target.value) inp.value = ev.target.value;
      },
    });
    sel.appendChild(el('option', { value: '' }, [t('pickPh')]));
    for (const m of options) {
      const opt = el('option', { value: m }, [m]);
      if (m === currentVal) opt.selected = true;
      sel.appendChild(opt);
    }
    return sel;
  }

  function notify(kind, msg) {
    if (typeof window !== 'undefined' && typeof window.showNotice === 'function') window.showNotice(kind, msg);
  }

  function refreshRolePicker(role) {
    const curInput = document.getElementById(`ce-${role}-model`);
    const curVal = (curInput && curInput.value.trim()) || state[`${role}_model`] || '';
    const oldPick = document.getElementById(`ce-${role}-pick`);
    if (!oldPick || !oldPick.parentNode) return;
    const fallback = role === 'smart' ? SUGGESTED_SMART : SUGGESTED_FAST;
    oldPick.parentNode.replaceChild(buildModelSelect(role, curVal, fallback), oldPick);
  }

  async function loadModelsForRole(role) {
    const apiFn = typeof window !== 'undefined' && typeof window.api === 'function' ? window.api : null;
    if (!apiFn) return;
    const provSel = document.getElementById(`ce-${role}-provider`);
    const prov = pickStr(provSel && provSel.value, state[`${role}_provider`], state.active_provider);
    const btn = document.getElementById(`ce-load-${role}`);
    if (btn) { btn.disabled = true; btn.textContent = t('loadingBtn'); }
    try {
      const res = await apiFn('/api/models', { provider: prov, base_url: '', api_key: '' });
      if (res && res.error) { notify('err', res.error); return; }
      const list = Array.isArray(res && res.models) ? res.models : [];
      modelsCache[prov] = list;
      refreshRolePicker(role);
      notify('ok', t('loadedFmt').replace('{n}', String(list.length)));
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = t('loadBtn'); }
    }
  }

  function buildRoleRow(role, provLabel, modLabel, provVal, modVal, placeholder, fallbackList, emptyProvLbl) {
    const provSel = buildProviderSelect(`ce-${role}-provider`, provVal, emptyProvLbl);
    provSel.addEventListener('change', () => {
      state[`${role}_provider`] = provSel.value;
    });
    const loadBtn = el('button', {
      type: 'button',
      id: `ce-load-${role}`,
      className: 'btn',
      style: 'width:auto;white-space:nowrap;padding:6px 10px;font-size:12px',
      onClick: () => loadModelsForRole(role),
    }, [t('loadBtn')]);
    const pickSel = buildModelSelect(role, modVal, fallbackList);
    const modInput = el('input', {
      id: `ce-${role}-model`,
      value: modVal || '',
      placeholder,
    });
    return el('div', { style: 'display:grid;grid-template-columns:1fr 1.3fr;gap:10px;align-items:start' }, [
      el('div', { className: 'field' }, [
        el('label', { for: `ce-${role}-provider` }, [provLabel]),
        el('div', { style: 'display:flex;gap:6px;align-items:center' }, [provSel, loadBtn]),
      ]),
      el('div', { className: 'field' }, [
        el('label', { for: `ce-${role}-pick` }, [modLabel]),
        pickSel,
        modInput,
      ]),
    ]);
  }

  function syncLegacyRoutingInputs() {
    const pairs = [
      ['smart-provider', state.smart_provider],
      ['smart-model', state.smart_model],
      ['fast-provider', state.fast_provider],
      ['fast-model', state.fast_model],
      ['fallback-provider', state.fallback_provider],
      ['fallback-model', state.fallback_model],
    ];
    for (const [id, val] of pairs) {
      const node = document.getElementById(id);
      if (node && 'value' in node) node.value = val || '';
    }
  }

  function collectRolePayload() {
    const out = {};
    for (const role of ['smart', 'fast', 'fallback']) {
      const p = document.getElementById(`ce-${role}-provider`);
      const m = document.getElementById(`ce-${role}-model`);
      if (p) out[`${role}_provider`] = p.value;
      if (m) out[`${role}_model`] = m.value.trim();
    }
    return out;
  }

  async function saveProviderKeyFromCard() {
    const apiFn = typeof window !== 'undefined' && typeof window.api === 'function' ? window.api : null;
    if (!apiFn) return;
    const pEl = document.getElementById('provider');
    const bEl = document.getElementById('base_url');
    const kEl = document.getElementById('api_key');
    const provider = pEl ? pEl.value : '';
    const base_url = bEl ? bEl.value : '';
    const api_key = kEl ? kEl.value.trim() : '';
    const btn = document.getElementById('ce-save-key-btn');
    if (btn) { btn.disabled = true; btn.textContent = t('loadingBtn'); }
    try {
      const res = await apiFn('/api/provider/save_key', { provider, base_url, api_key });
      if (res && res.error) { notify('err', res.error); return; }
      const list = Array.isArray(res && res.models) ? res.models : [];
      modelsCache[provider] = list;
      if (kEl) kEl.value = '';
      if (res && res.status) {
        if (typeof window.updateBadges === 'function') window.updateBadges(res.status);
        syncFromStatus(res.status, true);
      }
      if (typeof window.renderProvidersMasterList === 'function') window.renderProvidersMasterList();
      if (typeof window.onProvider === 'function') window.onProvider();
      notify('ok', t('keySavedFmt').replace('{p}', provider).replace('{n}', String(list.length)));
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = t('saveKeyBtn'); }
    }
  }

  function simplifyProviderKeyCard() {
    const pick = document.getElementById('model-pick');
    if (pick && pick.parentNode && pick.parentNode.style) pick.parentNode.style.display = 'none';
    const viewProv = document.getElementById('view-providers');
    if (!viewProv || typeof viewProv.querySelector !== 'function') return;
    const oldConn = viewProv.querySelector('button[onclick="connect()"]');
    if (oldConn && oldConn.style) oldConn.style.display = 'none';
    const oldTest = viewProv.querySelector('button[onclick="loadModels()"]');
    if (oldTest && !document.getElementById('ce-save-key-btn')) {
      const saveKeyBtn = el('button', {
        type: 'button',
        id: 'ce-save-key-btn',
        className: 'btn primary',
        onClick: saveProviderKeyFromCard,
      }, [t('saveKeyBtn')]);
      oldTest.style.display = 'none';
      if (oldTest.parentNode && typeof oldTest.parentNode.insertBefore === 'function') {
        oldTest.parentNode.insertBefore(saveKeyBtn, oldTest);
      }
    } else {
      const saveKeyBtn = document.getElementById('ce-save-key-btn');
      if (saveKeyBtn && !saveKeyBtn.disabled) saveKeyBtn.textContent = t('saveKeyBtn');
    }
  }

  async function saveFromPanel(overrides) {
    const mode = (overrides && overrides.code_engine_mode) || state.mode;
    const workersSel = document.getElementById('ce-workers-select');
    const workers = (overrides && overrides.code_engine_workers) || Number((workersSel && workersSel.value) || state.workers || 2);
    const applyPrimary = Boolean(overrides && overrides.apply_primary);
    const payload = { code_engine_mode: mode, code_engine_workers: workers, apply_primary: applyPrimary, ...collectRolePayload() };
    const apiFn = typeof window !== 'undefined' && typeof window.api === 'function' ? window.api : null;
    if (!apiFn) return;
    const res = await apiFn('/api/code_engine', payload);
    if (res && res.error) {
      if (typeof window.showNotice === 'function') window.showNotice('err', res.error);
      return;
    }
    syncFromStatus(res, true);
    syncLegacyRoutingInputs();
    const msg = state.pending_apply ? `${t('saved')} ${t('pendingNote')}` : t('saved');
    if (typeof window.showNotice === 'function') window.showNotice('ok', msg);
  }

  async function toggleQuickMode() {
    const next = state.mode === 'advanced' ? 'classic' : 'advanced';
    await saveFromPanel({ code_engine_mode: next });
  }

  function renderTopbarPill() {
    const anchor = document.getElementById('model-badge') || document.getElementById('mode-badge');
    const bar = anchor && anchor.parentNode;
    if (!bar) return;
    let btn = document.getElementById('ce-chat-pill');
    if (!btn) {
      btn = el('button', {
        id: 'ce-chat-pill',
        type: 'button',
        className: 'btn',
        style: 'width:auto;padding:3px 9px;font-size:11.5px;border-radius:999px;white-space:nowrap',
        onClick: toggleQuickMode,
      });
      if (typeof bar.insertBefore === 'function') bar.insertBefore(btn, anchor.nextSibling || null);
      else bar.appendChild(btn);
    }
    const isAdv = state.mode === 'advanced';
    const pend = state.pending_apply ? ' ⏳' : '';
    btn.textContent = isAdv ? `${t('pillAdv')} · ${state.workers}w${pend}` : `${t('pillClassic')}${pend}`;
    btn.setAttribute('aria-pressed', String(isAdv));
    btn.style.borderColor = isAdv ? 'var(--accent)' : 'var(--border)';
    btn.style.color = isAdv ? 'var(--accent)' : 'var(--text)';
    const tipParts = [
      t('pillTip'),
      state.architect_model ? `Architect: ${state.architect_model}` : '',
      state.worker_model ? `Workers: ${state.worker_model}` : '',
    ].filter(Boolean);
    btn.title = tipParts.join(' · ');
  }

  function buildMissingKeyWarn() {
    const missingProvs = [
      state.smart_missing_key ? state.smart_provider : '',
      state.fast_missing_key ? state.fast_provider : '',
      state.fallback_missing_key ? state.fallback_provider : '',
    ].filter(Boolean);
    if (!missingProvs.length) return null;
    return el('div', { className: 'hint', style: 'color:var(--red, #e05555);font-weight:600' }, [
      t('missingKeyWarn').replace('{p}', Array.from(new Set(missingProvs)).join(', ')),
    ]);
  }

  function renderSettingsPaneContent(force) {
    const pane = document.getElementById('set-pane-code-engine');
    if (!pane) return;
    const sig = computePaneSig();
    if (!force && pane.children && pane.children.length > 0) {
      if (sig === lastPaneSig || isPaneFocused(pane)) return;
    }
    lastPaneSig = sig;
    pane.replaceChildren();

    const isAdv = state.mode === 'advanced';
    const mkModeBtn = (modeKey, title, sub, active) => {
      const btn = el(
        'button',
        {
          type: 'button',
          className: 'btn' + (active ? ' primary' : ''),
          style: 'flex:1;text-align:left;padding:10px 12px;display:flex;flex-direction:column;gap:3px',
          'aria-pressed': String(active),
          onClick: () => saveFromPanel({ code_engine_mode: modeKey }),
        },
        [
          el('strong', { style: 'font-size:13px' }, [title]),
          el('span', { className: 'hint', style: 'font-size:11.5px;color:inherit;opacity:.85' }, [sub]),
        ]
      );
      return btn;
    };

    const modeRow = el('div', { style: 'display:flex;gap:8px;flex-wrap:wrap' }, [
      mkModeBtn('classic', `⚙️ ${t('classic')}`, t('classicSub'), !isAdv),
      mkModeBtn('advanced', `⚡ ${t('advanced')}`, t('advancedSub'), isAdv),
    ]);

    const workersSelect = el(
      'select',
      { id: 'ce-workers-select', onChange: () => saveFromPanel() },
      [
        el('option', { value: '2', ...(state.workers === 2 ? { selected: 'selected' } : {}) }, [t('w2')]),
        el('option', { value: '3', ...(state.workers === 3 ? { selected: 'selected' } : {}) }, [t('w3')]),
      ]
    );
    const workersField = el(
      'div',
      { className: 'field', style: isAdv ? '' : 'display:none' },
      [el('label', { for: 'ce-workers-select' }, [t('workersLbl')]), workersSelect]
    );

    const modelsGrid = el('div', { style: 'display:flex;flex-direction:column;gap:10px;border-top:1px solid var(--border);padding-top:10px' }, [
      el('strong', { style: 'font-size:12.5px' }, [t('modelsTitle')]),
      buildRoleRow(
        'smart',
        t('smartProv'),
        t('smartMod'),
        state.smart_provider,
        state.smart_model || state.architect_model,
        'deepseek-reasoner / gemini-2.5-pro / claude-sonnet-4-5',
        SUGGESTED_SMART
      ),
      ...(isAdv
        ? [
            buildRoleRow(
              'fast',
              t('fastProv'),
              t('fastMod'),
              state.fast_provider,
              state.fast_model,
              'deepseek-chat / gemini-2.5-flash / gpt-4.1-mini',
              SUGGESTED_FAST
            ),
          ]
        : []),
      buildRoleRow(
        'fallback',
        t('fbProv'),
        t('fbMod'),
        state.fallback_provider,
        state.fallback_model,
        'deepseek-chat / gemini-2.5-flash',
        SUGGESTED_FAST,
        t('noFb')
      ),
    ]);

    const keyWarn = buildMissingKeyWarn();

    const warn = !state.has_fast_model && isAdv
      ? el('div', { className: 'hint', style: 'color:var(--warn, #e0a82e)' }, [t('noFastWarn')])
      : null;

    const saveBtn = el('button', {
      type: 'button',
      id: 'ce-save-btn',
      className: 'btn primary',
      style: 'width:auto',
      onClick: () => saveFromPanel({ apply_primary: true }),
    }, [t('saveBtn')]);

    pane.append(
      el('h4', {}, [t('title')]),
      el('div', { className: 'hint' }, [t('desc')]),
      modeRow,
      workersField,
      modelsGrid,
      ...(keyWarn ? [keyWarn] : []),
      ...(warn ? [warn] : []),
      el('div', { style: 'display:flex;gap:8px;align-items:center' }, [saveBtn])
    );
  }

  function ensureSettingsMount(force) {
    // Keep all LLM/Provider/Model/Code Engine controls unified inside #view-providers, not duplicated in Settings.
    const oldRoutingNav = document.getElementById('set-nav-routing');
    if (oldRoutingNav && oldRoutingNav.style) oldRoutingNav.style.display = 'none';
    const oldCeNav = document.getElementById('set-nav-code-engine');
    if (oldCeNav && oldCeNav.parentNode) oldCeNav.parentNode.removeChild(oldCeNav);

    const viewProv = document.getElementById('view-providers');
    const detailWrap = (viewProv && typeof viewProv.querySelector === 'function' && viewProv.querySelector('.md-detail')) || viewProv;
    if (!detailWrap) return;

    let pane = document.getElementById('set-pane-code-engine');
    if (!pane) {
      pane = el('div', { className: 'menu-card', id: 'set-pane-code-engine', style: 'margin-top:12px' });
      detailWrap.appendChild(pane);
    } else if (pane.parentNode !== detailWrap) {
      detailWrap.appendChild(pane);
    }
    pane.style.display = 'flex';
    simplifyProviderKeyCard();
    renderSettingsPaneContent(force);
  }

  function pickStr(a, b, c) {
    if (a !== undefined && a !== null && a !== '') return String(a);
    if (b !== undefined && b !== null && b !== '') return String(b);
    return c ? String(c) : '';
  }

  function syncFromStatus(s, force) {
    if (!s || typeof s !== 'object') return;
    const ce = s.code_engine || {};
    state = {
      mode: ce.mode === 'advanced' ? 'advanced' : 'classic',
      workers: Number(ce.workers) === 3 ? 3 : 2,
      pending_apply: Boolean(ce.pending_apply),
      active_provider: pickStr(s.provider, state.active_provider, ''),
      architect_model: pickStr(ce.architect_model, s.smart_model, s.model),
      worker_model: pickStr(ce.worker_model, s.fast_model, s.model),
      has_fast_model: ce.has_fast_model !== undefined ? Boolean(ce.has_fast_model) : Boolean(s.fast_model),
      smart_missing_key: Boolean(ce.smart_missing_key),
      fast_missing_key: Boolean(ce.fast_missing_key),
      fallback_missing_key: Boolean(ce.fallback_missing_key),
      configured_providers: Array.isArray(ce.configured_providers) ? ce.configured_providers.slice() : state.configured_providers,
      smart_provider: s.smart_provider !== undefined ? String(s.smart_provider || '') : state.smart_provider,
      smart_model: s.smart_model !== undefined ? String(s.smart_model || '') : state.smart_model,
      fast_provider: s.fast_provider !== undefined ? String(s.fast_provider || '') : state.fast_provider,
      fast_model: s.fast_model !== undefined ? String(s.fast_model || '') : state.fast_model,
      fallback_provider: s.fallback_provider !== undefined ? String(s.fallback_provider || '') : state.fallback_provider,
      fallback_model: s.fallback_model !== undefined ? String(s.fallback_model || '') : state.fallback_model,
    };
    ensureSettingsMount(force);
    renderTopbarPill();
  }

  function patchHooks() {
    if (typeof window === 'undefined') return;
    if (typeof window.updateBadges === 'function' && !window.updateBadges._ceWrapped) {
      const orig = window.updateBadges;
      const wrapped = function (s) {
        const res = orig.apply(this, arguments);
        syncFromStatus(s);
        return res;
      };
      wrapped._ceWrapped = true;
      window.updateBadges = wrapped;
    }
    if (typeof window.applyI18n === 'function' && !window.applyI18n._ceWrapped) {
      const orig = window.applyI18n;
      const wrapped = function () {
        const res = orig.apply(this, arguments);
        ensureSettingsMount();
        renderTopbarPill();
        return res;
      };
      wrapped._ceWrapped = true;
      window.applyI18n = wrapped;
    }
  }

  function init() {
    patchHooks();
    ensureSettingsMount();
    renderTopbarPill();
    const langSel = document.getElementById('ui-lang');
    if (langSel && !langSel._ceBound) {
      langSel._ceBound = true;
      langSel.addEventListener('change', () => {
        ensureSettingsMount();
        renderTopbarPill();
      });
    }
  }

  const apiObj = { init, syncFromStatus, toggleQuickMode, saveFromPanel, loadModelsForRole, getState: () => ({ ...state }) };
  if (typeof window !== 'undefined') {
    window.CodeEngineUI = apiObj;
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
    else init();
  }
  if (typeof module !== 'undefined' && module.exports) module.exports = apiObj;
})();
