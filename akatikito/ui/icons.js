/**
 * Εικονίδια SVG σε ένα sprite: αντί για emoji, ίδιο σχήμα σε κάθε σύστημα και θέμα.
 *
 * Χρήση: Icons.use('folder', 16) → <svg class="i"><use href="#i-folder"></use></svg>
 * Τα σχήματα είναι σταθερά δεδομένα εδώ· δεν γράφεται HTML από έξω.
 */
(function (root) {
  'use strict';

  var SHAPES = {
    'folder': [{ t: 'path', d: 'M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z' }],
    'file': [{ t: 'path', d: 'M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z' }, { t: 'path', d: 'M14 3v5h5' }],
    'globe': [{ t: 'circle', cx: 12, cy: 12, r: 9 }, { t: 'path', d: 'M3 12h18M12 3a15 15 0 0 1 0 18M12 3a15 15 0 0 0 0 18' }],
    'diff': [{ t: 'path', d: 'M4 8h8M8 4v8' }, { t: 'path', d: 'M14 17h6' }],
    'dots': [{ t: 'circle', cx: 5, cy: 12, r: 1.6 }, { t: 'circle', cx: 12, cy: 12, r: 1.6 }, { t: 'circle', cx: 19, cy: 12, r: 1.6 }],
    'close': [{ t: 'path', d: 'M6 6l12 12M18 6L6 18' }],
    'play': [{ t: 'path', d: 'M7 4l12 8-12 8z' }],
    'external': [{ t: 'path', d: 'M14 4h6v6' }, { t: 'path', d: 'M20 4l-8 8' }, { t: 'path', d: 'M19 13v6a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1h6' }],
    'maximize': [{ t: 'path', d: 'M4 9V4h5' }, { t: 'path', d: 'M20 15v5h-5' }, { t: 'path', d: 'M15 4h5v5' }, { t: 'path', d: 'M9 20H4v-5' }],
    'download': [{ t: 'path', d: 'M12 4v10' }, { t: 'path', d: 'M8 11l4 4 4-4' }, { t: 'path', d: 'M4 19h16' }],
    'refresh': [{ t: 'path', d: 'M20 12a8 8 0 1 1-2.3-5.6' }, { t: 'path', d: 'M20 4v5h-5' }],
    'gear': [{ t: 'circle', cx: 12, cy: 12, r: 3 }, { t: 'path', d: 'M12 3v2m0 14v2M4.2 7.5l1.7 1M18.1 15.5l1.7 1M4.2 16.5l1.7-1M18.1 8.5l1.7-1' }],
    'edit': [{ t: 'path', d: 'M4 20h4L20 8l-4-4L4 16z' }, { t: 'path', d: 'M14 6l4 4' }],
    'pin': [{ t: 'path', d: 'M8 3h8l-1 5 3 3H6l3-3z' }, { t: 'path', d: 'M12 11v10' }],
    'trash': [{ t: 'path', d: 'M4 7h16' }, { t: 'path', d: 'M9 7V5h6v2' }, { t: 'path', d: 'M6 7l1 13h10l1-13' }],
    'attach': [{ t: 'path', d: 'M12 5v14' }, { t: 'path', d: 'M5 12h14' }],
    'send': [{ t: 'path', d: 'M4 12l16-8-6 16-4-6z' }],
    'check': [{ t: 'path', d: 'M4 13l5 5L20 6' }],
    'theme': [{ t: 'circle', cx: '12', cy: '12', r: '4' }, { t: 'path', d: 'M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6l1.4 1.4M17 17l1.4 1.4M5.6 18.4L7 17M17 7l1.4-1.4' }],
    'camera': [{ t: 'path', d: 'M4 8h3l1.5-2h7L17 8h3v11H4z' }, { t: 'circle', cx: '12', cy: '13', r: '3' }],
    'mic': [{ t: 'path', d: 'M12 4a3 3 0 0 1 3 3v5a3 3 0 0 1-6 0V7a3 3 0 0 1 3-3z' }, { t: 'path', d: 'M5 11a7 7 0 0 0 14 0M12 18v3' }],
    'save': [{ t: 'path', d: 'M5 4h11l3 3v13H5z' }, { t: 'path', d: 'M8 4v5h7M8 20v-6h8v6' }],
    'mail': [{ t: 'path', d: 'M3 6h18v12H3z' }, { t: 'path', d: 'M3 7l9 6 9-6' }],
    'sparkle': [{ t: 'path', d: 'M12 4l1.8 4.6L18 10l-4.2 1.4L12 16l-1.8-4.6L6 10l4.2-1.4z' }],
  };

  var SIZE = { sm: 14, md: 16, lg: 20 };
  var SVG_NS = 'http://www.w3.org/2000/svg';

  function shapeNode(shape) {
    var node = document.createElementNS(SVG_NS, shape.t);
    if (shape.t === 'path') node.setAttribute('d', shape.d);
    else { node.setAttribute('cx', shape.cx); node.setAttribute('cy', shape.cy); node.setAttribute('r', shape.r); }
    return node;
  }

  function mount() {
    if (typeof document === 'undefined' || document.getElementById('icon-sprite')) return;
    var holder = document.createElement('div');
    holder.id = 'icon-sprite';
    holder.setAttribute('aria-hidden', 'true');
    holder.style.display = 'none';
    var svg = document.createElementNS(SVG_NS, 'svg');
    svg.setAttribute('xmlns', SVG_NS);
    Object.keys(SHAPES).forEach(function (name) {
      var sym = document.createElementNS(SVG_NS, 'symbol');
      sym.setAttribute('id', 'i-' + name);
      sym.setAttribute('viewBox', '0 0 24 24');
      sym.setAttribute('fill', 'none');
      sym.setAttribute('stroke', 'currentColor');
      sym.setAttribute('stroke-width', '1.8');
      sym.setAttribute('stroke-linecap', 'round');
      sym.setAttribute('stroke-linejoin', 'round');
      SHAPES[name].forEach(function (shape) { sym.appendChild(shapeNode(shape)); });
      svg.appendChild(sym);
    });
    holder.appendChild(svg);
    (document.body || document.documentElement).appendChild(holder);
  }

  function use(name, size) {
    if (!SHAPES[name]) return null;
    var svg = document.createElementNS(SVG_NS, 'svg');
    svg.setAttribute('class', 'i');
    svg.setAttribute('aria-hidden', 'true');
    svg.setAttribute('focusable', 'false');
    var px = typeof size === 'number' ? size : (SIZE[size] || SIZE.md);
    svg.setAttribute('width', String(px));
    svg.setAttribute('height', String(px));
    var node = document.createElementNS(SVG_NS, 'use');
    node.setAttribute('href', '#i-' + name);
    svg.appendChild(node);
    return svg;
  }

  /** Ετικέτα με εικονίδιο + κείμενο, για κουμπιά που είχαν emoji. */
  function label(name, text, size) {
    var holder = document.createElement('span');
    holder.className = 'i-label';
    var glyph = use(name, size);
    if (glyph) holder.appendChild(glyph);
    if (text) {
      var span = document.createElement('span');
      span.textContent = text;
      holder.appendChild(span);
    }
    return holder;
  }

  root.Icons = { mount: mount, use: use, label: label, names: Object.keys(SHAPES) };
  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount);
    else mount();
  }
})(typeof globalThis !== 'undefined' ? globalThis : window);
