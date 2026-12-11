"""Results tab: per period, the plan in force with its facts, attainment and both semaforo scores.

Numbers come from render.score_period (the snapshot uses the same call), so the page, the snapshot
and the web app agree."""
from __future__ import annotations

import os
import re
from decimal import Decimal

from pages import common as C
from pages.shell import esc
from pages.symbols import DATA_PROBLEM

GROUP_LABEL = {"kpi": "RUN / KPI", "correction": "Correction", "monitoring": "Monitoring"}
CHECK_FIELDS = (("targets", lambda it, p, f: (p.get("target_value") or p.get("target_text") or "").strip()),
                ("units", lambda it, p, f: (it.get("unit") or "").strip()),
                ("baseline", lambda it, p, f: (it.get("baseline") or it.get("baseline_text") or "").strip()),
                ("methodology", lambda it, p, f: (it.get("methodology") or "").strip()),
                ("direction", lambda it, p, f: (it.get("direction") or "unknown") != "unknown"),
                ("source_owner", lambda it, p, f: (it.get("data_source") or "").strip() and (it.get("responsible_unit") or "").strip()),
                ("results", lambda it, p, f: (f.get("fact_value") or f.get("fact_text") or f.get("agreed_attainment") or "").strip()))


def missing_of(it, p, f) -> str:
    """Readiness rows this item fails, for #missing=… filters."""
    return " ".join(name for name, ok in CHECK_FIELDS if not ok(it, p or {}, f or {}))


class PrevYear:
    """Facts of last year's workbook (<Product>_<Year-1>.xlsx next to this one), for the trend."""

    def __init__(self, wb, wb_path):
        self.wb = None
        self.year = None
        try:
            from check import prev_year_path
            path = prev_year_path(wb, os.path.dirname(os.path.abspath(wb_path)))
            if path:
                from workbook import Workbook
                self.wb = Workbook.load(path)
                self.year = int(self.wb.about().get("year", "0"))
        except Exception:  # noqa: BLE001 - a broken neighbour never breaks this page
            self.wb = None

    def fact(self, item_id, period):
        if not self.wb or not item_id:
            return None
        f = self.wb.facts_in_force(period).get(item_id)
        return (f.get("fact_value") or f.get("fact_text") or None) if f else None


def _score(label, value_frac, color, why=""):
    shape = C.band_color(color) if color and value_frac is not None else ""
    shown = C.pct(value_frac) if value_frac is not None else "—"
    return ('<div class="pg-score"><div class="score-label">%s</div><div class="score-value">%s<span class="num">%s</span></div>%s</div>') % (
        esc(label), shape, esc(shown), ('<div class="why">%s</div>' % esc(why)) if why else "")


def _details(item, p, f, r, issues):
    bits = []
    if item.get("methodology"):
        bits.append("<p><b>Methodology</b> %s</p>" % esc(item["methodology"]))
    if item.get("formula"):
        bits.append("<p><b>Formula</b> %s</p>" % esc(item["formula"]))
    if item.get("aggregation") and item["aggregation"] != "unknown":
        bits.append("<p>Aggregation: %s%s</p>" % (esc(item["aggregation"]), (" — " + esc(item["aggregation_detail"])) if item.get("aggregation_detail") else ""))
    if item.get("data_source") or item.get("responsible_unit"):
        bits.append("<p>Data source: %s · owner unit: %s</p>" % (esc(item.get("data_source") or "not stated"), esc(item.get("responsible_unit") or "not stated")))
    if r and r.get("agreed"):
        bits.append("<p><b>Agreed attainment</b> %s %% — %s</p>" % (esc(C.fixed(f.get("agreed_attainment"))), esc(r.get("agreed_reason") or "no reason given")))
    if r and r.get("raw") is not None and r.get("att") is not None and r["raw"] != r["att"]:
        bits.append("<p>Before cap and floor: %s</p>" % esc(C.pct(r["raw"])))
    if f.get("reported_attainment"):
        bits.append("<p>The source states %s %%</p>" % esc(C.fixed(f["reported_attainment"])))
    if f.get("comment"):
        bits.append("<p>Comment: %s</p>" % esc(f["comment"]))
    probs = "; ".join(x for x in (item.get("source_problem"), (p or {}).get("source_problem"), f.get("source_problem")) if x)
    if probs:
        bits.append('<p>%s Source problem: %s</p>' % (DATA_PROBLEM, esc(probs)))
    for iss in issues:
        bits.append("<p>Review issue %s (%s): %s</p>" % (esc(iss["issue_id"]), esc(iss.get("category", "")), esc(iss.get("text", ""))))
    src = f.get("source") or (p or {}).get("source")
    if src:
        bits.append("<p>Source: %s</p>" % esc(src))
    return "".join(bits) or "<p>No methodology recorded.</p>"


def period_panel(wb, wb_path, period, prev: PrevYear, issues_for) -> str:
    import render
    from readiness import scale_text
    from shared import load_scoring
    S = load_scoring()
    ref, rows = wb.plan_rows_in_force(period)
    if not rows:
        return '<div data-period-panel="%s" hidden><p class="pg-note">No goals for %s in the version in force.</p></div>' % (period, period)
    fid = wb.fact_iteration_for(period)
    d = render.score_period(wb, fid, period, at_fact=False)
    plan_id = d["plan_iteration"]
    head = []
    it = wb.iteration(plan_id) or {}
    if d["ref"].provisional:
        head.append('<span class="pg-draft">DRAFT</span> %s — not signed' % esc(C.plan_words(plan_id)))
    else:
        head.append('Approved %s · ✓ signed %s' % (esc(C.plan_words(plan_id)), esc(C.ddmm(it.get("signed_date", "")) or "(no date)")))
    if fid:
        conf = wb.results_confirmed(period)
        head.append("%s · %s" % (esc(C.plan_words(fid)), "confirmed" if conf else "preliminary"))
    why = "" if fid else "no results yet"
    entered, expected = d["entered"]
    partial = bool(fid) and entered < expected
    if partial:  # no band on an incomplete quarter: missing results would paint it red
        why = "%d of %d results entered" % (entered, expected)
    scores = "".join((
        _score("Weighted", d["final"] if fid else None,
               None if partial else (S.semaforo_color(d["final"]) if d["final"] is not None else None), why),
        _score("Semaforo (by KR)", d["sema_kr"] if fid else None, None if partial else d["sema_kr_color"], why),
        _score("Semaforo (by objective)", d["sema_obj"] if fid else None, None if partial else d["sema_obj_color"], why),
        ('<div class="pg-score"><div class="score-label">Grade</div><div class="score-value">%s</div></div>' % esc(d["grade"])) if fid and d["grade"] else "",
    ))
    notes = []
    if fid and not partial and d["sema_kr_color"] != d["sema_obj_color"]:
        notes.append("Same figure, two marks: Semaforo (by objective) bands each objective, Semaforo (by KR) "
                     "each key result; each mark follows the share of weight in each band (20 % rule).")
    if partial:
        notes.append("%d of %d results entered; the missing ones count as 0 %% until they arrive, "
                     "so the scores are not final." % (entered, expected))
    if d["correction"] is not None and fid:
        notes.append("Correction ×%s applied: %s before the correction." % (C.fixed(d["correction"]), C.pct(d["total"])))
    n, share = d["unscored"]
    if n and fid:
        notes.append("%s %d KR%s carry weight but cannot be scored (%s of the weight)." % ("⚠", n, "s" if n > 1 else "", C.pct(share)))
    rules = '<div class="pg-rules">Scoring rules: <b>%s</b></div>' % esc(scale_text(wb, period))
    # table
    facts = wb.facts_in_force(period) if fid else {}
    by_id = {r["item"]["item_id"]: r for r in d["rows"]}
    items = [r["item"] for r in d["rows"]] + [x for x in d["items"].values() if x["kind"] == "objective"]
    rank = list(d["items"])
    body = []
    if not fid:
        body.append('<tr class="pg-empty-row"><td colspan="7">no results yet for %s</td></tr>' % esc(period))
    for gkey, obj, members in render.ordered_groups(sorted(items, key=lambda x: rank.index(x["item_id"]))):
        trs = []
        for it_row in members:
            r = by_id.get(it_row["item_id"])
            if r is None:
                continue
            item, p, f = r["item"], r["plan"], r["fact"]
            iid = item["item_id"]
            scored = item["kind"] in ("kr", "kpi")
            off = scored and r["att"] is not None and fid and r["att"] <= Decimal("0.85")
            tgt = C.value(p.get("target_value")) or esc(p.get("target_text") or "") or "—"
            fact = C.value(f.get("fact_value")) or esc(f.get("fact_text") or "") or ("—" if fid else "")
            if scored and fid:
                att = '%s<span class="num">%s</span>' % (C.band(r["att"], S), esc(C.pct(r["att"])))
                if r.get("agreed"):
                    att += '<span class="pg-agreed" title="%s">agreed</span>' % esc(r.get("agreed_reason") or "no reason given")
            elif item["kind"] == "correction":
                att = '<span class="num">×%s</span>' % esc(C.fixed(f.get("fact_value"))) if f.get("fact_value") else ""
            elif item["kind"] == "monitoring":
                att = '<span class="pg-unit">monitoring, not scored</span>'
            else:
                att = ""
            if scored and fid and r["input"].formula == "binary" and not r.get("agreed"):
                done = r["att"] is not None and r["att"] > 0
                att += ('<span class="pg-tag" title="Binary key result: a result of 1 means done, '
                        'anything else not done">%s</span>') % ("done" if done else "not done")
            elif scored and fid and r["input"].formula == "scale_points" and render.kr_type_of(item) == "kpi":
                att += ('<span class="pg-tag" title="KPI: scored on its own minimum / target / maximum '
                        'points">KPI points</span>')
            if scored and not r["input"].include_in_semaforo:
                att += '<span class="pg-tag">not in semaforo</span>'
            if scored and item.get("direction") not in ("higher_better", "lower_better"):
                att += ('<span class="pg-tag" title="Items.direction is not set; scored as higher is better">'
                        'direction unknown</span>')
            trend = ""
            pv = prev.fact(item.get("prev_year_item"), period)
            if pv is not None:
                trend = '<span class="pg-trend">%s: %s</span>' % (prev.year, C.value(pv) or esc(pv))
            name = item.get("name") or render.display_name(item)[:90] or "(no name in source)"
            det_id = "res-%s-%s" % (period, re.sub(r"[^A-Za-z0-9_-]", "_", iid or ""))
            trs.append(
                '<tr data-item="%s" data-kind="%s" data-missing="%s">'
                '<td class="lbl">%s<span class="pg-id">%s</span>%s<span class="pg-unit">%s</span></td>'
                '<td class="num">%s</td><td class="num">%s</td><td class="num result-cell">%s</td>'
                '<td class="num attain">%s</td><td>%s</td>'
                '<td><button type="button" class="pg-det-btn" aria-expanded="false" aria-controls="%s" data-open-id="%s">details</button></td></tr>'
                '<tr class="pg-details" id="%s" data-open-id="%s" hidden><td colspan="7">%s</td></tr>' % (
                    esc(iid), esc(item["kind"]), esc(missing_of(item, p, f)),
                    "",  # off target: the red band shape says it (the flag means a data problem to check)
                    esc(iid), esc(name), esc(item.get("unit", "")),
                    esc(C.weight(r["weight"])) if r["weight"] is not None and scored else "",
                    tgt, fact, att, trend, esc(det_id), esc(det_id), esc(det_id), esc(det_id),
                    _details(item, p, f, r, issues_for(iid))))
        if not trs:
            continue
        if obj is not None:
            st = d["objectives"].get(obj["item_id"], {})
            sub = st.get("subtotal") if fid else None
            gname = obj.get("name") or "(objective %s)" % obj["item_id"]
            stats = '<span class="num">%s</span> %s<span class="num">%s</span>' % (
                esc(C.weight(st.get("weight"))) if st.get("weight") is not None else "",
                C.band_color(st.get("color")) if fid else "", esc(C.pct(sub)) if sub is not None else "")
            head_row = '<tr class="pg-group"><td class="lbl"><span class="pg-id">%s</span>%s</td><td colspan="6">%s</td></tr>' % (
                esc(obj["item_id"]), esc(gname), stats)
        else:
            head_row = '<tr class="pg-group"><td class="lbl" colspan="7">%s</td></tr>' % esc(GROUP_LABEL.get(gkey, gkey))
        body.append(head_row + "".join(trs))
    total = ""
    if fid:
        total = '<tr class="total-row"><td class="lbl">Total</td><td class="num">%s</td><td></td><td></td><td class="num">%s<span class="num">%s</span></td><td colspan="2"></td></tr>' % (
            esc(C.weight(d["weight_sum"])), C.band(d["total"], S) if d["total"] is not None else "", esc(C.pct(d["total"])))
    table = ('<table class="pg-table"><thead><tr><th class="left lbl">Goal / metric</th><th>Weight</th><th>Target</th>'
             '<th>Result</th><th>Attainment</th><th class="left">Last year</th><th><span class="sr-only">Details</span></th></tr></thead>'
             '<tbody>%s%s</tbody></table>') % ("".join(body), total)
    return ('<div data-period-panel="%s" hidden><p class="pg-note">%s</p><div class="pg-scores">%s</div>%s%s%s</div>') % (
        period, " · ".join(head), scores, rules, "".join('<p class="pg-note">%s</p>' % esc(n) for n in notes), table)


def results_tab(wb, wb_path, issues_for) -> str:
    prev = PrevYear(wb, wb_path)
    return "".join(period_panel(wb, wb_path, p, prev, issues_for) for p in C.PERIODS)
