// Timeline page: every metric against every period at once (Q1–Q4 + Year),
// read-only. A period shows the fact once a result is filled in, and falls back
// to the plan (target) until then — so the row reads left-to-right as "what
// happened, then what we still intend". No weights, no arch-goal spine: this is
// the tracking view, not the composition view (that lives on /admin).
const st = { productId: null, year: 2026 };

const PERIODS = ["0", "1", "2", "3", "year"];

// One value cell. Facts carry the metric's real ink; plans are muted and marked
// with a leading "~" so a glance separates recorded from intended.
function valueCell(period, unit) {
  const td = document.createElement("td");
  td.className = "num gnum tl-cell";
  const fact = period.is_fact;
  const shown = fact ? period.result : period.target;
  td.classList.add(fact ? "tl-fact" : "tl-plan");
  if (shown === null || shown === undefined) {
    td.classList.add("tl-blank");
    td.textContent = "—";
    return td;
  }
  td.textContent = (fact ? "" : "~") + fmtVal(shown);
  // The other number is still worth having, just not worth a column: a fact cell
  // reveals its plan on hover, and vice versa.
  const other = fact ? period.target : period.result;
  const label = fact ? "plan" : "fact";
  td.title = other === null || other === undefined
    ? (fact ? "fact (no plan set)" : "plan · no fact yet")
    : `${fact ? "fact" : "plan"} ${fmtVal(shown)}${unit ? " " + unit : ""} · ` +
      `${label} ${fmtVal(other)}${unit ? " " + unit : ""}`;
  return td;
}

function metricRow(m) {
  const tr = document.createElement("tr");

  const nameTd = document.createElement("td");
  nameTd.className = "left metric-name";
  nameTd.textContent = m.name;
  if (m.unit) {
    const u = document.createElement("span");
    u.className = "score-label"; u.textContent = " " + m.unit;
    nameTd.appendChild(u);
  }
  if (m.inverted) {
    const inv = document.createElement("span");
    inv.className = "score-label"; inv.textContent = " ↓";
    inv.title = "Lower is better";
    nameTd.appendChild(inv);
  }
  tr.appendChild(nameTd);

  m.quarters.forEach(q => tr.appendChild(valueCell(q, m.unit)));
  const yearTd = valueCell(m.year, m.unit);
  yearTd.classList.add("grp-end");
  tr.appendChild(yearTd);

  const bench = document.createElement("td");
  bench.className = "gnum tl-bench";
  bench.textContent = m.benchmark || "—";
  if (m.benchmark) bench.title = m.benchmark;
  tr.appendChild(bench);

  return tr;
}

// A period with no facts anywhere is still entirely ahead of us — tint the whole
// column so the boundary between the tracked past and the planned rest of the
// year is visible without reading a single number.
function shadePlanColumns(metrics) {
  const anyFact = {
    0: false, 1: false, 2: false, 3: false, year: false,
  };
  metrics.forEach(m => {
    [0, 1, 2, 3].forEach(i => { if (m.quarters[i].is_fact) anyFact[i] = true; });
    if (m.year.is_fact) anyFact.year = true;
  });
  PERIODS.forEach((key, col) => {
    const planOnly = !anyFact[key === "year" ? "year" : Number(key)];
    document.querySelectorAll(
      `.timeline-table thead th[data-period="${key}"]`
    ).forEach(th => th.classList.toggle("tl-col-plan", planOnly));
    document.querySelectorAll(".timeline-table tbody tr").forEach(tr => {
      const td = tr.children[col + 1];  // +1: the metric-name column
      if (td) td.classList.toggle("tl-col-plan", planOnly);
    });
  });
}

async function refresh() {
  const data = await getTimeline(st.productId, st.year).catch(() => null);
  const box = document.getElementById("rows");
  box.innerHTML = "";
  const empty = document.getElementById("empty");
  document.getElementById("cpo").textContent = data ? data.product.cpo_name : "";
  if (!data || !data.metrics.length) {
    empty.hidden = false;
    return;
  }
  empty.hidden = true;
  data.metrics.forEach(m => box.appendChild(metricRow(m)));
  shadePlanColumns(data.metrics);
}

async function init() {
  const products = await getProducts();
  const sel = document.getElementById("product");
  products.forEach(p => {
    const o = document.createElement("option"); o.value = p.id; o.textContent = p.name;
    sel.appendChild(o);
  });
  // Same shared product/year selection as every other page (quarter is unused here).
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
  refresh();
}
init();
