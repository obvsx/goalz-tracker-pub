// Import page: one file can carry many products, so it is three steps —
// map books to products, review the diff, then apply. The parsed payload lives
// here in the browser between steps; the server keeps no state.
const st = {
  books: [],        // parsed books, exactly as returned by analyze
  products: [],     // existing products, for the "map to existing" picker
  decisions: {},    // group_key -> {action, product_id, year, name, cpo_name}
  preview: null,
};

const esc = s => String(s ?? "").replace(/[&<>"']/g, c =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;" }[c]));

// PERIOD_LABEL comes from shell.js (loaded first on every page).

function show(id, visible) {
  document.getElementById(id).hidden = !visible;
}

function setError(message) {
  const el = document.getElementById("dz-error");
  el.textContent = message || "";
  el.hidden = !message;
}

function setHint(text) {
  document.getElementById("step-hint").textContent = text;
}

// --- step 1: books -------------------------------------------------------

// Weights are validated per period, so a book gets one badge per period: it can
// be balanced in Q2 and short in Q3, and hiding that behind one number would
// misreport it.
function weightBadges(book) {
  return Object.entries(book.weight_sums).map(([period, sum]) => {
    const ok = sum !== null && Math.abs(Number(sum) - 100) <= 0.05;
    return `<span class="wsum ${ok ? "wsum-ok" : "wsum-bad"}">` +
      `${PERIOD_LABEL(period)} ${fmtFixed(sum, 2)}</span>`;
  }).join(" ");
}

function countMetrics(book) {
  return book.goals.reduce((n, g) => n + g.metrics.length, 0);
}

function targetCell(book) {
  const d = st.decisions[book.group_key];
  const options = st.products.map(p =>
    `<option value="${p.id}"${d.action === "map" && d.product_id === p.id ? " selected" : ""}>` +
    `${esc(p.name)}</option>`).join("");
  const draftTick = book.draft && book.kind !== "kit"
    ? `<label class="kit-tick"><input type="checkbox" class="accept-draft" ` +
      `data-key="${esc(book.group_key)}"${d.accept_draft ? " checked" : ""}> ` +
      `import the draft (not approved in the goals system)</label>` : "";
  return `
    <select class="num act" data-key="${esc(book.group_key)}">
      <option value="create"${d.action === "create" ? " selected" : ""}>Create new product</option>
      <option value="map"${d.action === "map" ? " selected" : ""}>Map to existing…</option>
      <option value="skip"${d.action === "skip" ? " selected" : ""}>Skip</option>
    </select>
    <select class="num pid" data-key="${esc(book.group_key)}"${d.action === "map" ? "" : " hidden"}>
      ${options}
    </select>
    <input class="result-input newname" data-key="${esc(book.group_key)}"
           value="${esc(d.name)}"${d.action === "create" ? "" : " hidden"} />
    ${d.action === "map" ? '<div class="score-label edit-hint">Its name and CPO stay as they are.</div>' : ""}
    ${draftTick}`;
}

// Why the "Goes to" column suggests what it does. A similar name is only offered:
// the row stays on "create" until the user presses "use it".
const WHY = {
  remembered: "✓ you chose this before",
  name: "same product name",
  cpo: "same CPO name",
  similar: "≈ similar name, confirm",
};

function whyCell(book) {
  const s = book.suggestion || {};
  const text = WHY[s.basis] || "nothing matches";
  const useIt = s.basis === "similar" && s.candidate_id
    ? ` <button type="button" class="tool-btn tool-btn-sm use-it" data-key="${esc(book.group_key)}" ` +
      `data-pid="${s.candidate_id}">use ${esc(s.candidate_name)}</button>` : "";
  return `<span class="imp-meta">${esc(text)}</span>${useIt}`;
}

function groupCell(book) {
  const periods = (book.periods || []).map(p => PERIOD_LABEL(String(p))).join(", ");
  const lines = [`<b>${esc(book.suggested_name)}</b>`];
  if (book.grouped_by === "person") lines.push('<div class="imp-meta">no product name</div>');
  if (book.grouped_by === "owner" && book.source_key) {
    lines.push(`<div class="score-label">participant code ${esc(book.source_key)}</div>`);
  }
  if (book.kind === "kit") lines.push(`<div class="score-label">goal workbook · ${esc(kitState(book))}</div>`);
  lines.push(`<div class="imp-meta">${countMetrics(book)} KRs · ${esc(periods)} · ${esc(book.year || "")}` +
    `${book.draft && book.kind !== "kit" ? " · DRAFT" : ""}</div>`);
  return lines.join("");
}

function renderBooks() {
  const body = document.getElementById("books");
  body.innerHTML = "";
  st.books.forEach(book => {
    const d = st.decisions[book.group_key];
    const tr = document.createElement("tr");
    tr.dataset.key = book.group_key;
    if (d.action === "skip") tr.className = "row-skipped";
    tr.innerHTML = `
      <td class="left">${groupCell(book)}</td>
      <td class="left">${esc(book.cpo_name || "—")}</td>
      <td><input class="result-input yr" data-key="${esc(book.group_key)}"
                 value="${d.year}" style="width:64px" /></td>
      <td class="left">${weightBadges(book)}</td>
      <td class="num">${book.goals.length}</td>
      <td class="num">${countMetrics(book)}</td>
      <td class="left">${targetCell(book)}</td>
      <td class="left">${whyCell(book)}</td>`;
    body.appendChild(tr);

    if (book.warnings.length) {
      const warn = document.createElement("tr");
      warn.innerHTML = `<td colspan="8" class="left book-warning">` +
        book.warnings.map(w => `<div>⚑ ${esc(w)}</div>`).join("") + `</td>`;
      body.appendChild(warn);
    }
  });
  wireBookInputs();
}

function wireBookInputs() {
  document.querySelectorAll("#books .act").forEach(sel => {
    sel.addEventListener("change", () => {
      st.decisions[sel.dataset.key].action = sel.value;
      saveState();
      renderBooks();
    });
  });
  document.querySelectorAll("#books .pid").forEach(sel => {
    sel.addEventListener("change", () => {
      st.decisions[sel.dataset.key].product_id = Number(sel.value);
      saveState();
    });
  });
  document.querySelectorAll("#books .newname").forEach(input => {
    input.addEventListener("change", () => {
      st.decisions[input.dataset.key].name = input.value.trim();
      saveState();
    });
  });
  document.querySelectorAll("#books .accept-draft").forEach(box => {
    box.addEventListener("change", () => {
      st.decisions[box.dataset.key].accept_draft = box.checked;
      saveState();
    });
  });
  document.querySelectorAll("#books .use-it").forEach(btn => {
    btn.addEventListener("click", () => {
      const d = st.decisions[btn.dataset.key];
      d.action = "map"; d.product_id = Number(btn.dataset.pid);
      saveState();
      renderBooks();
    });
  });
  document.querySelectorAll("#books .yr").forEach(input => {
    input.addEventListener("change", () => {
      const year = Number(input.value);
      if (Number.isInteger(year) && year > 1990 && year < 2200) {
        st.decisions[input.dataset.key].year = year;
        saveState();
      } else {
        input.value = st.decisions[input.dataset.key].year;
      }
    });
  });
}

function defaultDecision(book) {
  const suggested = book.suggestion.product_id;
  return {
    action: suggested ? "map" : "create",
    product_id: suggested || (st.products[0] || {}).id || null,
    year: book.year || new Date().getFullYear(),
    name: book.suggested_name || "",
    cpo_name: book.cpo_name || "",
    accept_draft: false,
  };
}

// --- step 2: review ------------------------------------------------------

// One change, shown like the kit's compare page: the old value struck through,
// the new one marked, and ▲ ▼ when a number went up or down (DESIGN.md --chg-*).
function changeLine(c) {
  const none = v => v === null || v === undefined || v === "";
  const isNum = v => typeof v === "number";
  let body;
  if (none(c.from)) {
    body = `<ins class="tc tc-added">${esc(c.to)}</ins>`;
  } else if (none(c.to)) {
    body = `<del class="tc tc-del">${esc(c.from)}</del>`;
  } else if (isNum(c.from) && isNum(c.to)) {
    const up = c.to > c.from;
    body = `<del class="tc tc-old">${esc(fmtVal(c.from))}</del> <span class="nw">` +
      `<ins class="tc tc-${up ? "up" : "down"}">${esc(fmtVal(c.to))}</ins>` +
      `<span class="tc-arrow" aria-label="${up ? "up" : "down"}">${up ? "▲" : "▼"}</span></span>`;
  } else {
    body = `<del class="tc tc-old">${esc(c.from)}</del> <ins class="tc tc-text">${esc(c.to)}</ins>`;
  }
  return `<div class="chg"><span class="chg-field">${esc(c.field)}</span> ${body}</div>`;
}

function metricBlock(m) {
  const flags = [
    m.direction_recognized ? "" : "scale not recognized — assuming standard",
    ...(m.conflicts || []).map(c => `rows disagree on ${c.field}`),
  ].filter(Boolean);
  return `
    <div class="rev-metric rev-${m.status}">
      <div class="rev-metric-head">
        <span class="rev-status rev-badge-${m.status}">${m.status}</span>
        <b>${esc(m.name)}</b>
        <span class="score-label">${esc(m.source_goal)}</span>
      </div>
      ${flags.map(f => `<div class="score-label rev-flag">⚑ ${esc(f)}</div>`).join("")}
      ${(m.changes || []).map(changeLine).join("")}
    </div>`;
}

function kitState(book) {
  const a = book.approval || {};
  if (a.approved && !a.draft) return `approved ${a.plan || ""}`.trim();
  return "DRAFT";
}

// Goal workbook snapshots: approval, rules, drafts and corrections, and the
// explicit tick a draft needs before it can be applied.
function kitBlock(entry) {
  const k = entry.kit;
  if (!k) return "";
  const d = st.decisions[entry.group_key];
  const lines = [`<div><b>${esc(k.approval)}</b></div>`];
  lines.push(`<div class="score-label">Scoring rules: ${esc(k.rules)}</div>`);
  if (k.rules_diff) {
    lines.push(changeLine({ field: "scoring rules", from: k.rules_diff.from, to: k.rules_diff.to }));
  }
  if (k.draft_periods.length) {
    lines.push(`<div class="book-warning">DRAFT for ${esc(k.draft_periods.join(", "))}: ` +
      `these goals are not signed; the dashboard will mark those periods DRAFT.</div>`);
  }
  k.corrections.forEach(c => lines.push(`<div class="book-warning">⚑ ${esc(c)}</div>`));
  if (k.older_approval) lines.push(`<div class="book-warning">⚑ ${esc(k.older_approval)}</div>`);
  if (k.draft) {
    lines.push(`<label class="kit-tick"><input type="checkbox" class="accept-draft" ` +
      `data-key="${esc(entry.group_key)}"${d.accept_draft ? " checked" : ""}> ` +
      `import the draft (not signed)</label>`);
  }
  return `<div class="rev-kit">${lines.join("")}</div>`;
}

function bookPanel(entry) {
  const book = st.books.find(b => b.group_key === entry.group_key);
  const c = entry.counts;
  const title = entry.action === "create"
    ? `${esc(book.suggested_name)} → new product`
    : `${esc(book.suggested_name)} → ${esc(productName(entry.product_id))}`;
  const orphans = entry.orphans.length ? `
    <div class="rev-orphans">
      <div class="score-label">${entry.kit
        ? "Not in the approved goals — kept with history:"
        : "Not in the file — left untouched, still carrying weight:"}</div>
      ${entry.orphans.map(o =>
        `<div class="chg"><span class="chg-field">${esc(o.goal)}</span> ` +
        `${esc(o.name)} <span class="score-label">${esc(o.note || o.periods.join(", "))}</span></div>`).join("")}
    </div>` : "";
  return `
    <details class="rev-book" data-key="${esc(entry.group_key)}"${closedBooks().has(entry.group_key) ? "" : " open"}>
      <summary>
        <b>${title}</b> · ${entry.year}
        <span class="score-label">
          ${c.new} new · ${c.changed} changed · ${c.unchanged} unchanged · ${c.orphan} orphaned
        </span>
      </summary>
      ${entry.repoint ? `<div class="book-warning">⚑ ${esc(entry.repoint)}</div>` : ""}
      ${kitBlock(entry)}
      ${entry.goals.map(g => `
        <div class="rev-goal">
          <div class="rev-goal-head">${esc(g.name)}
            <span class="score-label">${g.status}</span>
            ${g.is_run && g.source_names.length > 1
              ? `<span class="score-label">collapsed from: ${g.source_names.map(esc).join(", ")}</span>`
              : ""}
          </div>
          ${g.metrics.map(metricBlock).join("")}
        </div>`).join("")}
      ${orphans}
    </details>`;
}

function productName(id) {
  const p = st.products.find(x => x.id === id);
  return p ? p.name : `#${id}`;
}

function renderReview() {
  document.getElementById("review").innerHTML =
    st.preview.books.length
      ? st.preview.books.map(bookPanel).join("")
      : '<p class="score-label edit-hint">Every book is skipped — nothing to apply.</p>';
  document.querySelectorAll("#review .accept-draft").forEach(box => {
    box.addEventListener("change", () => {
      st.decisions[box.dataset.key].accept_draft = box.checked;
      saveState();
    });
  });
  document.querySelectorAll("#review details.rev-book").forEach(det => {
    det.addEventListener("toggle", () => {
      const closed = closedBooks();
      if (det.open) closed.delete(det.dataset.key); else closed.add(det.dataset.key);
      st.closed = [...closed];
      saveState();
    });
  });
}

// --- step 3: applied -----------------------------------------------------

function renderResult(applied) {
  const box = document.getElementById("result");
  box.innerHTML = applied.books.map(b => `
    <div class="rev-book">
      <b>${esc(b.product_name)}</b> · ${b.year}
      <span class="score-label">
        ${b.goals_created} goal(s) created · ${b.metrics_created} metric(s) created ·
        ${b.metrics_updated} updated · ${b.quarters_written} period value(s) written
      </span>
      ${(b.notes || []).map(n => `<div class="score-label">${esc(n)}</div>`).join("")}
      <div><a href="${GOALZ_BASE}/product/${Number(b.product_id)}/${Number(b.year)}" class="go-dash">Open its dashboard →</a></div>
    </div>`).join("") ||
    '<p class="score-label edit-hint">Nothing was written.</p>';
}

// --- remembering the page across a refresh -------------------------------
// Choices (step, decisions, closed review sections) go to localStorage under one
// key; the analysed file itself (books, products, preview) to sessionStorage, so
// a refresh keeps the work while a new browser session starts clean.
const STATE_KEY = "goalz.import";
const DATA_KEY = "goalz.import.data";

function closedBooks() {
  return new Set(st.closed || []);
}

function saveState() {
  try {
    localStorage.setItem(STATE_KEY, JSON.stringify({
      step: st.step || "books", decisions: st.decisions, closed: st.closed || [],
      scroll: Math.round(window.scrollY),
    }));
    sessionStorage.setItem(DATA_KEY, JSON.stringify({
      books: st.books, products: st.products, preview: st.preview, file: st.file || null,
      result: st.result || null,
    }));
  } catch (e) { /* storage full or blocked: the page still works, it just forgets */ }
}

function clearState() {
  try { localStorage.removeItem(STATE_KEY); sessionStorage.removeItem(DATA_KEY); } catch (e) { /* ignore */ }
}

function restoreState() {
  let saved, data;
  try {
    saved = JSON.parse(localStorage.getItem(STATE_KEY) || "null");
    data = JSON.parse(sessionStorage.getItem(DATA_KEY) || "null");
  } catch (e) { return; }
  if (!saved || !data || !Array.isArray(data.books) || !data.books.length) return;
  st.books = data.books; st.products = data.products || []; st.preview = data.preview;
  st.file = data.file; st.result = data.result; st.closed = saved.closed || [];
  st.decisions = {};
  st.books.forEach(b => {
    st.decisions[b.group_key] = { ...defaultDecision(b), ...((saved.decisions || {})[b.group_key] || {}) };
  });
  st.step = saved.step || "books";
  if (st.file) {
    const chip = document.getElementById("file-chip");
    chip.hidden = false;
    chip.querySelector(".fc-name").textContent = st.file.name;
    chip.querySelector(".fc-size").textContent = `${st.file.kb} KB`;
  }
  if (st.step === "result" && st.result) {
    renderResult(st.result);
    show("result-section", true);
    return;
  }
  renderBooks();
  show("books-section", true);
  setHint(`${st.books.length} book(s) found — nothing written yet`);
  if (st.step === "review" && st.preview) {
    renderReview();
    show("review-section", true);
    setHint("Reviewing — still nothing written");
  }
  if (saved.scroll) window.scrollTo(0, saved.scroll);
}

// The scroll position is part of the page state: saved shortly after scrolling stops.
let scrollTimer = null;
window.addEventListener("scroll", () => {
  clearTimeout(scrollTimer);
  scrollTimer = setTimeout(() => { if (st.books.length) saveState(); }, 150);
}, { passive: true });

// --- wiring --------------------------------------------------------------

function decisionList() {
  return st.books.map(b => ({ group_key: b.group_key, ...st.decisions[b.group_key] }));
}

async function setFile(file) {
  const chip = document.getElementById("file-chip");
  setError("");
  if (!file) {
    chip.hidden = true;
    st.books = []; st.preview = null; st.step = "books"; st.file = null; st.result = null;
    clearState();
    show("books-section", false); show("review-section", false);
    show("result-section", false);
    setHint("");
    return;
  }
  chip.hidden = false;
  chip.querySelector(".fc-name").textContent = file.name;
  chip.querySelector(".fc-size").textContent = `${Math.round(file.size / 1024)} KB`;
  try {
    const body = await importAnalyze(file);
    st.books = body.books;
    st.products = body.products;
    st.decisions = {};
    st.books.forEach(b => { st.decisions[b.group_key] = defaultDecision(b); });
    st.step = "books"; st.preview = null; st.result = null; st.closed = [];
    st.file = { name: file.name, kb: Math.round(file.size / 1024) };
    saveState();
    renderBooks();
    show("books-section", true);
    show("review-section", false);
    show("result-section", false);
    setHint(`${st.books.length} book(s) found — nothing written yet`);
  } catch (err) {
    setError(err.message);
    show("books-section", false);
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

function init() {
  wireDropzone();

  document.getElementById("bulk-map").addEventListener("click", () => {
    st.books.forEach(b => {
      const d = st.decisions[b.group_key];
      if (b.suggestion.product_id) {  // never a "similar" suggestion: it has no product_id
        d.action = "map"; d.product_id = b.suggestion.product_id;
      }
    });
    saveState();
    renderBooks();
  });
  document.getElementById("bulk-skip").addEventListener("click", () => {
    st.books.forEach(b => { st.decisions[b.group_key].action = "skip"; });
    saveState();
    renderBooks();
  });

  document.getElementById("to-review").addEventListener("click", async () => {
    setError("");
    try {
      st.preview = await importPreview(st.books, decisionList());
      st.step = "review";
      saveState();
      renderReview();
      show("review-section", true);
      setHint("Reviewing — still nothing written");
      document.getElementById("review-section").scrollIntoView({ behavior: "smooth" });
    } catch (err) {
      setError(err.message);
    }
  });

  document.getElementById("back-to-books").addEventListener("click", () => {
    st.step = "books";
    saveState();
    show("review-section", false);
    setHint(`${st.books.length} book(s) found — nothing written yet`);
  });

  document.getElementById("apply").addEventListener("click", async () => {
    setError("");
    const button = document.getElementById("apply");
    button.disabled = true;
    try {
      const applied = await importApply(st.books, decisionList());
      st.step = "result"; st.result = applied;
      saveState();
      renderResult(applied);
      show("result-section", true);
      show("review-section", false);
      show("books-section", false);
      setHint("Applied");
    } catch (err) {
      setError(err.message);
    } finally {
      button.disabled = false;
    }
  });

  restoreState();
}

init();
