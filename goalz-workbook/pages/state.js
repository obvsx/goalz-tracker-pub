/* Page state for the kit's static pages. One localStorage key per page (data-state-key on <body>).
   Stored: tab, period, version, compare, toggles (changes, only-changed, gaps-only), filters,
   open rows/sections (ids built from item ids and product names), scroll position.
   A link hash (#tab=…&period=…&missing=…) overrides the saved state once and shows a chip;
   closing the chip returns to the saved state. "Reset view" clears the saved state. */
(function () {
  'use strict';
  var body = document.body;
  var KEY = body.getAttribute('data-state-key');
  var cfgEl = document.getElementById('pg-config');
  var CFG = cfgEl ? JSON.parse(cfgEl.textContent) : {};
  var DEF = CFG.defaults || {};
  var override = false;
  // goalz.html (pages/single.py) keeps every page's state inside its one key: window.goalzStore
  var STORE = window.goalzStore || {
    get: function (k) { return localStorage.getItem(k); },
    set: function (k, v) { localStorage.setItem(k, v); },
    remove: function (k) { localStorage.removeItem(k); }
  };

  function blank() {
    return { tab: DEF.tab || null, period: DEF.period || null, version: DEF.version || null,
             compare: DEF.compare === undefined ? null : DEF.compare, toggles: Object.assign({}, DEF.toggles || {}),
             filters: [], open: {}, clamp: {}, scroll: 0, missing: null };
  }
  function load() {
    var s = blank();
    try {
      var raw = STORE.get(KEY);
      if (raw) {
        var v = JSON.parse(raw);
        ['tab', 'period', 'version', 'compare', 'scroll'].forEach(function (k) { if (v[k] !== undefined) s[k] = v[k]; });
        if (v.toggles) Object.assign(s.toggles, v.toggles);
        if (Array.isArray(v.filters)) s.filters = v.filters;
        if (v.open) s.open = v.open;
        if (v.clamp) s.clamp = v.clamp;
      }
    } catch (e) { /* storage unavailable: defaults */ }
    return s;
  }
  var st = load();

  function save() {
    if (override) return; // a link view is shown once; it never overwrites the saved state
    try {
      var out = { tab: st.tab, period: st.period, version: st.version, compare: st.compare,
                  toggles: st.toggles, filters: st.filters, open: st.open, clamp: st.clamp,
                  scroll: Math.round(window.scrollY) };
      STORE.set(KEY, JSON.stringify(out));
    } catch (e) { /* ignore */ }
  }

  function all(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function valid(list, v) { return list && list.indexOf(v) >= 0; }

  function fixState() {
    if (CFG.tabs && !valid(CFG.tabs, st.tab)) st.tab = DEF.tab || CFG.tabs[0];
    if (CFG.periods && !valid(CFG.periods, st.period)) st.period = DEF.period || CFG.periods[0];
    if (CFG.versions) {
      if (!valid(CFG.versions, st.version)) st.version = DEF.version;
      var anc = (CFG.ancestors || {})[st.version] || [];
      if (st.compare && !valid(anc, st.compare)) st.compare = null;
      if (!st.compare && anc.length) st.compare = anc[0];
    }
  }

  function apply() {
    fixState();
    // tabs
    all('[data-tab]').forEach(function (b) { b.setAttribute('aria-selected', String(b.getAttribute('data-tab') === st.tab)); });
    all('[data-tab-panel]').forEach(function (p) { p.hidden = p.getAttribute('data-tab-panel') !== st.tab; });
    (CFG.tabs || []).forEach(function (t) { body.classList.toggle('tab-' + t, t === st.tab); }); // e.g. the wide Goals tab
    // periods
    all('[data-period]').forEach(function (b) { b.setAttribute('aria-pressed', String(b.getAttribute('data-period') === st.period)); });
    all('[data-period-panel]').forEach(function (p) { p.hidden = p.getAttribute('data-period-panel') !== st.period; });
    (CFG.periods || []).forEach(function (p) { body.classList.toggle('col-' + p, p === st.period); });
    all('[data-period-label]').forEach(function (el) { el.textContent = st.period; });
    // version + compare
    var anc = (CFG.ancestors || {})[st.version] || [];
    var single = anc.length === 0;
    all('select[data-select="version"]').forEach(function (s) { s.value = st.version || ''; });
    all('select[data-select="compare"]').forEach(function (s) {
      all('option', s).forEach(function (o) { o.disabled = o.value !== '' && !valid(anc, o.value); o.hidden = o.disabled; });
      s.value = st.compare || '';
      s.disabled = single;
    });
    all('[data-goals]').forEach(function (p) { p.hidden = p.getAttribute('data-goals') !== (st.version + '|' + (st.compare || '')); });
    all('[data-version-panel]').forEach(function (p) { p.hidden = p.getAttribute('data-version-panel') !== st.version; });
    all('[data-single-note]').forEach(function (n) { n.hidden = !single; });
    // toggles
    if (single) st.toggles.changes = false;
    all('input[data-toggle]').forEach(function (cb) {
      var k = cb.getAttribute('data-toggle');
      cb.checked = !!st.toggles[k];
      if (k === 'changes') cb.disabled = single;
    });
    Object.keys(st.toggles).forEach(function (k) { body.classList.toggle('st-' + k, !!st.toggles[k]); });
    // filters (any of) and the one-off "missing" filter from a link
    all('[data-filter]').forEach(function (b) { b.setAttribute('aria-pressed', String(valid(st.filters, b.getAttribute('data-filter')))); });
    all('tr[data-item]').forEach(function (tr) {
      var show = true;
      if (st.filters.length && st.toggles.changes) {
        var flags = (tr.getAttribute('data-flags') || '').split(' ');
        show = st.filters.some(function (f) { return valid(flags, f); });
      }
      if (st.missing && tr.hasAttribute('data-missing')) {
        show = show && valid((tr.getAttribute('data-missing') || '').split(' '), st.missing);
      }
      tr.classList.toggle('pg-filtered-out', !show);
      tr.hidden = !show;
      var det = tr.nextElementSibling;
      if (det && det.classList.contains('pg-details')) det.hidden = !show || !st.open[det.getAttribute('data-open-id')];
    });
    // open rows and sections
    all('details[data-open-id]').forEach(function (d) { d.open = !!st.open[d.getAttribute('data-open-id')]; });
    all('button[aria-controls][data-open-id]').forEach(function (b) {
      var id = b.getAttribute('data-open-id');
      var target = document.getElementById(b.getAttribute('aria-controls'));
      var open = !!st.open[id];
      b.setAttribute('aria-expanded', String(open));
      if (target) {
        var row = target.previousElementSibling;
        target.hidden = !open || (row && row.hidden);
      }
    });
    // portfolio: rows without gaps in the selected period
    all('[data-gaps]').forEach(function (r) {
      r.classList.toggle('no-gaps', !valid((r.getAttribute('data-gaps') || '').split(' '), st.period));
    });
    // chip
    var chip = document.getElementById('pg-chip');
    if (chip) {
      chip.hidden = !st.missing;
      var label = (CFG.missingLabels || {})[st.missing] || st.missing;
      var t = chip.querySelector('[data-chip-text]');
      if (t) t.textContent = 'filtered: missing ' + (label || '').toLowerCase();
    }
    if (window.goalzClamp) window.goalzClamp.refresh(); // cells of a newly shown panel get measured
  }

  function parseHash() {
    var h = (location.hash || '').replace(/^#/, '');
    if (!h) return null;
    var out = {};
    h.split('&').forEach(function (kv) {
      var i = kv.indexOf('=');
      if (i > 0) out[decodeURIComponent(kv.slice(0, i))] = decodeURIComponent(kv.slice(i + 1));
    });
    return Object.keys(out).length ? out : null;
  }

  function applyHash() {
    var h = parseHash();
    if (!h) return false;
    st = load();
    if (h.tab) st.tab = h.tab;
    if (h.period) st.period = h.period;
    if (h.version) st.version = h.version;
    if (h.compare !== undefined) st.compare = h.compare || null;
    if (h.changes !== undefined) st.toggles.changes = h.changes === '1';
    if (h.open) st.open[h.open] = true;
    st.filters = [];
    st.missing = h.missing || null;
    override = true;
    apply();
    var target = h.open && document.querySelector('[data-open-id="' + h.open.replace(/"/g, '') + '"]');
    if (target && target.scrollIntoView) target.scrollIntoView({ block: 'start' });
    else window.scrollTo(0, 0);
    return true;
  }

  function closeChip() {
    override = false;
    if (history.replaceState) history.replaceState(null, '', location.pathname + location.search);
    st = load();
    apply();
    window.scrollTo(0, st.scroll || 0);
  }

  function setBarHeight() {
    var bar = document.querySelector('.pg-bar');
    if (bar) document.documentElement.style.setProperty('--bar-h', bar.offsetHeight + 'px');
  }

  function cycleTab() {
    if (!CFG.tabs) return;
    var i = CFG.tabs.indexOf(st.tab);
    st.tab = CFG.tabs[(i + 1) % CFG.tabs.length];
  }

  document.addEventListener('click', function (e) {
    var el = e.target.closest('[data-tab],[data-period],[data-filter],[data-action],button[aria-controls][data-open-id]');
    if (!el) return;
    if (el.hasAttribute('data-tab')) { st.tab = el.getAttribute('data-tab'); }
    else if (el.hasAttribute('data-period')) { st.period = el.getAttribute('data-period'); }
    else if (el.hasAttribute('data-filter')) {
      var f = el.getAttribute('data-filter');
      var i = st.filters.indexOf(f);
      if (i >= 0) st.filters.splice(i, 1); else { st.filters.push(f); st.toggles['only-changed'] = true; st.toggles.changes = true; }
    } else if (el.hasAttribute('aria-controls') && el.hasAttribute('data-open-id')) {
      var id = el.getAttribute('data-open-id');
      if (st.open[id]) delete st.open[id]; else st.open[id] = true;
    } else {
      var a = el.getAttribute('data-action');
      if (a === 'view-version') {
        st.tab = el.getAttribute('data-to-tab') || st.tab;
        st.version = el.getAttribute('data-version');
        st.compare = el.getAttribute('data-compare') || null;
        st.toggles.changes = !!st.compare;
      } else if (a === 'compare') {
        st.compare = el.getAttribute('data-compare');
        st.toggles.changes = true;
      } else if (a === 'close-chip') { closeChip(); return; }
      else if (a === 'reset') {
        e.preventDefault();
        try { STORE.remove(KEY); } catch (err) { /* ignore */ }
        override = false;
        if (history.replaceState) history.replaceState(null, '', location.pathname + location.search);
        st = blank(); apply(); window.scrollTo(0, 0);
        return;
      } else if (a === 'expand-all' || a === 'collapse-all') {
        all('details[data-open-id]').forEach(function (d) {
          var id = d.getAttribute('data-open-id');
          if (a === 'expand-all') st.open[id] = true; else delete st.open[id];
        });
      } else if (a === 'clear-filters') { st.filters = []; }
      else return;
    }
    apply(); save();
  });

  document.addEventListener('change', function (e) {
    var el = e.target;
    if (el.matches('input[data-toggle]')) { st.toggles[el.getAttribute('data-toggle')] = el.checked; if (el.getAttribute('data-toggle') === 'changes' && !el.checked) st.filters = []; }
    else if (el.matches('select[data-select="version"]')) { st.version = el.value; st.compare = null; }
    else if (el.matches('select[data-select="compare"]')) { st.compare = el.value || null; st.toggles.changes = !!el.value; }
    else return;
    apply(); save();
  });

  // <details> rows: remember open/closed by id
  all('details[data-open-id]').forEach(function (d) {
    d.addEventListener('toggle', function () {
      var id = d.getAttribute('data-open-id');
      if (d.open) st.open[id] = true; else delete st.open[id];
      save();
    });
  });

  document.addEventListener('keydown', function (e) {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    var t = e.target;
    if (t && (t.tagName === 'INPUT' || t.tagName === 'SELECT' || t.tagName === 'TEXTAREA' || t.isContentEditable)) return;
    var k = e.key;
    var map = { '1': 'Q1', '2': 'Q2', '3': 'Q3', '4': 'Q4', 'y': 'FY', 'Y': 'FY' };
    if (map[k] && valid(CFG.periods, map[k])) st.period = map[k];
    else if ((k === 'c' || k === 'C') && CFG.versions) st.toggles.changes = !st.toggles.changes;
    else if ((k === 't' || k === 'T') && CFG.tabs) cycleTab();
    else return;
    apply(); save();
  });

  var timer = null;
  window.addEventListener('scroll', function () {
    if (timer) clearTimeout(timer);
    timer = setTimeout(save, 200);
  }, { passive: true });
  window.addEventListener('resize', setBarHeight);
  window.addEventListener('hashchange', function () { if (!applyHash()) closeChip(); });

  // opened long cells (pages/kit.js): kept in this page's one key
  window.goalzState = {
    get: function (id) { return !!st.clamp[id]; },
    set: function (id, v) { if (v) st.clamp[id] = true; else delete st.clamp[id]; save(); },
    flush: function () { save(); } // before goalz.html switches to another page
  };

  setBarHeight();
  if (!applyHash()) {
    apply();
    if (st.scroll) window.scrollTo(0, st.scroll);
  }
  setBarHeight();
}());
