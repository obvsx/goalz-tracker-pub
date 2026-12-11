// Shared attainment presentation, loaded by both the dashboard and the editing
// page because they render the same Attain column.
//
// A key result can carry three readings of the same thing: the figure the
// formula computes, a manual override someone typed, and a figure an imported
// Excel export stated for itself. Only one of them scores. The column shows
// that one; when the readings disagree an asterisk opens a popover laying all
// of them out side by side, so a discrepancy is visible without the column
// having to carry two numbers in a narrow cell.
//
// Depends on globals the pages already define: esc(), semaColor(), fmtFixed().

// Semáforo mark: each band has its own shape, so the status never rests on
// colour alone (DESIGN.md "Symbol registry", the same glyphs as the kit pages).
// Every page reads this map, so the shape is decided in exactly one place.
const SEMA_MARK = { red: "■", orange: "◆", grey: "●", green: "★", none: "" };
const SEMA_WORD = { red: "85 % and below", orange: "85–98 %", grey: "98–115 %", green: "115 % and above" };
const semaMark = color => SEMA_MARK[color] || "";

let popoverCloser = null;
let popoverKeyHandler = null;
let popoverPrevFocus = null;
// The page's ui store (GoalzShell.ui) when it remembers its open popover across a
// refresh. A popover is remembered by its anchor's data-pop id ("info:<metric id>").
let popoverMemory = null;

function rememberPopovers(store) {
  popoverMemory = store;
}

// After the page has drawn: re-open the popover that was open before the refresh.
function reopenPopover() {
  const key = popoverMemory && popoverMemory.get("popover", null);
  if (!key) return;
  const anchor = document.querySelector(`[data-pop="${CSS.escape(key)}"]`);
  if (!anchor) { popoverMemory.set("popover", null); return; }  // that row is gone
  if (anchor.offsetParent !== null) anchor.click();  // not on a hidden tab
}

// `forget` = false when the page closes popovers only to redraw (it re-opens them).
function closePopovers(forget = true) {
  if (forget && popoverMemory && document.querySelector(".popover")) popoverMemory.set("popover", null);
  document.querySelectorAll(".popover").forEach(p => p.remove());
  if (popoverKeyHandler) {
    document.removeEventListener("keydown", popoverKeyHandler);
    popoverKeyHandler = null;
  }
  if (popoverCloser) {
    document.removeEventListener("click", popoverCloser);
    popoverCloser = null;
  }
  const prev = popoverPrevFocus;
  popoverPrevFocus = null;
  if (prev && typeof prev.focus === "function") prev.focus();
}

function openPopover(anchor, title, body) {
  const prevFocus = document.activeElement;
  closePopovers();
  popoverPrevFocus = prevFocus;
  const pop = document.createElement("div");
  pop.className = "popover";
  pop.setAttribute("role", "dialog");
  pop.setAttribute("aria-label", title);
  pop.tabIndex = -1;
  pop.innerHTML = `<h4>${title}</h4><div>${body}</div>`;
  document.body.appendChild(pop);
  const r = anchor.getBoundingClientRect();
  pop.style.top = `${window.scrollY + r.bottom + 4}px`;
  pop.style.left = `${window.scrollX + r.left - 40}px`;
  pop.focus();
  if (popoverMemory && anchor.dataset && anchor.dataset.pop) popoverMemory.set("popover", anchor.dataset.pop);
  // Clicks inside are for reading and copying the figures, so only a click
  // outside dismisses it. Escape closes from anywhere.
  popoverCloser = e => { if (!pop.contains(e.target)) closePopovers(); };
  popoverKeyHandler = e => { if (e.key === "Escape") closePopovers(); };
  document.addEventListener("keydown", popoverKeyHandler);
  setTimeout(() => document.addEventListener("click", popoverCloser), 0);
}

const _hasVal = v => v !== null && v !== undefined;

// The readings this row actually carries, in the order they are shown. There is
// no separate manual field on the wire: `attainment` IS whichever figure scores,
// so the override is read off it when `attainment_manual` says that is what it is.
function attainmentSources(m) {
  const out = [];
  if (m.attainment_manual && _hasVal(m.attainment)) {
    out.push({ label: "Manual override", value: m.attainment, scoring: true });
  }
  // Raw first, then capped: read top to bottom it says "the KR got this far, and
  // this much of it counts". Raw is only worth a line when the clamps bit.
  const clamped = _hasVal(m.attainment_raw) && _hasVal(m.attainment_computed) &&
    fmtFixed(m.attainment_raw, 2) !== fmtFixed(m.attainment_computed, 2);
  if (clamped) {
    // Context, not a discrepancy: a cap doing its job is expected, so this line
    // never raises the asterisk — it only explains a row already showing one.
    out.push({
      label: "Raw calculation", value: m.attainment_raw, scoring: false, informational: true,
    });
  }
  if (_hasVal(m.attainment_computed)) {
    out.push({
      label: clamped ? "Capped calculation" : "Calculated",
      value: m.attainment_computed,
      scoring: !m.attainment_manual,
    });
  }
  if (_hasVal(m.attainment_imported)) {
    out.push({ label: "From Excel", value: m.attainment_imported, scoring: false });
  }
  return out;
}

// Compared as displayed, at 2 decimals. An imported file rounded to 2 places
// must not raise a marker on every row through invisible rounding noise.
// Informational lines are excluded: the asterisk means "these readings of the
// same thing disagree", and a capped figure differing from its raw value is the
// cap working as configured, not a disagreement.
function attainmentConflict(m) {
  const shown = attainmentSources(m)
    .filter(s => !s.informational)
    .map(s => fmtFixed(s.value, 2));
  return shown.length > 1 && new Set(shown).size > 1;
}

// The Attain column's slot geometry, shared by metric rows and the total row so
// figures line up down the column. Four slots: mark, figure, asterisk, and the
// editing page's clear-override control. Callers pass real controls or nothing;
// what they omit is held open as an invisible placeholder.
function attainmentSlotsHTML(figure, { color = "none", star = "", numClass = "", title = "" } = {}) {
  return `<span class="att-wrap">` +
    `<span class="status-badge badge-${color}">${semaMark(color)}</span>` +
    `<span class="num att-pct${numClass ? " " + numClass : ""}"${title}>${figure}</span>` +
    (star || `<span class="att-star att-star-empty" aria-hidden="true">*</span>`) +
    `<span class="manual-clear manual-clear-empty" aria-hidden="true">×</span>` +
    `</span>`;
}

function attainmentStarHTML() {
  return '<button class="att-star" data-att-star="1" ' +
    'title="These figures disagree — click to compare">*</button>';
}

function openAttainmentPopover(anchor, m) {
  const rows = attainmentSources(m).map(s =>
    `<div class="att-src${s.scoring ? " att-src-scoring" : ""}">` +
    `<span class="att-src-label">${esc(s.label)}</span>` +
    `<span class="num att-src-val">${fmtScore(s.value)}</span>` +
    `<span class="att-src-note">${s.scoring ? "scoring" : ""}</span>` +
    `</div>`).join("");
  openPopover(anchor, "Attainment sources", rows);
}
