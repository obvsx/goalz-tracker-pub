/* Shared behaviour of the kit pages (added to piece 2 on request).
   1. Long methodology cells are clamped to 3 lines on screen; "show all" opens one cell, "show less"
      closes it. The button shows only when the text really overflows. Opened cells are remembered
      through window.goalzState (the page's one localStorage key), by stable ids clamp-<period>-<item>-meth.
   2. Issue badges: hover or focus shows the full text in a popover, a click pins it open, a click
      outside or Esc closes it. The popover flips left near the right edge of the window. */
(function () {
  'use strict';
  function all(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function state() { return window.goalzState || { get: function () { return false; }, set: function () {} }; }

  // ---------------------------------------------------------------- clamped cells
  function refresh() {
    all('.clamp').forEach(function (c) {
      var btn = document.querySelector('[data-clamp="' + c.id + '"]');
      if (!btn) return;
      var open = !!state().get(c.id);
      c.classList.toggle('open', open);
      btn.setAttribute('aria-expanded', String(open));
      btn.setAttribute('aria-controls', c.id);
      if (open) { btn.hidden = false; btn.textContent = 'show less'; return; }
      btn.textContent = 'show all';
      if (!c.offsetParent) return; // in a hidden panel: measured when it is shown
      btn.hidden = !(c.scrollHeight > c.clientHeight + 1);
    });
  }
  document.addEventListener('click', function (e) {
    var btn = e.target.closest && e.target.closest('.clamp-btn');
    if (!btn) return;
    var id = btn.getAttribute('data-clamp');
    state().set(id, !state().get(id));
    refresh();
  });
  window.addEventListener('resize', refresh);
  window.goalzClamp = { refresh: refresh };

  // ---------------------------------------------------------------- issue popovers
  var pinned = null;
  function popOf(btn) { return document.getElementById(btn.getAttribute('aria-describedby')); }
  function show(btn) {
    var pop = popOf(btn);
    if (!pop) return;
    pop.classList.remove('flip');
    pop.classList.add('show');
    btn.setAttribute('aria-expanded', 'true');
    var r = pop.getBoundingClientRect();
    if (r.right > window.innerWidth - 8) pop.classList.add('flip');
  }
  function hide(btn) {
    var pop = popOf(btn);
    if (pop) pop.classList.remove('show', 'flip');
    btn.setAttribute('aria-expanded', 'false');
  }
  function badge(t) { return t && t.closest ? t.closest('button.iss') : null; }
  document.addEventListener('mouseover', function (e) { var b = badge(e.target); if (b) show(b); });
  document.addEventListener('mouseout', function (e) {
    var b = badge(e.target);
    if (b && b !== pinned && !b.contains(e.relatedTarget)) hide(b);
  });
  document.addEventListener('focusin', function (e) { var b = badge(e.target); if (b) show(b); });
  document.addEventListener('focusout', function (e) { var b = badge(e.target); if (b && b !== pinned) hide(b); });
  document.addEventListener('click', function (e) {
    var b = badge(e.target);
    if (b) {
      if (pinned && pinned !== b) hide(pinned);
      pinned = pinned === b ? null : b;
      if (pinned) show(b); else hide(b);
      return;
    }
    if (pinned && !(e.target.closest && e.target.closest('.iss-pop'))) { hide(pinned); pinned = null; }
  });
  document.addEventListener('keydown', function (e) {
    if (e.key !== 'Escape') return;
    all('button.iss[aria-expanded="true"]').forEach(hide);
    pinned = null;
  });
  window.goalzIssues = { close: function () { if (pinned) hide(pinned); pinned = null; } };

  refresh();
}());
