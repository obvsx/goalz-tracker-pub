"""The approved snapshot: the content of `<Product>_<Year>.snapshot.json` (format in spec/snapshot.md).

    build_snapshot(wb, allow_draft=False, now="2026-12-09T10:00:00") -> dict

The scores come from render.score_period, the same function the product page uses, so the page,
the snapshot and the web app (which scores with the snapshot's rules) show the same numbers.
Numbers are strings written from Decimal, never floats. Pure data: no I/O.
"""
from __future__ import annotations

import os
import sys
from decimal import Decimal, InvalidOperation

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

FORMAT = "goalz-snapshot"
VERSION = 1
PERIODS = ("Q1", "Q2", "Q3", "Q4", "FY")
APP_DEFAULT_RULES = {"formula": "ratio", "cap": "150", "floor": "0"}
ITEM_FIELDS = ("item_id", "kind", "parent_id", "name", "unit", "direction", "methodology", "in_semaforo",
               "prev_year_item", "change_kind", "came_from", "change_note", "threshold_min", "threshold_max",
               "kr_type")
PLAN_FIELDS = ("target_text", "min_value", "max_value", "min_coef", "target_coef", "max_coef")


class NotApproved(Exception):
    pass


def _s(v):
    """'' → None; anything else as a stripped string."""
    v = "" if v is None else str(v).strip()
    return v or None


def _num(v):
    """A workbook number as a canonical decimal string, or None."""
    v = _s(v)
    if v is None:
        return None
    try:
        d = Decimal(v)
    except InvalidOperation:
        return v
    return _dec(d)


def _dec(d, places=None):
    if d is None:
        return None
    d = Decimal(d)
    if places is not None:
        d = d.quantize(Decimal(1).scaleb(-places))
        return format(d, "f")
    s = format(d.normalize(), "f")
    return s if s != "-0" else "0"


def _same(a, b) -> bool:
    try:
        return Decimal(str(a)) == Decimal(str(b))
    except InvalidOperation:
        return str(a).strip().lower() == str(b).strip().lower()


def non_default_rules(rules: dict) -> dict:
    out = {}
    for k, v in sorted(rules.items()):
        if v in (None, ""):
            continue
        if k in APP_DEFAULT_RULES and _same(v, APP_DEFAULT_RULES[k]):
            continue
        out[k] = _num(v) if k in ("cap", "floor", "objective_cap") else v
    return out


def workbook_name(wb) -> str:
    a = wb.about()
    return "%s_%s.xlsx" % (a.get("product", ""), a.get("year", ""))


def is_approved(wb) -> bool:
    ref = wb.plan_in_force("FY")
    return bool(ref.fy) and not ref.provisional


def _period_ref(wb, period, allow_draft):
    return wb.plan_in_force(period, latest=allow_draft)


def build_snapshot(wb, *, allow_draft: bool = False, now: str) -> dict:
    import render
    approved = is_approved(wb)
    if not approved and not allow_draft:
        raise NotApproved("No signed full-year goals in %s. Sign a version, or export a draft with --draft." % workbook_name(wb))
    a = wb.about()
    try:
        year = int(a.get("year", ""))
    except ValueError:
        year = a.get("year") or None

    periods, scores, per_item, rules_by_period = {}, {}, {}, {}
    order = []
    for period in PERIODS:
        ref = _period_ref(wb, period, allow_draft)
        plan_id = ref.quarter or ref.fy
        if plan_id and not wb.plan_rows_in_force(period, latest=allow_draft)[1]:
            plan_id = None  # the plan in force sets nothing for this period (e.g. a year-only plan)
        fid = wb.fact_iteration_for(period)
        it = wb.iteration(plan_id) or {}
        periods[period] = {
            "plan": plan_id, "fy_plan": ref.fy, "quarter_plan": ref.quarter,
            "signed": bool(plan_id) and not ref.provisional,
            "signed_date": _s(it.get("signed_date")) if not ref.provisional else None,
            "stage": _s(it.get("stage")), "stage_date": _s(it.get("stage_date")),
            "draft": bool(plan_id) and ref.provisional,
            "fact_iteration": fid,
            "results_confirmed": wb.results_confirmed(period),
        }
        if not plan_id:
            scores[period] = None
            continue
        d = render.score_period(wb, fid, period, at_fact=False, latest=allow_draft)
        rules_by_period[period] = d["rules"]
        if fid:
            scores[period] = {
                "weighted": _dec(d["final"], 4), "weighted_uncorrected": _dec(d["total"], 4),
                "sema_kr": _dec(d["sema_kr"], 4), "sema_obj": _dec(d["sema_obj"], 4),
                "sema_kr_color": d["sema_kr_color"], "sema_obj_color": d["sema_obj_color"],
                "grade": d["grade"], "correction": _dec(d["correction"]),
            }
        else:
            scores[period] = None
        _ref, rows = wb.plan_rows_in_force(period, latest=allow_draft)
        scored = {r["item"]["item_id"]: r for r in d["rows"]}
        facts = wb.facts_in_force(period) if fid else {}
        # objectives that only exist through their KRs (of_total forms) are in d["items"]
        in_force = dict((iid, item) for iid, (item, _p) in rows.items())
        for iid, item in d["items"].items():
            in_force.setdefault(iid, item)
        for iid, item in in_force.items():
            if iid not in per_item:
                per_item[iid] = {"item": item, "periods": {}}
                order.append(iid)
            else:
                per_item[iid]["item"] = item  # a later period's row (same id) wins for the descriptive fields
            p = rows.get(iid, (None, {}))[1]
            f = facts.get(iid, {})
            r = scored.get(iid)
            if item.get("kind") == "objective":
                st = d["objectives"].get(iid, {})
                weight = _dec(st.get("weight")) if st.get("weight") is not None else None
                att = _dec(st.get("subtotal"), 4) if fid and st.get("subtotal") is not None else None
            else:
                weight = _dec(Decimal(str(r["weight"]))) if r and r["weight"] is not None else _num(p.get("weight"))
                att = _dec(r["att"], 4) if (r and fid and r["att"] is not None) else None
            entry = {"weight": weight, "target": _num(p.get("target_value")),
                     "fact": _num(f.get("fact_value")), "fact_text": _s(f.get("fact_text")),
                     "attainment": att,
                     "agreed_attainment": _num(f.get("agreed_attainment")), "agreed_reason": _s(f.get("agreed_reason"))}
            for c in PLAN_FIELDS:
                entry[c] = _num(p.get(c)) if c != "target_text" else _s(p.get(c))
            per_item[iid]["periods"][period] = entry

    # workbook order: as the items stand in the FY plan, then quarter overlays
    rank = {}
    for it in wb.plan_iterations():
        for r in wb.items(it["iteration_id"]):
            rank.setdefault(r["item_id"], len(rank))
    order.sort(key=lambda x: rank.get(x, 10 ** 6))
    items = []
    for iid in order:
        item = per_item[iid]["item"]
        out = {}
        for c in ITEM_FIELDS:
            if c == "in_semaforo":
                out[c] = "yes" if render.in_semaforo(item) else "no"
            elif c in ("threshold_min", "threshold_max"):
                out[c] = _num(item.get(c))
            else:
                out[c] = _s(item.get(c))
        out["periods"] = {p: per_item[iid]["periods"][p] for p in PERIODS if p in per_item[iid]["periods"]}
        items.append(out)

    fy = periods["FY"]
    fy_it = (wb.iteration(fy["fy_plan"]) or {}) if fy["fy_plan"] else {}
    rules = rules_by_period.get("FY")
    if rules is None:
        rules = next(iter(rules_by_period.values()), {})
    return {
        "format": FORMAT, "version": VERSION,
        "product": a.get("product") or None, "year": year, "owner": _s(a.get("owner")),
        "deadlines": {"goals_due": _s(a.get("goals_due")), "results_due_days": _s(a.get("results_due_days"))},
        # approved = the FY plan exported is signed (with --draft the newest FY plan may be a draft)
        "approved": bool(fy["fy_plan"]) and fy_it.get("signed") == "yes" and (approved or allow_draft),
        "draft": any(periods[p]["draft"] for p in PERIODS),
        "plan": {"iteration_id": fy["fy_plan"], "signed": fy_it.get("signed") == "yes",
                 "signed_date": _s(fy_it.get("signed_date")) if fy_it.get("signed") == "yes" else None,
                 "draft": not (fy_it.get("signed") == "yes")},
        "rules": non_default_rules(rules),
        "periods": periods,
        "scores": scores,
        "items": items,
        "generated": {"by": "goalz-workbook export.py", "at": now},
    }


def draft_periods(snap: dict) -> list:
    return [p for p in PERIODS if (snap.get("periods", {}).get(p) or {}).get("draft")]
