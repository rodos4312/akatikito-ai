/**
 * Κάρτες αρχείων στο chat: μέχρι 2 ως έχουν, περισσότερα σε μία συμπτυγμένη γραμμή
 * με κάρτα «✅ Έτοιμο». Χωρισμένο από το chat_pro.js ώστε να μένει κάτω από 800 γραμμές.
 */
(function (root) {
  'use strict';

  /** Κουμπί με SVG εικονίδιο + κείμενο· αν λείπει το sprite, μένει σκέτο κείμενο. */
  function withIcon(node, name, text) {
    const glyph = root.Icons ? root.Icons.use(name, 13) : null;
    if (!glyph) { node.textContent = text; return node; }
    node.textContent = '';
    const holder = document.createElement('span');
    holder.className = 'i-label';
    holder.appendChild(glyph);
    const span = document.createElement('span');
    span.textContent = text;
    holder.appendChild(span);
    node.appendChild(holder);
    return node;
  }

  function fileCard(item, extBadge, theRoot) {
    const card = document.createElement('div');
    card.className = 'file-card';
    const badge = document.createElement('span');
    badge.className = 'attach-badge';
    badge.textContent = extBadge(item.path);
    const info = document.createElement('div');
    info.className = 'file-card-info';
    const nm = document.createElement('span');
    nm.className = 'file-card-name';
    nm.textContent = item.path;
    const sub = document.createElement('span');
    sub.className = 'file-card-sub';
    sub.textContent = item.action || 'αρχείο';
    info.append(nm, sub);
    const btns = document.createElement('div');
    btns.className = 'file-card-btns';
    const defs = [
      ['file', 'Προεπισκόπηση', () => theRoot.openProjectFile?.(item.path)],
      ['external', 'Άνοιγμα', () => theRoot.openFileInOs?.(item.path, false)],
      ['folder', 'Φάκελος', () => theRoot.openFileInOs?.(item.path, true)],
    ];
    for (const [iconName, label, fn] of defs) {
      const b = document.createElement('button');
      b.type = 'button';
      withIcon(b, iconName, label);
      b.onclick = fn;
      btns.appendChild(b);
    }
    card.append(badge, info, btns);
    return card;
  }

  function pickEntry(names) {
    const pick = (re) => names.find((n) => re.test(n));
    return pick(/(^|\/)index\.html?$/i) || pick(/(^|\/)main\.py$/i) || pick(/(^|\/)app\.py$/i)
      || pick(/\.exe$/i) || pick(/\.html?$/i) || null;
  }

  function readyCard(entry, count, msgDir, root) {
    const ready = document.createElement('div');
    ready.className = 'ready-card';
    const head = document.createElement('div');
    head.className = 'ready-head';
    head.textContent = entry
      ? '✅ Έτοιμο — τρέχει με ' + entry
      : '✅ Έτοιμο — ' + count + (msgDir ? ' αρχεία στον φάκελο ' + msgDir : ' αρχεία στη ρίζα του έργου');
    const actions = document.createElement('div');
    actions.className = 'ready-actions';
    if (entry) {
      const run = document.createElement('button');
      run.type = 'button'; run.className = 'btn primary'; withIcon(run, 'play', 'Άνοιγμα');
      run.onclick = () => {
        if (/\.html?$/i.test(String(entry))) {
          // Πρώτα το κάτω παράθυρο της εφαρμογής· αλλιώς το παλιό ενσωματωμένο preview.
          if (root.PageDock && typeof root.PageDock.open === 'function') root.PageDock.open(entry);
          else root.LivePreviewUI?.openLivePreview?.(entry);
        } else {
          root.openProjectFile?.(entry);
        }
      };
      actions.appendChild(run);
      const folder = document.createElement('button');
      folder.type = 'button'; folder.className = 'btn'; withIcon(folder, 'folder', 'Φάκελος');
      folder.onclick = () => root.openFileInOs?.(entry, true);
      actions.appendChild(folder);
    }
    ready.append(head, actions);
    return ready;
  }

  function attach(msgEl, ctx) {
    const { files, extBadge, root } = ctx;
    if (!msgEl || !files || !files.length) return;
    const row = document.createElement('div');
    row.className = 'file-cards-row';
    for (const item of files) row.appendChild(fileCard(item, extBadge, root));
    // Μέχρι 2 αρχεία: φαίνονται ως έχουν. Περισσότερα: ένα συμπτυγμένο σύνολο,
    // ώστε μια εργασία με 9 αρχεία να μη γεμίζει όλη τη συνομιλία.
    if (files.length <= 2) {
      msgEl.appendChild(row);
      return;
    }
    const dirs = files.map((f) => String(f.path || '').split('/').slice(0, -1).join('/'));
    const sameDir = dirs.every((d) => d === dirs[0]) && dirs[0] ? dirs[0] + '/' : '';
    const created = files.filter((f) => /δημιουργ/i.test(String(f.action || ''))).length;
    const updated = files.length - created;
    // Ένα καθαρό «Έτοιμο» πλαίσιο με το αρχείο που τρέχει, πριν τη λίστα.
    const entry = pickEntry(files.map((f) => String(f.path || '')));
    root.IconBar?.setEntry?.(entry);
    const msgDir = sameDir || (entry ? String(entry).split('/').slice(0, -1).join('/') + '/' : '');
    msgEl.appendChild(readyCard(entry, files.length, msgDir, root));

    const wrap = document.createElement('details');
    wrap.className = 'file-cards-wrap';
    const summary = document.createElement('summary');
    summary.className = 'file-cards-summary';
    summary.textContent = '📁 ' + files.length + ' αρχεία' + (sameDir ? ' σε ' + sameDir : '')
      + ' · ' + created + ' νέα' + (updated ? ', ' + updated + ' ενημερωμένα' : '')
      + ' — άνοιξε τη λίστα';
    wrap.append(summary, row);
    msgEl.appendChild(wrap);
  }

  root.FileCards = { attach };
})(typeof globalThis !== 'undefined' ? globalThis : window);
