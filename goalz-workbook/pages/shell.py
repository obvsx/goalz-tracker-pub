"""The page frame shared by the portfolio and the product pages: one sticky bar (breadcrumb,
product switcher, period tabs with their version state, tabs), the legend, inlined CSS and the
state script. Pages are self-contained and work opened from disk."""
from __future__ import annotations

import html
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def esc(s) -> str:
    return html.escape("" if s is None else str(s), quote=True)


class Page(str):
    """A whole page as text (what every caller writes to disk), that also keeps its parts so the
    single-file view (pages/single.py) can hold many pages under one stylesheet: the <title>, the
    <body> class and state key, the body's content and the page script."""
    title = body_class = state_key = inner = js = ""


def document(title: str, body_class: str, state_key: str, inner: str, js: str) -> Page:
    # The file starts with the charset line (so Cyrillic shows correctly from disk); pages.css
    # neutralises the quirks-mode table font rules that follow from not starting with a doctype.
    text = ('<meta charset="utf-8">\n<html lang="ru">\n<head>\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            '<title>%s</title>\n<style>\n%s\n</style>\n</head>\n'
            '<body%s data-state-key="%s">\n%s\n<script>\n%s\n</script>\n</body>\n</html>\n') % (
        esc(title), kit_css(), (' class="%s"' % esc(body_class)) if body_class else "", esc(state_key), inner, js)
    out = Page(text)
    out.title, out.body_class, out.state_key, out.inner, out.js = title, body_class, state_key, inner, js
    return out


def kit_css() -> str:
    """The Goalz-tracker stylesheet plus the kit's own views, inlined into every page."""
    from shared import goalz_css
    css = goalz_css()
    for name in ("workbook.css", "pages.css", "changes.css"):
        with open(os.path.join(ROOT, "views", name), encoding="utf-8") as f:
            css += "\n/* goal workbook: %s */\n%s" % (name, f.read())
    from pages.columns import columns_css
    return css + "\n/* goal workbook: column widths (pages/columns.py) */\n" + columns_css()


def state_js() -> str:
    """The page state script, then the shared clamp / issue-popover behaviour (kit.js)."""
    out = []
    for name in ("state.js", "kit.js"):
        with open(os.path.join(HERE, name), encoding="utf-8") as f:
            out.append(f.read())
    return "\n".join(out)


def crumbs_html(crumbs) -> str:
    out = []
    for i, (label, href) in enumerate(crumbs):
        if i:
            out.append('<span class="pg-sep" aria-hidden="true">›</span>')
        if label == "{period}":  # follows the selected period
            out.append('<span class="here" data-period-label>%s</span>' % esc(href or ""))
        elif href:
            out.append('<a href="%s">%s</a>' % (esc(href), esc(label)))
        else:
            out.append('<span class="here" aria-current="page">%s</span>' % esc(label))
    return '<nav class="pg-crumbs" aria-label="Breadcrumb">%s</nav>' % "".join(out)


def page(title: str, crumbs: list, products: list, periods: list, active_period: str,
         tabs: list | None, body: str, state_key: str, config: dict | None = None,
         right: str = "", tools: str = "") -> str:
    """crumbs: [(label, href | None)]; products: [(label, href | None for this page)];
    periods: [(period, label)]; tabs: [(id, label)] or None. `config` goes to the state script."""
    cfg = dict(config or {})
    cfg.setdefault("periods", [p for p, _l in periods])
    cfg.setdefault("defaults", {})
    cfg["defaults"].setdefault("period", active_period)
    if tabs:
        cfg.setdefault("tabs", [t for t, _l in tabs])
        cfg["defaults"].setdefault("tab", tabs[0][0])
    switch = ""
    if products:
        links = []
        for label, href in products:
            if href:
                links.append('<a href="%s">%s</a>' % (esc(href), esc(label)))
            else:
                links.append('<span class="here" aria-current="page">%s</span>' % esc(label))
        switch = '<nav class="pg-switch" aria-label="Other products">Products: %s</nav>' % "".join(links)
    period_btns = "".join(
        '<button type="button" data-period="%s" aria-pressed="%s" aria-keyshortcuts="%s">%s</button>' % (
            esc(p), "true" if p == active_period else "false", "Y" if p == "FY" else p[1:], label)
        for p, label in periods)
    tab_btns = ""
    if tabs:
        tab_btns = '<div class="pg-tabs" role="tablist" aria-label="Views">%s</div>' % "".join(
            '<button type="button" role="tab" data-tab="%s" aria-selected="%s">%s</button>' % (
                esc(t), "true" if i == 0 else "false", esc(label)) for i, (t, label) in enumerate(tabs))
    chip = ('<span class="pg-chip" id="pg-chip" hidden><span data-chip-text>filtered</span>'
            '<button type="button" data-action="close-chip" aria-label="Clear the filter from the link">×</button></span>')
    bar = ('<header class="pg-bar"><div class="pg-bar-in">'
           '<div class="pg-row">%s%s<span class="pg-right">%s%s'
           '<a class="lg-jump" href="#legend">Legend</a> <a href="#" data-action="reset">reset view</a></span></div>'
           '<div class="pg-row"><div class="pg-periods" role="group" aria-label="Period (keys 1–4, Y)">%s</div>%s%s</div>'
           '</div></header>') % (crumbs_html(crumbs), switch, chip, right, period_btns, tab_btns, tools)
    from pages.symbols import legend_html
    legend = legend_html(body)
    if not legend:
        bar = bar.replace('<a class="lg-jump" href="#legend">Legend</a> ', "")
    inner = '%s\n<main class="pg-main">\n%s\n%s\n</main>\n<script type="application/json" id="pg-config">%s</script>' % (
        bar, body, legend, json.dumps(cfg, ensure_ascii=False).replace("</", "<\\/"))
    return document(title, "pg-shell", state_key, inner, state_js())
