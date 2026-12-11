// One sticky bar for every page: Portfolio › product · year › period, the page's
// own controls, and the Data menu (Import, Edit values, Setup, Evaluate a file).
// The bar replaces the per-page link rows. It also keeps each page's UI state
// (tab, scroll) in one localStorage key per page: "goalz.ui:<page>".
//
// Symbols (DESIGN.md "Symbol registry"), shared with the kit's static pages:
//   ★ ● ◆ ■ semáforo bands (attainment.js SEMA_MARK) · ✓ ◐ ✗ ○ states.

const STATE_MARK = { ok: "✓", partial: "◐", missing: "✗", none: "○" };
// Same words as the kit (goalz-workbook/pages/symbols.py STATE_WORD).
const STATE_WORD = { ok: "complete", partial: "partial", missing: "missing", none: "nothing there yet" };

const PERIOD_LABEL = q => (Number(q) === 0 ? "FY" : `Q${q}`);
const periodNumber = label => {
  if (label === null || label === undefined || label === "") return null;
  const s = String(label).toUpperCase();
  if (s === "FY" || s === "0") return 0;
  const m = s.match(/^Q?([1-4])$/);
  return m ? Number(m[1]) : null;
};

function productUrl(productId, year, { tab, period } = {}) {
  const q = new URLSearchParams();
  if (tab && tab !== "results") q.set("tab", tab);
  if (period !== undefined && period !== null) q.set("period", PERIOD_LABEL(period));
  const qs = q.toString();
  return `${GOALZ_BASE}/product/${productId}/${year}${qs ? "?" + qs : ""}`;
}

const GoalzShell = {
  // Per-page UI state, one key per page.
  ui(page) {
    const key = `goalz.ui:${page}`;
    const read = () => {
      try { return JSON.parse(localStorage.getItem(key) || "{}") || {}; } catch (e) { return {}; }
    };
    return {
      get: (k, d) => (k in read() ? read()[k] : d),
      set: (k, v) => {
        const s = read(); s[k] = v;
        localStorage.setItem(key, JSON.stringify(s));
      },
    };
  },

  // Data menu links carry the current product, year and period, so the edit page
  // opens on what the user was just looking at.
  dataLinks() {
    const s = goalzState.read({ productId: null, year: new Date().getFullYear(), quarter: 1 });
    const q = s.productId ? `?product=${s.productId}&year=${s.year}&period=${PERIOD_LABEL(s.quarter)}` : "";
    return [
      ["Import", GOALZ_BASE + "/import"],
      ["Edit values", GOALZ_BASE + "/edit" + q],
      ["Setup", GOALZ_BASE + "/admin" + q],
      ["Evaluate a file", GOALZ_BASE + "/evaluate" + q],
      // A download, not a page: every product of the year, one sheet each.
      ["Export to Excel", GOALZ_BASE + `/api/export.xlsx?year=${s.year}`],
    ];
  },

  dataMenu(current) {
    const wrap = document.createElement("div");
    wrap.className = "bar-menu";
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "bar-menu-btn";
    btn.id = "data-menu-btn";
    btn.setAttribute("aria-haspopup", "true");
    btn.setAttribute("aria-expanded", "false");
    btn.setAttribute("aria-controls", "data-menu");
    btn.textContent = "Data ▾";
    const list = document.createElement("ul");
    list.id = "data-menu";
    list.className = "bar-menu-list";
    list.setAttribute("role", "menu");
    list.setAttribute("aria-labelledby", "data-menu-btn");
    list.hidden = true;
    const links = () => {
      list.innerHTML = GoalzShell.dataLinks().map(([label, href]) =>
        `<li role="none"><a role="menuitem" href="${href}"` +
        `${current === label ? ' aria-current="page"' : ""}>${label}</a></li>`).join("");
    };
    const close = (focusButton) => {
      list.hidden = true;
      btn.setAttribute("aria-expanded", "false");
      if (focusButton) btn.focus();
    };
    const open = () => {
      links();
      list.hidden = false;
      btn.setAttribute("aria-expanded", "true");
      const first = list.querySelector("a");
      if (first) first.focus();
    };
    btn.addEventListener("click", () => (list.hidden ? open() : close(false)));
    btn.addEventListener("keydown", e => {
      if (e.key === "ArrowDown") { e.preventDefault(); open(); }
    });
    list.addEventListener("keydown", e => {
      const items = [...list.querySelectorAll("a")];
      const i = items.indexOf(document.activeElement);
      if (e.key === "Escape") { e.preventDefault(); close(true); }
      else if (e.key === "ArrowDown") { e.preventDefault(); (items[i + 1] || items[0]).focus(); }
      else if (e.key === "ArrowUp") { e.preventDefault(); (items[i - 1] || items[items.length - 1]).focus(); }
    });
    document.addEventListener("keydown", e => { if (e.key === "Escape" && !list.hidden) close(true); });
    document.addEventListener("click", e => { if (!wrap.contains(e.target)) close(false); });
    wrap.append(btn, list);
    return wrap;
  },

  // Breadcrumb for pages that are not the product page: Portfolio › product · year › title.
  async crumbs(bar, title) {
    const nav = document.createElement("nav");
    nav.className = "bar-crumbs";
    nav.setAttribute("aria-label", "Breadcrumb");
    nav.innerHTML = `<a href="${GOALZ_BASE}/">Portfolio</a>`;
    bar.prepend(nav);
    if (!title) return;
    const s = goalzState.read({ productId: null, year: new Date().getFullYear(), quarter: 1 });
    let product = null;
    if (s.productId) {
      try {
        product = (await getProducts()).find(p => p.id === s.productId) || null;
      } catch (e) { product = null; }
    }
    const esc = v => String(v ?? "").replace(/[&<>"']/g, c =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;" }[c]));
    nav.innerHTML = `<a href="${GOALZ_BASE}/">Portfolio</a>` +
      (product ? `<span class="sep" aria-hidden="true">›</span>` +
        `<a href="${productUrl(product.id, s.year, { period: s.quarter })}">${esc(product.name)} · ${s.year}</a>` : "") +
      `<span class="sep" aria-hidden="true">›</span><span class="here" aria-current="page">${esc(title)}</span>`;
  },

  // The bar's height feeds `--bar-h`, so sticky table headers sit right under it
  // however the bar wraps (a narrow window wraps it onto two lines).
  trackHeight(bar) {
    const set = () => document.documentElement.style.setProperty("--bar-h", bar.offsetHeight + "px");
    set();
    if (window.ResizeObserver) new ResizeObserver(set).observe(bar);
    window.addEventListener("resize", set);
  },

  // Scroll position per page, restored once the page has drawn its content.
  keepScroll(page) {
    const ui = GoalzShell.ui(page);
    let t = null;
    window.addEventListener("scroll", () => {
      clearTimeout(t);
      t = setTimeout(() => ui.set("scroll", Math.round(window.scrollY)), 150);
    }, { passive: true });
    const y = ui.get("scroll", 0);
    if (y) {
      // Content arrives asynchronously; try again until the page is tall enough.
      let tries = 0;
      const go = () => {
        if (document.documentElement.scrollHeight - window.innerHeight >= y || tries > 20) {
          window.scrollTo(0, y);
          return;
        }
        tries += 1;
        setTimeout(go, 100);
      };
      setTimeout(go, 50);
    }
  },

  mount() {
    const bar = document.getElementById("app-bar");
    if (!bar) return;
    const page = bar.dataset.page || "page";
    if (page !== "product" && page !== "portfolio") GoalzShell.crumbs(bar, bar.dataset.title || "");
    if (page === "portfolio") GoalzShell.crumbs(bar, "");
    const menuLabel = { import: "Import", edit: "Edit values", setup: "Setup", evaluate: "Evaluate a file" }[page];
    bar.appendChild(GoalzShell.dataMenu(menuLabel));
    GoalzShell.trackHeight(bar);
    GoalzShell.keepScroll(page);
  },
};

// Data-menu links (/edit?product=7&year=2026&period=Q3) hand the selection over
// once: it is saved to the shared goalz.* keys and dropped from the URL, so a
// later change on the page is not undone by a refresh.
(function adoptLinkSelection() {
  if (appPath().startsWith("/product")) return;
  const q = new URLSearchParams(location.search);
  if (!q.has("product") && !q.has("period")) return;
  goalzState.save(goalzState.read({ productId: null, year: new Date().getFullYear(), quarter: 1 }));
  ["product", "year", "period"].forEach(k => q.delete(k));
  const rest = q.toString();
  history.replaceState(null, "", location.pathname + (rest ? "?" + rest : "") + location.hash);
})();

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", () => GoalzShell.mount());
} else {
  GoalzShell.mount();
}
