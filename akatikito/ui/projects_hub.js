/* Projects Hub UI: 1-project-per-folder sidebar list, 1-click New Project & Explorer actions (textContent only). */
(function () {
  'use strict';

  let lastKnownProject = '';
  let cachedListing = null;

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

  function toggleNewProjectForm(forceOpen) {
    const box = document.getElementById('new-project-box');
    if (!box) return;
    const open = typeof forceOpen === 'boolean' ? forceOpen : box.style.display === 'none';
    box.style.display = open ? 'flex' : 'none';
    if (open) {
      const inp = document.getElementById('new-project-name');
      if (inp && typeof inp.focus === 'function') inp.focus();
    }
  }

  async function submitNewProject() {
    const inp = document.getElementById('new-project-name');
    const name = (inp ? inp.value : '').trim();
    if (!name) { window.showNotice?.('err', 'Γράψε όνομα για το νέο έργο (π.χ. invoice-app).'); return; }
    const r = await window.api('/api/projects/create', { name });
    if (r.error) { window.showNotice?.('err', r.error); return; }
    if (inp) inp.value = '';
    toggleNewProjectForm(false);
    window.showNotice?.('ok', 'Δημιουργήθηκε νέο έργο: ' + name);
    if (r.created) lastKnownProject = r.created;
    if (r.status && typeof window.updateBadges === 'function') window.updateBadges(r.status);
    cachedListing = r;
    renderProjectsList(r);
    if (typeof window.loadSessions === 'function') await window.loadSessions();
  }

  async function changeProjectsRoot() {
    const picked = await window.api('/api/pick-folder', {});
    if (!picked || !picked.path) return;
    const r = await window.api('/api/projects/set-root', { root: picked.path });
    if (r.error) { window.showNotice?.('err', r.error); return; }
    cachedListing = r;
    renderProjectsList(r);
    window.showNotice?.('ok', 'Ο Χώρος Έργων ορίστηκε σε: ' + picked.path);
  }

  async function openProjectFolder(projPath) {
    const r = await window.api('/api/projects/open-folder', { project: projPath });
    if (r && r.error) window.showNotice?.('err', r.error);
  }

  async function hideProjectFromSidebar(projPath) {
    const r = await window.api('/api/projects/hide', { project: projPath });
    if (r && r.error) { window.showNotice?.('err', r.error); return; }
    cachedListing = r;
    renderProjectsList(r);
  }

  function buildProjectRow(row) {
    const wrap = el('div', {
      className: 'proj-hub-row',
      style: 'display:flex;align-items:center;gap:4px',
    });
    const switchBtn = el('button', {
      className: row.active ? 'btn primary' : 'btn',
      style: 'flex:1;text-align:left;padding:5px 8px;font-size:12px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap',
      title: row.path,
    }, (row.active ? '🟢 ' : '📁 ') + row.name + (row.sessions_count ? ' (' + row.sessions_count + ')' : ''));
    switchBtn.onclick = () => { if (!row.active && typeof window.switchProjectTo === 'function') window.switchProjectTo(row.path); };

    const openBtn = el('button', {
      className: 'btn',
      style: 'width:auto;padding:4px 6px;font-size:11px',
      title: 'Άνοιγμα φακέλου στον Explorer',
    }, '📂');
    openBtn.onclick = () => openProjectFolder(row.path);

    wrap.append(switchBtn, openBtn);
    if (!row.active && !row.in_hub) {
      const hideBtn = el('button', {
        className: 'btn',
        style: 'width:auto;padding:4px 6px;font-size:11px',
        title: 'Αφαίρεση από τη λίστα (δεν διαγράφει αρχεία)',
      }, '✕');
      hideBtn.onclick = () => hideProjectFromSidebar(row.path);
      wrap.appendChild(hideBtn);
    }
    return wrap;
  }

  function renderProjectsList(data) {
    const list = document.getElementById('projects-hub-list');
    const rootLbl = document.getElementById('projects-hub-root');
    if (rootLbl && data && data.projects_root) {
      rootLbl.textContent = 'Home: ' + data.projects_root;
      rootLbl.setAttribute('title', data.projects_root);
    }
    if (!list || !data) return;
    list.replaceChildren();
    const hubKey = String(data.projects_root || '').toLowerCase();
    const rows = (Array.isArray(data.projects) ? data.projects : []).filter(
      r => r && String(r.path || '').toLowerCase() !== hubKey,
    );
    if (!rows.length) {
      list.appendChild(el('div', { className: 'hint', style: 'font-size:11.5px' }, 'Κανένα έργο ακόμα στο Home. Πάτησε «＋ Νέο» για να φτιάξεις το πρώτο.'));
      return;
    }
    for (const row of rows) list.appendChild(buildProjectRow(row));
  }

  async function refreshProjects() {
    if (typeof window.api !== 'function') return;
    const r = await window.api('/api/projects/list', {});
    if (!r || r.error) return;
    cachedListing = r;
    renderProjectsList(r);
  }

  function buildProjectsCard() {
    const card = el('div', {
      id: 'projects-hub-card',
      style: 'display:flex;flex-direction:column;gap:6px;background:var(--panel2);border:1px solid var(--border);border-radius:8px;padding:8px',
    });
    const hdr = el('div', { style: 'display:flex;align-items:center;justify-content:space-between;gap:6px' });
    hdr.appendChild(el('strong', { style: 'font-size:12.5px' }, '📁 Έργα (Projects)'));
    const actions = el('div', { style: 'display:flex;gap:4px' });
    const newBtn = el('button', { id: 'btn-sidebar-new-proj', className: 'btn primary', style: 'width:auto;padding:3px 8px;font-size:11.5px' }, '＋ Νέο');
    newBtn.onclick = () => toggleNewProjectForm();
    const openHomeBtn = el('button', { id: 'btn-projects-open-home', className: 'btn', style: 'width:auto;padding:3px 6px;font-size:11.5px', title: 'Άνοιγμα Home έργων στον Explorer' }, '📂');
    openHomeBtn.onclick = () => { if (cachedListing && cachedListing.projects_root) openProjectFolder(cachedListing.projects_root); };
    const cfgBtn = el('button', { id: 'btn-projects-root', className: 'btn', style: 'width:auto;padding:3px 7px;font-size:11.5px', title: 'Αλλαγή βασικού Home φακέλου έργων' }, '⚙️');
    cfgBtn.onclick = changeProjectsRoot;
    actions.append(newBtn, openHomeBtn, cfgBtn);
    hdr.appendChild(actions);

    const rootLbl = el('div', { id: 'projects-hub-root', className: 'hint', style: 'font-size:11px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap' }, 'Home: …');
    const form = el('div', {
      id: 'new-project-box',
      style: 'display:none;flex-direction:column;gap:5px;padding:7px;border:1px solid var(--accent);border-radius:7px;background:var(--bg)',
    });
    const inp = el('input', {
      id: 'new-project-name',
      placeholder: 'Όνομα νέου έργου (π.χ. invoice-app)',
      style: 'background:var(--panel2);border:1px solid var(--border);border-radius:6px;color:var(--text);padding:6px 8px;font-size:12px',
    });
    inp.onkeydown = (e) => { if (e && e.key === 'Enter') submitNewProject(); };
    const createBtn = el('button', { id: 'btn-create-project', className: 'btn primary', style: 'padding:5px;font-size:12px' }, '📁 Δημιουργία & Άνοιγμα');
    createBtn.onclick = submitNewProject;
    form.append(inp, createBtn);

    const list = el('div', { id: 'projects-hub-list', style: 'display:flex;flex-direction:column;gap:4px;max-height:170px;overflow-y:auto' });
    card.append(hdr, rootLbl, form, list);
    return card;
  }

  function injectTopbarButton() {
    const changeBtn = document.getElementById('proj-change-btn');
    if (!changeBtn || !changeBtn.parentNode || document.getElementById('proj-new-btn')) return;
    const btn = el('button', {
      id: 'proj-new-btn',
      className: 'btn primary',
      style: 'width:auto;padding:4px 9px;font-size:12px',
      title: 'Δημιουργία νέου ξεχωριστού φακέλου έργου',
    }, '＋ Νέο Έργο');
    btn.onclick = () => {
      if (typeof window.toggleFiles === 'function') window.toggleFiles(true);
      toggleNewProjectForm(true);
    };
    changeBtn.parentNode.insertBefore(btn, changeBtn.nextSibling);
  }

  function injectRightPanelCard() {
    if (document.getElementById('projects-hub-card')) return;
    const filesPanel = document.getElementById('files-panel');
    const filesRoot = document.getElementById('files-root');
    if (filesPanel && filesRoot && filesRoot.parentNode === filesPanel) {
      filesPanel.insertBefore(buildProjectsCard(), filesRoot);
    } else if (filesPanel) {
      filesPanel.appendChild(buildProjectsCard());
    }
  }

  function hookUpdates() {
    const origUpdate = window.updateBadges;
    if (typeof origUpdate === 'function') {
      window.updateBadges = function (s) {
        origUpdate(s);
        const proj = (s && s.project) || '';
        if (proj && proj !== lastKnownProject) {
          lastKnownProject = proj;
          refreshProjects();
        }
      };
    }
  }

  function boot() {
    injectTopbarButton();
    injectRightPanelCard();
    hookUpdates();
    refreshProjects();
  }

  window.AkatikitoProjectsHub = {
    toggleNewProjectForm,
    submitNewProject,
    changeProjectsRoot,
    openProjectFolder,
    hideProjectFromSidebar,
    renderProjectsList,
    refreshProjects,
    getCached: () => cachedListing,
    boot,
  };

  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
    else boot();
  }
})();
