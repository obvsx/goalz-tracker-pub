"""Goals & changes tab: one goals version, optionally with track changes against an earlier one.

Matching comes from the workbook (change_kind, came_from) through changes.py; nothing is
re-matched here. Every (version, compared-with) pair is rendered once; the state script shows
the chosen one, so the page works from disk without a server."""
from __future__ import annotations

import re

import changes as CH
from pages import common as C
from pages import diff as D
from pages.issues import issues_cell, problems_of
from pages.columns import GOALS_COLS, colgroup
from pages.results import missing_of
from pages.shell import esc
from pages.symbols import MOVED, MOVED_ICON_SVG, WARNING

DIRECTION_WORDS = {"higher_better": "higher is better", "lower_better": "lower is better",
                   "fixed": "fixed target", "unknown": "direction not stated", "": "direction not stated"}
FILTER_WORDS = (("changed", "changed"), ("moved", "moved"), ("split", "split"), ("merged", "merged"),
                ("new", "new"), ("removed", "removed"), (CH.RESTRUCTURED, "restructured"))
WARNING_WORDS = (("eased", "target eased", "targets eased"), ("methodology", "methodology changed", "methodology changed"),
                 ("unit", "unit changed", "units changed"))


# ---------------------------------------------------------------- track-change pieces

def num_cell(old: str, new: str, fmt) -> str:
    """A number with its change (pages/diff.py, shared with the compare page). Equal values show plainly."""
    out = D.num_change(old, new, fmt)
    if out and "<" not in out and CH._dec(new) is None:
        out = '<span class="tgt-text">%s</span>' % out  # a worded target wraps between words
    return out


text_diff = D.text_diff


def _links(word: str, ids, scope: str, prefix: str = "") -> str:
    """The moved icon(s) at the start of the label cell, each a link to the other place ('moved to M04')."""
    return "".join('<a class="mv-icon chg-only" href="#%s" aria-label="%s" title="%s">%s</a>' % (
        esc(D.anchor_id(scope, prefix + i)), esc("%s %s" % (word, i)), esc("%s %s" % (word, i)), MOVED_ICON_SVG) for i in ids)


FROM_WORD = {"moved": "moved from", "split": "split from", "merged": "merged from"}
TO_WORD = {"moved": "moved to", "split": "split into", "merged": "merged into"}


def _badge(kind: str) -> str:
    return '<span class="badge badge-%s">%s</span>' % (kind, kind.upper())


def _wfmt(_it=None):
    """Page weights are already percent of the scorecard (weights.shown_plan), in every version."""
    def f(v):
        d = CH._dec(v)
        if d is None:
            return v or ""
        return C.weight(d)
    return f


def _vfmt(v):
    return C.value(v) if CH._dec(v) is not None else (v or "")


# ---------------------------------------------------------------- one table

def _warnings(chg: CH.ItemChange, period: str, item: dict) -> str:
    out = []
    note = (item or {}).get("change_note") or ""
    direction = DIRECTION_WORDS.get((item or {}).get("direction", ""), "")
    for fc in chg.changes:
        if fc.period not in (None, period):
            continue
        if "eased" in fc.flags:
            what = {"target_value": "target eased", "min_value": "scale point eased (minimum)",
                    "threshold_min": "minimum threshold eased"}.get(fc.field, "%s eased" % fc.field)
            txt = "%s %s: %s → %s" % (WARNING, what, _vfmt(fc.old), _vfmt(fc.new))
            if fc.field != "threshold_min":
                txt += " (%s)" % direction
            out.append('<span class="pg-warn chg-only">%s <span class="why">— %s</span></span>' % (
                esc(txt), esc(note) if note else "no reason given"))
    flags = chg.flags
    if "methodology" in flags:
        out.append('<span class="pg-warn chg-only">%s methodology changed%s</span>' % (
            WARNING, (' <span class="why">— %s</span>' % esc(note)) if note else ""))
    if "unit" in flags:
        out.append('<span class="pg-warn chg-only">%s unit changed — compare with care</span>' % WARNING)
    return "".join(out)


def _moves(chg: CH.ItemChange, wb, a: str, b: str, scope: str = "") -> str:
    k = chg.kind
    if k == CH.RESTRUCTURED:
        adj = (wb.iteration(b) or {}).get("based_on") or ""
        btn = ""
        if adj and adj != a:
            btn = ' <button type="button" class="pg-link-btn" data-action="compare" data-compare="%s">compare %s with %s</button>' % (
                esc(adj), esc(b), esc(adj))
        return '<span class="pg-move chg-only">%s restructured between %s and %s — compare step by step%s</span>' % (
            MOVED, esc(a), esc(b), btn)
    return ""


def _details(chg, item, prev, issues, wb_issue_words):
    bits = []
    meth_old = (prev or {}).get("methodology", "") if prev else ""
    meth = item.get("methodology") or ""
    if meth or meth_old:
        bits.append("<p><b>Methodology</b> %s</p>" % (text_diff(meth_old, meth) if prev is not None and prev is not item else esc(meth)))
    for field, label in (("formula", "Formula"), ("data_source", "Data source"), ("responsible_unit", "Owner unit"),
                         ("benchmark", "Benchmark"), ("baseline", "Baseline"), ("baseline_text", "Baseline (as written)")):
        if item.get(field):
            bits.append("<p>%s: %s</p>" % (label, esc(item[field])))
    # what changed shows as highlighting in the row; the raw field names stay in the workbook
    if item.get("change_note"):
        bits.append("<p>Reason given: %s</p>" % esc(item["change_note"]))
    if item.get("source"):
        bits.append("<p>Source: %s</p>" % esc(item["source"]))
    return "".join(bits) or "<p>No methodology recorded.</p>"


def _group_order(entries):
    """entries: [(item dict, ItemChange)] → [(key, objective entry | None, [entries])]."""
    objs, by_obj, others = [], {}, {}
    for e in entries:
        it = e[0]
        if it["kind"] == "objective":
            g = [it["item_id"], e, []]
            objs.append(g)
            by_obj[it["item_id"]] = g
    for e in entries:
        it = e[0]
        if it["kind"] == "kr":
            g = by_obj.get(it.get("parent_id"))
            if g is None:
                g = [it.get("parent_id") or "?", None, []]
                objs.append(g)
                by_obj[g[0]] = g
            g[2].append(e)
        elif it["kind"] in ("kpi", "correction", "monitoring"):
            others.setdefault(it["kind"], []).append(e)
    head = [("kpi", None, others["kpi"])] if "kpi" in others else []
    tail = [(k, None, others[k]) for k in ("correction", "monitoring") if k in others]
    return head + [tuple(g) for g in objs] + tail


def version_table(wb, a: str | None, b: str, period: str, issues_for, issue_word) -> str:
    ib, ia = wb.iteration(b) or {}, (wb.iteration(a) or {}) if a else {}
    import weights  # every weight as a share of the whole scorecard (the workbook keeps the source's too)
    pb = {(r["item_id"], r["period"]): r for r in weights.shown_plan(wb, b)}
    pa = {(r["item_id"], r["period"]): r for r in weights.shown_plan(wb, a)} if a else {}
    if a:
        chs = CH.item_changes(wb, a, b)
    else:
        chs = CH.item_changes(wb, b, b)
    entries = []
    for c in chs:
        it = c.item if c.item is not None else c.prev
        entries.append((it, c))
    wf_b, wf_a = _wfmt(ib), _wfmt(ia)
    scope = "%s%s-%s" % (b, a or "", period)  # ids are unique per (version, compared-with, period) table
    items_a = {r["item_id"]: r for r in wb.items(a)} if a else {}
    outgoing = {}  # old id -> [old item, kind, [new ids]]
    for c in (chs if a else []):
        if c.kind in TO_WORD:
            for cid in c.came_from:
                if cid in items_a:
                    outgoing.setdefault(cid, [items_a[cid], c.kind, []])[2].append(c.item_id)
    moved_out = {}
    for cid, (old, k, news) in outgoing.items():
        key = old.get("parent_id") or (old["kind"] if old["kind"] in ("kpi", "correction", "monitoring") else old["item_id"])
        moved_out.setdefault(key, []).append((old, k, news))

    findings_b = [f for f in wb.rows("Checks") if f.get("iteration_id") == b]

    def iss_of(it, prow):
        return issues_cell(problems_of(it, prow), [f for f in findings_b if f.get("item_id") == it["item_id"]],
                           issues_for(it["item_id"]), issue_word, uid="pop-" + D.anchor_id(scope, it["item_id"])[3:])

    def moved_from_row(old, k, news):
        op = pa.get((old["item_id"], period), {})
        t = op.get("target_value") or op.get("target_text", "")
        return ('<tr class="row-moved-from chg-only" id="%s" data-item="%s" data-kind="%s" data-flags="%s">'
                '<td class="lbl">%s<span class="pg-id">%s</span><del class="tc tc-moved"><span class="sr-only">was here </span>%s</del></td>'
                '<td></td><td class="num">%s</td><td></td><td></td><td></td><td></td><td></td></tr>') % (
            esc(D.anchor_id(scope, "from-" + old["item_id"])), esc(old["item_id"]), esc(k), esc(k),
            _links(TO_WORD[k], news, scope), esc(old["item_id"]), esc(old.get("name") or "(no name)"),
            ('<del class="tc tc-moved">%s</del>' % esc(_vfmt(t))) if t else "")

    rows = []
    for key, oentry, members in _group_order(entries):
        trs = []
        for it, c in members:
            prev = c.prev if a else None
            pid = prev["item_id"] if prev else None
            new_p = pb.get((it["item_id"], period), {}) if c.kind != "removed" else {}
            old_p = pa.get((pid, period), {}) if pid else {}
            if not new_p and not old_p:
                continue
            flags = [c.kind] + sorted(c.flags)
            det_id = "gl-" + D.anchor_id("%s%s-%s" % (b, a or "", period), it["item_id"])[3:]
            low = ""
            if a and c.low_confidence and c.kind != "new":
                low = '<span class="pg-low chg-only">matched by similar wording, please confirm it\'s the same goal</span>'
            if c.kind == "removed":
                old_t = (old_p.get("target_value") or old_p.get("target_text", "")) if old_p else ""
                rows_html = (
                    '<tr class="row-removed chg-only" id="%s" data-item="%s" data-kind="removed" data-flags="removed">'
                    '<td class="lbl">%s<span class="pg-id">%s</span>%s'
                    ' <span class="pg-unit">removed in %s</span></td><td class="num">%s</td><td class="num">%s</td><td></td>'
                    '<td></td><td></td><td class="left pg-iss">%s</td><td></td></tr>') % (
                    esc(D.anchor_id(scope, it["item_id"])), esc(it["item_id"]), _badge("removed"), esc(it["item_id"]),
                    D.deleted(it.get("name") or "(no name)"), esc(b),
                    D.deleted(wf_a(old_p.get("weight", ""))) if old_p.get("weight") else "",
                    D.deleted(_vfmt(old_t)) if old_t else "", iss_of(it, old_p))
                trs.append(rows_html)
                continue
            name = text_diff(prev.get("name", ""), it.get("name", "")) if prev else esc(it.get("name") or "")
            if not (it.get("name") or "").strip():
                name = '<span class="wb-noname">%s</span>' % esc((it.get("formula") or it.get("methodology") or "(no name in source)")[:90])
            unit = text_diff(prev.get("unit", ""), it.get("unit", "")) if prev else esc(it.get("unit", ""))
            tag = ""
            lead = ""  # row-kind badge or moved icon: first in the cell, before the id
            if a and c.kind == "new":
                lead = _badge("new")
            elif a and c.kind not in ("same", "changed") + tuple(FROM_WORD):
                tag = '<span class="pg-tag chg-only">%s</span>' % esc(c.kind)
            w = num_cell(old_p.get("weight", "") if prev else new_p.get("weight", ""), new_p.get("weight", ""), wf_b)
            new_t = new_p.get("target_value") or new_p.get("target_text", "")
            old_t = (old_p.get("target_value") or old_p.get("target_text", "")) if prev else new_t
            t = num_cell(old_t, new_t, _vfmt) or "—"
            scale_bits = []
            for col, label in (("min_value", "min"), ("max_value", "max")):
                ov = old_p.get(col, "") if prev else new_p.get(col, "")
                nv = new_p.get(col, "")
                if (ov or nv):
                    scale_bits.append("%s %s" % (label, num_cell(ov, nv, _vfmt)))
            dir_old = DIRECTION_WORDS.get((prev or it).get("direction", ""), "")
            dir_new = DIRECTION_WORDS.get(it.get("direction", ""), "")
            direction = esc(dir_new) if dir_old == dir_new else D.num_change("", "", str, dir_old, dir_new)
            cls = {"new": "row-new", "moved": "row-moved-to", "split": "row-moved-to", "merged": "row-moved-to"}.get(c.kind, "") if a else ""
            trs.append(
                '<tr class="%s" id="%s" data-item="%s" data-kind="%s" data-flags="%s" data-missing="%s">'
                '<td class="lbl">%s<span class="pg-id">%s</span>%s<span class="pg-unit">%s</span>%s%s%s%s</td>'
                '<td class="num">%s</td><td class="num">%s</td><td class="num">%s</td><td class="left">%s</td>'
                '<td class="left pg-unit">%s</td><td class="left pg-iss">%s</td>'
                '<td><button type="button" class="pg-det-btn" aria-expanded="false" aria-controls="%s" data-open-id="%s">details</button></td></tr>'
                '<tr class="pg-details" id="%s" data-open-id="%s" hidden><td colspan="8">%s</td></tr>' % (
                    cls, esc(D.anchor_id(scope, it["item_id"])), esc(it["item_id"]), esc(c.kind if a else "same"), esc(" ".join(flags)),
                    esc(" ".join(x for x in missing_of(it, new_p, {}).split() if x != "results")),
                    (_links(FROM_WORD[c.kind], list(c.came_from), scope, "from-") if a and c.kind in FROM_WORD else lead),
                    esc(it["item_id"]), name, unit, tag, _moves(c, wb, a, b, scope) if a else "", low,
                    _warnings(c, period, it) if a else "",
                    w, t, " · ".join(scale_bits), direction, esc(it.get("kr_type") or ""), iss_of(it, new_p),
                    esc(det_id), esc(det_id), esc(det_id), esc(det_id),
                    _details(c, it, prev, issues_for(it["item_id"]), issue_word)))
        for old, k, news in moved_out.pop(key, []):
            trs.append(moved_from_row(old, k, news))
        if not trs:
            continue
        if oentry is not None:
            o, oc = oentry
            oprev = oc.prev if a else None
            gname = text_diff(oprev.get("name", ""), o.get("name", "")) if oprev else esc(o.get("name") or "(objective %s, no name in source)" % o["item_id"])
            if a and oc.kind == "removed":
                gname = _badge("removed") + D.deleted(o.get("name", ""))
            elif a and oc.kind == "new":
                gname = _badge("new") + gname
            onew = pb.get((o["item_id"], period), {})
            oold = pa.get((oprev["item_id"], period), {}) if oprev else {}
            ow = num_cell(oold.get("weight", "") if oprev else onew.get("weight", ""), onew.get("weight", ""), lambda v: wf_b(v))
            head = '<tr class="pg-group" data-kind="group"><td class="lbl"><span class="pg-id">%s</span>%s%s</td><td class="num">%s</td><td colspan="4"></td><td class="left pg-iss">%s</td><td></td></tr>' % (
                esc(o["item_id"]), gname, ('<span class="pg-tag chg-only">%s</span>' % esc(oc.kind)) if a and oc.kind not in ("same", "changed", "new", "removed") else "", ow,
                iss_of(o, onew))
        else:
            head = '<tr class="pg-group" data-kind="group"><td class="lbl" colspan="8">%s</td></tr>' % esc(
                {"kpi": "RUN / KPI", "correction": "Correction", "monitoring": "Monitoring"}.get(key, key))
        rows.append(head + "".join(trs))
    left = [x for v in moved_out.values() for x in v]
    if left:
        rows.append('<tr class="pg-group chg-only" data-kind="group"><td class="lbl" colspan="8">earlier place</td></tr>'
                    + "".join(moved_from_row(old, k, news) for old, k, news in left))
    if not rows:
        return '<p class="pg-note">%s sets nothing for %s.</p>' % (esc(C.plan_words(b)), esc(period))
    return D.drop_dead_links('<table class="pg-table" data-cols="goals">%s<thead><tr><th class="left lbl">Goal / metric</th><th>Weight</th>'
            '<th>Target</th><th>Scale points</th><th class="left">Direction</th><th class="left">Type</th>'
            '<th class="left pg-iss-col">Issues</th><th><span class="sr-only">Details</span></th></tr></thead>'
            '<tbody>%s</tbody></table>' % (colgroup(GOALS_COLS), "".join(rows)))


def summary_strip(wb, a: str, b: str) -> str:
    s = CH.summarise(wb, a, b)
    items = ['<button type="button" class="pg-filter" data-filter="%s" aria-pressed="false">%d %s</button>' % (k, s[k], w)
             for k, w in FILTER_WORDS if s.get(k)]
    warns = ['<button type="button" class="pg-filter" data-filter="%s" aria-pressed="false">%s %d %s</button>' % (
        k, WARNING, s[k], one if s[k] == 1 else many) for k, one, many in WARNING_WORDS if s.get(k)]
    if not items and not warns:
        body = '<span>no changes</span>'
    else:
        body = "".join(items) + ('<span class="rule" aria-hidden="true"></span>' + "".join(warns) if warns else "")
    return ('<div class="pg-strip chg-only" role="group" aria-label="Changes %s → %s">'
            '<span>Changes vs %s:</span>%s'
            '<label class="pg-ctl"><input type="checkbox" data-toggle="only-changed"> only changed</label>'
            '<button type="button" class="pg-link-btn" data-action="clear-filters">show all</button></div>') % (
        esc(a), esc(b), esc(a), body)


def goals_tab(wb, issues_for, issue_word):
    """(html, config) for the tab. config: versions, ancestors, defaults (version, compare, toggles)."""
    plans = wb.plan_iterations()
    ids = [p["iteration_id"] for p in plans]
    anc = {i: C.ancestors(wb, i) for i in ids}
    default_v = C.default_version(wb)
    cfg = {"versions": ids, "ancestors": anc,
           "defaults": {"version": default_v, "compare": (anc.get(default_v) or [None])[0],
                        "toggles": {"changes": False, "only-changed": False}}}
    opts = "".join('<option value="%s">%s</option>' % (esc(p["iteration_id"]), esc(C.version_label(wb, p))) for p in reversed(plans))
    cmp_opts = '<option value="">nothing</option>' + "".join(
        '<option value="%s">%s</option>' % (esc(p["iteration_id"]), esc(C.version_label(wb, p))) for p in reversed(plans))
    controls = ('<div class="pg-strip"><label class="pg-ctl">Version <select data-select="version">%s</select></label>'
                '<label class="pg-ctl"><input type="checkbox" data-toggle="changes" aria-keyshortcuts="C"> Changes</label>'
                '<label class="pg-ctl">vs <select data-select="compare">%s</select></label>'
                '<span class="pg-note" data-single-note hidden>%s</span></div>') % (
                    opts, cmp_opts, "only one version, nothing to compare" if len(ids) < 2
                    else "the first version: nothing earlier to compare with")
    notice = ""  # the page-level "Newer draft" banner (pages/product.py) already links its changes (K8)
    info = []
    for p in plans:
        it = p
        state = ("✓ signed %s" % C.ddmm(it.get("signed_date", ""))) if it.get("signed") == "yes" else '<span class="pg-draft">DRAFT</span> — not signed'
        stage = ""
        if it.get("stage") and it.get("stage") != "signed":
            stage = " · review stage: %s%s" % (esc(it["stage"]), (" " + esc(C.ddmm(it["stage_date"]))) if it.get("stage_date") else "")
        info.append('<p class="pg-note" data-version-panel="%s" hidden>Showing %s · %s%s · %s</p>' % (
            esc(it["iteration_id"]), esc(C.plan_words(it["iteration_id"])), state if "DRAFT" in state else esc(state), stage,
            esc(it.get("source_file") or "no source file")))
    panels = []
    for b in ids:
        compares = anc.get(b) or [None]
        for a in compares:
            periods_here = [p for p in C.PERIODS if any(r["period"] == p for r in wb.plan(b))
                            or (a and any(r["period"] == p for r in wb.plan(a)))]
            inner = []
            if a:
                try:
                    inner.append(summary_strip(wb, a, b))
                except ValueError as e:
                    inner.append('<p class="pg-note">%s</p>' % esc(e))
                    continue
            for period in C.PERIODS:
                if period in periods_here:
                    tbl = version_table(wb, a, b, period, issues_for, issue_word)
                else:
                    tbl = '<p class="pg-note">%s sets nothing for %s.</p>' % (esc(C.plan_words(b)), esc(period))
                inner.append('<div data-period-panel="%s" hidden>%s</div>' % (period, tbl))
            panels.append('<div data-goals="%s|%s" hidden>%s</div>' % (esc(b), esc(a or ""), "".join(inner)))
    return controls + notice + "".join(info) + "".join(panels), cfg
