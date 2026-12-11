// The path the app is served under ("/demo" on the public site, "" locally). The server
// puts it into every page as window.GOALZ_BASE; every URL below starts with it.
const GOALZ_BASE = window.GOALZ_BASE || "";
const appPath = () => location.pathname.slice(GOALZ_BASE.length) || "/";

async function _json(resp) {
  if (!resp.ok) throw new Error(`${resp.status}`);
  return resp.json();
}

// Selected product / year / quarter, remembered across refreshes and shared by
// every page (dashboard, editing, setup). quarter 0 == the Full-Year (FY) period.
const goalzState = {
  read(defaults) {
    const num = (k, d) => {
      const v = localStorage.getItem("goalz." + k);
      return v === null || v === "" || Number.isNaN(Number(v)) ? d : Number(v);
    };
    const out = {
      productId: num("productId", defaults.productId),
      year: num("year", defaults.year),
      quarter: num("quarter", defaults.quarter),
    };
    // A link (the Data menu, an old bookmark, /product/{id}/{year}) names the
    // product, year and period; it wins over the remembered selection.
    const q = new URLSearchParams(location.search);
    const path = appPath().match(/^\/product\/(\d+)\/(\d{4})/);
    const pid = path ? path[1] : q.get("product");
    const year = path ? path[2] : q.get("year");
    if (pid && !Number.isNaN(Number(pid))) out.productId = Number(pid);
    if (year && !Number.isNaN(Number(year))) out.year = Number(year);
    const p = (q.get("period") || q.get("quarter") || "").toUpperCase();
    if (p === "FY" || p === "0") out.quarter = 0;
    else if (/^Q?[1-4]$/.test(p)) out.quarter = Number(p.replace("Q", ""));
    return out;
  },
  save(s) {
    for (const k of ["productId", "year", "quarter"])
      if (s[k] !== null && s[k] !== undefined) localStorage.setItem("goalz." + k, s[k]);
  },
};
const getProducts = () => fetch(GOALZ_BASE + "/api/products").then(_json);
const getDashboard = (pid, year, quarter) =>
  fetch(GOALZ_BASE + `/api/dashboard?product_id=${pid}&year=${year}&quarter=${quarter}`).then(_json);
const getTimeline = (pid, year) =>
  fetch(GOALZ_BASE + `/api/timeline?product_id=${pid}&year=${year}`).then(_json);
// Evaluate page: the workbook itself is the payload, so this one posts
// multipart/form-data rather than JSON. Nothing is stored server-side.
const postEvaluate = (file, pid, year, quarter) => {
  const fd = new FormData();
  fd.append("file", file);
  fd.append("product_id", pid);
  fd.append("year", year);
  fd.append("quarter", quarter);
  // Unlike the JSON endpoints, a rejection here is worth reading aloud: it says
  // what was wrong with the workbook, so surface the server's detail verbatim.
  return fetch(GOALZ_BASE + "/api/evaluate", { method: "POST", body: fd }).then(async resp => {
    if (resp.ok) return resp.json();
    const detail = await resp.json().then(b => b.detail).catch(() => null);
    throw new Error(detail || `${resp.status}`);
  });
};
// Import page. analyze takes the file itself (multipart); preview and apply
// take the parsed books back from the browser, which holds them between steps.
// All three surface the server's detail verbatim — it says what was wrong with
// the file, which is worth reading aloud.
const _importJson = async resp => {
  if (resp.ok) return resp.json();
  const detail = await resp.json().then(b => b.detail).catch(() => null);
  throw new Error(detail || `${resp.status}`);
};
const importAnalyze = file => {
  const fd = new FormData();
  fd.append("file", file);
  return fetch(GOALZ_BASE + "/api/import/analyze", { method: "POST", body: fd }).then(_importJson);
};
const _importPost = (path, books, decisions) =>
  fetch(GOALZ_BASE + `/api/import/${path}`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ books, decisions }),
  }).then(_importJson);
const importPreview = (books, decisions) => _importPost("preview", books, decisions);
const importApply = (books, decisions) => _importPost("apply", books, decisions);
const patchQuarter = (id, patch) =>
  fetch(GOALZ_BASE + `/api/quarter/${id}`, {
    method: "PUT", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  }).then(_json);
const setMetricSemaforo = (metricId, include) =>
  fetch(GOALZ_BASE + `/api/metric/${metricId}/semaforo`, {
    method: "PUT", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ include_in_semaforo: include }),
  }).then(_json);
const setMetricHasSubmetrics = (metricId, has) =>
  fetch(GOALZ_BASE + `/api/metric/${metricId}/has-submetrics`, {
    method: "PUT", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ has_submetrics: has }),
  }).then(_json);
const setManualAttainment = (quarterId, value) =>
  fetch(GOALZ_BASE + `/api/quarter/${quarterId}/manual-attainment`, {
    method: "PUT", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ value }),
  }).then(_json);
const setYearManualAttainment = (metricId, value) =>
  fetch(GOALZ_BASE + `/api/metric/${metricId}/year-manual-attainment`, {
    method: "PUT", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ value }),
  }).then(_json);
// The override lives on the quarter row, or on the metric for the full year.
const setRowManualAttainment = (m, value) =>
  m.is_fy ? setYearManualAttainment(m.id, value) : setManualAttainment(m.quarter_id, value);
const setMetricInverted = (metricId, inverted) =>
  fetch(GOALZ_BASE + `/api/metric/${metricId}/inverted`, {
    method: "PUT", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ inverted }),
  }).then(_json);
const setMetricName = (metricId, name) =>
  fetch(GOALZ_BASE + `/api/metric/${metricId}/name`, {
    method: "PUT", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  }).then(_json);
const setMetricMethodology = (metricId, methodology) =>
  fetch(GOALZ_BASE + `/api/metric/${metricId}/methodology`, {
    method: "PUT", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ methodology }),
  }).then(_json);
// Product name + CPO together: the endpoint sets both, so send both even when
// only one changed. Deliberately not the generic admin PUT, which would reset
// sort_order and reshuffle the product picker.
const setProductIdentity = (productId, name, cpoName) =>
  fetch(GOALZ_BASE + `/api/product/${productId}/identity`, {
    method: "PUT", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, cpo_name: cpoName }),
  }).then(_json);
const setArchGoalName = (goalId, name) =>
  fetch(GOALZ_BASE + `/api/arch-goal/${goalId}/name`, {
    method: "PUT", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  }).then(_json);
const getGrid = (pid, year) =>
  fetch(GOALZ_BASE + `/api/admin/grid?product_id=${pid}&year=${year}`).then(_json);
const setMetricYear = (metricId, patch) =>
  fetch(GOALZ_BASE + `/api/metric/${metricId}/year`, {
    method: "PUT", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  }).then(_json);
// Cap and floor are metric-level. Percent scale on the wire (150 == 150%); only
// fields present in the body are applied, so null clears one without the other.
const setMetricClamps = (metricId, patch) =>
  fetch(GOALZ_BASE + `/api/metric/${metricId}/clamps`, {
    method: "PUT", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  }).then(_json);
const patchSubmetricQuarter = (id, patch) =>
  fetch(GOALZ_BASE + `/api/submetric-quarter/${id}`, {
    method: "PUT", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  }).then(_json);
const adminCreate = (path, body) =>
  fetch(GOALZ_BASE + `/api/admin/${path}`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }).then(_json);
const adminUpdate = (path, id, body) =>
  fetch(GOALZ_BASE + `/api/admin/${path}/${id}`, {
    method: "PUT", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }).then(_json);
const adminDelete = (path, id) =>
  fetch(GOALZ_BASE + `/api/admin/${path}/${id}`, { method: "DELETE" }).then(_json);
