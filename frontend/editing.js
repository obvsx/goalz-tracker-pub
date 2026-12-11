// Editing page: same instrument face as the dashboard, but every value is
// hover-to-edit, and rows/goals can be added or removed. Reads the same
// /api/dashboard payload; writes through the quarter + admin endpoints.
const state = { productId: null, year: 2026, quarter: 2 };
rememberPopovers(GoalzShell.ui("edit"));   // the open popover survives a refresh
const esc = s => String(s ?? "").replace(/[&<>"']/g, c =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const semaColor = c => (["red", "orange", "grey", "green", "none"].includes(c) ? c : "none");

// field -> QuarterPatch / MetricQuarterIn key
const PATCH_KEY = { weight: "weight", target: "target_value", result: "result_value" };
// field -> MetricYearPatch key, used when the FY period (quarter 0) is selected.
const FY_KEY = { weight: "year_weight", target: "year_target", result: "year_result" };

// startNameEdit() lives in format.js — shared with the dashboard header.

function editableName(current, onSave) {
  const span = document.createElement("span");
  span.className = "editable-name";
  span.textContent = current;
  span.title = "Click to rename";
  span.addEventListener("click", () => startNameEdit(span, current, onSave));
  return span;
}

// Attainment cell: shows the badge + value; clicking the value sets a manual
// override (typed as a percent, stored 0–1), and a trailing "*" marks an active override whose click
// offers to remove it (revert to automatic calculation).
// Same three fixed slots as the dashboard — mark, figure, asterisk — plus a
// fourth for the "clear override" control. Every slot is held open even when
// empty, so marks line up down the left, digits down the right, and a row that
// gains an asterisk or a clear button shifts nothing.
function renderAttainCell(td, m) {
  td.innerHTML = "";
  const wrap = document.createElement("span");
  wrap.className = "att-wrap";
  const hasVal = m.attainment !== null && m.attainment !== undefined;

  const color = hasVal ? semaColor(m.attainment_color) : "none";
  const badge = document.createElement("span");
  badge.className = `status-badge badge-${color}`;
  badge.textContent = semaMark(color);
  wrap.appendChild(badge);

  const val = document.createElement("span");
  val.className = "num att-pct" + (m.quarter_id != null || m.is_fy ? " attain-editable" : "");
  val.textContent = hasVal ? fmtScore(m.attainment) : "—";
  if (m.quarter_id != null || m.is_fy) {
    val.title = "Click to set a manual attainment";
    val.addEventListener("click", () => startAttainEdit(val, m));
  }
  wrap.appendChild(val);

  // One asterisk, one meaning: the row's readings disagree. Clicking it opens
  // the comparison rather than editing, so it never collides with the
  // click-to-edit on the figure itself.
  if (attainmentConflict(m)) {
    const star = document.createElement("button");
    star.className = "att-star"; star.textContent = "*";
    star.dataset.pop = `att:${m.id}`;
    star.title = "These figures disagree — click to compare";
    star.addEventListener("click", e => {
      e.stopPropagation();
      openAttainmentPopover(e.target, m);
    });
    wrap.appendChild(star);
  } else {
    const pad = document.createElement("span");
    pad.className = "att-star att-star-empty"; pad.textContent = "*";
    pad.setAttribute("aria-hidden", "true");
    wrap.appendChild(pad);
  }

  const clear = document.createElement("button");
  clear.className = "manual-clear"; clear.textContent = "×";
  if (m.attainment_manual) {
    clear.title = "Manual override — click to remove";
    clear.addEventListener("click", async e => {
      e.stopPropagation();
      if (!confirm("Remove the manual attainment and revert to automatic calculation?")) return;
      await setRowManualAttainment(m, null);
      await load();
    });
  } else {
    clear.className += " manual-clear-empty";
    clear.setAttribute("aria-hidden", "true");
    clear.tabIndex = -1;
  }
  wrap.appendChild(clear);
  td.appendChild(wrap);
}

function startAttainEdit(valSpan, m) {
  if (valSpan.querySelector("input")) return;
  const input = document.createElement("input");
  input.className = "result-input num";
  // Typed as a percent, like it is shown ("95,5" = 95,5 %); stored as a 0–1 fraction.
  input.value = m.attainment_manual && m.attainment != null ? fmtFixed(m.attainment * 100, 2) : "";
  input.placeholder = "%";
  valSpan.textContent = "";
  valSpan.appendChild(input);
  input.focus(); input.select();
  let cancelled = false;
  const commit = async () => {
    if (cancelled) return;
    const pct = parseNum(input.value);
    if (Number.isNaN(pct)) { load(); return; }
    await setRowManualAttainment(m, pct == null ? null : pct / 100);
    await load();
  };
  input.addEventListener("blur", commit);
  input.addEventListener("keydown", e => {
    if (e.key === "Enter") input.blur();
    if (e.key === "Escape") { cancelled = true; input.removeEventListener("blur", commit); load(); }
  });
}

function editCell(m, field) {
  const td = document.createElement("td");
  td.className = "num edit-cell";
  td.dataset.field = field;
  td.dataset.mid = m.id;
  if (m.quarter_id != null) td.dataset.qid = m.quarter_id;
  const raw = m[field];
  td.dataset.val = raw ?? "";
  td.textContent = field === "weight" ? fmtPct(raw) : fmtVal(raw);
  td.addEventListener("click", () => startEdit(td));
  return td;
}

function startEdit(cell) {
  if (cell.querySelector("input")) return;
  const field = cell.dataset.field;
  cell.textContent = "";
  const input = document.createElement("input");
  input.className = "result-input num";
  input.value = cell.dataset.val;
  cell.appendChild(input); input.focus(); input.select();
  let cancelled = false;
  const render = () => {
    const v = cell.dataset.val === "" ? null : Number(cell.dataset.val);
    cell.textContent = field === "weight" ? fmtPct(v) : fmtVal(v);
  };
  const commit = async () => {
    if (cancelled) return;
    const val = parseNum(input.value);
    if (Number.isNaN(val)) { render(); return; }
    if (state.quarter === 0) {
      // FY period: weight/target/result live on the metric, not a quarter row.
      await setMetricYear(Number(cell.dataset.mid), { [FY_KEY[field]]: val });
    } else if (cell.dataset.qid) {
      await patchQuarter(Number(cell.dataset.qid), { [PATCH_KEY[field]]: val });
    } else {
      await adminCreate("quarter", { metric_id: Number(cell.dataset.mid), quarter: state.quarter, [PATCH_KEY[field]]: val });
    }
    await load();
  };
  input.addEventListener("blur", commit);
  input.addEventListener("keydown", e => {
    if (e.key === "Enter") input.blur();
    if (e.key === "Escape") { cancelled = true; input.removeEventListener("blur", commit); render(); }
  });
}

const CLAMP_TITLE = {
  attainment_cap: "Attainment is capped here. Default 1.50.",
  attainment_floor: "Below this, attainment counts as 0. Default 0 — no cut-off.",
};

// Cap and Min are metric-level and stored as percent, but the column sits beside
// Attain, so it shows the 0–1 scale and converts on both sides. Blank means "no
// explicit value" and renders as an em dash — the default lives in the tooltip
// rather than being pre-filled, so an inherited value is never mistaken for a set one.
function clampCell(m, field) {
  const td = document.createElement("td");
  td.className = "num edit-cell clamp-col";
  const norm = m[field] == null ? null : m[field] / 100;
  td.dataset.val = norm == null ? "" : String(norm);
  td.textContent = norm == null ? "—" : fmtFixed(norm, 2);
  td.title = CLAMP_TITLE[field];
  td.addEventListener("click", () => startClampEdit(td, m.id, field));
  return td;
}

function startClampEdit(cell, metricId, field) {
  if (cell.querySelector("input")) return;
  const input = document.createElement("input");
  input.className = "result-input num";
  input.value = cell.dataset.val;
  input.placeholder = field === "attainment_cap" ? "1.50" : "0";
  cell.textContent = "";
  cell.appendChild(input); input.focus(); input.select();
  let cancelled = false;
  const render = () => {
    const v = cell.dataset.val === "" ? null : Number(cell.dataset.val);
    cell.textContent = v == null ? "—" : fmtFixed(v, 2);
  };
  const commit = async () => {
    if (cancelled) return;
    const text = input.value.trim();
    if (text === "") {
      await setMetricClamps(metricId, { [field]: null });
      await load();
      return;
    }
    const val = parseNum(text);
    if (Number.isNaN(val) || val < 0) { render(); return; }
    await setMetricClamps(metricId, { [field]: val * 100 });
    await load();
  };
  input.addEventListener("blur", commit);
  input.addEventListener("keydown", e => {
    if (e.key === "Enter") input.blur();
    if (e.key === "Escape") { cancelled = true; input.removeEventListener("blur", commit); render(); }
  });
}

function metricRow(m) {
  const tr = document.createElement("tr");

  const name = document.createElement("td");
  name.className = "left metric-name";
  // off target is shown by the red ■ band; ⚑ means a data problem to check (DESIGN.md)
  name.appendChild(editableName(m.name, async v => {
    await setMetricName(m.id, v);
    await load();
  }));
  const unit = document.createElement("span");
  unit.className = "score-label"; unit.textContent = " " + (m.unit || "");
  name.appendChild(unit);

  // Methodology: free-text, saved on blur. It feeds no score, so no reload —
  // that keeps the cursor in place while typing across rows.
  const meth = document.createElement("td");
  meth.className = "left meth-cell";
  const methInput = document.createElement("input");
  methInput.className = "cell-input meth-input";
  methInput.value = m.methodology || "";
  methInput.placeholder = "—";
  methInput.title = m.methodology || "Methodology";
  methInput.setAttribute("aria-label", `Methodology: ${m.name}`);
  methInput.addEventListener("change", () => {
    const v = methInput.value.trim();
    methInput.title = v || "Methodology";
    setMetricMethodology(m.id, v || null);
  });
  meth.appendChild(methInput);

  const attain = document.createElement("td");
  attain.className = "num attain";
  renderAttainCell(attain, m);

  const year = document.createElement("td");
  year.className = "num year-col";
  year.innerHTML = fmtVal(m.year_target) +
    (m.year_target_mirrors_q4 ? '<span class="chip-q4">=Q4</span>' : "");

  // Benchmark: one free-form text note per metric (not period-specific), saved on
  // blur via the annual endpoint. It feeds no score, so no reload.
  const bench = document.createElement("td");
  bench.className = "benchmark-col";
  const benchInput = document.createElement("input");
  benchInput.className = "cell-input";
  benchInput.value = m.benchmark ?? "";
  benchInput.placeholder = "—";
  benchInput.title = m.benchmark || "Benchmark";
  benchInput.setAttribute("aria-label", `Benchmark: ${m.name}`);
  benchInput.addEventListener("change", () => {
    const v = benchInput.value.trim();
    benchInput.title = v || "Benchmark";
    setMetricYear(m.id, { benchmark: v || null });
  });
  bench.appendChild(benchInput);

  const sem = document.createElement("td");
  sem.className = "sem-col";
  const box = document.createElement("input");
  box.type = "checkbox"; box.className = "sem-box";
  box.checked = m.include_in_semaforo;
  box.title = m.include_in_semaforo ? "Counted in semáforo" : "Excluded from semáforo";
  box.addEventListener("change", async () => {
    await setMetricSemaforo(m.id, box.checked);
    await load();
  });
  sem.appendChild(box);

  const subChk = document.createElement("td");
  subChk.className = "sem-col";
  const sbox = document.createElement("input");
  sbox.type = "checkbox"; sbox.className = "sem-box";
  sbox.checked = m.has_submetrics;
  sbox.title = "Has sub-metrics";
  sbox.addEventListener("change", async () => {
    await setMetricHasSubmetrics(m.id, sbox.checked);
    await load();
  });
  subChk.appendChild(sbox);

  const invChk = document.createElement("td");
  invChk.className = "sem-col";
  const ibox = document.createElement("input");
  ibox.type = "checkbox"; ibox.className = "sem-box";
  ibox.checked = m.inverted;
  ibox.title = "Inverted scale — attainment = plan ÷ fact";
  ibox.addEventListener("change", async () => {
    await setMetricInverted(m.id, ibox.checked);
    await load();
  });
  invChk.appendChild(ibox);

  const actions = document.createElement("td");
  const del = document.createElement("button");
  del.className = "del-btn"; del.title = "Delete metric"; del.textContent = "×";
  del.addEventListener("click", async () => {
    if (!confirm(`Delete metric “${m.name}”? This removes all its quarters.`)) return;
    await adminDelete("metric", m.id);
    await load();
  });
  actions.appendChild(del);

  tr.append(editCell(m, "weight"), name, meth, editCell(m, "target"),
    editCell(m, "result"), attain, year, bench, sem, subChk, invChk,
    clampCell(m, "attainment_cap"), clampCell(m, "attainment_floor"), actions);
  return tr;
}

function subEditCell(s, field) {
  const td = document.createElement("td");
  td.className = "num edit-cell";
  td.dataset.field = field;
  td.dataset.sid = s.id;
  if (s.quarter_id != null) td.dataset.qid = s.quarter_id;
  td.dataset.val = s[field] ?? "";
  td.textContent = fmtVal(s[field]);
  td.addEventListener("click", () => subStartEdit(td));
  return td;
}

function subStartEdit(cell) {
  if (cell.querySelector("input")) return;
  const field = cell.dataset.field;
  cell.textContent = "";
  const input = document.createElement("input");
  input.className = "result-input num";
  input.value = cell.dataset.val;
  cell.appendChild(input); input.focus(); input.select();
  let cancelled = false;
  const render = () => {
    cell.textContent = fmtVal(cell.dataset.val === "" ? null : Number(cell.dataset.val));
  };
  const commit = async () => {
    if (cancelled) return;
    const val = parseNum(input.value);
    if (Number.isNaN(val)) { render(); return; }
    if (cell.dataset.qid) {
      await patchSubmetricQuarter(Number(cell.dataset.qid), { [field]: val });
    } else {
      await adminCreate("submetric-quarter",
        { sub_metric_id: Number(cell.dataset.sid), quarter: state.quarter, [field]: val });
    }
    await load();
  };
  input.addEventListener("blur", commit);
  input.addEventListener("keydown", e => {
    if (e.key === "Enter") input.blur();
    if (e.key === "Escape") { cancelled = true; input.removeEventListener("blur", commit); render(); }
  });
}

function subMetricRow(m, s) {
  const tr = document.createElement("tr");
  tr.className = "submetric-row";
  const name = document.createElement("td");
  name.className = "left submetric-name"; name.textContent = s.name;
  const meth = document.createElement("td"); meth.className = "left";  // methodology (n/a for sub-metrics)
  const weight = document.createElement("td"); weight.className = "num";
  const attain = document.createElement("td"); attain.className = "num";
  const year = document.createElement("td"); year.className = "num";
  const bench = document.createElement("td"); bench.className = "num";  // benchmark (n/a for sub-metrics)
  const sem = document.createElement("td"); sem.className = "sem-col";
  const subc = document.createElement("td"); subc.className = "sem-col";
  const invc = document.createElement("td"); invc.className = "sem-col";
  const actions = document.createElement("td");
  const del = document.createElement("button");
  del.className = "del-btn"; del.title = "Delete sub-metric"; del.textContent = "×";
  del.addEventListener("click", async () => {
    if (!confirm(`Delete sub-metric “${s.name}”?`)) return;
    await adminDelete("submetric", s.id);
    await load();
  });
  actions.appendChild(del);
  const capPad = document.createElement("td"); capPad.className = "num";
  const minPad = document.createElement("td"); minPad.className = "num";
  tr.append(weight, name, meth, subEditCell(s, "target"), subEditCell(s, "value"),
    attain, year, bench, sem, subc, invc, capPad, minPad, actions);
  return tr;
}

async function addSubmetric(metricId) {
  const name = prompt("New sub-metric name:");
  if (!name || !name.trim()) return;
  const { id } = await adminCreate("submetric", { metric_id: metricId, name: name.trim() });
  await adminCreate("submetric-quarter", { sub_metric_id: id, quarter: state.quarter });
  await load();
}

async function addMetric(goalId) {
  const name = prompt("New metric name:");
  if (!name || !name.trim()) return;
  const { id } = await adminCreate("metric", {
    product_id: state.productId, arch_goal_id: goalId, year: state.year, name: name.trim(),
  });
  // FY (quarter 0) keeps its values on the metric, so it needs no quarter row.
  if (state.quarter !== 0) await adminCreate("quarter", { metric_id: id, quarter: state.quarter });
  await load();
}

// Explicit Save: flush every editable field currently on the interface to the
// DB in one pass. Edits already auto-save on blur; this re-commits the visible
// state as-is (and materializes any not-yet-persisted cells).
async function saveAll() {
  const btn = document.getElementById("save-all");
  const status = document.getElementById("save-status");
  btn.disabled = true;
  status.className = "score-label";
  status.textContent = "Saving…";
  try {
    if (state.quarter === 0) {
      // FY period: flush each metric's annual weight/target/result in one pass.
      const perMetric = {};  // mid -> MetricYearPatch
      document.querySelectorAll("#rows td.edit-cell[data-mid]").forEach(td => {
        const key = FY_KEY[td.dataset.field];
        if (!key) return;
        (perMetric[td.dataset.mid] ??= {})[key] = td.dataset.val === "" ? null : Number(td.dataset.val);
      });
      await Promise.all(Object.entries(perMetric).map(([mid, p]) => setMetricYear(Number(mid), p)));
      await load();
      status.textContent = `Saved ✓ ${new Date().toLocaleTimeString()}`;
      btn.disabled = false;
      return;
    }
    const quarterPatch = {}, quarterCreate = {};  // qid->{key:val} / mid->{key:val}
    document.querySelectorAll("#rows td.edit-cell[data-mid]").forEach(td => {
      const key = PATCH_KEY[td.dataset.field];
      if (!key) return;
      const val = td.dataset.val === "" ? null : Number(td.dataset.val);
      if (td.dataset.qid) (quarterPatch[td.dataset.qid] ??= {})[key] = val;
      else (quarterCreate[td.dataset.mid] ??= {})[key] = val;
    });
    const subPatch = {}, subCreate = {};  // qid->{field:val} / sid->{field:val}
    document.querySelectorAll("#rows td.edit-cell[data-sid]").forEach(td => {
      const val = td.dataset.val === "" ? null : Number(td.dataset.val);
      if (td.dataset.qid) (subPatch[td.dataset.qid] ??= {})[td.dataset.field] = val;
      else (subCreate[td.dataset.sid] ??= {})[td.dataset.field] = val;
    });
    const hasVal = o => Object.values(o).some(v => v !== null);
    const tasks = [];
    for (const [qid, p] of Object.entries(quarterPatch)) tasks.push(patchQuarter(Number(qid), p));
    for (const [mid, p] of Object.entries(quarterCreate))
      if (hasVal(p)) tasks.push(adminCreate("quarter", { metric_id: Number(mid), quarter: state.quarter, ...p }));
    for (const [qid, p] of Object.entries(subPatch)) tasks.push(patchSubmetricQuarter(Number(qid), p));
    for (const [sid, p] of Object.entries(subCreate))
      if (hasVal(p)) tasks.push(adminCreate("submetric-quarter", { sub_metric_id: Number(sid), quarter: state.quarter, ...p }));
    await Promise.all(tasks);
    await load();
    status.textContent = `Saved ✓ ${new Date().toLocaleTimeString()}`;
  } catch (e) {
    status.className = "score-label save-error";
    status.textContent = "Save failed — try again";
  } finally {
    btn.disabled = false;
  }
}

async function load() {
  const d = await getDashboard(state.productId, state.year, state.quarter);
  const v = document.getElementById("validator");
  v.textContent = `Σ weight ${fmtFixed(d.weight_sum)}%${d.weights_valid ? " ✓" : ""}`;
  v.className = d.weights_valid ? "validator" : "validator invalid";
  document.getElementById("cpo").textContent = d.product.cpo_name;

  const body = document.getElementById("rows");
  body.innerHTML = "";
  d.groups.forEach(g => {
    const rows = [];
    g.metrics.forEach(m => {
      rows.push(metricRow(m));
      if (m.has_submetrics) {
        m.submetrics.forEach(s => rows.push(subMetricRow(m, s)));
        const addRow = document.createElement("tr");
        addRow.className = "submetric-row";
        const cell = document.createElement("td");
        cell.colSpan = 14; cell.className = "left submetric-name";
        const b = document.createElement("button");
        b.className = "tool-btn tool-btn-sm"; b.textContent = "+ sub-metric";
        b.addEventListener("click", () => addSubmetric(m.id));
        cell.appendChild(b);
        addRow.appendChild(cell);
        rows.push(addRow);
      }
    });
    // The goal ("objective") cell carries everything for the arch-goal: its
    // editable name, the summed weight, the calculated subtotal attainment, and
    // the "+ metric" button. There is no separate subtotal row anymore.
    const goalCell = document.createElement("td");
    goalCell.className = "left goal-col";
    goalCell.appendChild(editableName(g.name, async v => {
      await setArchGoalName(g.id, v);
      await load();
    }));
    // Weight and attainment share one line, side by side, under the goal name.
    const stats = document.createElement("div");
    stats.className = "goal-stats";
    const gw = document.createElement("span");
    gw.className = "goal-weight";
    gw.textContent = fmtPct(g.weight);
    gw.title = "Sum of this arch-goal's metric weights";
    const gsub = document.createElement("span");
    gsub.className = "goal-subtotal";
    gsub.textContent = fmtScore(g.subtotal);
    gsub.title = "Weighted attainment of this arch-goal";
    stats.append(gw, gsub);
    goalCell.appendChild(stats);
    const addBtn = document.createElement("button");
    addBtn.className = "tool-btn tool-btn-sm goal-add";
    addBtn.textContent = "+ metric";
    addBtn.addEventListener("click", () => addMetric(g.id));
    goalCell.appendChild(addBtn);

    if (rows.length) {
      goalCell.rowSpan = rows.length;
      rows[0].classList.add("group-start");
      rows[0].prepend(goalCell);
      rows.forEach(tr => body.appendChild(tr));
    } else {
      // A goal with no metrics yet still needs one row to host the goal cell so
      // its "+ metric" button stays reachable.
      const empty = document.createElement("tr");
      empty.className = "group-start";
      goalCell.rowSpan = 1;
      const pad = document.createElement("td"); pad.colSpan = 14;
      empty.append(goalCell, pad);
      body.appendChild(empty);
    }
  });

  // Grand total row: the sum of every metric weight across all goals, so weights
  // can be balanced to 100 % at a glance (red until they do), plus the overall
  // weighted result. Mirrors the dashboard's total line.
  const total = document.createElement("tr");
  total.className = "total-row";
  const tGoal = document.createElement("td"); tGoal.className = "goal-col";
  const tWeight = document.createElement("td");
  tWeight.className = "num" + (d.weights_valid ? "" : " invalid");
  tWeight.textContent = fmtPct(d.weight_sum) + (d.weights_valid ? " ✓" : "");
  tWeight.title = "Sum of all metric weights — should be 100 %";
  const tLabel = document.createElement("td");
  tLabel.className = "left"; tLabel.textContent = "Total";
  const tMeth = document.createElement("td");
  // Target and result have no total; the weighted result sits in the Attain
  // column proper, in the same slots as the rows above it, so it lines up.
  const tSkip = document.createElement("td"); tSkip.colSpan = 2;
  const tVal = document.createElement("td");
  tVal.className = "num attain";
  tVal.innerHTML = attainmentSlotsHTML(fmtScore(d.weighted_result));
  const tPad = document.createElement("td"); tPad.colSpan = 8;
  total.append(tGoal, tWeight, tLabel, tMeth, tSkip, tVal, tPad);
  body.appendChild(total);
  reopenPopover();
}

function renderQuarters() {
  const box = document.getElementById("quarters");
  box.innerHTML = "";
  // Q1–Q4 plus FY (the Full-Year period, internally quarter 0).
  [1, 2, 3, 4, 0].forEach(q => {
    const b = document.createElement("button");
    b.className = "num" + (q === state.quarter ? " active" : "");
    b.textContent = q === 0 ? "FY" : `Q${q}`;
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
  const saved = goalzState.read({ productId: products[0].id, year: state.year, quarter: state.quarter });
  state.productId = products.some(p => p.id === saved.productId) ? saved.productId : products[0].id;
  state.year = saved.year;
  state.quarter = [0, 1, 2, 3, 4].includes(saved.quarter) ? saved.quarter : state.quarter;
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
  document.getElementById("save-all").addEventListener("click", saveAll);
  document.getElementById("add-goal").addEventListener("click", async () => {
    const name = prompt("New arch-goal name:");
    if (!name || !name.trim()) return;
    await adminCreate("arch-goal", { product_id: state.productId, year: state.year, name: name.trim() });
    await load();
  });
  setYear(); renderQuarters(); load();
}
init();
