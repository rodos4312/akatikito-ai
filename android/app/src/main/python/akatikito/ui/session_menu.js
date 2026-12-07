/* session_menu.js — το μενού «⋯» κάθε συνομιλίας στη στήλη ΣΥΝΟΜΙΛΙΕΣ.
   Χτίζει το κουμπί και δίνει στο Menu τις ενέργειες που υπάρχουν ήδη (άνοιγμα, μετονομασία,
   καρφίτσωμα, διαγραφή). Νέα ενέργειες μπαίνουν εδώ με μία γραμμή. */
(function (root) {
  'use strict';

  function msg(key, fallback) {
    return typeof root.i18nText === 'function' ? root.i18nText(key, fallback) : fallback;
  }

  function glyph(name, size) {
    if (typeof root.paintGlyph === 'function') root.paintGlyph(null, name, size);
    const Icons = root.Icons;
    return Icons && Icons.use ? Icons.use(name, size || 14) : null;
  }

  function items(s, ctx) {
    const source = (s.source && s.source.platform) || 'desktop';
    const list = [
      { id: 'open', label: msg('sess_open', 'Άνοιγμα'), icon: 'file', onClick: () => ctx.onOpen(s, source) },
      { id: 'rename', label: msg('sess_rename', 'Μετονομασία'), icon: 'edit', onClick: () => ctx.onRename && ctx.onRename(s) },
      {
        id: 'pin',
        label: s.pinned ? msg('sess_unpin', 'Ξεκαρφίτσωμα') : msg('sess_pin', 'Καρφίτσωμα στην κορυφή'),
        icon: 'pin',
        onClick: () => ctx.onPin && ctx.onPin(s),
      },
      { sep: true },
      {
        id: 'delete',
        label: msg('sess_delete', 'Διαγραφή'),
        icon: 'trash',
        danger: true,
        disabled: source !== 'desktop',
        onClick: () => ctx.onDelete && ctx.onDelete(s),
      },
    ];
    if (typeof root.SessionMenuExtras === 'function') list.splice(3, 0, ...root.SessionMenuExtras(s, ctx));
    return list;
  }

  function openFor(anchor, s, ctx) {
    if (!root.Menu) return null;
    return root.Menu.open(anchor, items(s, ctx), { align: 'right' });
  }

  function button(s, ctx) {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'btn sess-act sess-more';
    b.title = msg('sess_more', 'Περισσότερα');
    b.setAttribute('aria-label', msg('sess_more', 'Περισσότερα'));
    b.setAttribute('aria-haspopup', 'menu');
    const ic = root.Icons && root.Icons.use ? root.Icons.use('dots', 15) : null;
    if (ic) b.appendChild(ic); else b.textContent = '⋯';
    b.onclick = (ev) => {
      ev.stopPropagation();
      if (root.Menu && root.Menu.isOpen() && b.classList.contains('menu-open')) {
        root.Menu.close();
        return;
      }
      openFor(b, s, ctx);
    };
    return b;
  }

  root.SessionMenu = { items, openFor, button };
})(typeof globalThis !== 'undefined' ? globalThis : this);
