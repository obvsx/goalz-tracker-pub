"""Importing a goal-workbook (kit) snapshot: `<Product>_<Year>.snapshot.json`.

The kit is the source of the approved goals; the app shows them and scores them
with the product's own rules. The format is documented in
goalz-workbook/spec/snapshot.md. Like importing.py this module never commits:

    parse_snapshot(payload)          -> [book]       (analyze)
    diff_kit(db, book, product, year)-> preview dict  (preview, reads only)
    apply_kit(db, book, product, year, accept_draft) -> counts (apply, no commit)

A kit book has the same outer keys as an export book (group_key, source_key,
suggested_name, cpo_name, year, periods, goals, warnings) so the import page's
mapping step works unchanged, plus `kind="kit"`, `approval`, `rules`, `scores`
and `corrections`. Numbers stay decimal strings end to end; floats are refused.

Matching, in order: the metric's `source_item_id` (the kit item id); for a
`moved` item, its `came_from` id (the metric is re-pointed: renamed, moved to
the new objective, keeping its quarters, history, sub-metrics and links); then,
for metrics never imported from a kit, the name within the objective.
Predecessors of split or merged items are kept with their history; their weight
is cleared for the periods the snapshot covers, so the period still sums to the
approved goals.
"""
from __future__ import annotations

import json
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import ArchGoal, Metric, MetricQuarter, Product, ProductYear

FORMAT = "goalz-snapshot"
VERSION = 1
PERIOD_NO = {"Q1": 1, "Q2": 2, "Q3": 3, "Q4": 4, "FY": 0}
NO_PERIOD = {v: k for k, v in PERIOD_NO.items()}


def _iso_date(value) -> str | None:
    """A yyyy-mm-dd date, else None (ProductYear.signed_date holds 10 characters)."""
    text = str(value or "").strip()
    try:
        return datetime.strptime(text, "%Y-%m-%d").date().isoformat()
    except ValueError:
        return None
RUN_GOAL, MONITORING_GOAL = "RUN", "MONITORING"
DEFAULT_RULES_NOTE = "default rules"

# period value -> (MetricQuarter column, Metric full-year column)
PLAN_COLS = {
    "weight": ("weight", "year_weight"),
    "target": ("target_value", "year_target"),
    "min_value": ("min_value", "year_min_value"),
    "max_value": ("max_value", "year_max_value"),
    "min_coef": ("min_coef", "year_min_coef"),
    "target_coef": ("target_coef", "year_target_coef"),
    "max_coef": ("max_coef", "year_max_coef"),
}
FACT_COLS = {
    "result": ("result_value", "year_result"),
    "agreed": ("manual_attainment", "year_manual_attainment"),
    "agreed_reason": ("agreed_reason", "year_agreed_reason"),
}


class SnapshotError(ValueError):
    """Anything that makes a snapshot unusable; the router answers 422."""


def _no_floats(text: str):
    raise SnapshotError(
        "The snapshot has a JSON number (%s); numbers must be strings. "
        "Re-export it with goalz.py export." % text)


def _dec(v) -> Decimal | None:
    if v is None or v == "":
        return None
    if isinstance(v, bool) or not isinstance(v, (str, int)):
        raise SnapshotError("Not a number: %r" % (v,))
    try:
        d = Decimal(str(v))
    except InvalidOperation as exc:
        raise SnapshotError("Not a number: %r" % (v,)) from exc
    if not d.is_finite():  # "NaN", "Infinity"
        raise SnapshotError("Not a number: %r" % (v,))
    return d


def _s(v) -> str | None:
    if v is None:
        return None
    v = str(v).strip()
    return v or None


def is_kit(book: dict) -> bool:
    return book.get("kind") == "kit"


# --------------------------------------------------------------------------
# Parse
# --------------------------------------------------------------------------

def parse_snapshot(payload: bytes) -> list[dict]:
    try:
        snap = json.loads(payload.decode("utf-8-sig"), parse_float=_no_floats)
    except SnapshotError:
        raise
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SnapshotError("Not a readable snapshot file: %s" % exc) from exc
    if not isinstance(snap, dict) or snap.get("format") != FORMAT:
        raise SnapshotError("Not a goal workbook snapshot (format must be %r)." % FORMAT)
    version = snap.get("version")
    if version != VERSION:
        raise SnapshotError(
            f"Snapshot format version {version} is not supported by this app (expected {VERSION}).")
    product = _s(snap.get("product"))
    year = snap.get("year")
    if not product or not isinstance(year, int):
        raise SnapshotError("The snapshot names no product or year.")
    return [_book(snap, product, year)]


def _book(snap: dict, product: str, year: int) -> dict:
    items = snap.get("items") or []
    warnings: list[str] = []
    periods_cfg = snap.get("periods") or {}
    covered = [PERIOD_NO[p] for p in ("Q1", "Q2", "Q3", "Q4", "FY") if (periods_cfg.get(p) or {}).get("plan")]

    by_id = {i["item_id"]: i for i in items}
    goals: dict[str, dict] = {}
    order: list[str] = []
    corrections: list[dict] = []

    def goal(key: str, name: str, is_run: bool, source_item_id: str | None) -> dict:
        g = goals.get(key)
        if g is None:
            g = goals[key] = {"name": name or key,
                              "is_run": is_run, "source_names": [name or key],
                              "source_item_id": source_item_id, "metrics": []}
            order.append(key)
        return g

    for it in items:
        kind = it.get("kind")
        if kind == "objective":
            goal(it["item_id"], _s(it.get("name")) or "Objective %s" % it["item_id"], False, it["item_id"])
    for it in items:
        kind = it.get("kind")
        if kind == "objective":
            continue
        if kind == "correction":
            for p, v in (it.get("periods") or {}).items():
                factor = _dec(v.get("fact"))
                if factor is not None:
                    corrections.append({"item_id": it["item_id"], "period": p, "factor": str(factor)})
            continue
        if kind == "kr":
            parent = by_id.get(it.get("parent_id") or "")
            g = goal(it.get("parent_id") or "?", _s((parent or {}).get("name")) or "Objective %s" % it.get("parent_id"),
                     False, it.get("parent_id"))
        elif kind == "monitoring":
            g = goal(MONITORING_GOAL, MONITORING_GOAL, False, None)
        else:  # kpi
            g = goal(RUN_GOAL, RUN_GOAL, True, None)
        g["metrics"].append(_metric(it, g["name"]))

    for c in corrections:
        warnings.append(
            "1 correction ×%s for %s will not be applied; scores will differ from the kit page."
            % (c["factor"].replace(".", ","), c["period"]))

    goal_list = [goals[k] for k in order if goals[k]["metrics"]]
    weight_sums = {}
    for p in covered:
        total = Decimal(0)
        for g in goal_list:
            for m in g["metrics"]:
                w = _dec((m["periods"].get(str(p)) or {}).get("weight"))
                total += w or 0
        weight_sums[str(p)] = str(total)
    plan = snap.get("plan") or {}
    approval = {
        "approved": bool(snap.get("approved")),
        "draft": bool(snap.get("draft")),
        "plan": _s(plan.get("iteration_id")),
        "signed_date": _iso_date(plan.get("signed_date")),
        "periods": {p: {k: (periods_cfg.get(p) or {}).get(k)
                        for k in ("plan", "draft", "signed", "signed_date", "stage", "stage_date",
                                  "fact_iteration", "results_confirmed")}
                    for p in ("Q1", "Q2", "Q3", "Q4", "FY")},
    }
    for p in approval["periods"].values():
        p["draft"] = bool(p.get("draft"))
    if not approval["approved"] or approval["draft"]:
        drafts = [p for p, v in approval["periods"].items() if v["draft"]]
        warnings.append("DRAFT: goals not signed for %s. Importing needs an explicit tick."
                        % (", ".join(drafts) or "the year"))
    return {
        "kind": "kit",
        "source_key": "kit:%s" % product,
        "group_key": "kit:%s" % product,
        "label": product,
        "suggested_name": product,
        "cpo_name": _s(snap.get("owner")) or "",
        "year": snap["year"],
        "periods": covered,
        "goals": goal_list,
        "weight_sums": weight_sums,
        "progress_as_percent": False,
        "resolved_columns": {},
        "warnings": warnings,
        "approval": approval,
        "rules": snap.get("rules") or {},
        "scores": snap.get("scores") or {},
        "corrections": corrections,
        "deadlines": snap.get("deadlines") or {},
    }


def _metric(it: dict, goal_name: str) -> dict:
    name = _s(it.get("name")) or it["item_id"]
    monitoring = it.get("kind") == "monitoring"
    periods = {}
    for p, v in (it.get("periods") or {}).items():
        if p not in PERIOD_NO:
            continue
        agreed = _dec(v.get("agreed_attainment"))
        out = {
            "weight": "0" if monitoring else _str(_dec(v.get("weight"))),
            "target": _str(_dec(v.get("target"))),
            "result": _str(_dec(v.get("fact"))),
            "agreed": _str(agreed / 100) if agreed is not None else None,
            "agreed_reason": _s(v.get("agreed_reason")),
            "attainment": _str(_dec(v.get("attainment"))),
        }
        for k in ("min_value", "max_value", "min_coef", "target_coef", "max_coef"):
            out[k] = _str(_dec(v.get(k)))
        periods[str(PERIOD_NO[p])] = out
    came_from = [x.strip() for x in (it.get("came_from") or "").split(";") if x.strip()]
    direction = it.get("direction")
    return {
        "name": name,
        "source_item_id": it["item_id"],
        "kit_kind": it.get("kind"),
        "unit": _s(it.get("unit")),
        "direction": direction if direction in ("higher_better", "lower_better") else "higher_better",
        "direction_recognized": direction in ("higher_better", "lower_better"),
        "methodology": _s(it.get("methodology")),
        # the KR's own type picks its formula (scoring.formula_for); "unknown" / blank = none
        "kr_type": it.get("kr_type") if it.get("kr_type") in ("metric", "binary", "kpi") else None,
        "reference_comments": None,
        "include_in_semaforo": (not monitoring) and it.get("in_semaforo") != "no",
        "cap": _str(_dec(it.get("threshold_max"))),
        "floor": _str(_dec(it.get("threshold_min"))),
        "prev_year_item": _s(it.get("prev_year_item")),
        "change_kind": _s(it.get("change_kind")),
        "came_from": came_from,
        "change_note": _s(it.get("change_note")),
        "source_goal": goal_name,
        "periods": periods,
        "conflicts": [],
    }


def _str(d: Decimal | None) -> str | None:
    if d is None:
        return None
    s = format(d.normalize(), "f")
    return "0" if s == "-0" else s


# --------------------------------------------------------------------------
# Matching (shared by preview and apply)
# --------------------------------------------------------------------------

def _existing(db: Session, product_id: int | None, year: int):
    if product_id is None:
        return [], {}
    metrics = list(db.scalars(select(Metric).where(Metric.product_id == product_id, Metric.year == year)
                              .order_by(Metric.id)))
    goals = {g.id: g for g in db.scalars(select(ArchGoal).where(
        ArchGoal.product_id == product_id, ArchGoal.year == year))}
    return metrics, goals


def match(db: Session, book: dict, product_id: int | None, year: int) -> dict:
    """{source_item_id: (Metric | None, how)} with how in new/same/repointed/name,
    plus "_orphans": [(Metric, reason)]."""
    metrics, goals = _existing(db, product_id, year)
    by_sid = {m.source_item_id: m for m in metrics if m.source_item_id}
    by_name = {}
    for m in metrics:
        if not m.source_item_id:
            g = goals.get(m.arch_goal_id)
            by_name.setdefault(((g.name if g else "").strip().casefold(), m.name.strip().casefold()), m)
    used: set[int] = set()
    out: dict = {}
    all_metrics = [(g, m) for g in book["goals"] for m in g["metrics"]]
    # exact ids first, so a moved item never steals a metric that keeps its id
    for g, m in all_metrics:
        hit = by_sid.get(m["source_item_id"])
        if hit is not None and hit.id not in used:
            out[m["source_item_id"]] = (hit, "same")
            used.add(hit.id)
    for g, m in all_metrics:
        sid = m["source_item_id"]
        if sid in out:
            continue
        hit = None
        if m.get("change_kind") in ("moved", "renamed") and len(m["came_from"]) == 1:
            hit = by_sid.get(m["came_from"][0])
            if hit is not None and hit.id not in used:
                out[sid] = (hit, "repointed")
                used.add(hit.id)
                continue
        hit = by_name.get((g["name"].strip().casefold(), m["name"].strip().casefold()))
        if hit is not None and hit.id not in used:
            out[sid] = (hit, "name")
            used.add(hit.id)
            continue
        out[sid] = (None, "new")
    successors: dict[str, list[str]] = {}
    for _g, m in all_metrics:
        if m.get("change_kind") in ("split", "merged"):
            for old in m["came_from"]:
                successors.setdefault(old, []).append(m["source_item_id"])
    orphans = []
    for m in metrics:
        if m.id in used:
            continue
        sid = m.source_item_id
        if sid and sid in successors:
            reason = "split or merged into %s — kept with history" % " + ".join(successors[sid])
        else:
            reason = "not in the approved goals — kept with history"
        orphans.append((m, reason))
    out["_orphans"] = orphans
    return out


# --------------------------------------------------------------------------
# Preview
# --------------------------------------------------------------------------

def _to_scale(model, column: str, v) -> Decimal | None:
    """`v` rounded the way the database column stores it (Numeric(18, 4) keeps 4 decimals), so a
    file value with more decimals compares equal to what an earlier import stored."""
    d = _dec(v) if not isinstance(v, Decimal) else v
    if d is None:
        return None
    scale = getattr(model, column).type.scale
    if scale is None:
        return d
    return d.quantize(Decimal(1).scaleb(-scale), rounding=ROUND_HALF_UP)


def _num_eq(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return Decimal(str(a)) == Decimal(str(b))


def rules_note(rules: dict | None) -> str:
    """'scale points 75 / 100 / 140 · cap 140 % · objective cap 120 %' or 'default rules'."""
    rules = rules or {}
    if not rules:
        return DEFAULT_RULES_NOTE
    parts = []
    f = rules.get("formula")
    if f == "scale_points":
        parts.append("scale points")
    elif f == "deviation":
        parts.append("deviation formula")
    elif f:
        parts.append("formula %s" % f)
    for key, label in (("cap", "cap"), ("floor", "floor"), ("objective_cap", "objective cap")):
        if rules.get(key) not in (None, ""):
            parts.append("%s %s %%" % (label, str(rules[key]).replace(".", ",")))
    if rules.get("floor_mode") == "clamp":
        parts.append("below the floor scores the floor")
    if rules.get("grades"):
        parts.append("grades %s" % rules["grades"])
    if rules.get("correction_applies") == "yes":
        parts.append("correction coefficient (not applied in the app)")
    return " · ".join(parts) or DEFAULT_RULES_NOTE


def approval_line(approval: dict) -> str:
    if approval.get("approved") and not approval.get("draft"):
        sd = approval.get("signed_date") or ""
        if sd:
            y, m, d = sd.split("-")
            sd = " · signed %s.%s.%s" % (d, m, y)
        return "Approved version %s%s" % (approval.get("plan") or "?", sd)
    drafts = [p for p, v in (approval.get("periods") or {}).items() if v.get("draft")]
    return "DRAFT — not signed for %s" % (", ".join(drafts) or "the year")


def _stored(db: Session, product_id: int | None, year: int) -> ProductYear | None:
    if product_id is None:
        return None
    return db.scalar(select(ProductYear).where(ProductYear.product_id == product_id, ProductYear.year == year))


def _older_approval(db, book, product_id, year) -> str | None:
    """A note when this snapshot's approval is older than the stored one (it will be skipped)."""
    row = _stored(db, product_id, year)
    new = book["approval"]
    if row is None or not row.approved or not row.signed_date:
        return None
    if new.get("approved") and new.get("signed_date") and new["signed_date"] < row.signed_date:
        return ("The app already holds a newer approval (%s signed %s); this snapshot's %s signed %s "
                "will not replace it, so this file cannot be imported." % (row.plan_iteration, row.signed_date, new.get("plan"), new["signed_date"]))
    return None


def diff_kit(db: Session, book: dict, product_id: int | None, year: int) -> dict:
    matched = match(db, book, product_id, year)
    counts = {"new": 0, "changed": 0, "unchanged": 0, "orphan": 0}
    goals_out = []
    existing_goals = {}
    if product_id is not None:
        existing_goals = {g.name.strip().casefold(): g for g in db.scalars(
            select(ArchGoal).where(ArchGoal.product_id == product_id, ArchGoal.year == year))}
    for g in book["goals"]:
        metrics_out = []
        for m in g["metrics"]:
            db_m, how = matched[m["source_item_id"]]
            stub = {"name": m["name"], "source_goal": g["name"],
                    "direction_recognized": True, "periods": m["periods"], "conflicts": [],
                    "source_item_id": m["source_item_id"], "match": how}
            if db_m is None:
                metrics_out.append({**stub, "status": "new", "changes": []})
                counts["new"] += 1
                continue
            changes = _changes(db, m, db_m, g["name"])
            if how == "repointed":
                changes.insert(0, {"field": "re-pointed", "from": db_m.source_item_id, "to": m["source_item_id"]})
            status = "changed" if changes else "unchanged"
            counts[status] += 1
            metrics_out.append({**stub, "status": status, "changes": changes})
        goals_out.append({"name": g["name"], "is_run": g["is_run"], "source_names": g["source_names"],
                          "status": "existing" if g["name"].strip().casefold() in existing_goals else "new",
                          "metrics": metrics_out})
    orphans = []
    for m, reason in matched["_orphans"]:
        goal = db.get(ArchGoal, m.arch_goal_id)
        present = [("Q%d" % q.quarter) for q in m.quarters if q.quarter in book["periods"] and q.weight is not None]
        if 0 in book["periods"] and m.year_weight is not None:
            present.append("Y")
        orphans.append({"goal": goal.name if goal else "", "name": m.name, "periods": present,
                        "note": reason + ((", weight cleared for %s" % ", ".join(present)) if present else "")})
    counts["orphan"] = len(orphans)
    row = _stored(db, product_id, year)
    old_rules = json.loads(row.rules_json) if row and row.rules_json else ({} if row else None)
    rules_diff = None
    if old_rules != book["rules"]:
        rules_diff = {"from": rules_note(old_rules) if old_rules is not None else "app defaults (not from kit)",
                      "to": rules_note(book["rules"])}
    return {
        "goals": goals_out, "orphans": orphans, "counts": counts,
        "kit": {
            "approval": approval_line(book["approval"]),
            "approved": book["approval"]["approved"],
            "draft": book["approval"]["draft"] or not book["approval"]["approved"],
            "draft_periods": [p for p, v in book["approval"]["periods"].items() if v["draft"]],
            "rules": rules_note(book["rules"]),
            "rules_diff": rules_diff,
            "corrections": [w for w in book["warnings"] if w.startswith("1 correction")],
            "older_approval": _older_approval(db, book, product_id, year),
        },
    }


def _changes(db: Session, m: dict, db_m: Metric, goal_name: str) -> list[dict]:
    changes = []
    if db_m.name != m["name"]:
        changes.append({"field": "name", "from": db_m.name, "to": m["name"]})
    goal = db.get(ArchGoal, db_m.arch_goal_id)
    if goal is not None and goal.name.strip().casefold() != goal_name.strip().casefold():
        changes.append({"field": "objective", "from": goal.name, "to": goal_name})
    for field in ("unit", "direction", "methodology", "kr_type"):
        new = m.get(field)
        if new is not None and (getattr(db_m, field) or None) != new:
            changes.append({"field": field, "from": getattr(db_m, field), "to": new})
    if db_m.include_in_semaforo != m["include_in_semaforo"]:
        changes.append({"field": "in semaforo", "from": db_m.include_in_semaforo, "to": m["include_in_semaforo"]})
    quarters = {q.quarter: q for q in db_m.quarters}
    for key, values in m["periods"].items():
        p = int(key)
        src = db_m if p == 0 else quarters.get(p)
        label = "Y" if p == 0 else "Q%d" % p
        for field, (qcol, ycol) in list(PLAN_COLS.items()) + list(FACT_COLS.items()):
            if field == "agreed_reason":
                continue
            new = values.get(field)
            if new is None and field in FACT_COLS:
                continue  # a blank result never clears what the app holds
            column = ycol if p == 0 else qcol
            old = None if src is None else getattr(src, column)
            if not _num_eq(old, _to_scale(Metric if p == 0 else MetricQuarter, column, new)):
                changes.append({"field": "%s %s" % (label, field),
                                "from": None if old is None else str(old), "to": new})
    return changes


# --------------------------------------------------------------------------
# Apply
# --------------------------------------------------------------------------

def needs_tick(book: dict) -> bool:
    a = book.get("approval") or {}
    return (not a.get("approved")) or bool(a.get("draft"))


def apply_kit(db: Session, book: dict, product: Product, year: int) -> dict:
    counts = {"goals_created": 0, "metrics_created": 0, "metrics_updated": 0, "quarters_written": 0,
              "metrics_repointed": 0, "orphans_kept": 0}
    notes: list[str] = []
    matched = match(db, book, product.id, year)
    existing_goals = {g.name.strip().casefold(): g for g in db.scalars(
        select(ArchGoal).where(ArchGoal.product_id == product.id, ArchGoal.year == year).order_by(ArchGoal.id))}
    prev_year = {m.source_item_id: m.id for m in db.scalars(select(Metric).where(
        Metric.product_id == product.id, Metric.year == year - 1, Metric.source_item_id.is_not(None)))}
    book_names = {g["name"].strip().casefold() for g in book["goals"]}
    held_before = {gid: n for gid, n in db.execute(
        select(Metric.arch_goal_id, func.count(Metric.id)).where(
            Metric.product_id == product.id, Metric.year == year).group_by(Metric.arch_goal_id))}
    claimed: set[int] = set()
    for gi, g in enumerate(book["goals"]):
        db_goal = existing_goals.get(g["name"].strip().casefold())
        if db_goal is None:
            db_goal = _renamed_goal(db, g, matched, product.id, year, book_names, claimed)
            if db_goal is not None:
                notes.append("objective renamed: %s → %s" % (db_goal.name, g["name"]))
                existing_goals.pop(db_goal.name.strip().casefold(), None)
                db_goal.name = g["name"]
                existing_goals[g["name"].strip().casefold()] = db_goal
        if db_goal is None:
            db_goal = ArchGoal(product_id=product.id, year=year, name=g["name"], sort_order=gi)
            db.add(db_goal)
            db.flush()
            existing_goals[g["name"].strip().casefold()] = db_goal
            counts["goals_created"] += 1
        db_goal.sort_order = gi  # the source's order, also for goals an earlier import made
        claimed.add(db_goal.id)
        for mi, m in enumerate(g["metrics"]):
            db_m, how = matched[m["source_item_id"]]
            if db_m is None:
                db_m = Metric(product_id=product.id, arch_goal_id=db_goal.id, year=year, name=m["name"],
                              sort_order=mi, direction=m["direction"])
                db.add(db_m)
                db.flush()
                counts["metrics_created"] += 1
            else:
                counts["metrics_updated"] += 1
                if how == "repointed":
                    counts["metrics_repointed"] += 1
                    notes.append("%s re-pointed to %s (kept its quarters and history)" % (db_m.source_item_id, m["source_item_id"]))
            db_m.arch_goal_id = db_goal.id
            db_m.name = m["name"]
            db_m.source_item_id = m["source_item_id"]
            db_m.sort_order = mi
            for field in ("unit", "methodology", "kr_type"):
                if m.get(field):
                    setattr(db_m, field, m[field])
            if m.get("direction_recognized"):
                db_m.direction = m["direction"]
            db_m.include_in_semaforo = m["include_in_semaforo"]
            db_m.attainment_cap = _dec(m.get("cap"))
            db_m.attainment_floor = _dec(m.get("floor"))
            if m.get("prev_year_item") and m["prev_year_item"] in prev_year:
                db_m.prev_year_metric_id = prev_year[m["prev_year_item"]]
            _write_periods(db, db_m, m, book["periods"], counts)
    for db_m, _reason in matched["_orphans"]:
        counts["orphans_kept"] += 1
        for q in db_m.quarters:
            if q.quarter in book["periods"]:
                q.weight = None
        if 0 in book["periods"]:
            db_m.year_weight = None
    db.flush()
    # An objective whose metrics all moved away in this import (renamed or merged) would stay
    # behind as an empty "0 %" row: drop it. Goals that were empty before are left alone.
    held_after = {gid for (gid,) in db.execute(select(Metric.arch_goal_id).where(
        Metric.product_id == product.id, Metric.year == year))}
    for gid, n in held_before.items():
        if n and gid not in held_after and gid not in claimed:
            ghost = db.get(ArchGoal, gid)
            if ghost is not None:
                db.delete(ghost)
    if not product.cpo_name and book.get("cpo_name"):
        product.cpo_name = book["cpo_name"]
    note = _upsert_year(db, book, product.id, year)
    if note:
        notes.append(note)
    notes.extend(w for w in book["warnings"] if w.startswith("1 correction"))
    return {**counts, "notes": notes}


def _renamed_goal(db: Session, g: dict, matched: dict, product_id: int, year: int,
                  book_names: set, claimed: set) -> ArchGoal | None:
    """The app objective that holds most of this kit objective's matched metrics, when its
    name is no longer in the snapshot: the objective was renamed in the workbook."""
    held: dict[int, int] = {}
    for m in g["metrics"]:
        db_m = (matched.get(m["source_item_id"]) or (None, None))[0]
        if db_m is not None:
            held[db_m.arch_goal_id] = held.get(db_m.arch_goal_id, 0) + 1
    for gid, _n in sorted(held.items(), key=lambda kv: -kv[1]):
        cand = db.get(ArchGoal, gid)
        if cand is None or gid in claimed or cand.product_id != product_id or cand.year != year:
            continue
        if cand.name.strip().casefold() in book_names:
            continue  # that name is still an objective of the snapshot
        return cand
    return None


def _write_periods(db: Session, db_m: Metric, m: dict, covered: list[int], counts: dict) -> None:
    quarters = {q.quarter: q for q in db.scalars(select(MetricQuarter).where(MetricQuarter.metric_id == db_m.id))}
    for p in covered:
        values = m["periods"].get(str(p))
        if p == 0:
            target = db_m
        else:
            target = quarters.get(p)
            if target is None:
                if values is None:
                    continue
                target = MetricQuarter(metric_id=db_m.id, quarter=p)
                db.add(target)
                db.flush()
                quarters[p] = target
        col = (lambda f: PLAN_COLS[f][1]) if p == 0 else (lambda f: PLAN_COLS[f][0])
        # The approved plan is authoritative for the periods it covers: a value it
        # does not state is cleared (a weight left behind would break the 100 %).
        for field in PLAN_COLS:
            setattr(target, col(field), _to_scale(type(target), col(field), (values or {}).get(field)))
        if values is None:
            continue
        for field, (qcol, ycol) in FACT_COLS.items():
            v = values.get(field)
            if v is None:
                continue  # results typed in the app survive an import without them
            column = ycol if p == 0 else qcol
            setattr(target, column, v if field == "agreed_reason" else _to_scale(type(target), column, v))
        counts["quarters_written"] += 1


def _upsert_year(db: Session, book: dict, product_id: int, year: int) -> str | None:
    row = _stored(db, product_id, year)
    a = book["approval"]
    note = _older_approval(db, book, product_id, year)
    if row is None:
        row = ProductYear(product_id=product_id, year=year)
        db.add(row)
    row.source = "kit"
    row.rules_json = json.dumps(book.get("rules") or {}, sort_keys=True)
    row.owner = (book.get("cpo_name") or None)
    try:
        days = int(str((book.get("deadlines") or {}).get("results_due_days") or "").strip())
        row.results_due_days = days if 0 <= days <= 366 else None
    except ValueError:
        row.results_due_days = None
    row.imported_at = datetime.now().replace(microsecond=0).isoformat()
    if note is None:
        row.approved = bool(a.get("approved")) and not a.get("draft")
        row.plan_iteration = a.get("plan")
        row.signed_date = a.get("signed_date")
        row.periods_json = json.dumps(a.get("periods") or {}, sort_keys=True)
    db.flush()
    return note


# --------------------------------------------------------------------------
# Reading back (dashboard, status)
# --------------------------------------------------------------------------

def year_info(db: Session, product_id: int, year: int) -> dict | None:
    """{source, approved, plan, signed_date, periods, rules, rules_note} or None (never imported from a kit)."""
    row = _stored(db, product_id, year)
    if row is None:
        return None
    rules = json.loads(row.rules_json) if row.rules_json else {}
    return {"source": row.source, "approved": row.approved, "plan": row.plan_iteration,
            "signed_date": row.signed_date,
            "periods": json.loads(row.periods_json) if row.periods_json else {},
            "rules": rules, "rules_note": rules_note(rules)}
