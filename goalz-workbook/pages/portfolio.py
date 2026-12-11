"""Portfolio (index.html): one row per product and year in a folder, with the two lights, the review
stage, the worst gap of the selected period, and a drop-down readiness checklist."""
from __future__ import annotations

import datetime as _dt
import os

from pages import common as C
from pages.shell import esc, page
from pages.symbols import STATE_MARK, STATE_WORD


def _light(state: str, label_html: str, note: str) -> str:
    mark = STATE_MARK.get(state, "")
    word = STATE_WORD.get(state, state)  # one wording for kit and app (shell.js STATE_WORD)
    return ('<span class="pf-light"><span class="st-mark" aria-hidden="true">%s</span>%s '
            '<span class="sr-only">%s: </span><span class="status-note">%s</span></span>') % (mark, label_html, esc(word), esc(note))


def product_row(path: str, today: _dt.date) -> str:
    from workbook import Workbook
    import readiness as R
    from pages.readiness_tab import readiness_table
    name = os.path.basename(path)
    rid = "prod:%s" % os.path.splitext(name)[0]
    href = C.page_name(path)
    try:
        wb = Workbook.load(path)
    except Exception as e:  # noqa: BLE001 - one broken file never hides the others
        return ('<details class="pf-row" data-open-id="%s" data-gaps="%s"><summary><span class="pf-name">%s</span>'
                '<span>✗ cannot read the workbook: %s</span></summary></details>') % (
            esc(rid), " ".join(C.PERIODS), esc(name), esc(e))
    a = wb.about()
    product, year = a.get("product") or name, a.get("year", "")
    table = R.readiness(wb, today)
    g_state, g_note = R.goals_light(wb)
    res = []
    worst = []
    gaps = []
    for p in C.PERIODS:
        st, note = R.results_light(wb, p, today)
        res.append('<span data-period-panel="%s" hidden>%s</span>' % (
            p, _light(st, '<span>%s results</span>' % esc(p), note)))
        w = R.worst(table, p)
        if w:
            gaps.append(p)
            row, cell = w
            worst.append('<span class="pf-worst" data-period-panel="%s" hidden>%s %s %s %s</span>' % (
                p, STATE_MARK.get(cell.state, ""), esc(p), esc(R.LABELS[row].lower()), esc(cell.text)))
        else:
            worst.append('<span class="pf-worst" data-period-panel="%s" hidden>✓ no gaps in %s</span>' % (p, esc(p)))
    summary = ('<summary><span class="pf-name">%s · %s</span>%s%s%s<span class="pf-stage">%s</span>%s'
               '<a class="pf-open" href="%s">open →</a></summary>') % (
        esc(product), esc(year), ('<span class="pf-owner">%s</span>' % esc(a["owner"])) if a.get("owner") else "",
        _light(g_state, "<span>%s goals</span>" % esc(year), g_note), "".join(res), esc(C.stage_phrase(wb)),
        "".join(worst), esc(href))
    return '<details class="pf-row" data-open-id="%s" data-gaps="%s">%s<div class="pf-body">%s</div></details>' % (
        esc(rid), " ".join(gaps), summary, readiness_table(table, href))


def default_period(books: list, today: _dt.date) -> str:
    """The last closed quarter of the workbooks' year: the newest year not after today's (in January
    2027 the 2026 workbooks open on Q4), today's year when every workbook is for a later year."""
    import readiness as R
    years = [y for _p, y, _path in books if y <= today.year]
    return R.last_closed_period(today, max(years) if years else today.year)


def render_portfolio(folder: str, today: _dt.date | None = None) -> str:
    import readiness as R
    today = today or _dt.date.today()
    books = C.folder_workbooks(folder)
    period = default_period(books, today)
    periods = [(p, esc(p)) for p in C.PERIODS]
    rows = [product_row(path, today) for _p, _y, path in books]
    tools = ('<span class="pf-tools"><button type="button" class="pg-link-btn" data-action="expand-all">expand all</button>'
             '<button type="button" class="pg-link-btn" data-action="collapse-all">collapse all</button>'
             '<label class="pg-ctl"><input type="checkbox" data-toggle="gaps-only"> show only products with gaps in '
             '<span data-period-label>%s</span></label></span>') % esc(period)
    if rows:
        body = ('<h1 class="wb-product">Portfolio</h1><p class="pg-note">%d workbook%s in %s. Open a row for its readiness '
                'checklist; every cell links to the product page.</p>%s') % (
            len(rows), "" if len(rows) == 1 else "s", esc(os.path.basename(os.path.abspath(folder))), "".join(rows))
    else:
        body = ('<div class="pg-empty"><p><b>No workbooks in this folder.</b></p><p>Workbooks are named '
                '<code>&lt;Product&gt;_&lt;Year&gt;.xlsx</code>. Start one with the <b>parse-plan</b> skill: '
                '<code>python3 goalz.py start &lt;Product&gt;_&lt;Year&gt;.xlsx &lt;goals file&gt; --plan</code>.</p></div>')
    body += '<p class="pg-foot">Written %s. A static page: run <code>goalz.py portfolio</code> again after changes.</p>' % esc(
        today.strftime("%d.%m.%Y"))
    config = {"defaults": {"toggles": {"gaps-only": False}}}
    key = "goalz:portfolio:%s" % os.path.basename(os.path.abspath(folder))
    return page("Portfolio · goals and results", [("Portfolio", None), ("{period}", period)], [], periods, period,
                None, body, key, config, tools=tools)


def write_portfolio(folder: str, today: _dt.date | None = None) -> str:
    path = os.path.join(folder, "index.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(render_portfolio(folder, today))
    return path
