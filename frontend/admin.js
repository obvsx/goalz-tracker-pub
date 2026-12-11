// Setup page: manage arch-goals and metrics. Arch-goals are a compact editable
// list; metrics are a full period grid (Q1–Q4 + Year) with a weight and a target
// box per period. Weights should sum to 100% within each period — the footer row
// shows each period's running total (warn, never block). Quarter weight/target
// write to metric_quarter (a row is created on first edit); the annual weight and
// target live on the metric itself.
const st = { productId: null, year: 2026, grid: null };

// A single editable number box. commit(value|null) persists; then we refresh so
// the period totals in the footer re-tally.
function gridCell(current, commit) {
  const td = document.createElement("td");
  td.className = "num gnum";
  const input = document.createElement("input");
  input.className = "cell-input";
  input.value = current ?? "";
  input.placeholder = "—";
  input.addEventListener("change", async () => {
    const val = parseNum(input.value);
    if (Number.isNaN(val)) { refresh(); return; }
    await commit(val);
    refresh();
  });
  td.appendChild(input);
  return td;
}

// A faint, non-editable "%" after a weight box, shown only when the cell holds a
// value (an empty cell stays a bare "—", no stray percent sign). The input keeps
// a plain number so editing is clean.
function pctSuffix(td, value) {
  if (value === null || value === undefined || value === "") return td;
  td.classList.add("wpct");
  const s = document.createElement("span");
  s.className = "pct-suffix"; s.textContent = "%";
  td.appendChild(s);
  return td;
}

function weightCell(m, qi) {
  const p = m.quarters[qi];
  return pctSuffix(gridCell(p.weight, async val => {
    if (p.quarter_id != null) await patchQuarter(p.quarter_id, { weight: val });
    else await adminCreate("quarter", { metric_id: m.id, quarter: qi + 1, weight: val });
  }), p.weight);
}

function targetCell(m, qi) {
  const p = m.quarters[qi];
  const td = gridCell(p.target, async val => {
    if (p.quarter_id != null) await patchQuarter(p.quarter_id, { target_value: val });
    else await adminCreate("quarter", { metric_id: m.id, quarter: qi + 1, target_value: val });
  });
  td.classList.add("tcell");
  return td;
}

// One benchmark per metric, shared across every period (Q1–Q4 + FY). A free-form
// text note (not limited to digits), patched through the same annual endpoint as
// year weight/target.
function benchmarkCell(m) {
  const td = document.createElement("td");
  td.className = "gnum tcell grp-end bench-cell";
  const input = document.createElement("input");
  input.className = "cell-input";
  input.value = m.benchmark ?? "";
  input.placeholder = "—";
  input.title = m.benchmark || "Benchmark";
  input.addEventListener("change", async () => {
    const v = input.value.trim();
    input.title = v || "Benchmark";
    await setMetricYear(m.id, { benchmark: v || null });
    refresh();
  });
  td.appendChild(input);
  return td;
}

function metricRow(m) {
  const tr = document.createElement("tr");

  const nameTd = document.createElement("td");
  nameTd.className = "left";
  const name = document.createElement("input");
  name.className = "cell-input";
  name.value = m.name;
  name.setAttribute("aria-label", "Metric name");
  name.addEventListener("change", () =>
    setMetricName(m.id, name.value.trim() || m.name).then(refresh));
  nameTd.appendChild(name);
  if (m.unit) {
    const u = document.createElement("span");
    u.className = "score-label"; u.textContent = " " + m.unit;
    nameTd.appendChild(u);
  }

  const yearW = pctSuffix(
    gridCell(m.year_weight, val => setMetricYear(m.id, { year_weight: val })), m.year_weight);
  yearW.classList.add("grp-end");
  const yearT = gridCell(m.year_target, val => setMetricYear(m.id, { year_target: val }));
  yearT.classList.add("tcell");
  if (m.year_target_mirrors_q4) {
    yearT.querySelector("input").placeholder = "=Q4";
    yearT.querySelector("input").disabled = true;
  }

  const actions = document.createElement("td");
  const del = document.createElement("button");
  del.className = "del-btn"; del.title = "Delete metric"; del.textContent = "×";
  del.addEventListener("click", () => {
    if (!confirm(`Delete metric “${m.name}”? This removes all its quarters.`)) return;
    adminDelete("metric", m.id).then(refresh);
  });
  actions.appendChild(del);

  tr.append(
    nameTd,
    weightCell(m, 0), weightCell(m, 1), weightCell(m, 2), weightCell(m, 3), yearW,
    targetCell(m, 0), targetCell(m, 1), targetCell(m, 2), targetCell(m, 3), yearT,
    benchmarkCell(m),
    actions,
  );
  return tr;
}

async function addMetric(goalId) {
  const name = prompt("New metric name:");
  if (!name || !name.trim()) return;
  await adminCreate("metric",
    { product_id: st.productId, arch_goal_id: goalId, year: st.year, name: name.trim() });
  refresh();
}

function goalEditRow(g, index) {
  const row = document.createElement("div");
  row.className = "goal-edit-row";

  const idx = document.createElement("span");
  idx.className = "goal-idx"; idx.textContent = index + 1;

  const name = document.createElement("input");
  name.className = "name-input";
  name.value = g.name;
  name.setAttribute("aria-label", "Arch-goal name");
  name.addEventListener("change", () =>
    setArchGoalName(g.id, name.value.trim() || g.name).then(refresh));

  const del = document.createElement("button");
  del.className = "del-btn"; del.title = "Delete arch-goal"; del.textContent = "×";
  del.addEventListener("click", () => {
    if (!confirm(`Delete arch-goal “${g.name}” and all its metrics?`)) return;
    adminDelete("arch-goal", g.id).then(refresh);
  });

  row.append(idx, name, del);
  return row;
}

// Per-period weight totals across every metric of every goal. A period is
// "on target" when its weights sum to 100% (within a rounding tolerance).
function renderSums(grid) {
  const metrics = grid.goals.flatMap(g => g.metrics);
  const sums = { 0: 0, 1: 0, 2: 0, 3: 0, year: 0 };
  metrics.forEach(m => {
    [0, 1, 2, 3].forEach(qi => { sums[qi] += m.quarters[qi].weight || 0; });
    sums.year += m.year_weight || 0;
  });
  document.querySelectorAll(".sum-cell").forEach(td => {
    const key = td.dataset.sum === "year" ? "year" : Number(td.dataset.sum);
    const total = sums[key];
    // Three states: an untouched period is neutral (not an error), a complete
    // period is green, and only a period carrying weights that miss 100 is red.
    const empty = total === 0;
    const ok = Math.abs(total - 100) < 0.05;
    const stateCls = empty ? " neutral" : ok ? " ok" : " invalid";
    td.className = "num gnum sum-cell" + (td.dataset.sum === "year" ? " grp-end" : "") + stateCls;
    // Header already says "Weight %", so the sum stays compact (no % suffix).
    td.textContent = empty ? "—" : fmtFixed(total) + (ok ? " ✓" : "");
  });
}

async function refresh() {
  const grid = await getGrid(st.productId, st.year).catch(() => null);
  st.grid = grid;
  const goalsBox = document.getElementById("goals");
  const metricsBox = document.getElementById("metrics");
  goalsBox.innerHTML = ""; metricsBox.innerHTML = "";
  if (!grid) return;

  grid.goals.forEach((g, i) => goalsBox.appendChild(goalEditRow(g, i)));

  grid.goals.forEach(g => {
    const rows = g.metrics.map(metricRow);
    // Trailing "+ metric" row so even an empty goal can gain a metric.
    const addRow = document.createElement("tr");
    const addCell = document.createElement("td");
    addCell.colSpan = 13; addCell.className = "left";
    const addBtn = document.createElement("button");
    addBtn.className = "tool-btn tool-btn-sm"; addBtn.textContent = "+ metric";
    addBtn.addEventListener("click", () => addMetric(g.id));
    addCell.appendChild(addBtn);
    addRow.appendChild(addCell);
    rows.push(addRow);

    const goalCell = document.createElement("td");
    goalCell.className = "left goal-col";
    goalCell.rowSpan = rows.length;
    goalCell.textContent = g.name;
    rows[0].classList.add("group-start");
    rows[0].prepend(goalCell);
    rows.forEach(r => metricsBox.appendChild(r));
  });

  renderSums(grid);
}

async function init() {
  const products = await getProducts();
  const sel = document.getElementById("product");
  products.forEach(p => {
    const o = document.createElement("option"); o.value = p.id; o.textContent = p.name;
    sel.appendChild(o);
  });
  // Restore the shared product/year selection (quarter is unused on this page).
  const saved = goalzState.read({ productId: products[0].id, year: st.year, quarter: 0 });
  st.productId = products.some(p => p.id === saved.productId) ? saved.productId : products[0].id;
  st.year = saved.year;
  sel.value = st.productId;
  document.getElementById("year").value = st.year;
  sel.addEventListener("change", () => {
    st.productId = Number(sel.value); goalzState.save(st); refresh();
  });
  document.getElementById("year").addEventListener("change", e => {
    st.year = Number(e.target.value); goalzState.save(st); refresh();
  });
  document.getElementById("add-goal").addEventListener("click", () =>
    adminCreate("arch-goal", { product_id: st.productId, year: st.year, name: "New goal" }).then(refresh));
  refresh();
}
init();
