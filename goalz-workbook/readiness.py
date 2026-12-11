"""The readiness checklist (spec §7.3) as data: one cell per row and period.

    readiness(wb, today) -> {row: {period: Cell}}
    worst(table, period) -> (row, Cell) | None
    goals_light(wb) -> (state, note)            yearly
    results_light(wb, period, today) -> (state, note)

Counts (n/m) cover the weighted kr/kpi items of the version in force for the period. Pure data.
"""
from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

PERIODS = ("Q1", "Q2", "Q3", "Q4", "FY")
ROWS = ("versions", "draft", "signed", "stage", "weights_objectives", "weights_krs", "targets",
        "units", "no_empty_objectives", "baseline", "methodology", "scale", "direction",
        "source_owner", "results", "issues", "findings")
LABELS = {"versions": "Versions of goals", "draft": "Draft version", "signed": "Signed version",
          "stage": "Review stage", "weights_objectives": "Weights: objectives",
          "weights_krs": "Weights: KRs", "targets": "Target values", "units": "Units filled",
          "no_empty_objectives": "No empty objectives", "baseline": "Baseline values",
          "methodology": "Methodology filled in", "scale": "Scale: caps, floors, points",
          "direction": "Direction known", "source_owner": "Data source / owner unit",
          "results": "Results entered", "issues": "Open review issues",
          "findings": "Script check findings"}
# rows whose missing items can filter the product page
COUNT_ROWS = ("targets", "units", "baseline", "methodology", "direction", "source_owner", "results")
QUARTER_END = {"Q1": (3, 31), "Q2": (6, 30), "Q3": (9, 30), "Q4": (12, 31), "FY": (12, 31)}
STAGE_WORDS = {"draft": "draft", "submitted": "submitted", "returned": "returned with comments", "signed": "signed"}


@dataclass
class Cell:
    state: str            # "ok" | "partial" | "missing" | "na" | "info"
    text: str
    n: int | None = None
    m: int | None = None
    missing_items: tuple = ()


def ddmmyyyy(iso: str) -> str:
    try:
        d = _dt.date.fromisoformat((iso or "")[:10])
    except ValueError:
        return iso or ""
    return d.strftime("%d.%m.%Y")


def _num(v):
    v = (v or "").strip()
    if not v:
        return None
    try:
        return Decimal(v)
    except InvalidOperation:
        return None


def _fmt(d: Decimal) -> str:
    s = format(d.quantize(Decimal("0.01")).normalize(), "f")
    return s.replace(".", ",")


def period_end(wb, period: str) -> _dt.date | None:
    try:
        year = int(wb.about().get("year", ""))
    except ValueError:
        return None
    m, d = QUARTER_END[period]
    return _dt.date(year, m, d)


def results_due(wb, period: str) -> _dt.date | None:
    """Quarter end + results_due_days; the quarter end when the days are not stated."""
    end = period_end(wb, period)
    if end is None:
        return None
    try:
        days = int((wb.about().get("results_due_days") or "").strip())
    except ValueError:
        return end
    return end + _dt.timedelta(days=days)


# ---------------------------------------------------------------- the version in force

def _covers(it, period):
    return it.get("scope") in ("FY", period)


def _in_force(wb, period):
    """(ref, {item_id: (item, plan_row)}, weighted kr/kpi [(item, plan_row)], objectives [item], scale)."""
    ref, rows = wb.plan_rows_in_force(period)
    weighted = []
    for iid, (it, p) in rows.items():
        if it.get("kind") in ("kr", "kpi") and _num(p.get("weight")) not in (None, Decimal(0)):
            weighted.append((it, p))
    order = {}
    for it_id in (ref.fy, ref.quarter):
        for i, r in enumerate(wb.items(it_id or "")):
            order.setdefault(r["item_id"], i)
    weighted.sort(key=lambda x: order.get(x[0]["item_id"], 999))
    objectives = []
    seen = set()
    for it_id in (ref.fy, ref.quarter):
        for r in wb.items(it_id or ""):
            if r.get("kind") == "objective" and r.get("change_kind") != "removed" and r["item_id"] not in seen:
                seen.add(r["item_id"])
                objectives.append(r)
    base = wb.iteration(ref.fy) if ref.fy else (wb.iteration(ref.quarter) if ref.quarter else None)
    scale = Decimal(100) if (base or {}).get("weight_scale") == "percent" else Decimal(1)
    basis = (base or {}).get("weight_basis") or "of_total"
    return ref, rows, weighted, objectives, scale, basis


def _count(weighted, has) -> Cell:
    m = len(weighted)
    if m == 0:
        return Cell("na", "n/a", 0, 0)
    miss = tuple(it["item_id"] for it, p in weighted if not has(it, p))
    n = m - len(miss)
    state = "ok" if n == m else ("missing" if n == 0 else "partial")
    return Cell(state, "%d/%d" % (n, m), n, m, miss)


def rules_note(rules: dict, items=()) -> str:
    """'scale points 75 / 100 / 140 · cap 140 % · objective cap 120 %' or 'default rules'."""
    parts = []
    f = rules.get("formula")
    if f == "scale_points":
        parts.append("scale points")
    elif f == "deviation":
        parts.append("deviation formula")
    elif f == "ratio":
        parts.append("ratio formula")
    for key, label in (("cap", "cap"), ("floor", "floor"), ("objective_cap", "objective cap")):
        if rules.get(key) not in (None, ""):
            parts.append("%s %s %%" % (label, str(rules[key]).replace(".", ",")))
    if rules.get("floor_mode") == "clamp":
        parts.append("below floor counts as the floor")
    if rules.get("correction_applies") == "yes":
        parts.append("correction applies")
    if rules.get("grades"):
        parts.append("grades " + rules["grades"].replace(";", " · "))
    return " · ".join(parts) if parts else "default rules"


def scale_text(wb, period: str) -> str:
    """The scoring-rules note of the version in force for a period."""
    ref, _rows, weighted, _o, _s, _b = _in_force(wb, period)
    return _scale_text(wb, ref, weighted)


def _scale_text(wb, ref, weighted) -> str:
    plan_it = ref.quarter or ref.fy
    rules = wb.rules_for(plan_it, ref.provisional) if plan_it else {}
    text = rules_note(rules)
    if rules.get("formula") == "scale_points":
        pts = set()
        for it, p in weighted:
            vals = [p.get(c) for c in ("min_coef", "target_coef", "max_coef") if (p.get(c) or "").strip()]
            if vals:
                pts.add(" / ".join(_fmt(_num(v) * 100) if _num(v) is not None and _num(v) <= 5 else v for v in vals))
        if len(pts) == 1:
            text = text.replace("scale points", "scale points " + pts.pop(), 1)
    own = sum(1 for it, _p in weighted if any((it.get(c) or "").strip() for c in ("threshold_min", "threshold_max")))
    if own:
        text += " · %d item%s with own thresholds" % (own, "s" if own > 1 else "")
    return text


# ---------------------------------------------------------------- rows

def _open_issues(wb):
    verdict = {}
    for c in wb.rows("Issue checks"):
        verdict[c["issue_id"]] = c.get("your_verdict") or c.get("verdict")
    return [i for i in wb.rows("Issues") if verdict.get(i["issue_id"]) not in ("fixed", "obsolete")]


def _period_cells(wb, period, today) -> dict:
    out = {}
    plans = [p for p in wb.plan_iterations() if _covers(p, period)
             and any(r.get("period") == period for r in wb.plan(p["iteration_id"]))]
    ref, rows, weighted, objectives, scale, basis = _in_force(wb, period)
    has_plan = bool(rows)
    # versions
    if plans:
        ids = [p["iteration_id"] for p in plans]
        rng = ids[0] if len(ids) == 1 else "%s–%s" % (ids[0], ids[-1])
        out["versions"] = Cell("info", "%d (%s)" % (len(ids), rng), len(ids), None)
    elif wb.plan_iterations():
        out["versions"] = Cell("na", "no goals for %s" % period, 0, None)
    else:
        out["versions"] = Cell("missing", "none", 0, None)
    # signed + draft
    signed_ids = [p["iteration_id"] for p in plans if p.get("signed") == "yes"]
    last_signed = signed_ids[-1] if signed_ids else None
    if not ref.provisional and has_plan:
        sid = ref.quarter or ref.fy
        it = wb.iteration(sid) or {}
        out["signed"] = Cell("ok", ("%s %s" % (sid, ddmmyyyy(it.get("signed_date", "")))).strip())
    elif plans:
        out["signed"] = Cell("missing", "not signed")
    else:
        out["signed"] = Cell("na", "n/a")
    newer = [p for p in plans if p.get("signed") != "yes" and
             (last_signed is None or [x["iteration_id"] for x in plans].index(p["iteration_id"]) >
              [x["iteration_id"] for x in plans].index(last_signed))]
    if newer:
        d = newer[-1]
        out["draft"] = Cell("partial", "%s draft" % d["iteration_id"])
    else:
        out["draft"] = Cell("ok", "none")
    # stage of the latest version
    if plans:
        last = plans[-1]
        st = last.get("stage", "")
        if st:
            txt = "%s %s" % (last["iteration_id"], STAGE_WORDS.get(st, st))
            if last.get("stage_date"):
                txt += " " + ddmmyyyy(last["stage_date"])
            out["stage"] = Cell("ok" if st == "signed" else "info", txt)
        else:
            out["stage"] = Cell("na", "not recorded")
    else:
        out["stage"] = Cell("na", "n/a")
    if not has_plan:
        for r in ("weights_objectives", "weights_krs", "targets", "units", "no_empty_objectives", "baseline",
                  "methodology", "scale", "direction", "source_owner"):
            out[r] = Cell("na", "no goals")
    else:
        # weights
        total = Decimal(0)
        obj_w = {}
        kr_w = {}
        for iid, (it, p) in rows.items():
            w = _num(p.get("weight"))
            if w is None:
                continue
            if it.get("kind") == "objective":
                obj_w[iid] = w
            elif it.get("kind") == "kr":
                kr_w.setdefault(it.get("parent_id"), []).append(w)
            elif it.get("kind") == "kpi":
                total += w
        for o in objectives:
            oid = o["item_id"]
            if oid in obj_w:
                total += obj_w[oid]
            elif basis == "of_total":
                total += sum(kr_w.get(oid, []), Decimal(0))
        pct = total * (Decimal(100) / scale)
        ok = abs(pct - 100) <= Decimal("0.15")
        out["weights_objectives"] = Cell("ok" if ok else "missing", _fmt(pct))
        tol = Decimal("0.0015") * scale
        passing = 0
        live_obj = [o for o in objectives if o["item_id"] in kr_w or o["item_id"] in obj_w]
        for o in live_obj:
            oid = o["item_id"]
            s = sum(kr_w.get(oid, []), Decimal(0))
            if basis == "of_total":
                want = obj_w.get(oid)
                good = want is None or abs(s - want) <= tol
            else:
                good = not kr_w.get(oid) or abs(s - scale) <= tol
            passing += good
        mo = len(live_obj)
        out["weights_krs"] = (Cell("na", "n/a", 0, 0) if mo == 0 else
                              Cell("ok" if passing == mo else ("missing" if passing == 0 else "partial"),
                                   "%d/%d obj" % (passing, mo), passing, mo))
        out["targets"] = _count(weighted, lambda it, p: bool((p.get("target_value") or "").strip() or (p.get("target_text") or "").strip()))
        out["units"] = _count(weighted, lambda it, p: bool((it.get("unit") or "").strip()))
        nonempty = [o for o in objectives if any(it.get("parent_id") == o["item_id"] and it.get("kind") == "kr" for it, _p in weighted)]
        mo = len(objectives)
        n = len(nonempty)
        out["no_empty_objectives"] = (Cell("na", "n/a", 0, 0) if mo == 0 else
                                      Cell("ok" if n == mo else ("missing" if n == 0 else "partial"), "%d/%d" % (n, mo), n, mo,
                                           tuple(o["item_id"] for o in objectives if o not in nonempty)))
        out["baseline"] = _count(weighted, lambda it, p: bool((it.get("baseline") or "").strip() or (it.get("baseline_text") or "").strip()))
        out["methodology"] = _count(weighted, lambda it, p: bool((it.get("methodology") or "").strip()))
        out["scale"] = Cell("info", _scale_text(wb, ref, weighted))
        out["direction"] = _count(weighted, lambda it, p: (it.get("direction") or "unknown") != "unknown")
        out["source_owner"] = _count(weighted, lambda it, p: bool((it.get("data_source") or "").strip() and (it.get("responsible_unit") or "").strip()))
    # results
    out["results"] = _results_cell(wb, period, today, weighted)
    # issues (not per period: the open review issues of the product)
    open_n = len(_open_issues(wb))
    out["issues"] = Cell("ok" if open_n == 0 else "partial", "0" if open_n == 0 else "%d open" % open_n, open_n, None)
    # findings for the iterations behind this period
    ids = {x for x in (ref.fy, ref.quarter, wb.fact_iteration_for(period)) if x}
    nf = sum(1 for f in wb.rows("Checks") if not f.get("iteration_id") or f.get("iteration_id") in ids)
    out["findings"] = Cell("ok" if nf == 0 else "partial", str(nf), nf, None)
    return out


def _facts_for(wb, period):
    fid = wb.fact_iteration_for(period)
    return fid, (wb.facts_in_force(period) if fid else {})


def _results_cell(wb, period, today, weighted) -> Cell:
    if not weighted:
        return Cell("na", "n/a", 0, 0)
    fid, facts = _facts_for(wb, period)

    def has(it, p):
        f = facts.get(it["item_id"], {})
        return bool((f.get("fact_value") or "").strip() or (f.get("fact_text") or "").strip()
                    or (f.get("agreed_attainment") or "").strip())
    c = _count(weighted, has)
    end = period_end(wb, period)
    due = results_due(wb, period)
    days_stated = (wb.about().get("results_due_days") or "").strip() != ""
    if c.n == c.m:
        confirmed = (wb.iteration(fid) or {}).get("signed") == "yes"
        return Cell("ok" if confirmed else "partial", "%s %s" % (c.text, "confirmed" if confirmed else "preliminary"),
                    c.n, c.m, ())
    if today is not None and due is not None and today <= due:
        if c.n == 0:
            if days_stated:
                return Cell("na", "not due until %s" % due.strftime("%d.%m.%Y"), c.n, c.m, c.missing_items)
            return Cell("na", "not due", c.n, c.m, c.missing_items)
        if today <= (end or due):
            return Cell("na", "%s, not due" % c.text, c.n, c.m, c.missing_items)
        return Cell("partial", "%s, due %s" % (c.text, due.strftime("%d.%m.%Y")), c.n, c.m, c.missing_items)
    if days_stated and due is not None:
        late = (due + _dt.timedelta(days=1)).strftime("%d.%m.%Y")
        return Cell("missing", "late since %s · %s" % (late, c.text), c.n, c.m, c.missing_items)
    return Cell("missing" if c.n == 0 else "partial", c.text, c.n, c.m, c.missing_items)


def readiness(wb, today: _dt.date) -> dict:
    table = {r: {} for r in ROWS}
    for period in PERIODS:
        cells = _period_cells(wb, period, today)
        for r in ROWS:
            table[r][period] = cells[r]
    return table


_RANK = {"missing": 0, "partial": 1}


def worst(table: dict, period: str):
    """The worst cell of a period: missing before partial; ties go to the earlier row."""
    best = None
    for r in ROWS:
        c = table.get(r, {}).get(period)
        if c is None or c.state not in _RANK:
            continue
        if best is None or _RANK[c.state] < _RANK[best[1].state]:
            best = (r, c)
    return best


# ---------------------------------------------------------------- lights

def periods_with_plan(wb) -> list:
    out = []
    for p in PERIODS:
        _ref, rows = wb.plan_rows_in_force(p)
        if rows:
            out.append(p)
    return out


def goals_light(wb) -> tuple:
    """('ok'|'partial'|'missing'|'none', note) for the year's goals (spec §7.3)."""
    if not wb.plan_iterations():
        return "none", "no goals yet"
    ref = wb.plan_in_force("FY")
    signed = bool(ref.fy) and not ref.provisional
    problems = []
    if not signed:
        problems.append("not signed")
    seen = set()
    for p in periods_with_plan(wb):
        cells = _period_cells(wb, p, None)
        wo, wk, tg = cells["weights_objectives"], cells["weights_krs"], cells["targets"]
        if wo.state != "ok" and "weights" not in seen:
            problems.append("%s weights sum to %s" % (p, wo.text))
            seen.add("weights")
        if wk.state not in ("ok", "na") and "krs" not in seen:
            problems.append("%s KR weights %s" % (p, wk.text))
            seen.add("krs")
        if tg.state not in ("ok",) and "targets" not in seen:
            problems.append("%s %s targets" % (p, tg.text))
            seen.add("targets")
    if not problems:
        return "ok", "signed %s" % (ref.fy or "")
    if signed or problems == ["not signed"]:
        return "partial", ", ".join(problems)
    return "missing", ", ".join(problems)


def results_light(wb, period: str, today: _dt.date) -> tuple:
    """Same rule as the web app's results light: every weighted item of the period has a result."""
    _ref, _rows, weighted, _o, _s, _b = _in_force(wb, period)
    if not weighted:
        return "none", "no goals set for %s" % period
    _fid, facts = _facts_for(wb, period)
    done = sum(1 for it, _p in weighted  # the checklist's rule: a value, a text result or an agreed attainment
               if any((facts.get(it["item_id"], {}).get(k) or "").strip()
                      for k in ("fact_value", "fact_text", "agreed_attainment")))
    due = results_due(wb, period)
    if done == len(weighted):
        return "ok", "%d of %d entered" % (done, len(weighted))
    # One due rule for the light, the checklist and the web app: quarter end + results_due_days.
    if done == 0 and due is not None and today is not None and today <= due:
        return "none", "not due until %s" % due.strftime("%d.%m.%Y")
    return ("missing" if done == 0 else "partial"), "%d of %d entered" % (done, len(weighted))


def last_closed_period(today: _dt.date, year: int) -> str:
    """The last quarter of `year` that has ended by `today` (Q1 before the first quarter ends)."""
    if today.year > year:
        return "Q4"
    if today.year < year:
        return "Q1"
    q = (today.month - 1) // 3
    return "Q%d" % max(1, q)
