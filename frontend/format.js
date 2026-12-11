// Shared number formatting for Goalz-tracker.
// Russian-style decimals: comma separator, thin-space thousands grouping (ru-RU locale).
// General rule: every value shows at least 4 significant display digits.
//   1 int digit  -> 3 decimals (5 -> "5,000")
//   2 int digits -> 2 decimals (12 -> "12,00")
//   3 int digits -> 1 decimal  (123 -> "123,0")
//   >=4 int digits -> 0 decimals (1234 -> "1 234")

function _decimalsFor(n) {
  const intDigits = Math.max(1, Math.floor(Math.abs(n)).toString().length);
  return Math.min(3, Math.max(0, 4 - intDigits));
}

// Value columns (target / result / year): the min-4-digit rule.
function fmtVal(v) {
  if (v === null || v === undefined || v === "") return "—";
  const n = Number(v);
  if (Number.isNaN(n)) return "—";
  const dec = _decimalsFor(n);
  return n.toLocaleString("ru-RU", { minimumFractionDigits: dec, maximumFractionDigits: dec });
}

// Percent columns (weight / attainment) and the headline scores: fixed 2 decimals.
function fmtFixed(v, decimals = 2) {
  if (v === null || v === undefined || v === "") return "—";
  const n = Number(v);
  if (Number.isNaN(n)) return "—";
  return n.toLocaleString("ru-RU", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
}

// Scores and attainment: a 0–1 fraction (4 decimals from the server) shown as a
// percent with 2 decimals, "95,67 %", the same figure the kit pages show.
function fmtScore(v) {
  if (v === null || v === undefined || v === "") return "—";
  const n = Number(v);
  if (Number.isNaN(n)) return "—";
  return fmtFixed(n * 100, 2) + "\u00a0%";  // no-break space: "%" never wraps alone
}

// Weight columns: one decimal is enough (e.g. "45,0 %"). Used only for weights.
function fmtPct(v) {
  return v === null || v === undefined || v === "" ? "—" : fmtFixed(v, 1) + " %";
}

// Parse a user-typed number tolerant of the ru-RU formatting we display back:
// comma decimals ("12,5") and any-whitespace thousands separators ("1 234").
// \s covers regular, thin, and non-breaking spaces. Empty input -> null;
// anything unparseable -> NaN, which callers guard on to revert the field.
function parseNum(s) {
  if (s === null || s === undefined) return null;
  const t = String(s).trim();
  if (t === "") return null;
  return Number(t.replace(/\s/g, "").replace(",", "."));
}

// Inline text rename, shared by the editing page (metric / arch-goal names) and
// the dashboard header (product name / CPO). Escape cancels; empty or unchanged
// input reverts without a write. onSave is expected to trigger a reload.
function startNameEdit(span, current, onSave, { allowEmpty = false } = {}) {
  if (span.querySelector("input")) return;
  const input = document.createElement("input");
  input.className = "result-input name-input";
  input.value = current;
  span.textContent = "";
  span.appendChild(input);
  input.focus(); input.select();
  let cancelled = false;
  const commit = async () => {
    if (cancelled) return;
    const v = input.value.trim();
    if ((!v && !allowEmpty) || v === current) { span.textContent = current; return; }
    await onSave(v);
  };
  input.addEventListener("blur", commit);
  input.addEventListener("keydown", e => {
    if (e.key === "Enter") input.blur();
    if (e.key === "Escape") {
      cancelled = true;
      input.removeEventListener("blur", commit);
      span.textContent = current;
    }
  });
}
