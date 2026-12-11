"""Render the comparison or facts view as one self-contained HTML file.

    python3 render.py <workbook> --compare P1 P2     → compare_P1_P2.html
    python3 render.py <workbook> --facts F1          → facts_F1.html
    python3 render.py <workbook> --compare-latest    → the last two plan iterations
    python3 render.py <workbook> --plan P1           → plan_P1.html (one version, no track changes)
    [--out DIR]   (default: next to the workbook)

The file embeds the Goalz-tracker stylesheet and needs no server and no network.
"""
from __future__ import annotations

import datetime as _dt
import html
import os
import re
import sys
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pages import diff as D  # noqa: E402
from pages.issues import issues_cell, problems_of  # noqa: E402
from pages.columns import COMPARE_COLS, colgroup  # noqa: E402
from pages.symbols import BAND_SHAPE, BAND_WORD, CHANGE_ARROW, DATA_PROBLEM, MOVED_ICON_SVG, legend_html  # noqa: E402
from schema import to_float  # noqa: E402
from shared import load_scoring  # noqa: E402
from workbook import Workbook  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
PERIODS = ["Q1", "Q2", "Q3", "Q4", "FY"]
GROUP_LABEL = {"kpi": "RUN / KPI", "correction": "Correction", "monitoring": "Monitoring"}
esc = lambda s: html.escape("" if s is None else str(s), quote=True)  # noqa: E731


# ---------------------------------------------------------------- formatting (as format.js)

def _group(int_part: str) -> str:
    out = []
    while len(int_part) > 3:
        out.insert(0, int_part[-3:])
        int_part = int_part[:-3]
    out.insert(0, int_part)
    return " ".join(out)


def fmt_fixed(v, decimals=2) -> str:
    if v is None or v == "":
        return "—"
    n = float(v)
    s = "%.*f" % (decimals, abs(n))
    ip, _, fp = s.partition(".")
    out = _group(ip) + ("," + fp if fp else "")
    return ("-" if n < 0 and float(s) != 0 else "") + out


def fmt_val(v) -> str:
    if v is None or v == "":
        return "—"
    n = float(v)
    digits = max(1, len(str(int(abs(n)))))
    return fmt_fixed(n, min(3, max(0, 4 - digits)))


def fmt_pct(v) -> str:
    return "—" if v is None else fmt_fixed(v, 1) + " %"


# ---------------------------------------------------------------- diff helpers

def word_diff(old: str, new: str) -> str:
    """Whole-word track changes (pages/diff.py, shared with the Goals tab)."""
    return D.text_diff(old, new)


def num_change(old: str, new: str, fmt=fmt_val, text_old="", text_new="") -> str:
    """A value with its change (pages/diff.py); this page's formatters take numbers, so parse first."""
    out = D.num_change(old, new, lambda v: fmt(to_float(v)), text_old, text_new)
    if out and "<" not in out and to_float(new) is not None:  # a plain number never breaks inside ("100,0 %")
        out = '<span class="nw">%s</span>' % out
    elif out and "<" not in out:  # a worded target ("as planned"): body font, wraps between words
        out = '<span class="tgt-text">%s</span>' % out
    return out or "—"


# ---------------------------------------------------------------- page shell

def page(title: str, body: str, extra_js: str = "", state_key: str = "") -> str:
    from pages.shell import document
    legend = legend_html(body)
    if not legend:
        body = body.replace(' <a class="lg-jump" href="#legend">Legend</a>', "")
    # pages.css keeps tables on the page font in the quirks mode that follows the charset line
    inner = '%s\n<div class="wrap %s">%s</div>' % (body, "wrap-wide" if "wrap-wide" in body else "wrap-dash", legend)
    return document(title, "", state_key, inner, extra_js)


def _page_js() -> str:
    """State (tab, switches, opened cells, scroll) and the shared clamp / issue-popover behaviour."""
    out = []
    for name in ("wbstate.js", "kit.js"):
        with open(os.path.join(HERE, "pages", name), encoding="utf-8") as f:
            out.append(f.read())
    return "\n".join(out)


TABS_JS = _page_js()


def tabs(periods, active) -> str:
    return "".join('<button class="num%s" data-tab="%s">%s</button>' % (" active" if p == active else "", p, p)
                   for p in periods)


def header_block(wb: Workbook, title: str, subtitle: str, right: str = "") -> str:
    a = wb.about()
    return ('<div class="controls"><span class="wb-product">%s</span>'
            '<span class="score-label">%s</span><span class="controls-right">%s <a class="lg-jump" href="#legend">Legend</a></span></div>'
            '<div class="wb-sub">%s</div>') % (esc(a.get("product", "")), esc(title), right, subtitle)


def footer(wb_path: str) -> str:
    stamp = _dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    return '<p class="wb-foot">Rendered %s from %s. Static snapshot: re-render after editing the workbook.</p>' % (
        esc(stamp), esc(os.path.basename(wb_path)))


def checks_strip(findings, iteration_ids) -> str:
    rel = [f for f in findings if f.get("iteration_id") in iteration_ids or not f.get("iteration_id")]
    if not rel:
        return '<div class="wb-checks wb-checks-ok">Checks: no findings</div>'
    by_rule = {}
    for f in rel:
        by_rule.setdefault(f["rule"], []).append(f)
    items = "".join('<li><span class="wb-rule">%s</span> %s%s</li>' % (
        esc(f["rule"]), ('<span class="num">%s</span> ' % esc(f["item_id"])) if f.get("item_id") else "", esc(f["message"]))
        for f in rel)
    summary = " · ".join("%s %d" % (k, len(v)) for k, v in by_rule.items())
    return '<details class="wb-checks"><summary>Checks: %d findings — %s</summary><ul>%s</ul></details>' % (
        len(rel), esc(summary), items)


# ---------------------------------------------------------------- structure

def ordered_groups(items):
    """[(group_key, objective_row | None, [rows])], objectives in sheet order, then kpi/correction/monitoring."""
    groups = []
    by_obj = {}
    for r in items:
        if r["kind"] == "objective":
            g = (r["item_id"], r, [])
            groups.append(g)
            by_obj[r["item_id"]] = g
    others = {}
    for r in items:
        if r["kind"] == "kr":
            g = by_obj.get(r.get("parent_id"))
            if g is None:
                g = (r.get("parent_id") or "?", None, [])
                groups.append(g)
                by_obj[g[0]] = g
            g[2].append(r)
        elif r["kind"] in GROUP_LABEL:
            others.setdefault(r["kind"], []).append(r)
    head = []
    if "kpi" in others:
        head.append(("kpi", None, others["kpi"]))
    tail = [(k, None, others[k]) for k in ("correction", "monitoring") if k in others]
    return head + groups + tail


def plan_index(rows):
    return {(r["item_id"], r["period"]): r for r in rows}


def display_name(item) -> str:
    """The name, or (for items the source left unnamed) the start of the formula/methodology."""
    return item.get("name") or item.get("formula") or item.get("methodology") or ""


# ---------------------------------------------------------------- compare view

def render_plan(wb_path: str, p: str) -> str:
    """One plan version on its own: the Goalz-tracker table, its issues and checks, no track changes."""
    return render_compare(wb_path, p, p)


def render_compare(wb_path: str, a: str, b: str) -> str:
    single = a == b
    wb = Workbook.load(wb_path)
    for x in (a, b):
        if not wb.iteration(x) or wb.iteration(x)["type"] != "plan":
            raise SystemExit("%s is not a plan iteration in %s" % (x, wb_path))
    ia, ib = wb.iteration(a), wb.iteration(b)
    items_a = {r["item_id"]: r for r in wb.items(a)}
    items_b = wb.items(b)
    if single:  # one version alone: no removed rows, no change markers
        items_b = [dict(r, changed_fields="", confidence="") for r in items_b if r.get("change_kind") != "removed"]
    import weights  # pages show each weight as a share of the whole scorecard
    pa, pb = plan_index(weights.shown_plan(wb, a)), plan_index(weights.shown_plan(wb, b))
    periods = [p for p in PERIODS if any(k[1] == p for k in list(pa) + list(pb))] or ["FY"]
    active = "FY" if "FY" in periods else periods[0]
    direct = b in [x["iteration_id"] for x in wb.iterations()] and ib.get("based_on") == a
    # versions that are not adjacent: kinds and predecessors follow the chain (changes.py), so a
    # target changed on the way is "changed", not "same" (review 2026-12-11 K3)
    far = {}
    if not direct and not single:
        import changes as CH
        far = {c.item_id: c for c in CH.item_changes(wb, a, b) if c.item is not None}

    # predecessor of each new row
    def pred(r):
        ck = r.get("change_kind")
        if not direct:
            c = far.get(r["item_id"])
            if c is not None:
                return c.prev
            return items_a.get(r["item_id"])
        if ck in ("moved",) and r.get("came_from"):
            return items_a.get(r["came_from"].split(";")[0])
        if ck in ("same", "changed", "removed"):
            return items_a.get(r["item_id"])
        return None

    def kind_of(r):
        if direct:
            return r.get("change_kind") or ("same" if r["item_id"] in items_a else "new")
        c = far.get(r["item_id"])
        if c is not None:
            # no "moved from" links here: the old places are only drawn for adjacent versions
            return "changed" if c.kind in ("restructured", "moved", "split", "merged") else c.kind
        return "same" if r["item_id"] in items_a else "new"

    ids_b = {r["item_id"] for r in items_b}
    # where moved / split / merged items left from: old id -> [old item, kind, [new items]]
    outgoing = {}
    for r in items_b:
        k = kind_of(r)
        if direct and k in ("moved", "split", "merged") and r.get("came_from"):
            for cid in [c.strip() for c in r["came_from"].split(";") if c.strip()]:
                if cid in items_a:
                    outgoing.setdefault(cid, [items_a[cid], k, []])[2].append(r)
    moved_out = {}  # old group key -> [(old item, kind, [new items])]
    for cid, (old, k, news) in outgoing.items():
        key = old.get("parent_id") or (old["kind"] if old["kind"] in GROUP_LABEL else old["item_id"])
        moved_out.setdefault(key, []).append((old, k, news))
    moved_all = {key: list(v) for key, v in moved_out.items()}
    # items of a that vanish without a row (non-direct comparison)
    vanished = [r for i, r in items_a.items() if i not in ids_b and not any(
        i in (x.get("came_from") or "").split(";") for x in items_b)]

    # issues
    issues = [r for r in wb.rows("Issues") if r["raised_in"] in _iters_upto(wb, a)]
    checks = {r["issue_id"]: r for r in wb.rows("Issue checks") if r["checked_in"] == b}

    def verdict(iss):
        c = checks.get(iss["issue_id"])
        if not c:
            return ("open" if single else "unchecked"), None
        return (c.get("your_verdict") or c.get("verdict") or "unchecked"), c

    def issue_card(iss, compact=False):
        v, c = verdict(iss)
        ev = ""
        if c and c.get("evidence"):
            ev = '<div class="wb-ev">%s</div>' % esc(c["evidence"])
        mine = ""
        if c and c.get("your_verdict"):
            mine = ' <span class="wb-mine" title="your verdict overrides the model (%s)">yours</span>' % esc(c.get("verdict"))
        conf = ' <span class="wb-q" title="model confidence low">?</span>' if c and c.get("confidence") == "low" and not c.get("your_verdict") else ""
        return ('<div class="wb-issue wb-v-%s"><div class="wb-issue-h"><span class="num">%s</span> '
                '<span class="wb-verdict">%s</span>%s%s <span class="score-label">%s</span></div>'
                '<div class="wb-issue-t">%s</div>%s%s</div>') % (
            esc(v), esc(iss["issue_id"]), esc(v.replace("_", " ")), mine, conf, esc(iss["category"]),
            esc(iss["text"]), ('<div class="score-label">%s</div>' % esc(iss["scope"])) if not compact else "", ev)

    def issues_for(item_id):
        return [i for i in issues if i["scope"] == item_id or i["scope"].split("›")[0].strip() == item_id]

    findings = wb.rows("Checks")
    findings_b = [f for f in findings if f.get("iteration_id") == b]

    def issues_html(row, plan_row, period, prefix=""):
        remarks = []
        for iss in issues_for(row["item_id"]):
            v, c = verdict(iss)
            remarks.append(dict(iss, verdict_word=v.replace("_", " "), evidence=(c or {}).get("evidence", "")))
        return issues_cell(problems_of(row, plan_row), [f for f in findings_b if f.get("item_id") == row["item_id"]],
                           remarks, lambda r: r["verdict_word"], uid="pop-%s-%s" % (period, D.anchor_id("", row["item_id"])[4:]),
                           prefix=prefix)

    panels = []
    for period in periods:
        rows_html = []
        for gkey, obj, members in ordered_groups(items_b):
            rows_in_group = []
            gk = kind_of(obj) if obj else "same"
            for r in members:
                rows_in_group.append(_compare_row(r, pred(r), kind_of(r), pa, pb, period,
                                                  issues_html(r, pb.get((r["item_id"], period), {}), period)))
            for old, k, news in moved_out.pop(gkey, []):
                rows_in_group.append(_moved_from_row(old, k, news, pa, period))
            for old in [v for v in vanished if (v.get("parent_id") or "") == gkey or (gkey in GROUP_LABEL and v["kind"] == gkey)]:
                rows_in_group.append(_ghost_row(old, "not in %s" % b, pa, period, removed=True))
            if obj is None and not members and not rows_in_group:
                continue
            if obj is None and gkey in GROUP_LABEL:
                gname, gold = GROUP_LABEL[gkey], GROUP_LABEL[gkey]
            elif obj is None:
                gname = gold = gkey
            else:
                po = pred(obj)
                gold = (po or {}).get("name", "")
                gname = obj.get("name") or "(objective %s, no name in source)" % obj["item_id"]
                if po and gk in ("changed", "same") and po.get("name") != obj.get("name"):
                    gname = word_diff(po.get("name", ""), obj.get("name", ""))
                elif gk == "removed":
                    gname = _badge_word("removed") + D.deleted(gname)
                elif gk == "new":
                    gname = _badge_word("new") + esc(gname)
                else:
                    gname = esc(gname)
            if obj is None:
                gname = esc(gname)
            ow = ""
            if obj is not None:
                o_old = pa.get(((pred(obj) or {}).get("item_id", ""), period), {})
                o_new = pb.get((obj["item_id"], period), {})
                old_w = o_old.get("weight", "") if pred(obj) else ""
                new_w = o_new.get("weight", "")
                if not new_w and not old_w:  # weights given per KR: show the objective as their sum
                    old_w = _kr_sum(pa, items_a.values(), (pred(obj) or {}).get("item_id"), period)
                    new_w = _kr_sum(pb, items_b, obj["item_id"], period)
                ow = num_change(old_w, new_w, fmt=_wfmt(ib))
            gclass = "wb-g-%s" % gk
            # the objective's issues open the Issues cell of the group's first row (never the Goal cell)
            obj_issues = issues_html(obj, pb.get((obj["item_id"], period), {}), period, obj["item_id"]) if obj else ""
            gid = ('<span class="num wb-id">%s</span> ' % esc(obj["item_id"])) if obj else ""
            goal_cell = ('<td class="left goal-col %s" rowspan="%d"><div class="goal-name">%s%s</div>'
                         '<div class="goal-stats"><span class="goal-weight">%s</span></div></td>') % (
                gclass, max(1, len(rows_in_group)), gid, gname, ow)
            if not rows_in_group:
                rows_in_group = ['<tr class="row-same"><td colspan="6"></td><td class="left wb-issue-cell"></td></tr>']
            first = rows_in_group[0]
            if obj_issues:
                first = first.replace('<td class="left wb-issue-cell">', '<td class="left wb-issue-cell">' + obj_issues, 1)
            first = first.replace("<tr class=\"", "<tr class=\"group-start ", 1)
            first = first.replace(">", ">" + goal_cell, 1)
            rows_html.append(first + "".join(rows_in_group[1:]))
        left = [x for v in moved_out.values() for x in v]
        if left:
            trs = [_moved_from_row(old, k, news, pa, period) for old, k, news in left]
            cell = '<td class="left goal-col" rowspan="%d"><div class="goal-name">earlier place</div></td>' % len(trs)
            trs[0] = trs[0].replace("<tr class=\"", "<tr class=\"group-start ", 1).replace(">", ">" + cell, 1)
            rows_html.append("".join(trs))
        moved_out = {key: list(v) for key, v in moved_all.items()}
        panels.append(D.drop_dead_links(('<div data-panel="%s"%s><table class="metrics wb-compare" data-cols="compare">%s<thead><tr>'
                       '<th class="left goal-col">Goal</th><th class="weight-col">Weight</th>'
                       '<th class="left wb-metric-col">Metric</th><th>Target</th><th class="year-col">Year</th>'
                       '<th class="left benchmark-col">Bench&shy;mark</th>'
                       '<th class="left wb-meth-col">Methodology</th><th class="left wb-issue-col">Issues</th>'
                       '</tr></thead><tbody>%s</tbody></table></div>') % (
                          period, "" if period == active else " hidden", colgroup(COMPARE_COLS), "".join(rows_html))))

    order = {"not_fixed": 0, "unchecked": 1, "open": 1, "partly": 2, "fixed": 3, "obsolete": 4}
    top = sorted(issues, key=lambda i: order.get(verdict(i)[0], 9))
    open_n = sum(1 for i in issues if verdict(i)[0] in ("not_fixed", "partly", "unchecked", "open"))
    issue_box = ""
    if issues:
        issue_box = ('<details class="wb-issues-top"%s><summary>Issues: %d open of %d</summary>'
                     '<div class="wb-issue-list">%s</div></details>') % (
            " open" if open_n else "", open_n, len(issues), "".join(issue_card(i) for i in top))
    counts = {}
    for r in items_b:
        counts[kind_of(r)] = counts.get(kind_of(r), 0) + 1
    count_txt = " · ".join("%s %d" % (k, counts[k]) for k in ("changed", "new", "removed", "moved", "split", "merged", "same") if counts.get(k))
    if single:
        kinds = {}
        for r in items_b:
            kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
        count_txt = " · ".join("%s %d" % (k, kinds[k]) for k in ("objective", "kr", "kpi", "correction", "monitoring") if kinds.get(k))
    rules_a, rules_b = wb.rules_for(a, True), wb.rules_for(b, True)
    rule_changes = [k for k in set(rules_a) | set(rules_b) if rules_a.get(k) != rules_b.get(k)]
    rules_html = ""
    if rule_changes:
        rules_html = '<div class="wb-rules">Scoring rules changed: %s</div>' % ", ".join(
            "%s %s" % (esc(k), num_change(rules_a.get(k, ""), rules_b.get(k, ""), fmt=fmt_val, text_old=rules_a.get(k, ""), text_new=rules_b.get(k, "")))
            for k in sorted(rule_changes))

    def it_label(it):
        s = "%s · %s · %s" % (it["iteration_id"], it.get("scope", ""), it.get("source_file", "") or "—")
        s += " · signed" if it.get("signed") == "yes" else " · not signed"
        return s
    synthetic = any("SYNTHETIC" in (x.get("note") or "") for x in (ia, ib))
    sub = '<span class="num">%s</span> → <span class="num">%s</span>' % (esc(it_label(ia)), esc(it_label(ib)))
    if single:
        sub = '<span class="num">%s</span>' % esc(it_label(ib))
    if synthetic:
        sub += ' <span class="wb-synth">synthetic test data</span>'
    controls = ('<label class="wb-ctl"><input type="checkbox" data-toggle="final-only"> Final only</label>'
                '<label class="wb-ctl"><input type="checkbox" data-toggle="only-changed"> Only changed rows</label>')
    if single:
        controls = ""
    base = os.path.splitext(os.path.basename(wb_path))[0]
    sub += version_picker(base, [x["iteration_id"] for x in wb.iterations() if x["type"] == "plan"], a, b)
    body = ('<div class="wrap wrap-wide wb-page"><div class="scores-header">%s<hr class="masthead-rule">'
            '<div class="wb-bar"><span id="quarters">%s</span><span class="wb-counts">%s</span>%s</div>'
            '%s%s%s<hr class="masthead-rule"></div>%s%s</div>') % (
        header_block(wb, ("goals %s" % b) if single else "compare %s ⟷ %s" % (a, b), sub), tabs(periods, active), esc(count_txt), controls,
        rules_html, checks_strip(findings, {b}), issue_box, "".join(panels), footer(wb_path))
    title = ("Goals %s %s" % (wb.about().get("product", ""), b)) if single else "Compare %s %s→%s" % (wb.about().get("product", ""), a, b)
    key = "goalz:%s_%s" % (base, ("plan_%s" % b) if single else "compare_%s_%s" % (a, b))
    return page(title, body, TABS_JS + PICKER_JS, key)


def version_picker(base: str, plans: list, a: str, b: str) -> str:
    """'Compare [P1] with [P3]' in the header when the workbook has more than two goal versions. Each
    choice opens the page written for it: <base>_compare_<older>_<newer>.html, or <base>_plan_<P#>.html
    when both sides are the same version (goalz.py write_pages writes all of them)."""
    if len(plans) <= 2:
        return ""
    def sel(side, cur):
        return '<select data-cmp="%s" aria-label="%s">%s</select>' % (side, "older version" if side == "a" else "newer version", "".join(
            '<option value="%s"%s>%s</option>' % (esc(p), " selected" if p == cur else "", esc(p)) for p in plans))
    return ('<div class="wb-picker" data-base="%s" data-plans="%s"><label class="wb-ctl">Compare %s with %s</label></div>' % (
        esc(base), esc(" ".join(plans)), sel("a", a), sel("b", b)))


PICKER_JS = """
(function () {
  var box = document.querySelector('.wb-picker'); if (!box) return;
  var plans = box.getAttribute('data-plans').split(' '), base = box.getAttribute('data-base');
  box.querySelectorAll('select').forEach(function (s) {
    s.addEventListener('change', function () {
      var a = box.querySelector('[data-cmp=a]').value, b = box.querySelector('[data-cmp=b]').value;
      if (plans.indexOf(a) > plans.indexOf(b)) { var t = a; a = b; b = t; }
      var name = base + (a === b ? '_plan_' + b : '_compare_' + a + '_' + b);
      if (window.goalzView) window.goalzView.go(name); // inside goalz.html: switch to that page's tab
      else location.href = encodeURIComponent(name + '.html');
    });
  });
})();
"""


def _kr_sum(plan_idx, items, obj_id, period) -> str:
    vals = [to_float(plan_idx.get((r["item_id"], period), {}).get("weight", "")) for r in items
            if obj_id and r.get("parent_id") == obj_id and r.get("change_kind") != "removed"]
    vals = [v for v in vals if v is not None]
    return repr(sum(vals)) if vals else ""


def _iters_upto(wb, it_id):
    ids = [r["iteration_id"] for r in wb.iterations()]
    return set(ids[: ids.index(it_id) + 1]) if it_id in ids else set(ids)


def _wfmt(_it=None):
    """Page weights are already percent of the scorecard (weights.shown_plan)."""
    return fmt_pct


ROW_KIND = {"new": "row-new", "removed": "row-removed", "moved": "row-moved-to", "split": "row-moved-to",
            "merged": "row-moved-to"}
FROM_WORD = {"moved": "moved from", "split": "split from", "merged": "merged from"}
TO_WORD = {"moved": "moved to", "split": "split into", "merged": "merged into"}


def _badge_word(kind: str) -> str:
    """The NEW / REMOVED badge of a whole row (the row tint repeats it in colour)."""
    return '<span class="badge badge-%s">%s</span>' % (kind, kind.upper())


def _links(word: str, ids, period: str, prefix: str = "") -> str:
    """The moved icon(s) at the start of the Metric cell, each a link to the other place ('moved to M04')."""
    return "".join('<a class="mv-icon" href="#%s" aria-label="%s" title="%s">%s</a>' % (
        esc(D.anchor_id(period, prefix + i)), esc("%s %s" % (word, i)), esc("%s %s" % (word, i)), MOVED_ICON_SVG) for i in ids)


def _compare_row(r, prev, kind, pa, pb, period, iss):
    cls = "row-%s" % ("same" if kind == "same" else "changed")
    cls += " wb-k-%s" % kind
    if kind in ROW_KIND:
        cls += " " + ROW_KIND[kind]
    new_p = pb.get((r["item_id"], period), {})
    old_p = pa.get((prev["item_id"], period), {}) if prev else {}
    new_fy = pb.get((r["item_id"], "FY"), {})
    old_fy = pa.get((prev["item_id"], "FY"), {}) if prev else {}
    wf = fmt_pct  # page weights are already percent of the scorecard (weights.shown_plan)
    tag = ""
    move = ""
    if kind in ("new", "removed"):
        move = _badge_word(kind)  # row-kind badges sit where the moved icon sits: before the id
    elif kind in FROM_WORD:
        tag = ""
        move = _links(FROM_WORD[kind], [c.strip() for c in (r.get("came_from") or "").split(";") if c.strip()],
                     period, "from-")
    q = ""
    if r.get("confidence") == "low":
        q = ' <span class="wb-q" title="low-confidence match: %s">?</span>' % esc(r.get("match_basis", ""))
    old_unit = (prev or {}).get("unit", "") if prev is not None and kind != "new" else r.get("unit", "")
    unit_html = word_diff(old_unit, r.get("unit", "")) if kind != "removed" else esc(old_unit)
    old_bm = (prev or {}).get("benchmark", "") if prev is not None and kind != "new" else r.get("benchmark", "")
    bench = word_diff(old_bm, r.get("benchmark", "")) if kind != "removed" else ""
    if kind == "removed":
        name = D.deleted((prev or r).get("name") or display_name(prev or r))
        w_old = to_float(old_p.get("weight", ""))
        weight = D.deleted(wf(w_old)) if w_old is not None else ""
        t_old = fmt_val(old_p.get("target_value")) if old_p.get("target_value") else old_p.get("target_text", "")
        target = D.deleted(t_old) if t_old else ""
        year = ""
        meth = ""
    else:
        base_name = r.get("name") or ""
        if prev is not None and kind != "new":
            name = word_diff(prev.get("name", ""), base_name)
        else:
            name = esc(base_name) or '<span class="wb-noname">%s</span>' % esc(display_name(r)[:90] or "(no name in source)")
        weight = num_change(old_p.get("weight", "") if prev else "", new_p.get("weight", ""), fmt=wf)
        target = num_change(old_p.get("target_value", "") if prev else "", new_p.get("target_value", ""),
                            text_old=old_p.get("target_text", "") if prev else "", text_new=new_p.get("target_text", ""))
        if not new_p.get("target_value") and not new_p.get("target_text") and not old_p:
            target = "—"
        year = num_change(old_fy.get("target_value", "") if prev else "", new_fy.get("target_value", ""),
                          text_old=old_fy.get("target_text", "") if prev else "", text_new=new_fy.get("target_text", "")) if period != "FY" else ""
        mo, mn = (prev or {}).get("methodology", "") if prev else "", r.get("methodology", "")
        meth = word_diff(mo, mn) if mo != mn and prev else esc(mn)
        if r.get("aggregation") and r["aggregation"] != "unknown":
            meth = '<span class="wb-agg">%s</span> %s' % (esc(r["aggregation"]), meth)
        meth = D.clamped(meth, D.clamp_id(period, r["item_id"], "meth"))
    changed = ""  # the highlighting shows what changed; the field names stay in the workbook
    problem = ""  # data problems live in the Issues column
    return ('<tr class="%s" id="%s"><td class="num weight-cell">%s</td><td class="left metric-name">%s<span class="num wb-id">%s</span> %s%s%s '
            '<span class="score-label">%s</span>%s%s</td><td class="num">%s</td><td class="num year-col">%s</td>'
            '<td class="left benchmark-col">%s</td><td class="left wb-meth">%s</td><td class="left wb-issue-cell">%s</td></tr>') % (
        cls, esc(D.anchor_id(period, r["item_id"])), weight, move, esc(r["item_id"]), tag, name, q, unit_html, changed, problem, target, year,
        bench, meth, iss)


def _moved_from_row(old, kind, news, pa, period):
    """The old place of a moved / split / merged item: grey strike, gradient row, link to the new place."""
    p = pa.get((old["item_id"], period), {})
    t = fmt_val(p.get("target_value")) if p.get("target_value") else p.get("target_text", "")
    return ('<tr class="row-changed row-moved-from" id="%s"><td class="num"></td><td class="left metric-name">'
            '%s<span class="num wb-id">%s</span> <del class="tc tc-moved"><span class="sr-only">was here </span>%s</del></td>'
            '<td class="num">%s</td><td class="year-col"></td><td class="benchmark-col"></td><td class="wb-meth"></td><td class="left wb-issue-cell"></td></tr>') % (
        esc(D.anchor_id(period, "from-" + old["item_id"])), _links(TO_WORD[kind], [n["item_id"] for n in news], period),
        esc(old["item_id"]), esc(old.get("name") or display_name(old)),
        ('<del class="tc tc-moved">%s</del>' % esc(t)) if t else "")


def _ghost_row(old, label, pa, period, removed=False):
    """An item of the older version with no row in the newer one (comparing versions that are not adjacent)."""
    p = pa.get((old["item_id"], period), {})
    t = fmt_val(p.get("target_value")) if p.get("target_value") else p.get("target_text", "")
    return ('<tr class="row-changed row-removed"><td class="num"></td><td class="left metric-name">'
            '%s<span class="num wb-id">%s</span> <span class="score-label">%s</span> %s</td>'
            '<td class="num">%s</td><td class="year-col"></td><td class="benchmark-col"></td><td class="wb-meth"></td><td class="left wb-issue-cell"></td></tr>') % (
        _badge_word("removed"), esc(old["item_id"]), esc(label), D.deleted(old.get("name", "")), D.deleted(t) if t else "")


# ---------------------------------------------------------------- facts view

def in_semaforo(it: dict) -> bool:
    """Items.in_semaforo when filled; otherwise by kind (kr/kpi count, others don't)."""
    v = (it.get("in_semaforo") or "").strip().lower()
    if v in ("yes", "no"):
        return v == "yes" and it.get("kind") in ("kr", "kpi")
    return it.get("kind") in ("kr", "kpi")


def kr_type_of(it: dict):
    """Items.kr_type as the scoring engine reads it: metric / binary / kpi, else None."""
    v = (it.get("kr_type") or "").strip().lower()
    return v if v in ("metric", "binary", "kpi") else None


def _num_or_none(x):
    """A workbook number cell as Decimal; a word there ("n/a") scores as empty, never a crash
    (check.py reports it as a finding) — review 2026-12-11 K6."""
    if x in (None, ""):
        return None
    f = to_float(str(x).strip())
    if f is None or f != f or f in (float("inf"), float("-inf")):
        return None
    return Decimal(str(x).strip())


def score_period(wb: Workbook, fact_it: str | None, period: str, *, at_fact: bool = True, latest: bool = False):
    """Everything the facts view shows for one period. Pure data, used by tests too.

    By default the facts are scored against the plan in force when `fact_it` arrived. With
    `at_fact=False` they are scored against today's plan in force (the snapshot and the product
    page); `latest=True` takes the newest plans even when unsigned (draft view). `fact_it=None`
    gives the plan with no facts."""
    S = load_scoring()
    ref, rows = wb.plan_rows_in_force(period, before=fact_it if at_fact else None, latest=latest)
    plan_it = ref.quarter or ref.fy
    rules = wb.rules_for(plan_it, ref.provisional)
    base_it = wb.iteration(ref.fy) if ref.fy else {}
    basis = (base_it or {}).get("weight_basis") or "of_total"
    scale = 100.0 if (base_it or {}).get("weight_scale") == "percent" else 1.0
    facts = wb.facts_in_force(period, upto=fact_it) if fact_it else {}
    D = _num_or_none
    formula = rules.get("formula") or None
    cap, floor = D(rules.get("cap")), D(rules.get("floor"))
    floor_mode = rules.get("floor_mode") or None
    obj_cap = D(rules.get("objective_cap"))
    grades = rules.get("grades") or None

    all_items = wb.items(ref.fy or "") + wb.items(ref.quarter or "")
    order = {r["item_id"]: i for i, r in enumerate(all_items)}
    plan = {i: p for i, (_it, p) in rows.items()}
    facts_ids = set(facts)

    def active(it):  # kr/kpi lines that carry weight in this period, or have a fact
        if it["kind"] not in ("kr", "kpi"):
            return True
        w = to_float(plan[it["item_id"]].get("weight", ""))
        return (w not in (None, 0)) or it["item_id"] in facts_ids
    items = [it for it, _p in rows.values() if active(it)]
    live_parents = {it.get("parent_id") for it in items if it["kind"] == "kr"}
    for o in all_items:  # objectives may have no plan row of their own (of_total forms)
        if o["kind"] == "objective" and o.get("change_kind") != "removed" and o["item_id"] in live_parents \
                and o["item_id"] not in {x["item_id"] for x in items}:
            items.append(o)
    items.sort(key=lambda r: order.get(r["item_id"], 999))
    obj_w = {i: to_float(p.get("weight", "")) for i, (it, p) in rows.items() if it["kind"] == "objective"}
    if period != "FY":  # an objective weighted only on FY lends that weight to its KRs (as weights.py does)
        _fy_ref, fy_rows = wb.plan_rows_in_force("FY", before=fact_it if at_fact else None, latest=latest)
        for i, (it, p) in fy_rows.items():
            if it["kind"] == "objective" and obj_w.get(i) is None:
                obj_w[i] = to_float(p.get("weight", ""))

    def eff_weight(it):
        w = to_float(plan[it["item_id"]].get("weight", ""))
        if w is None:
            return None
        if it["kind"] == "kr" and basis in ("within_objective", "mixed"):
            ow = obj_w.get(it.get("parent_id"))
            if ow is None:
                return None
            w = ow * w / scale
        return w * (100.0 / scale)

    out_rows = []
    for it in items:
        if it["kind"] == "objective":
            continue
        p = plan[it["item_id"]]
        f = facts.get(it["item_id"], {})
        w = eff_weight(it)
        pts = ((D(p.get("min_value")), D(p.get("min_coef"))), (D(p.get("target_value")), D(p.get("target_coef"))),
               (D(p.get("max_value")), D(p.get("max_coef"))))
        # the item's own KR type picks its formula, as the web app does (scoring.formula_for)
        it_formula, pts = S.formula_for(kr_type_of(it), formula, pts)
        agreed = D(f.get("agreed_attainment"))
        m = S.MetricScoreInput(
            weight=D(w) if w is not None and it["kind"] in ("kr", "kpi") else None,
            target=D(p.get("target_value")), result=D(f.get("fact_value")),
            direction=it.get("direction") if it.get("direction") in ("higher_better", "lower_better") else "higher_better",
            cap=D(it.get("threshold_max")) if it.get("threshold_max") else cap,
            floor=D(it.get("threshold_min")) if it.get("threshold_min") else floor,
            include_in_semaforo=in_semaforo(it),
            manual=(agreed / 100) if agreed is not None else None,
            formula=it_formula, floor_mode=floor_mode, points=pts)
        att = S.attainment(m) if f.get("fact_value") not in (None, "") or it["kind"] in ("kr", "kpi") else None
        if it["kind"] in ("correction", "monitoring"):
            att = None
        out_rows.append({"item": it, "plan": p, "fact": f, "weight": w, "input": m, "att": att,
                         "raw": S.raw_attainment(m) if att is not None else None,
                         "agreed": agreed is not None and it["kind"] in ("kr", "kpi"),
                         "agreed_reason": f.get("agreed_reason", "") or ""})

    scored = [r for r in out_rows if r["item"]["kind"] in ("kr", "kpi") and r["weight"] not in (None, 0)]
    inputs = [r["input"] for r in scored]
    # objectives
    groups = []
    for oid in [it["item_id"] for it in items if it["kind"] == "objective"]:
        mem = [r for r in scored if r["item"].get("parent_id") == oid]
        groups.append((oid, mem))
    obj_stats = {}
    for oid, mem in groups:
        ins = [r["input"] for r in mem]
        wsum = sum((x.weight for x in S.semaforo_inputs(ins)), Decimal(0))
        sub = S.semaforo_result(ins)
        obj_stats[oid] = {"weight": wsum if ins else None, "subtotal": S.capped(sub, obj_cap),
                          "color": S.objective_color(ins)}
    # total: objectives (capped) + kpi lines, by weight — the shared engine's rule
    total = S.objective_weighted_total([[r["input"] for r in mem] for _oid, mem in groups],
                                       [r["input"] for r in scored if r["item"]["kind"] == "kpi"], obj_cap)
    correction = None
    if rules.get("correction_applies") == "yes":
        for r in out_rows:
            if r["item"]["kind"] == "correction" and to_float(r["fact"].get("fact_value", "")) is not None:
                correction = Decimal(str(r["fact"]["fact_value"]))
    final = total * correction if (total is not None and correction is not None) else total
    sema_groups = [(oid, [r["input"] for r in mem]) for oid, mem in groups]
    sema_groups.append(("RUN", [r["input"] for r in scored if r["item"]["kind"] == "kpi"]))
    return {
        "ref": ref, "plan_iteration": plan_it, "rules": rules, "rows": out_rows, "objectives": obj_stats,
        "items": {r["item_id"]: r for r in items},
        "total": total, "correction": correction, "final": final,
        "grade": S.grade(final * 100 if final is not None else None, grades),
        "weight_sum": sum((x.weight for x in inputs), Decimal(0)),
        "sema_kr": S.semaforo_result(inputs), "sema_kr_color": S.overall_semaforo_color(inputs),
        "sema_obj": S.objective_semaforo_result(sema_groups), "sema_obj_color": S.objective_semaforo_color(sema_groups),
        "unscored": S.unscored_weight(inputs), "defaults": not rules,
        # results entered for the weighted lines: (entered, expected); missing ones score 0 %
        "entered": (sum(1 for r in scored if (r["fact"].get("fact_value") or "").strip()
                        or (r["fact"].get("agreed_attainment") or "").strip()), len(scored)),
    }


def _badge(att, S, reported=None):
    color = S.semaforo_color(att) if att is not None else "none"
    fig = fmt_fixed(att * 100) if att is not None else "—"
    star = '<span class="att-star att-star-empty" aria-hidden="true">*</span>'
    if reported not in (None, ""):
        rep = to_float(reported)
        if rep is not None and (att is None or abs(rep - float(att) * 100) > 0.5):
            star = '<span class="att-star" title="Source states %s %%">*</span>' % esc(fmt_fixed(rep))
    return ('<span class="att-wrap"><span class="status-badge badge-%s"%s>%s</span>'
            '<span class="num att-pct">%s</span>%s<span class="manual-clear manual-clear-empty" aria-hidden="true">×</span></span>') % (
        color, (' title="%s"' % BAND_WORD[color]) if color in BAND_WORD else "", BAND_SHAPE.get(color, ""), fig, star)


def render_facts(wb_path: str, fact_it: str) -> str:
    S = load_scoring()
    wb = Workbook.load(wb_path)
    it = wb.iteration(fact_it)
    if not it or it["type"] != "fact":
        raise SystemExit("%s is not a fact iteration in %s" % (fact_it, wb_path))
    periods = [p for p in PERIODS if any(f["period"] == p for f in wb.facts(fact_it))] or ["FY"]
    active = periods[0]
    panels = []
    heads = []
    for period in periods:
        d = score_period(wb, fact_it, period)
        rows_html = []
        pop_n = [0]

        def pop(title, body):
            pop_n[0] += 1
            pid = "pop-%s-%d" % (period, pop_n[0])
            return ('<button class="info-btn" data-pop="%s">(i)</button>'
                    '<div class="wb-pop popover" id="%s" hidden><div class="wb-pop-h">%s</div>%s</div>') % (pid, pid, esc(title), body)

        items = [r["item"] for r in d["rows"]] + [x for x in d["items"].values() if x["kind"] == "objective"]
        rank = list(d["items"])
        by_id = {r["item"]["item_id"]: r for r in d["rows"]}
        for gkey, obj, members in ordered_groups(sorted(items, key=lambda x: rank.index(x["item_id"]))):
            trs = []
            for it_row in members:
                r = by_id.get(it_row["item_id"])
                if r is None:
                    continue
                item, p, f = r["item"], r["plan"], r["fact"]
                flag = ""  # off target is shown by the red band shape; the flag means a data problem
                tgt = fmt_val(p.get("target_value")) if p.get("target_value") else (esc(p.get("target_text")) or "—")
                res = fmt_val(f.get("fact_value")) if f.get("fact_value") else (esc(f.get("fact_text")) or "—")
                fy = wb_fy_target(wb, d, item)
                meth = "".join(x for x in (
                    ('<p>%s</p>' % esc(item["methodology"])) if item.get("methodology") else "",
                    ('<p><b>Formula</b> %s</p>' % esc(item["formula"])) if item.get("formula") else "",
                    ('<p class="score-label">aggregation: %s%s</p>' % (esc(item.get("aggregation")), (" — " + esc(item["aggregation_detail"])) if item.get("aggregation_detail") else "")) if item.get("aggregation") else "",
                    ('<p class="score-label">raw attainment %s %%</p>' % fmt_fixed(r["raw"] * 100)) if r["raw"] is not None and r["att"] is not None and r["raw"] != r["att"] else "",
                    ('<p>Comment: %s</p>' % esc(f.get("comment"))) if f.get("comment") else "",
                    ('<p class="wb-sp">%s %s</p>' % (DATA_PROBLEM, esc("; ".join(x for x in (item.get("source_problem"), p.get("source_problem"), f.get("source_problem")) if x)))) if (item.get("source_problem") or p.get("source_problem") or f.get("source_problem")) else "",
                    ('<p class="score-label">source: %s</p>' % esc(f.get("source") or p.get("source"))),
                )) or "<p class='score-label'>No methodology recorded.</p>"
                name = item.get("name") or display_name(item)[:90] or "(no name in source)"
                name_html = esc(name) if item.get("name") else '<span class="wb-noname">%s</span>' % esc(name)
                trs.append(('<tr class="%s"><td class="num">%s</td><td class="left metric-name">%s<span class="num wb-id">%s</span> %s '
                            '<span class="score-label">%s</span></td><td class="num">%s</td><td class="num result-cell">%s</td>'
                            '<td class="num attain">%s</td><td class="num year-col">%s</td><td class="benchmark-col">%s</td>'
                            '<td class="wb-info">%s</td></tr>') % (
                    "wb-k-%s" % item["kind"], fmt_pct(r["weight"]) if r["weight"] is not None and item["kind"] in ("kr", "kpi") else "—",
                    flag, esc(item["item_id"]), name_html, esc(item.get("unit", "")), tgt, res,
                    _badge(r["att"], S, f.get("reported_attainment")) if item["kind"] in ("kr", "kpi") else _plain(item, f),
                    fy, esc(item.get("benchmark") or "—"), pop(name, meth)))
            if obj is not None:
                st = d["objectives"].get(obj["item_id"], {})
                gname = obj.get("name") or "(objective %s)" % obj["item_id"]
                band = st.get("color", "none")
                dot = '' if band == "none" else '<span class="goal-dot dot-%s">%s</span>' % (band, BAND_SHAPE[band])
                stats = '<span class="goal-weight">%s</span>%s<span class="goal-subtotal">%s</span>' % (
                    fmt_pct(st.get("weight")), dot, fmt_fixed(st["subtotal"] * 100) if st.get("subtotal") is not None else "—")
            else:
                gname = GROUP_LABEL.get(gkey, gkey)
                stats = ""
            if not trs:
                continue
            cell = '<td class="left goal-col" rowspan="%d"><div class="goal-name">%s</div><div class="goal-stats">%s</div></td>' % (
                len(trs), esc(gname), stats)
            trs[0] = trs[0].replace('<tr class="', '<tr class="group-start ', 1).replace(">", ">" + cell, 1)
            rows_html.extend(trs)
        corr = ""
        if d["correction"] is not None:
            corr = '<tr class="total-row"><td class="goal-col"></td><td></td><td class="left">Correction ×%s</td><td colspan="2"></td><td class="num attain">%s</td><td colspan="3"></td></tr>' % (
                fmt_fixed(d["correction"]), _badge(d["final"], S))
        total = ('<tr class="total-row"><td class="goal-col"></td><td class="num">%s</td><td class="left">Total</td>'
                 '<td colspan="2"></td><td class="num attain">%s</td><td colspan="3"></td></tr>') % (
            fmt_pct(d["weight_sum"]), _badge(d["total"], S))
        panels.append(('<div data-panel="%s"%s><table class="metrics"><thead><tr><th class="left goal-col">Goal</th>'
                       '<th class="weight-col">Weight</th><th class="left">Metric</th><th>Target</th><th>Result</th>'
                       '<th class="attain-col">Attain</th><th class="year-col">Year</th><th class="benchmark-col">Benchmark</th><th></th>'
                       '</tr></thead><tbody>%s%s%s</tbody></table></div>') % (
            period, "" if period == active else " hidden", "".join(rows_html), total, corr))
        heads.append((period, d))

    def score_tile(label, value, color=None):
        mark = ""
        cls = "score-value"
        if color is not None:
            mark = '<span class="sema-mark">%s</span>' % BAND_SHAPE.get(color, "")
            cls += " sema-%s" % color
        return '<div><div class="score-label">%s</div><div class="%s">%s<span class="sema-figure">%s</span></div></div>' % (
            esc(label), cls, mark, value)

    tiles = []
    for period, d in heads:
        notes = []
        if d["ref"].provisional:
            notes.append('<div class="validator invalid">provisional: no signed version</div>')
        if d["defaults"]:
            notes.append('<div class="validator invalid">scoring rules not stated in source, using Goalz-tracker defaults</div>')
        n, share = d["unscored"]
        if n:
            notes.append('<div class="validator invalid">⚠ %d KR%s unscored (%s%% of weight)</div>' % (n, "s" if n > 1 else "", fmt_fixed(share * 100)))
        rules = ", ".join("%s %s" % (k, v) for k, v in sorted(d["rules"].items())) or "defaults"
        tiles.append(('<div data-panel="%s"%s><div class="scores">%s%s%s%s%s</div>'
                      '<div class="wb-sub">scored against <span class="num">%s</span> · rules: %s</div></div>') % (
            period, "" if period == active else " hidden",
            score_tile("Weighted", fmt_fixed(d["final"] * 100) if d["final"] is not None else "—"),
            score_tile("Semáforo-O", fmt_fixed(d["sema_obj"] * 100) if d["sema_obj"] is not None else "—", d["sema_obj_color"]),
            score_tile("Semáforo-KR", fmt_fixed(d["sema_kr"] * 100) if d["sema_kr"] is not None else "—", d["sema_kr_color"]),
            score_tile("Grade", esc(d["grade"])) if d["grade"] else "",
            "".join(notes),
            esc(" + ".join(x for x in (d["ref"].fy, d["ref"].quarter) if x)), esc(rules)))
    synthetic = "SYNTHETIC" in (it.get("note") or "")
    sub = '<span class="num">%s · %s · %s</span>%s' % (
        esc(fact_it), esc(it.get("scope", "")), esc(it.get("source_file") or "—"),
        ' <span class="wb-synth">synthetic test data</span>' if synthetic else "")
    body = ('<div class="wrap wrap-wide wb-page"><div class="scores-header">%s<hr class="masthead-rule">'
            '<div class="wb-bar"><span id="quarters">%s</span></div>%s%s<hr class="masthead-rule"></div>%s%s</div>') % (
        header_block(wb, "facts %s" % fact_it, sub), tabs(periods, active), "".join(tiles),
        checks_strip(wb.rows("Checks"), {fact_it}), "".join(panels), footer(wb_path))
    return page("Facts %s %s" % (wb.about().get("product", ""), fact_it), body, TABS_JS,
                "goalz:%s_facts_%s" % (os.path.splitext(os.path.basename(wb_path))[0], fact_it))


def _plain(item, f):
    if item["kind"] == "correction":
        return '<span class="num">×%s</span>' % (fmt_fixed(f.get("fact_value")) if f.get("fact_value") else "—")
    return '<span class="score-label">monitoring</span>'


def wb_fy_target(wb, d, item):
    ref = d["ref"]
    for it_id in (ref.fy,):
        for p in wb.plan(it_id or ""):
            if p["item_id"] == item["item_id"] and p["period"] == "FY":
                return fmt_val(p["target_value"]) if p.get("target_value") else (esc(p.get("target_text")) or "—")
    return "—"


# ---------------------------------------------------------------- cli

def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print(__doc__)
        return 2
    wb_path = argv.pop(0)
    out_dir = os.path.dirname(os.path.abspath(wb_path))
    if "--out" in argv:
        i = argv.index("--out")
        out_dir = argv[i + 1]
        del argv[i:i + 2]
    if argv[:1] == ["--compare-latest"]:
        plans = [r["iteration_id"] for r in Workbook.load(wb_path).plan_iterations()]
        if len(plans) < 2:
            print("need two plan iterations to compare (have %s)" % (", ".join(plans) or "none"))
            return 1
        argv = ["--compare", plans[-2], plans[-1]]
    if argv[:1] == ["--compare"] and len(argv) == 3:
        a, b = argv[1].upper(), argv[2].upper()
        text = render_compare(wb_path, a, b)
        name = "compare_%s_%s.html" % (a, b)
    elif argv[:1] == ["--plan"] and len(argv) == 2:
        p = argv[1].upper()
        text = render_plan(wb_path, p)
        name = "plan_%s.html" % p
    elif argv[:1] == ["--facts"] and len(argv) == 2:
        f = argv[1].upper()
        text = render_facts(wb_path, f)
        name = "facts_%s.html" % f
    else:
        print(__doc__)
        return 2
    os.makedirs(out_dir, exist_ok=True)
    # the same names goalz.py gives these pages: <Product>_<Year>_compare_P1_P2.html …
    path = os.path.join(out_dir, "%s_%s" % (os.path.splitext(os.path.basename(wb_path))[0], name))
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    print("wrote %s" % path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
