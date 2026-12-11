// The product · year page (/product/{id}/{year}?tab=results|goals&period=Q3):
// Results (today's dashboard; FY adds the quarter-by-quarter view) and Goals
// (the approved version). Product, year and period live in the shared goalz.*
// keys; the tab and scroll in this page's own key (shell.js "goalz.ui:product").
const state = { productId: null, year: 2026, quarter: 2, tab: "results" };
const ui = GoalzShell.ui("product");
rememberPopovers(ui);   // the open popover ("info:<metric id>") survives a refresh
const esc = s => String(s ?? "").replace(/[&<>"']/g, c =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const semaColor = c => (["red", "orange", "grey", "green", "none"].includes(c) ? c : "none");

// Metric ids whose sub-metrics are open, kept across a refresh.
const expanded = new Set(ui.get("expanded", []));
let lastDash = null;          // last payload, so toggling re-renders without a refetch

// Popover primitives and the attainment-source logic live in attainment.js,
// shared with the editing page.

// The headline is whichever figure scores — the manual override when one is
// set, the formula's otherwise. When the row's readings disagree an asterisk
// opens the comparison popover. The colour band always follows the scoring
// value: an imported file never drives the semáforo.
// Three fixed slots — mark, figure, asterisk — so the marks line up down the
// left of the column, the digits line up down the right, and a row that grows
// an asterisk does not shift anything. Empty slots are held open rather than
// omitted, which is what keeps the column a column.
function semaBadge(m) {
  const has = v => v !== null && v !== undefined;
  const scored = has(m.attainment);
  const importedOnly = !scored && has(m.attainment_imported);
  const color = scored ? semaColor(m.attainment_color) : "none";
  const figure = scored ? fmtScore(m.attainment)
    : importedOnly ? fmtScore(m.attainment_imported) : "—";
  return attainmentSlotsHTML(figure, {
    color,
    star: attainmentConflict(m) ? attainmentStarHTML() : "",
    numClass: importedOnly ? "att-imported" : "",
    title: importedOnly
      ? ' title="From the imported file; Goalz-tracker has no target/fact to compute from"' : "",
  });
}

function metricRow(m, g) {
  const tr = document.createElement("tr");
  const q4 = m.year_target_mirrors_q4 ? '<span class="chip-q4">=Q4</span>' : "";
  const linkBadge = m.links.some(l => l.conflict)
    ? `<button class="link-badge" data-pop="links:${m.id}" title="linked target conflict">⚑</button>` : "";
  const caret = m.has_submetrics
    ? `<button class="sub-toggle" aria-expanded="${expanded.has(m.id)}" title="Show sub-metrics">${expanded.has(m.id) ? "▾" : "▸"}</button>`
    : "";
  tr.innerHTML = `
    <td class="spark trend-col"></td>
    <td class="num">${fmtPct(m.weight)}</td>
    <td class="left metric-name">${caret}${esc(m.name)} <span class="score-label">${esc(m.unit || "")}</span></td>
    <td class="num">${fmtVal(m.target)}</td>
    <td class="num result-cell" data-qid="${m.quarter_id}" data-val="${m.result ?? ""}">${fmtVal(m.result)}</td>
    <td class="num attain">${semaBadge(m)}</td>
    <td class="num year-col">${fmtVal(m.year_target)}${q4}</td>
    <td class="benchmark-col">${m.benchmark ? esc(m.benchmark) : "—"}</td>
    <td><button class="info-btn" data-pop="info:${m.id}">(i)</button>${linkBadge}</td>`;

  tr.querySelector(".spark").appendChild(renderSparkline(m.sparkline));
  tr.querySelector(".info-btn").addEventListener("click", e => {
    e.stopPropagation();
    const body = [
      m.methodology ? `<p>${esc(m.methodology)}</p>` : "",
      m.reference_comments ? `<p>${esc(m.reference_comments)}</p>` : "",
      sourceFactsHTML(m, g),
    ].join("") || "<p class='score-label'>No methodology recorded.</p>";
    openPopover(e.target, esc(m.name), body);
  });
  const star = tr.querySelector(".att-star");
  if (star) star.dataset.pop = `att:${m.id}`;
  if (star) star.addEventListener("click", e => {
    e.stopPropagation();
    openAttainmentPopover(e.target, m);
  });
  const lb = tr.querySelector(".link-badge");
  if (lb) lb.addEventListener("click", e => {
    e.stopPropagation();
    const rows = m.links.map(l =>
      `<p>${esc(l.product_name)} · ${esc(l.metric_name)}: target ${fmtVal(l.target)} ${l.conflict ? "⚑" : ""}</p>`).join("");
    openPopover(e.target, "Linked metrics", rows);
  });

  const cell = tr.querySelector(".result-cell");
  if (m.quarter_id != null) {
    cell.classList.add("editable");
    cell.tabIndex = 0;
    cell.setAttribute("role", "button");
    cell.setAttribute("aria-label", `Edit result: ${m.name}`);
    cell.addEventListener("click", () => startEdit(cell));
    cell.addEventListener("keydown", e => {
      if ((e.key === "Enter" || e.key === " ") && !cell.querySelector("input")) {
        e.preventDefault();
        startEdit(cell);
      }
    });
  }
  const tog = tr.querySelector(".sub-toggle");
  if (tog) tog.addEventListener("click", e => {
    e.stopPropagation();
    if (expanded.has(m.id)) expanded.delete(m.id); else expanded.add(m.id);
    ui.set("expanded", [...expanded]);
    render(lastDash);
  });
  return tr;
}

// Goals-system export details, shown under the methodology in the (i) popover.
function sourceFactsHTML(m, g) {
  const has = v => v !== null && v !== undefined && v !== "";
  const lines = [];
  if (g && has(g.description)) lines.push(`Goal description: ${esc(g.description)}`);
  const KR_TYPE = { binary: "binary (done / not done)", metric: "metric", kpi: "KPI (scored on its own min / max scale)",
                    development: "development", adaptation: "adaptation" };
  if (has(m.kr_type)) lines.push(`KR type: ${esc(KR_TYPE[m.kr_type] || m.kr_type)}`);
  if (has(m.start_value)) lines.push(`Baseline: ${esc(fmtVal(m.start_value))}`);
  if (has(m.result_date)) lines.push(`Fact date: ${esc(ddmmyyyy(m.result_date))}`);
  if (g && has(g.source_progress)) {
    lines.push(`Goals system progress (goal): ${esc(fmtFixed(g.source_progress))} %`);
  }
  return lines.map(l => `<p>${l}</p>`).join("");
}

function submetricRow(s) {
  const tr = document.createElement("tr");
  tr.className = "submetric-row";
  tr.innerHTML =
    `<td class="trend-col"></td>` +
    `<td class="left submetric-name">${esc(s.name)}</td>` +
    `<td class="num"></td>` +
    `<td class="num">${fmtVal(s.target)}</td>` +
    `<td class="num">${fmtVal(s.value)}</td>` +
    `<td class="num"></td><td class="num"></td><td class="num"></td><td></td>`;
  return tr;
}

function startEdit(cell) {
  if (cell.querySelector("input")) return;
  const cur = cell.dataset.val;
  cell.textContent = "";
  const input = document.createElement("input");
  input.className = "result-input num"; input.value = cur;
  cell.appendChild(input); input.focus(); input.select();
  let cancelled = false;
  const commit = async () => {
    if (cancelled) return;
    const val = parseNum(input.value);
    if (Number.isNaN(val)) {
      cell.textContent = fmtVal(cell.dataset.val === "" ? null : Number(cell.dataset.val));
      return;
    }
    await patchQuarter(Number(cell.dataset.qid), { result_value: val });
    await load();
  };
  input.addEventListener("blur", commit);
  input.addEventListener("keydown", e => {
    if (e.key === "Enter") input.blur();
    if (e.key === "Escape") {
      cancelled = true;
      input.removeEventListener("blur", commit);
      cell.textContent = fmtVal(cell.dataset.val === "" ? null : Number(cell.dataset.val));
    }
  });
}

async function load() {
  closePopovers(false);
  syncUrl();
  lastDash = await getDashboard(state.productId, state.year, state.quarter);
  render(lastDash);
  renderGoals(lastDash);
  renderTimeline();
  reopenPopover();
}

function syncUrl() {
  const url = productUrl(state.productId, state.year, { tab: state.tab, period: state.quarter });
  if (location.pathname + location.search !== url) history.replaceState(null, "", url);
}

function showTab(tab) {
  state.tab = tab === "goals" ? "goals" : "results";
  ui.set("tab", state.tab);
  document.querySelectorAll("#tabs [data-tab]").forEach(b => {
    b.setAttribute("aria-selected", String(b.dataset.tab === state.tab));
  });
  document.querySelectorAll("[data-tab-panel]").forEach(p => {
    p.hidden = p.dataset.tabPanel !== state.tab;
  });
  syncUrl();
}

// FY only: the former timeline page, every metric quarter by quarter.
async function renderTimeline() {
  const box = document.getElementById("fy-timeline");
  box.hidden = state.quarter !== 0;
  if (state.quarter !== 0) return;
  const data = await getTimeline(state.productId, state.year).catch(() => null);
  const body = document.getElementById("tl-rows");
  body.innerHTML = "";
  if (!data) return;
  const cell = p => {
    const shown = p.is_fact ? p.result : p.target;
    if (shown === null || shown === undefined) return `<td class="num gnum tl-cell tl-blank">—</td>`;
    return `<td class="num gnum tl-cell ${p.is_fact ? "tl-fact" : "tl-plan"}">${p.is_fact ? "" : "~"}${fmtVal(shown)}</td>`;
  };
  data.metrics.forEach(m => {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td class="left metric-name">${esc(m.name)}` +
      `${m.unit ? ` <span class="score-label">${esc(m.unit)}</span>` : ""}` +
      `${m.inverted ? ' <span class="score-label" title="Lower is better">↓</span>' : ""}</td>` +
      m.quarters.map(cell).join("") + cell(m.year).replace("tl-cell", "tl-cell grp-end") +
      `<td class="gnum tl-bench">${esc(m.benchmark || "—")}</td>`;
    body.appendChild(tr);
  });
}

// Goals tab: the version the scores use, its targets, methodology and rules.
function renderGoals(d) {
  const box = document.getElementById("goals-tab");
  const a = d.approval;
  const period = PERIOD_LABEL(state.quarter);
  const head = [];
  if (a) {
    const p = a.period || {};
    const n = (p.plan || "").replace(/^P/, "");
    head.push(p.plan
      ? (p.draft
        ? `<p class="validator invalid">${period}: DRAFT — goals version ${esc(n)} (${esc(p.plan)}) is not signed</p>`
        : `<p class="validator">${period}: Approved version ${esc(p.plan)} · ✓ signed ${esc(ddmmyyyy(p.signed_date))}</p>`)
      : `<p class="validator">${period}: no goals in the approved version</p>`);
    head.push(`<p class="validator">Scoring rules: ${esc(d.rules_note || "default rules")}</p>`);
    head.push(`<p class="score-label edit-hint">These goals come from the product's goal workbook; ` +
      `this tab shows the approved version only. Earlier versions, what changed between them and ` +
      `the readiness checklist are kept with the workbook by the goal owner` +
      `${d.product && d.product.cpo_name ? ` (${esc(d.product.cpo_name)})` : ""}.</p>`);
  } else {
    head.push(`<p class="score-label edit-hint">Goals entered in the app (not from the goal workbook): ` +
      `no signed version to show. Scored with the default rules.</p>`);
  }
  const rows = [];
  d.groups.forEach(g => {
    rows.push(`<tr class="group-start"><td class="left goal-name" colspan="6">${esc(g.name)}` +
      ` <span class="score-label">${fmtPct(g.weight)}</span></td></tr>`);
    g.metrics.forEach(m => {
      const limits = [
        m.attainment_cap !== null && m.attainment_cap !== undefined ? `cap ${fmtFixed(m.attainment_cap, 0)} %` : "",
        m.attainment_floor !== null && m.attainment_floor !== undefined ? `floor ${fmtFixed(m.attainment_floor, 0)} %` : "",
      ].filter(Boolean).join(" · ");
      rows.push(`<tr><td class="left metric-name">${esc(m.name)}` +
        `${m.unit ? ` <span class="score-label">${esc(m.unit)}</span>` : ""}</td>` +
        `<td class="num">${fmtPct(m.weight)}</td><td class="num">${fmtVal(m.target)}</td>` +
        `<td class="left">${m.inverted ? "lower is better" : "higher is better"}</td>` +
        `<td class="left">${esc(limits)}${m.include_in_semaforo ? "" : (limits ? " · " : "") + "not in semáforo"}</td>` +
        `<td class="left goals-method">${esc(m.methodology || "")}</td></tr>`);
    });
  });
  box.innerHTML = head.join("") +
    `<table class="metrics goals-table"><thead><tr><th class="left">Goal / metric</th><th>Weight</th>` +
    `<th>Target</th><th class="left">Direction</th><th class="left">Limits</th><th class="left">Methodology</th>` +
    `</tr></thead><tbody>${rows.join("")}</tbody></table>`;
}

// Product name and CPO are editable in place. The name lives in the product
// <select>, so renaming swaps the picker for a text field and swaps it back;
// the CPO is a plain span and edits directly. Both go through the same narrow
// endpoint, which sends name and cpo_name together and leaves sort_order alone.
async function saveProductIdentity(name, cpoName) {
  await setProductIdentity(state.productId, name, cpoName);
  const opt = document.querySelector(`#product option[value="${state.productId}"]`);
  if (opt) opt.textContent = name;
  await load();
}

function renderProductIdentity(product) {
  const cpo = document.getElementById("cpo");
  const current = product.cpo_name || "";
  cpo.textContent = current || "— set CPO —";
  cpo.onclick = () => startNameEdit(
    cpo, current, v => saveProductIdentity(product.name, v), { allowEmpty: true },
  );

  const sel = document.getElementById("product");
  const nameSpan = document.getElementById("product-name-edit");
  document.getElementById("product-rename").onclick = () => {
    sel.hidden = true;
    nameSpan.hidden = false;
    startNameEdit(nameSpan, product.name, async v => {
      await saveProductIdentity(v, product.cpo_name || "");
      nameSpan.hidden = true;
      sel.hidden = false;
    });
    // Escape/blur restores the picker even when nothing was saved.
    nameSpan.querySelector("input").addEventListener("blur", () => setTimeout(() => {
      nameSpan.hidden = true;
      sel.hidden = false;
    }, 0));
  };
}

// One semáforo tile: the coloured mark and the figure are written into separate
// elements. The figures are a transitional aid — both readings print the same
// number by construction — so when they go, only the figure line here goes.
function renderSemaforo(markId, figureId, color, value) {
  const band = semaColor(color);
  const mark = document.getElementById(markId);
  mark.textContent = SEMA_MARK[band] || "";
  mark.parentElement.className = `score-value sema-${band}`;
  document.getElementById(figureId).textContent =
    value === null || value === undefined ? "—" : fmtScore(value);
}

// Weighted lines with a result (or a manual attainment) against all weighted lines.
// Missing results score 0 %, so an incomplete period would read as a red failure.
function resultsEntered(d) {
  const rows = (d.groups || []).flatMap(g => g.metrics).filter(m => m.weight > 0);
  const has = v => v !== null && v !== undefined;
  return [rows.filter(m => has(m.result) || m.attainment_manual).length, rows.length];
}

function render(d) {
  document.getElementById("weighted").textContent = fmtScore(d.weighted_result);
  const [entered, expected] = resultsEntered(d);
  const partial = expected > 0 && entered < expected;
  // Same rule as the kit pages: no band on an incomplete period, and a note says why.
  renderSemaforo("semaforo-obj-mark", "semaforo-obj", partial ? null : d.semaforo_color_obj, d.semaforo_result_obj);
  renderSemaforo("semaforo-kr-mark", "semaforo-kr", partial ? null : d.semaforo_color, d.semaforo_result);
  // The two headlines share one figure; when their marks differ, say why instead of
  // letting "● 102 %" next to "■ 102 %" read as a contradiction.
  const sr = document.getElementById("sema-rule");
  sr.hidden = partial || semaColor(d.semaforo_color_obj) === semaColor(d.semaforo_color);
  sr.textContent = sr.hidden ? "" : "Same figure, two marks: Semáforo-O bands each objective, Semáforo-KR each key result; each mark follows the share of weight in each band (20 % rule).";
  const pn = document.getElementById("partial");
  pn.hidden = !partial;
  pn.textContent = partial
    ? `${entered} of ${expected} results entered; the missing ones count as 0 % until they arrive, so the scores are not final.`
    : "";
  const v = document.getElementById("validator");
  v.textContent = `Σ weight ${fmtFixed(d.weight_sum)}%${d.weights_valid ? " ✓" : ""}`;
  v.className = d.weights_valid ? "validator" : "validator invalid";
  // Weighted key results with no target score 0%, so say why the score is low
  // rather than letting missing setup read as poor performance.
  const u = document.getElementById("unscored");
  u.hidden = !d.unscored_count;
  if (d.unscored_count) {
    u.textContent = `⚑ ${d.unscored_count} KR${d.unscored_count > 1 ? "s" : ""} unscored` +
      ` (${fmtFixed(d.unscored_weight_share * 100)}% of weight)`;
    u.className = "validator invalid";
  }
  renderProductIdentity(d.product);
  renderApproval(d);
  renderQuarters();

  const body = document.getElementById("rows");
  body.innerHTML = "";
  d.groups.forEach(g => {
    // Each metric row is optionally followed by its expanded sub-metric rows;
    // the goal column spans all of them. There is no separate subtotal row — the
    // goal weight and attainment sit in the goal cell on the left instead.
    const rows = [];
    g.metrics.forEach(m => {
      rows.push(metricRow(m, g));
      if (m.has_submetrics && expanded.has(m.id)) {
        m.submetrics.forEach(s => rows.push(submetricRow(s)));
      }
    });
    const goalCell = document.createElement("td");
    goalCell.className = "left goal-col";
    // The objective's own band — the unit Semáforo-O counts. The backend sends
    // "none" where no band applies, including for RUN, whose key results are
    // counted individually; a dot there would assert a colour the headline
    // distribution never uses.
    const goalBand = semaColor(g.semaforo_color);
    const goalDot = goalBand === "none" ? "" :
      `<span class="goal-dot dot-${goalBand}" title="This objective's semáforo band: ${SEMA_WORD[goalBand]}">${SEMA_MARK[goalBand]}</span>`;
    goalCell.innerHTML =
      `<div class="goal-name">${esc(g.name)}</div>` +
      `<div class="goal-stats">` +
        `<span class="goal-weight" title="Sum of this objective's metric weights">${fmtPct(g.weight)}</span>` +
        goalDot +
        `<span class="goal-subtotal" title="Weighted attainment of this objective">${fmtScore(g.subtotal)}</span>` +
      `</div>`;
    if (rows.length) {
      goalCell.rowSpan = rows.length;
      rows[0].classList.add("group-start");
      rows[0].prepend(goalCell);
      rows.forEach(tr => body.appendChild(tr));
    } else {
      // A goal with no metrics still needs one row to host the goal cell.
      const empty = document.createElement("tr");
      empty.className = "group-start";
      goalCell.rowSpan = 1;
      const pad = document.createElement("td"); pad.colSpan = 9;
      empty.append(goalCell, pad);
      body.appendChild(empty);
    }
  });

  const total = document.createElement("tr");
  total.className = "total-row";
  total.innerHTML =
    `<td class="goal-col"></td><td class="trend-col"></td>` +
    `<td class="num">${fmtPct(d.weight_sum)}</td><td class="left">Total</td>` +
    // Target and result have no total; the weighted result sits in the Attain
    // column proper, in the same slots as the rows above it, so it lines up.
    `<td colspan="2"></td>` +
    `<td class="num attain">${attainmentSlotsHTML(fmtScore(d.weighted_result))}</td>` +
    `<td colspan="3"></td>`;
  body.appendChild(total);
}

// Kit products: which goals version this period shows, signed or DRAFT, and the
// product's scoring rules. Other products show nothing here.
function ddmmyyyy(iso) {
  if (!iso || iso.length !== 10) return iso || "";
  const [y, m, d] = iso.split("-");
  return `${d}.${m}.${y}`;
}

function renderApproval(d) {
  const box = document.getElementById("approval");
  const rules = document.getElementById("rules-note");
  const a = d.approval;
  box.hidden = !a;
  rules.hidden = !d.rules_note;
  if (a) {
    const p = a.period || {};
    const n = (p.plan || "").replace(/^P/, "");
    if (a.source === "export" && p.plan) {
      box.textContent = p.draft ? "DRAFT — goals not approved in the goals system"
        : "Goals approved in the goals system";
      box.className = p.draft ? "validator invalid" : "validator";
    } else if (!p.plan) {
      box.textContent = "No goals for this period in the approved version";
      box.className = "validator";
    } else if (p.draft) {
      box.textContent = `DRAFT — goals version ${n} (${p.plan}) is not signed`;
      box.className = "validator invalid";
    } else {
      box.textContent = `Approved goals version ${n} (${p.plan}) · ✓ signed ${ddmmyyyy(p.signed_date)}`;
      box.className = "validator";
    }
  }
  if (d.rules_note) {
    rules.textContent = `Scoring rules: ${d.rules_note}${d.grade ? ` · grade ${d.grade}` : ""}`;
  }
}

function renderQuarters() {
  const box = document.getElementById("quarters");
  box.innerHTML = "";
  // Q1–Q4 plus FY (the Full-Year period, internally quarter 0).
  [1, 2, 3, 4, 0].forEach(q => {
    const b = document.createElement("button");
    b.className = "num" + (q === state.quarter ? " active" : "");
    const label = q === 0 ? "FY" : `Q${q}`;
    // Approval marks only for kit products (approval is null otherwise), so a
    // product without kit approval never reads "DRAFT" by mistake.
    const periods = lastDash && lastDash.approval ? lastDash.approval.periods || {} : {};
    const p = periods[label];
    const mark = !p || !p.plan ? "" : p.draft ? " DRAFT" : " ✓";
    b.textContent = label + mark;
    b.setAttribute("aria-pressed", String(q === state.quarter));
    if (p && p.plan) {
      const fromExport = lastDash.approval.source === "export";
      b.title = p.draft ? (fromExport ? "These goals are not approved in the goals system"
        : "These goals are a draft (not signed)")
        : (fromExport ? "Goals approved in the goals system" : `Signed goals ${p.plan}`);
    }
    b.addEventListener("click", () => {
      state.quarter = q; goalzState.save(state); renderQuarters(); load();
    });
    box.appendChild(b);
  });
}

async function init() {
  const products = await getProducts();
  const sel = document.getElementById("product");
  products.forEach(p => {
    const o = document.createElement("option");
    o.value = p.id; o.textContent = p.name; sel.appendChild(o);
  });
  // Restore the last-used product/year/quarter; fall back to the first product
  // when the remembered one no longer exists.
  const saved = goalzState.read({ productId: products[0].id, year: state.year, quarter: state.quarter });
  state.productId = products.some(p => p.id === saved.productId) ? saved.productId : products[0].id;
  state.year = saved.year;
  state.quarter = [0, 1, 2, 3, 4].includes(saved.quarter) ? saved.quarter : state.quarter;
  goalzState.save(state);
  const tabParam = new URLSearchParams(location.search).get("tab");
  document.querySelectorAll("#tabs [data-tab]").forEach(b => {
    b.addEventListener("click", () => showTab(b.dataset.tab));
  });
  showTab(tabParam || ui.get("tab", "results"));
  sel.value = state.productId;
  sel.addEventListener("change", () => {
    state.productId = Number(sel.value); goalzState.save(state); load();
  });
  const setYear = () => (document.getElementById("year").textContent = state.year);
  document.getElementById("year-dec").addEventListener("click", () => {
    state.year--; goalzState.save(state); setYear(); load();
  });
  document.getElementById("year-inc").addEventListener("click", () => {
    state.year++; goalzState.save(state); setYear(); load();
  });
  setYear(); renderQuarters(); load();
}
init();
