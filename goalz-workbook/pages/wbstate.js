/* Page state of the compare, plan and facts pages (render.py). One localStorage key per page
   (data-state-key on <body>): the period tab, the "Final only" / "Only changed rows" switches,
   opened long cells (pages/kit.js) and the scroll position all survive a refresh. */
(function () {
  'use strict';
  var body = document.body;
  var KEY = body.getAttribute('data-state-key');
  function all(sel) { return Array.prototype.slice.call(document.querySelectorAll(sel)); }
  var st = { tab: null, toggles: {}, clamp: {}, scroll: 0 };
  var STORE = window.goalzStore || { // goalz.html (pages/single.py) keeps all pages in its one key
    get: function (k) { return localStorage.getItem(k); },
    set: function (k, v) { localStorage.setItem(k, v); }
  };
  try {
    var raw = KEY && STORE.get(KEY);
    if (raw) {
      var v = JSON.parse(raw);
      if (v.tab) st.tab = v.tab;
      if (v.toggles) st.toggles = v.toggles;
      if (v.clamp) st.clamp = v.clamp;
      if (v.scroll) st.scroll = v.scroll;
    }
  } catch (e) { /* storage unavailable: defaults */ }
  function save() {
    if (!KEY) return;
    try {
      STORE.set(KEY, JSON.stringify({ tab: st.tab, toggles: st.toggles, clamp: st.clamp,
                                                 scroll: Math.round(window.scrollY) }));
    } catch (e) { /* ignore */ }
  }
  window.goalzState = {
    get: function (id) { return !!st.clamp[id]; },
    set: function (id, v) { if (v) st.clamp[id] = true; else delete st.clamp[id]; save(); },
    flush: function () { save(); }
  };

  function showTab(t) {
    var known = all('[data-tab]').some(function (b) { return b.getAttribute('data-tab') === t; });
    if (!known) return;
    st.tab = t;
    all('[data-tab]').forEach(function (x) { x.classList.toggle('active', x.getAttribute('data-tab') === t); });
    all('[data-panel]').forEach(function (p) { p.hidden = p.getAttribute('data-panel') !== t; });
    if (window.goalzClamp) window.goalzClamp.refresh();
  }
  all('[data-tab]').forEach(function (b) {
    b.addEventListener('click', function () { showTab(b.getAttribute('data-tab')); save(); });
  });
  all('[data-toggle]').forEach(function (cb) {
    var name = cb.getAttribute('data-toggle');
    if (st.toggles[name] !== undefined) cb.checked = !!st.toggles[name];
    var apply = function () { body.classList.toggle(name, cb.checked); };
    cb.addEventListener('change', function () { st.toggles[name] = cb.checked; apply(); save(); });
    apply();
  });
  // the facts page's anchored popovers
  all('[data-pop]').forEach(function (b) {
    b.addEventListener('click', function (e) {
      e.stopPropagation();
      var box = document.getElementById(b.getAttribute('data-pop'));
      var open = box.hidden;
      all('.wb-pop').forEach(function (p) { p.hidden = true; });
      box.hidden = !open;
    });
  });
  document.addEventListener('click', function () { all('.wb-pop').forEach(function (p) { p.hidden = true; }); });

  var timer = null;
  window.addEventListener('scroll', function () {
    if (timer) clearTimeout(timer);
    timer = setTimeout(save, 200);
  }, { passive: true });
  if (st.tab) showTab(st.tab);
  window.addEventListener('load', function () { if (st.scroll) window.scrollTo(0, st.scroll); });
}());
