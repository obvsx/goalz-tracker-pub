"""The product · year page: three in-page tabs (Results · Goals & changes · Readiness) under one
sticky bar. Written as <Product>_<Year>.html next to the workbook."""
from __future__ import annotations

import datetime as _dt
import os

from pages import common as C
from pages.shell import esc, page

TABS = [("results", "Results"), ("goals", "Goals & changes"), ("readiness", "Readiness")]


def issue_helpers(wb):
    verdict = {}
    for c in wb.rows("Issue checks"):  # later checks win
        verdict[c["issue_id"]] = c.get("your_verdict") or c.get("verdict") or ""
    issues = wb.rows("Issues")

    def word(iss):
        return (verdict.get(iss["issue_id"]) or "open").replace("_", " ")

    def for_item(item_id):
        return [i for i in issues if (i.get("scope") or "") == item_id
                or (i.get("scope") or "").split("›")[0].strip() == item_id]
    return for_item, word


def siblings_of(wb_path: str) -> list:
    """[(label, file)] of the other workbooks in the same folder (the static product switcher)."""
    folder = os.path.dirname(os.path.abspath(wb_path))
    out = []
    for product, year, path in C.folder_workbooks(folder):
        same = os.path.abspath(path) == os.path.abspath(wb_path)
        out.append(("%s %d" % (product, year), None if same else C.page_name(path)))
    return out


def render_product(wb_path: str, today: _dt.date | None = None, siblings: list | None = None,
                   portfolio_href: str = "index.html") -> str:
    from workbook import Workbook
    import readiness as R
    from pages.goals import goals_tab
    from pages.readiness_tab import readiness_table
    from pages.results import results_tab
    today = today or _dt.date.today()
    wb = Workbook.load(wb_path)
    a = wb.about()
    product, year = a.get("product", ""), a.get("year", "")
    title = "%s %s" % (product, year)
    period = C.default_period(wb, today)
    periods = [(p, C.period_tab_label(wb, p)) for p in C.PERIODS]
    if siblings is None:
        siblings = siblings_of(wb_path)
    issues_for, issue_word = issue_helpers(wb)
    table = R.readiness(wb, today)
    config = {"missingLabels": {k: v for k, v in R.LABELS.items()}}
    if not wb.plan_iterations():
        empty = ('<div class="pg-empty"><p><b>No goals in %s yet.</b></p>'
                 '<p>Fill the workbook with the <b>parse-plan</b> skill: '
                 '<code>python3 goalz.py start %s &lt;goals file&gt; --plan</code>, then follow <code>goalz.py next</code>. '
                 'Results come after that with <b>parse-facts</b>.</p></div>') % (
            esc(os.path.basename(wb_path)), esc(os.path.basename(wb_path)))
        results_html = goals_html = empty
    else:
        results_html = results_tab(wb, wb_path, issues_for)
        goals_html, gcfg = goals_tab(wb, issues_for, issue_word)
        config.update({k: v for k, v in gcfg.items() if k != "defaults"})
        config["defaults"] = gcfg["defaults"]
    notice = ""
    nd = C.newer_draft(wb)
    if nd:
        notice = ('<p class="pg-notice">Newer draft %s exists (not signed); the results use the signed %s → '
                  '<button type="button" class="pg-link-btn" data-action="view-version" data-to-tab="goals" '
                  'data-version="%s" data-compare="%s">view its changes</button></p>') % (
            esc(nd[0]), esc(C.plan_words(nd[1])), esc(nd[0]), esc(nd[1] if nd[1] in C.ancestors(wb, nd[0]) else ""))
    owner = a.get("owner") or ""
    heading = '<h1 class="wb-product">%s%s</h1><p class="pg-note">%s</p>' % (
        esc(title), (' <span class="pf-owner">%s</span>' % esc(owner)) if owner else "", esc(C.stage_phrase(wb)))
    body = (heading + notice
            + '<section data-tab-panel="results" aria-label="Results">%s</section>' % results_html
            + '<section data-tab-panel="goals" aria-label="Goals and changes" hidden>%s</section>' % goals_html
            + '<section data-tab-panel="readiness" aria-label="Readiness" hidden>%s</section>' % readiness_table(table, "")
            + '<p class="pg-foot">Written %s from %s. A static page: run <code>goalz.py refresh</code> after editing the workbook.</p>' % (
                esc(today.strftime("%d.%m.%Y")), esc(os.path.basename(wb_path))))
    crumbs = [("Portfolio", portfolio_href), (title, None), ("{period}", period)]
    return page("%s · goals and results" % title, crumbs, siblings, periods, period, TABS, body,
                "goalz:%s_%s" % (product, year), config)
