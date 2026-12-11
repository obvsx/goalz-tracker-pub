// Evaluate page: read attainment out of an exported .xlsx rather than out of the
// database. The file is parsed on the backend (openpyxl) and comes back already
// shaped like the dashboard — objectives with their key results underneath — so
// this module only picks the file, posts it, and renders the answer. Nothing
// here is persisted: the page is a calculator, not an editor.
const esc = s => String(s ?? "").replace(/[&<>"']/g, c =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const st = { productId: null, year: 2026, quarter: 1, file: null, data: null };

// KRs opted out of the attainment, keyed by the export's "ID КР" — stable across
// exports, so the same exclusions still apply to next quarter's file without
// being re-picked by hand.
//
// Ticking a box does not move the numbers: `pending` holds what the checkboxes
// currently say, `applied` holds what the figures on screen were computed from,
// and Recalculate closes the gap. Picking several KRs then seeing the result
// once beats watching every total lurch on each click.
const excluded = {
  key: "goalz.evalExcluded",
  applied: new Set(JSON.parse(localStorage.getItem("goalz.evalExcluded") || "[]")),
  pending: null,  // initialized from `applied` below
  has(id) { return this.applied.has(String(id)); },
  isPending(id) { return this.pending.has(String(id)); },
  stage(id, include) {
    if (include) this.pending.delete(String(id)); else this.pending.add(String(id));
  },
  dirty() {
    return this.pending.size !== this.applied.size ||
      [...this.pending].some(id => !this.applied.has(id));
  },
  apply() {
    this.applied = new Set(this.pending);
    localStorage.setItem(this.key, JSON.stringify([...this.applied]));
  },
};
excluded.pending = new Set(excluded.applied);

// Attainment indicator for this page: the shared semáforo rhombus in the band
// colour, followed by the number. Every page uses the one glyph, so colour
// alone carries the status.
// Same bands as scoring.semaforo_color on the backend. Duplicated rather than
// fetched because the page rescores locally every time Recalculate is pressed.
function colorFor(att) {
  if (att === null || att === undefined) return "none";
  if (att <= 0.85) return "red";
  if (att < 0.98) return "orange";
  if (att < 1.15) return "grey";
  return "green";
}

function dotBadge(color, att) {
  if (att === null || att === undefined) return "—";
  const c = ["red", "orange", "grey", "green"].includes(color) ? color : "none";
  return `<span class="dot-badge dot-${c}" aria-hidden="true">${SEMA_MARK[c] || ""}</span>` +
    `<span class="num att-pct">${fmtFixed(att, 2)}</span>`;
}

const fmtSize = bytes => bytes < 1024 * 1024
  ? `${Math.round(bytes / 1024)} KB`
  : `${(bytes / (1024 * 1024)).toFixed(1)} MB`;

function showError(msg) {
  const p = document.getElementById("dz-error");
  p.textContent = msg || "";
  p.hidden = !msg;
}

function renderFile() {
  const chip = document.getElementById("file-chip");
  const drop = document.getElementById("drop");
  if (!st.file) {
    chip.hidden = true;
    drop.hidden = false;
    return;
  }
  chip.querySelector(".fc-name").textContent = st.file.name;
  chip.querySelector(".fc-size").textContent = fmtSize(st.file.size);
  chip.hidden = false;
  drop.hidden = true;
}

function setFile(file) {
  if (file && !file.name.toLowerCase().endsWith(".xlsx")) {
    showError(`${file.name} is not an .xlsx file.`);
    return;
  }
  showError("");
  st.file = file || null;
  renderFile();
  if (!file) {
    cache.clear();
    render(null);
    return;
  }
  evaluate();
}

// Weighted average of attainment over key results, with weights renormalized
// over exactly the rows passed in — which is what makes an opt-out meaningful:
// drop a KR and the rest absorbs its share instead of the total falling short.
// Each row carries its own weight, so this works for one objective's KRs or for
// the whole book (where the weight is objective × KR).
function rollup(krs) {
  let total = 0, wsum = 0;
  krs.forEach(kr => {
    if (kr.attainment === null || kr.attainment === undefined || kr.weight === null) return;
    total += kr.weight * kr.attainment;
    wsum += kr.weight;
  });
  return wsum ? total / wsum : null;
}

const included = krs => krs.filter(kr => !excluded.has(kr.id));

// Every KR across every objective, weighted for the book as a whole: an
// objective's share of the year times the KR's share of that objective.
function bookKrs(data) {
  return data.objectives.flatMap(o => (o.key_results || []).map(kr => ({
    ...kr,
    weight: kr.weight === null || o.weight === null ? null : (o.weight / 100) * kr.weight,
  })));
}

// What each KR is actually worth once exclusions are taken into account: its
// absolute share of the whole book (objective × KR), renormalized so the
// included rows sum to 100%. An excluded row is worth nothing and says so.
function weightShares(book) {
  const kept = included(book).filter(kr => kr.weight !== null);
  const total = kept.reduce((s, kr) => s + kr.weight, 0);
  const shares = new Map();
  book.forEach(kr => shares.set(
    kr.id,
    excluded.has(kr.id) || kr.weight === null || !total ? null : (kr.weight / total) * 100,
  ));
  return shares;
}

// Headline colour, following scoring.overall_semaforo_color: a colour holding
// 20% or more of total weight claims the light, worst first — so material risk
// surfaces even when most of the book is green.
function overallColor(krs) {
  const scored = krs.filter(kr =>
    kr.weight !== null && kr.attainment !== null && kr.attainment !== undefined);
  const total = scored.reduce((s, kr) => s + kr.weight, 0);
  if (!total) return "none";
  const share = color => scored
    .filter(kr => colorFor(kr.attainment) === color)
    .reduce((s, kr) => s + kr.weight, 0) / total;
  return ["red", "orange", "green"].find(c => share(c) >= 0.20) || "grey";
}

// Semáforo-O: the same key results, banded one level up. Each objective gets a
// colour from its own rolled-up attainment, and those objectives — not the key
// results — form the distribution. Banding an average is not the same as
// averaging the bands, so this can disagree with the KR reading; the figures
// cannot, since grouping never changes a weighted mean.
//
// RUN is exempt. It is the bucket unrelated KPI lines are collapsed into rather
// than a real objective, so averaging it would bury a failing line; its key
// results enter individually at their own weights.
function objectiveUnits(data) {
  const raw = [];
  data.objectives.forEach(o => {
    const krs = included((o.key_results || []).map(kr => ({
      ...kr,
      weight: kr.weight === null || o.weight === null ? null : (o.weight / 100) * kr.weight,
    }))).filter(kr => kr.weight !== null && kr.weight !== 0
      && kr.attainment !== null && kr.attainment !== undefined);
    if (!krs.length) return;
    if ((o.name || "").trim().toUpperCase() === "RUN") {
      krs.forEach(kr => raw.push({ weight: kr.weight, attainment: kr.attainment }));
      return;
    }
    const weight = krs.reduce((s, kr) => s + kr.weight, 0);
    if (weight) raw.push({ weight, attainment: rollup(krs) });
  });
  // Normalized so the units sum to 100%, as on the dashboard.
  const total = raw.reduce((s, u) => s + u.weight, 0);
  return total ? raw.map(u => ({ ...u, weight: (u.weight / total) * 100 })) : [];
}

const unitsTotal = units => units.reduce((s, u) => s + u.weight, 0);

function unitsFigure(units) {
  const total = unitsTotal(units);
  return total ? units.reduce((s, u) => s + u.weight * u.attainment, 0) / total : null;
}

function unitsColor(units) {
  const total = unitsTotal(units);
  if (!total) return "none";
  const share = c => units
    .filter(u => colorFor(u.attainment) === c)
    .reduce((s, u) => s + u.weight, 0) / total;
  return ["red", "orange", "green"].find(c => share(c) >= 0.20) || "grey";
}

// One semáforo tile. Mark and figure are separate elements so the transitional
// figures can be dropped later without touching anything else.
function renderSemaforo(markId, figureId, color, value) {
  const mark = document.getElementById(markId);
  mark.textContent = semaMark(color);
  mark.parentElement.className = `score-value sema-${color}`;
  document.getElementById(figureId).textContent =
    value === null || value === undefined ? "—" : fmtFixed(value);
}

// Headline trio, mirroring the dashboard: "Weighted" is the whole book as the
// file reports it; the two semáforos are the same average over only what is
// still opted in, coloured by the distribution rule rather than by their own band.
function renderScores(data) {
  const all = bookKrs(data);
  const kept = included(all);
  const weighted = rollup(all);
  document.getElementById("weighted").textContent =
    weighted === null ? "—" : fmtFixed(weighted);
  const units = objectiveUnits(data);
  renderSemaforo("semaforo-obj-mark", "semaforo-obj", unitsColor(units), unitsFigure(units));
  renderSemaforo("semaforo-kr-mark", "semaforo-kr", overallColor(kept), rollup(kept));
}

// One key-result row. Target, result and weight are whatever the export carried;
// the attainment is its "Прогресс КР". The checkbox stages an opt-out — the row
// greys out immediately so the intent is visible, but the figures stay put until
// Recalculate.
function keyResultRow(kr, share) {
  const tr = document.createElement("tr");
  if (excluded.has(kr.id)) tr.className = "kr-excluded";
  tr.innerHTML =
    `<td class="left metric-name">${esc(kr.name)}` +
    `<span class="score-label"> ${esc(kr.unit || "")}${kr.inverted ? " ↓" : ""}</span></td>` +
    `<td class="num">${fmtVal(kr.target)}</td>` +
    `<td class="num">${fmtVal(kr.result)}</td>` +
    `<td class="num" title="Share of total weight after exclusions">` +
    `${share === null || share === undefined ? "—" : fmtPct(share)}</td>` +
    `<td class="num attain">${dotBadge(colorFor(kr.attainment), kr.attainment)}</td>` +
    `<td class="sem-col"><input type="checkbox" class="sem-box"` +
    `${excluded.isPending(kr.id) ? "" : " checked"}` +
    ` aria-label="Include ${esc(kr.name)} in attainment" /></td>`;
  tr.querySelector(".sem-box").addEventListener("change", e => {
    excluded.stage(kr.id, e.target.checked);
    tr.classList.toggle("kr-staged", excluded.isPending(kr.id) !== excluded.has(kr.id));
    renderRecalc();
  });
  return tr;
}

// The Recalculate button only has work to do while the checkboxes and the
// figures disagree; otherwise it says so and sits disabled.
function renderRecalc() {
  const btn = document.getElementById("recalc");
  const dirty = excluded.dirty();
  btn.disabled = !dirty || !st.data;
  btn.textContent = dirty ? "Recalculate" : "Recalculated";
}

// Objectives own a left-hand spine spanning their key results, exactly as on the
// dashboard, with the objective-level attainment sitting in that spine cell.
function render(data) {
  st.data = data;
  const body = document.getElementById("rows");
  const empty = document.getElementById("empty");
  const note = document.getElementById("excluded-note");
  body.innerHTML = "";
  if (!data || !data.objectives || !data.objectives.length) {
    empty.hidden = false;
    note.hidden = true;
    return;
  }
  empty.hidden = true;
  const book = bookKrs(data);
  const off = book.filter(kr => excluded.has(kr.id)).length;
  note.textContent = off ? `${off} of ${book.length} key results excluded` : "";
  const shown = weightShares(book);
  renderScores(data);
  renderRecalc();

  data.objectives.forEach(o => {
    const krs = o.key_results || [];
    const rows = krs.map(kr => keyResultRow(kr, shown.get(kr.id)));
    const goalCell = document.createElement("td");
    goalCell.className = "left goal-col";
    // The objective's own attainment, over the key results still included, and
    // its share of the book after the same renormalization.
    const att = rollup(included(krs));
    const weight = krs.reduce((s, kr) => s + (shown.get(kr.id) || 0), 0);
    goalCell.innerHTML =
      `<div class="goal-name">${esc(o.name)}</div>` +
      `<div class="goal-stats">` +
        `<span class="goal-weight" title="Share of total weight after exclusions">` +
        `${fmtPct(weight)}</span>` +
        `<span class="goal-subtotal" title="Attainment of this objective (Прогресс КР)">` +
        `${dotBadge(colorFor(att), att)}</span>` +
      `</div>`;
    if (rows.length) {
      goalCell.rowSpan = rows.length;
      rows[0].classList.add("group-start");
      rows[0].prepend(goalCell);
      rows.forEach(tr => body.appendChild(tr));
    } else {
      // An objective the export gave no key results for still gets its own row,
      // so its headline attainment is not silently dropped.
      const only = document.createElement("tr");
      only.className = "group-start";
      const pad = document.createElement("td"); pad.colSpan = 6;
      only.append(goalCell, pad);
      body.appendChild(only);
    }
  });

  // Totals, so the weights can be eyeballed: after renormalization the included
  // rows must sum to 100%, and anything else is a signal that the export carried
  // weights the page could not read.
  const wsum = [...shown.values()].reduce((s, w) => s + (w || 0), 0);
  const ok = Math.abs(wsum - 100) < 0.05;
  const att = rollup(included(book));
  const total = document.createElement("tr");
  total.className = "total-row";
  total.innerHTML =
    `<td class="goal-col"></td><td class="left">Total</td>` +
    `<td></td><td></td>` +
    `<td class="num sum-cell ${ok ? "ok" : "invalid"}"` +
    ` title="Included weights, renormalized">${fmtPct(wsum)}${ok ? " ✓" : ""}</td>` +
    `<td class="num attain">${dotBadge(colorFor(att), att)}</td><td></td>`;
  body.appendChild(total);
}

// A refresh should not cost you the upload. The workbook itself is kept — as a
// data URL, so it can be re-posted when the period changes — alongside the last
// result, and both come back on load. Anything too big for localStorage keeps
// its result only, and asks for the file again if the period moves.
const cache = {
  key: "goalz.evalFile",
  limit: 2 * 1024 * 1024,
  async save(file, data) {
    const body = { name: file.name, size: file.size, data, url: null };
    if (file.size <= this.limit) {
      body.url = await new Promise(resolve => {
        const r = new FileReader();
        r.onload = () => resolve(r.result);
        r.onerror = () => resolve(null);
        r.readAsDataURL(file);
      });
    }
    try {
      localStorage.setItem(this.key, JSON.stringify(body));
    } catch {
      this.clear();  // over quota: better no cache than a half-written one
    }
  },
  async load() {
    const body = JSON.parse(localStorage.getItem(this.key) || "null");
    if (!body) return null;
    if (!body.url) return { file: null, ...body };
    const blob = await fetch(body.url).then(r => r.blob()).catch(() => null);
    return { ...body, file: blob ? new File([blob], body.name) : null };
  },
  clear() { localStorage.removeItem(this.key); },
};

async function evaluate() {
  if (!st.file) {
    showError(st.data ? "Re-upload the file to evaluate a different period." : "");
    return;
  }
  try {
    const data = await postEvaluate(st.file, st.productId, st.year, st.quarter);
    excluded.pending = new Set(excluded.applied);  // a fresh parse starts settled
    render(data);
    cache.save(st.file, data);
  } catch (e) {
    showError(e.message);
    render(null);
  }
}

function wireDropzone() {
  const drop = document.getElementById("drop");
  const input = document.getElementById("file");
  drop.addEventListener("click", () => input.click());
  drop.addEventListener("keydown", e => {
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); input.click(); }
  });
  input.addEventListener("change", () => setFile(input.files[0]));
  ["dragenter", "dragover"].forEach(ev => drop.addEventListener(ev, e => {
    e.preventDefault(); drop.classList.add("dz-over");
  }));
  ["dragleave", "drop"].forEach(ev => drop.addEventListener(ev, e => {
    e.preventDefault(); drop.classList.remove("dz-over");
  }));
  drop.addEventListener("drop", e => setFile(e.dataTransfer.files[0]));
  document.querySelector(".fc-clear").addEventListener("click", () => {
    input.value = "";
    setFile(null);
  });
}

async function init() {
  const products = await getProducts();
  const sel = document.getElementById("product");
  products.forEach(p => {
    const o = document.createElement("option"); o.value = p.id; o.textContent = p.name;
    sel.appendChild(o);
  });
  // Same shared product/year/period selection as every other page.
  const saved = goalzState.read({ productId: products[0].id, year: st.year, quarter: st.quarter });
  st.productId = products.some(p => p.id === saved.productId) ? saved.productId : products[0].id;
  st.year = saved.year;
  st.quarter = [0, 1, 2, 3, 4].includes(saved.quarter) ? saved.quarter : st.quarter;
  sel.value = st.productId;
  document.getElementById("year").value = st.year;
  document.getElementById("period").value = st.quarter;
  document.getElementById("cpo").textContent =
    (products.find(p => p.id === st.productId) || {}).cpo_name || "";

  sel.addEventListener("change", () => {
    st.productId = Number(sel.value); goalzState.save(st);
    document.getElementById("cpo").textContent =
      (products.find(p => p.id === st.productId) || {}).cpo_name || "";
    evaluate();
  });
  document.getElementById("year").addEventListener("change", e => {
    st.year = Number(e.target.value); goalzState.save(st); evaluate();
  });
  document.getElementById("period").addEventListener("change", e => {
    st.quarter = Number(e.target.value); goalzState.save(st); evaluate();
  });
  document.getElementById("recalc").addEventListener("click", () => {
    excluded.apply();
    render(st.data);
  });
  wireDropzone();

  // Restore the last upload, so a refresh picks up where the page left off.
  const held = await cache.load();
  if (held) {
    st.file = held.file;
    if (held.file) renderFile();
    render(held.data);
  } else {
    renderRecalc();
  }
}
init();
