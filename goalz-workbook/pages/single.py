"""goalz.html: every page of a folder in ONE self-contained file, as tabs.

    Portfolio | <Product> <Year> | …                          top row: one tab per page group
      Product page | Goals P1 | Goals P2 | Results F1 | Compare [P1 → P2 ▾]   second row (the product's pages)

The product page keeps its own tabs (Results · Goals & changes · Readiness) and period buttons. Each
page is stored as a <template>; the chosen one is put into the body and gets its own page script
(pages/state.js or pages/wbstate.js), exactly as when it was a file of its own. Switching pages is a
link `#view=<page>` (plus the usual `&tab=…&period=…` of a link view), so every link between pages
(portfolio → product, readiness cells, product switcher, version picker) keeps working as a tab
switch. One localStorage key for the whole file holds the chosen page and every page's own state
(tabs, nested tabs, periods, filters, opened rows, scroll). The stylesheet is in the file once.

Page ids are the old file names without .html (index, <Product>_<Year>,
<Product>_<Year>_plan_P1, …_compare_P1_P2, …_facts_F1), so they are stable names, not positions.
"""
from __future__ import annotations

import datetime as _dt
import html
import json
import os
import re
from urllib.parse import quote

from pages.shell import esc, kit_css

FILE_NAME = "goalz.html"

NAV_CSS = """
/* goalz.html: the page tabs above each page (pages/single.py) */
.gz-nav { background: var(--paper); border-bottom: 1px solid var(--line-strong); }
.gz-nav-in { max-width: 1357px; margin: 0 auto; padding: 8px 40px 6px; display: flex; flex-direction: column; gap: 4px; }
.gz-row { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 14px; }
.gz-row a { color: inherit; text-decoration: none; padding: 2px 0; border-bottom: 2px solid transparent; }
.gz-row a:hover { border-bottom-color: var(--line-strong); }
.gz-row a[aria-selected="true"] { font-weight: 600; border-bottom-color: currentColor; }
.gz-row .gz-lbl { opacity: .7; }
.gz-sub { font-size: 13px; }
.gz-sub[hidden] { display: none; }
"""

BOOT_JS = r"""
(function () {
  'use strict';
  var body = document.body;
  var FILE_KEY = body.getAttribute('data-file-key');
  function readAll() { try { return JSON.parse(localStorage.getItem(FILE_KEY)) || {}; } catch (e) { return {}; } }
  function writeAll(o) { try { localStorage.setItem(FILE_KEY, JSON.stringify(o)); } catch (e) { /* ignore */ } }
  // every page's own state lives inside this file's one key
  window.goalzStore = {
    get: function (k) { var v = (readAll().views || {})[k]; return v === undefined ? null : v; },
    set: function (k, v) { var o = readAll(); o.views = o.views || {}; o.views[k] = v; writeAll(o); },
    remove: function (k) { var o = readAll(); if (o.views) delete o.views[k]; writeAll(o); }
  };
  var tpls = {};
  Array.prototype.forEach.call(document.querySelectorAll('template[data-view]'), function (t) {
    tpls[t.getAttribute('data-view')] = t;
  });
  function parse(h) {  // "#view=X&tab=…" → {view: X, rest: "tab=…"}
    var view = null, rest = [];
    (h || '').replace(/^#/, '').split('&').forEach(function (kv) {
      if (!kv) return;
      if (kv.indexOf('view=') === 0) {
        try { view = decodeURIComponent(kv.slice(5)); } catch (e) { view = kv.slice(5); }
      } else rest.push(kv);
    });
    return { view: view, rest: rest.join('&') };
  }
  var p = parse(location.hash);
  var saved = readAll().view;
  var view = (p.view && tpls[p.view]) ? p.view : (tpls[saved] ? saved : body.getAttribute('data-default-view'));
  if (p.view) {
    var o = readAll(); o.view = view; writeAll(o);
    // the page's own script sees only its part of the link (tab, period, missing …)
    if (history.replaceState) history.replaceState(null, '', location.pathname + location.search + (p.rest ? '#' + p.rest : ''));
  }
  var tpl = tpls[view];
  document.title = tpl.getAttribute('data-title');
  var cls = tpl.getAttribute('data-body-class');
  if (cls) cls.split(' ').forEach(function (c) { body.classList.add(c); });
  body.setAttribute('data-state-key', tpl.getAttribute('data-state-key'));
  var group = tpl.getAttribute('data-group');
  Array.prototype.forEach.call(document.querySelectorAll('.gz-nav [data-view]'), function (a) {
    var on = a.getAttribute('data-view') === view || (a.hasAttribute('data-group-tab') && a.getAttribute('data-group-tab') === group);
    a.setAttribute('aria-selected', String(on));
  });
  Array.prototype.forEach.call(document.querySelectorAll('.gz-sub'), function (r) {
    r.hidden = r.getAttribute('data-group') !== group;
  });
  Array.prototype.forEach.call(document.querySelectorAll('select[data-gz-compare]'), function (s) {
    if (tpls[view] && Array.prototype.some.call(s.options, function (op) { return op.value === view; })) s.value = view;
    s.addEventListener('change', function () { if (s.value) go(s.value); });
  });
  function go(id, rest) {
    if (window.goalzState && window.goalzState.flush) window.goalzState.flush();
    location.hash = 'view=' + encodeURIComponent(id) + (rest ? '&' + rest : '');
  }
  window.goalzView = { current: view, go: go };
  // a link to another page (#view=…): remember it and show it. Registered before the page script,
  // so that script never reads a #view link as its own.
  window.addEventListener('hashchange', function (e) {
    var q = parse(location.hash);
    if (!q.view) return;
    e.stopImmediatePropagation();
    if (window.goalzState && window.goalzState.flush) window.goalzState.flush();
    location.reload();
  });
  var anchor = document.getElementById('gz-page');
  body.insertBefore(tpl.content.cloneNode(true), anchor);
  var js = document.getElementById('gz-js-' + tpl.getAttribute('data-js'));
  var sc = document.createElement('script');
  sc.text = js.textContent;
  body.insertBefore(sc, anchor);
}());
"""

_HREF = re.compile(r'href="([^"#:]+)\.html(#[^"]*)?"')


def link_views(inner: str, ids: set) -> str:
    """href="<page>.html#frag" of a page in this file → href="#view=<page>&frag"."""
    def sub(m):
        name = html.unescape(m.group(1))
        if name not in ids:
            return m.group(0)
        frag = (m.group(2) or "")[1:]
        return 'href="#view=%s%s"' % (esc(quote(name, safe="")), ("&amp;" + frag) if frag else "")
    return _HREF.sub(sub, inner)


def collect(folder: str, today: _dt.date | None = None, log=None) -> list:
    """[{id, label, group, kind, page}] of every page of the folder, portfolio first. A workbook
    that cannot be rendered is skipped (and reported through `log`), never stopping the rest."""
    import render
    from pages import common as C
    from pages.portfolio import render_portfolio
    from pages.product import render_product
    from workbook import Workbook
    log = log or (lambda msg: None)
    views = [{"id": "index", "label": "Portfolio", "group": "index", "kind": "portfolio",
              "page": render_portfolio(folder, today)}]
    for product, year, path in C.folder_workbooks(folder):
        stem = os.path.splitext(os.path.basename(path))[0]
        try:
            page = render_product(path, today)
        except Exception as e:  # noqa: BLE001 - one broken workbook never stops the others
            log("skipped %s: %s" % (os.path.basename(path), e))
            continue
        views.append({"id": stem, "label": "%s %d" % (product, year), "group": stem, "kind": "product", "page": page})
        try:
            its = Workbook.load(path).iterations()
            plans = [it["iteration_id"] for it in its if it["type"] == "plan"]
            more = [("%s_plan_%s" % (stem, p), "Goals %s" % p, "plan", render.render_plan, (p,)) for p in plans]
            more += [("%s_facts_%s" % (stem, it["iteration_id"]), "Results %s" % it["iteration_id"], "facts",
                      render.render_facts, (it["iteration_id"],)) for it in its if it["type"] != "plan"]
            # every pair of goal versions, so the compare page's version picker always has a page
            more += [("%s_compare_%s_%s" % (stem, a, b), "%s → %s" % (a, b), "compare", render.render_compare, (a, b))
                     for i, b in enumerate(plans) for a in plans[:i]]
            for vid, label, kind, fn, args in more:
                views.append({"id": vid, "label": label, "group": stem, "kind": kind, "page": fn(path, *args)})
        except Exception as e:  # noqa: BLE001
            log("skipped the version pages of %s: %s" % (os.path.basename(path), e))
    return views


def nav_html(views: list) -> str:
    def tab(v, label=None, group_tab=False):
        return '<a role="tab" href="#view=%s" data-view="%s"%s aria-selected="false">%s</a>' % (
            esc(quote(v["id"], safe="")), esc(v["id"]), (' data-group-tab="%s"' % esc(v["group"])) if group_tab else "",
            esc(label or v["label"]))
    top = [tab(v, group_tab=True) for v in views if v["kind"] in ("portfolio", "product")]
    rows = ['<div class="gz-row" role="tablist" aria-label="Pages">%s</div>' % "".join(top)]
    for v in views:
        if v["kind"] != "product":
            continue
        own = [x for x in views if x["group"] == v["group"]]
        links = [tab(v, "Product page")]
        links += [tab(x) for x in own if x["kind"] in ("plan", "facts")]
        cmp_ = [x for x in own if x["kind"] == "compare"]
        if cmp_:
            links.append('<label class="gz-lbl">Compare <select data-gz-compare aria-label="Compare two goal versions">'
                         '<option value="">choose…</option>%s</select></label>' % "".join(
                             '<option value="%s">%s</option>' % (esc(x["id"]), esc(x["label"])) for x in cmp_))
        rows.append('<div class="gz-row gz-sub" role="tablist" data-group="%s" aria-label="%s pages" hidden>%s</div>' % (
            esc(v["group"]), esc(v["label"]), "".join(links)))
    return '<nav class="gz-nav" aria-label="Pages in this file"><div class="gz-nav-in">%s</div></nav>' % "".join(rows)


def render_single(folder: str, today: _dt.date | None = None, log=None) -> str:
    views = collect(folder, today, log)
    ids = {v["id"] for v in views}
    scripts, tpls = [], []
    for v in views:
        page = v["page"]
        if page.js not in scripts:
            scripts.append(page.js)
        tpls.append('<template data-view="%s" data-group="%s" data-title="%s" data-body-class="%s" '
                    'data-state-key="%s" data-js="%d">%s</template>' % (
                        esc(v["id"]), esc(v["group"]), esc(page.title), esc(page.body_class), esc(page.state_key),
                        scripts.index(page.js), link_views(page.inner, ids)))
    js_blocks = "".join('<script type="text/plain" id="gz-js-%d">\n%s\n</script>\n' % (i, js) for i, js in enumerate(scripts))
    key = "goalz:file:%s" % os.path.basename(os.path.abspath(folder))
    # The file starts with the charset line, like every kit page (Cyrillic shows correctly from disk).
    return ('<meta charset="utf-8">\n<html lang="ru">\n<head>\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            '<title>Goals and results</title>\n<style>\n%s\n%s\n</style>\n</head>\n'
            '<body data-file-key="%s" data-default-view="index">\n%s\n<div id="gz-page" hidden></div>\n'
            '%s\n%s<script>\n%s\n</script>\n</body>\n</html>\n') % (
        kit_css(), NAV_CSS, esc(key), nav_html(views), "\n".join(tpls), js_blocks, BOOT_JS)


def write_single(folder: str, today: _dt.date | None = None, log=None) -> str:
    """Writes <folder>/goalz.html; returns its path."""
    path = os.path.join(folder, FILE_NAME)
    text = render_single(folder, today, log)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def view_html(text: str, view_id: str) -> str | None:
    """The content of one page inside a goalz.html text (tests and checks), or None."""
    m = re.search(r'<template data-view="%s" [^>]*>(.*?)</template>' % re.escape(esc(view_id)), text, re.S)
    return m.group(1) if m else None
