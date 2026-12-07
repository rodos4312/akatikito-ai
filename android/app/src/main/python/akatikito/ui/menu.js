/* menu.js — μικρό αναδυόμενο μενού με γραμμές (⋯).
   Χρήση: Menu.open(anchorEl, [{ label, icon, onClick, danger, disabled, sep }], { align: 'right' })
   Χωρίς innerHTML, χωρίς εξωτερικές βιβλιοθήκες. Κλείνει με Esc, κλικ έξω, ή επιλογή. */
(function (root) {
  'use strict';
  let openMenu = null;

  function iconEl(name) {
    if (!name) return null;
    const Icons = root.Icons;
    if (Icons && Icons.use) {
      const el = Icons.use(name, 14);
      if (el) { el.classList.add('menu-ico'); return el; }
    }
    return null;
  }

  function close() {
    if (!openMenu) return;
    const { el, anchor, onDoc, onKey } = openMenu;
    if (el.remove) el.remove();
    if (anchor && anchor.classList) anchor.classList.remove('menu-open');
    document.removeEventListener('mousedown', onDoc, true);
    document.removeEventListener('keydown', onKey, true);
    openMenu = null;
  }

  function place(el, anchor, align) {
    const r = anchor.getBoundingClientRect();
    const box = el.getBoundingClientRect();
    const gap = 4;
    let top = r.bottom + gap;
    if (top + box.height > window.innerHeight - 8) top = Math.max(8, r.top - box.height - gap);
    let left = align === 'left' ? r.left : r.right - box.width;
    left = Math.max(8, Math.min(left, window.innerWidth - box.width - 8));
    el.style.top = Math.round(top) + 'px';
    el.style.left = Math.round(left) + 'px';
  }

  function span(className, text) {
    const s = document.createElement('span');
    s.className = className;
    if (text) s.textContent = text;
    return s;
  }

  function makeRow(item) {
    const row = document.createElement('button');
    row.type = 'button';
    row.className = 'menu-item' + (item.danger ? ' danger' : '');
    row.setAttribute('role', 'menuitem');
    if (item.disabled) {
      row.disabled = true;
      row.classList.add('is-disabled');
    }
    const ic = iconEl(item.icon);
    if (ic) row.appendChild(ic);
    row.appendChild(span('menu-label', item.label || ''));
    if (item.hint) row.appendChild(span('menu-hint', item.hint));
    row.addEventListener('click', (ev) => {
      ev.stopPropagation();
      if (row.disabled) return;
      close();
      if (typeof item.onClick === 'function') item.onClick();
    });
    return row;
  }

  function makeSep() {
    const hr = document.createElement('div');
    hr.className = 'menu-sep';
    return hr;
  }

  function step(size, at, delta) {
    return (at + delta + size) % size;
  }

  function onArrow(el, ev) {
    const rows = Array.prototype.slice.call(el.querySelectorAll('.menu-item:not(.is-disabled)'));
    if (!rows.length) return;
    const at = rows.indexOf(document.activeElement);
    if (ev.key === 'ArrowDown') {
      ev.preventDefault();
      rows[step(rows.length, at, 1)].focus();
    } else if (ev.key === 'ArrowUp') {
      ev.preventDefault();
      rows[step(rows.length, at, -1)].focus();
    } else if (ev.key === 'Enter' && at === -1) {
      ev.preventDefault();
      rows[0].click();
    }
  }

  function keyHandler(el) {
    return (ev) => {
      if (ev.key === 'Escape') {
        ev.preventDefault();
        close();
        return;
      }
      onArrow(el, ev);
    };
  }

  function open(anchor, items, opts) {
    close();
    if (!anchor || !items || !items.length) return null;
    const el = document.createElement('div');
    el.className = 'menu';
    el.setAttribute('role', 'menu');
    el.tabIndex = -1;
    items.forEach((item) => {
      if (item) el.appendChild(item.sep ? makeSep() : makeRow(item));
    });

    document.body.appendChild(el);
    place(el, anchor, (opts || {}).align);
    if (anchor.classList) anchor.classList.add('menu-open');

    const onDoc = (ev) => {
      if (el.contains(ev.target) || anchor.contains(ev.target)) return;
      close();
    };
    const onKey = keyHandler(el);
    document.addEventListener('mousedown', onDoc, true);
    document.addEventListener('keydown', onKey, true);
    openMenu = { el, anchor, onDoc, onKey };
    el.focus();
    return el;
  }

  root.Menu = { open, close, isOpen: () => !!openMenu };
})(typeof globalThis !== 'undefined' ? globalThis : this);
