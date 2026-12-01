// MEU-style Inline Screenshots in Chat + 1-Click Live HTML Game/App Preview (Desktop & Mobile 390x844).
(function (root) {
  'use strict';

  const IMG_RE = /(?:^|[\s(`"'])([A-Za-z0-9_.\-/\\]+\.(?:png|jpe?g|webp|gif))(?=[\s)`"',;]|$)/gi;
  let previewHtmlPath = '';
  let viewportMode = 'desktop';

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

  function previewUrl(relPath, bust) {
    const clean = String(relPath || '').replace(/\\/g, '/').replace(/^\/+/, '');
    const encoded = clean.split('/').map(encodeURIComponent).join('/');
    return '/preview/' + encoded + (bust ? ('?t=' + Date.now()) : '');
  }

  function ensurePreviewPillBar() {
    let bar = byId('live-preview-pill-bar');
    if (bar) return bar;
    const anchor = byId('clarify-card-host') || byId('msg-queue-bar') || byId('inputbar');
    if (!anchor || !anchor.parentNode) return null;
    bar = elNode('div', {
      id: 'live-preview-pill-bar',
      style: 'display:none;align-items:center;gap:8px;padding:4px 12px 2px;font-size:12px',
    });
    anchor.parentNode.insertBefore(bar, anchor);
    return bar;
  }

  function syncPreviewPill(files) {
    const list = Array.isArray(files) ? files : [];
    const hit = list.find((f) => f && typeof f.path === 'string' && /\.html?$/i.test(f.path));
    previewHtmlPath = hit ? hit.path : '';
    const bar = ensurePreviewPillBar();
    if (!bar) return;
    bar.replaceChildren();
    if (!previewHtmlPath) {
      bar.style.display = 'none';
      return;
    }
    bar.style.display = 'flex';
    const pill = elNode('button', {
      id: 'live-preview-open-btn',
      type: 'button',
      class: 'btn',
      title: 'Άνοιγμα ζωντανής προεπισκόπησης (Desktop & Mobile)',
      style: 'width:auto;padding:3px 10px;font-size:11.5px;border-radius:999px;display:inline-flex;align-items:center;gap:6px',
    }, '▶ Preview · ' + previewHtmlPath);
    pill.onclick = () => openLivePreview(previewHtmlPath);
    bar.appendChild(pill);
  }

  function applyIframeSize(frame, deskBtn, mobBtn) {
    const isMob = viewportMode === 'mobile';
    frame.style.width = isMob ? '390px' : '100%';
    frame.style.height = isMob ? '844px' : '100%';
    frame.style.maxHeight = '100%';
    frame.style.borderRadius = isMob ? '18px' : '8px';
    if (deskBtn) deskBtn.className = isMob ? 'btn' : 'btn primary';
    if (mobBtn) mobBtn.className = isMob ? 'btn primary' : 'btn';
  }

  function currentPreviewPath() {
    return previewHtmlPath || '';
  }

  function openLivePreview(relPath) {
    if (!relPath || typeof document === 'undefined' || !document.body) return;
    let overlay = byId('live-preview-overlay');
    if (overlay) overlay.remove();
    overlay = elNode('div', {
      id: 'live-preview-overlay',
      style: 'position:fixed;inset:0;z-index:1200;background:rgba(10,12,18,.78);'
        + 'display:flex;flex-direction:column;padding:14px;box-sizing:border-box;gap:10px',
    });
    const hdr = elNode('div', {
      style: 'display:flex;align-items:center;gap:8px;padding:8px 12px;border-radius:10px;'
        + 'background:var(--panel2);border:1px solid var(--border);font-size:12.5px',
    });
    const title = elNode('strong', { style: 'flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap' }, '▶ ' + relPath);
    const deskBtn = elNode('button', { type: 'button', class: 'btn primary', style: 'width:auto;padding:4px 10px;font-size:11.5px' }, '🖥️ Desktop');
    const mobBtn = elNode('button', { type: 'button', class: 'btn', style: 'width:auto;padding:4px 10px;font-size:11.5px' }, '📱 Mobile 390×844');
    const reloadBtn = elNode('button', { type: 'button', class: 'btn', style: 'width:auto;padding:4px 10px;font-size:11.5px' }, '↻ Ανανέωση');
    const extBtn = elNode('button', { type: 'button', class: 'btn', style: 'width:auto;padding:4px 10px;font-size:11.5px' }, '↗ Browser');
    const closeBtn = elNode('button', { type: 'button', class: 'btn', style: 'width:auto;padding:4px 10px;font-size:11.5px' }, '✕');
    hdr.append(title, deskBtn, mobBtn, reloadBtn, extBtn, closeBtn);

    const stage = elNode('div', {
      style: 'flex:1;min-height:0;display:flex;align-items:center;justify-content:center;'
        + 'background:var(--bg);border:1px solid var(--border);border-radius:12px;padding:10px;overflow:auto',
    });
    const frame = elNode('iframe', {
      id: 'live-preview-frame',
      src: previewUrl(relPath, true),
      sandbox: 'allow-scripts allow-same-origin allow-forms allow-modals allow-popups',
      style: 'border:1px solid var(--border);background:#fff;box-shadow:0 12px 32px rgba(0,0,0,.35)',
    });
    applyIframeSize(frame, deskBtn, mobBtn);
    deskBtn.onclick = () => { viewportMode = 'desktop'; applyIframeSize(frame, deskBtn, mobBtn); };
    mobBtn.onclick = () => { viewportMode = 'mobile'; applyIframeSize(frame, deskBtn, mobBtn); };
    reloadBtn.onclick = () => { frame.setAttribute('src', previewUrl(relPath, true)); };
    extBtn.onclick = () => { if (typeof root.open === 'function') root.open(previewUrl(relPath, false), '_blank'); };
    closeBtn.onclick = () => overlay.remove();
    stage.appendChild(frame);
    overlay.append(hdr, stage);
    document.body.appendChild(overlay);
  }

  function extractLocalImages(text) {
    const out = [];
    const raw = String(text || '');
    IMG_RE.lastIndex = 0;
    let m;
    while ((m = IMG_RE.exec(raw)) !== null) {
      const p = String(m[1] || '').replace(/\\/g, '/');
      if (p && !p.startsWith('http') && !p.includes('..') && !out.includes(p)) out.push(p);
      if (out.length >= 4) break;
    }
    return out;
  }

  function attachInlineImages(msgNode, text) {
    if (!msgNode || typeof msgNode.appendChild !== 'function') return;
    const imgs = extractLocalImages(text);
    if (!imgs.length) return;
    const gallery = elNode('div', {
      class: 'inline-shot-gallery',
      style: 'display:flex;flex-wrap:wrap;gap:8px;margin-top:10px',
    });
    for (const rel of imgs) {
      const card = elNode('div', {
        style: 'border:1px solid var(--border);border-radius:10px;overflow:hidden;background:var(--panel2);max-width:420px;cursor:pointer',
      });
      const img = elNode('img', {
        src: previewUrl(rel, false),
        alt: rel,
        style: 'display:block;max-width:100%;max-height:280px;object-fit:contain',
      });
      img.onerror = () => { card.style.display = 'none'; };
      card.onclick = () => { if (typeof root.open === 'function') root.open(previewUrl(rel, false), '_blank'); };
      card.appendChild(img);
      gallery.appendChild(card);
    }
    msgNode.appendChild(gallery);
  }

  function patchHooks() {
    if (typeof root.updateBadges === 'function' && !root.updateBadges._lpWrapped) {
      const orig = root.updateBadges;
      const wrapped = function (s) {
        const res = orig.apply(this, arguments);
        if (s && typeof s === 'object' && Array.isArray(s.files)) syncPreviewPill(s.files);
        return res;
      };
      wrapped._lpWrapped = true;
      root.updateBadges = wrapped;
    }
    if (typeof root.addMsg === 'function' && !root.addMsg._lpWrapped) {
      const origAdd = root.addMsg;
      const wrappedAdd = function (role, text) {
        const node = origAdd.apply(this, arguments);
        if (role === 'assistant' && text) attachInlineImages(node, text);
        return node;
      };
      wrappedAdd._lpWrapped = true;
      root.addMsg = wrappedAdd;
    }
  }

  root.LivePreviewUI = { syncPreviewPill, openLivePreview, current: currentPreviewPath, attachInlineImages, extractLocalImages, patchHooks };
  if (typeof document !== 'undefined' && document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', patchHooks, { once: true });
  } else {
    patchHooks();
  }
})(globalThis);
