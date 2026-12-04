/* Method drawer, desk table filter and group column sort. Vanilla JS, no dependencies. */
(() => {
  'use strict';

  const WORST_ASC = new Set(['capacity', 'depth']);

  function parseMetric(value) {
    if (value === 'inf') return Infinity;
    if (value === '-inf') return -Infinity;
    const num = Number(value);
    return Number.isFinite(num) ? num : NaN;
  }

  function compareGroups(a, b, key, dir) {
    const sign = dir === 'asc' ? 1 : -1;
    let diff = 0;
    if (key === 'asset') {
      const av = (a.getAttribute('data-asset') || '').toLowerCase();
      const bv = (b.getAttribute('data-asset') || '').toLowerCase();
      diff = av < bv ? -1 : av > bv ? 1 : 0;
    } else {
      const av = parseMetric(a.getAttribute('data-' + key));
      const bv = parseMetric(b.getAttribute('data-' + key));
      const aNan = Number.isNaN(av), bNan = Number.isNaN(bv);
      if (aNan && bNan) diff = 0;
      else if (aNan) return 1;
      else if (bNan) return -1;
      else diff = av < bv ? -1 : av > bv ? 1 : 0;
    }
    if (diff !== 0) return diff * sign;
    return Number(a.getAttribute('data-order') || 0) - Number(b.getAttribute('data-order') || 0);
  }

  function mountDrawer(doc) {
    const openBtn = doc.getElementById('drawer-open');
    const drawer = doc.getElementById('method-drawer');
    const closeBtn = doc.getElementById('drawer-close');
    if (!openBtn || !drawer) return;
    const open = () => {
      if (typeof drawer.showModal === 'function') {
        if (!drawer.open) drawer.showModal();
      } else {
        drawer.open = true;
        drawer.setAttribute?.('open', '');
      }
    };
    const close = () => {
      if (typeof drawer.close === 'function') {
        if (drawer.open) drawer.close();
      } else {
        drawer.open = false;
        drawer.removeAttribute?.('open');
      }
    };
    openBtn.addEventListener('click', open);
    if (closeBtn) closeBtn.addEventListener('click', close);
    drawer.addEventListener('click', event => { if (event.target === drawer) close(); });
    doc.addEventListener('keydown', event => { if (event.key === 'Escape' && drawer.open) close(); });
  }

  function mountDesk(doc) {
    const table = doc.getElementById('desk-table');
    if (!table) return;
    const groups = Array.from(table.querySelectorAll('tbody.asset-group'));
    const empty = doc.getElementById('desk-empty');
    const filter = doc.getElementById('desk-filter');
    const orderLabel = doc.getElementById('tokens-order');

    if (filter) {
      const applyFilter = () => {
        const terms = filter.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
        let shown = 0;
        for (const group of groups) {
          const hay = (group.getAttribute('data-search') || '').toLowerCase();
          const match = !terms.length || terms.every(term => hay.includes(term));
          group.hidden = !match;
          if (match) shown++;
        }
        if (empty) empty.hidden = shown > 0 || !groups.length;
      };
      filter.addEventListener('input', applyFilter);
    }

    const buttons = Array.from(table.querySelectorAll('thead button[data-sort]'));
    let activeKey = null, activeDir = null;
    for (const button of buttons) {
      button.addEventListener('click', () => {
        const key = button.getAttribute('data-sort');
        const defaultDir = key === 'asset' || WORST_ASC.has(key) ? 'asc' : 'desc';
        const dir = activeKey === key ? (activeDir === 'asc' ? 'desc' : 'asc') : defaultDir;
        activeKey = key; activeDir = dir;
        for (const other of buttons) {
          const th = other.parentElement || other.parent;
          if (th) {
            if (other === button) th.setAttribute('aria-sort', dir === 'asc' ? 'ascending' : 'descending');
            else th.removeAttribute('aria-sort');
          }
        }
        groups.sort((a, b) => compareGroups(a, b, key, dir));
        for (const group of groups) table.append(group);
        if (empty) table.append(empty);
        if (orderLabel) {
          const label = button.textContent.trim();
          const note = key === 'asset' ? (dir === 'asc' ? 'A–Z' : 'Z–A')
            : dir === defaultDir ? 'worst first' : 'best first';
          orderLabel.textContent = 'Grouped by asset · sorted by ' + label + ' (' + note + ')';
        }
      });
    }
  }

  function mount(doc) {
    mountDrawer(doc);
    mountDesk(doc);
  }

  const desk = {compareGroups, parseMetric, mountDrawer, mountDesk, mount};
  if (typeof module !== 'undefined') module.exports = desk;
  if (typeof document !== 'undefined') mount(document);
})();
