"""Parsing an export into importable books, and diffing them against the DB.

Nothing here writes: parse() turns a file into JSON-ready book dictionaries and
diff() reports what applying one would change. The browser holds the parsed
payload between the analyze / preview / apply steps, so every structure returned
here must survive a JSON round trip.

The shape of the source file, and the rules that matter:

* One row per key result. Objective columns repeat across the rows of a goal.
* A **book** is one `Технический код участника` (the goal owner). That, not
  `Компания`, is the unit that becomes a Goalz-tracker product — the company column can
  be blank while the owner code is still present.
* `Период выполнения КР` is read **per row** and picks which `Вес цели Qn`
  column applies, which quarter the values belong to, and what `Вес КР` means.
  `Признак годового КР = да` is the annual case, kept as period 0 (Goalz-tracker's FY).
* KR share is computed per goal **and per period**: a goal with key results in
  Q2 and Q3 has two independent denominators.
* Goals named `RUN…`/`КПЭ…`, or whose name equals their key result's name,
  collapse into one `RUN` objective — after their weights are computed, so the
  merge moves key results between goals without ever rescaling them.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import exportfmt as fmt
from app.models import ArchGoal, Metric, MetricQuarter

# Goalz-tracker name columns are String(200); export titles are free text.

# Period 0 is the Full-Year slot, matching the dashboard's quarter indexing.
ANNUAL = 0

RUN_GOAL = "RUN"
_RUN_PREFIXES = ("run", "кпэ")

_CENT = Decimal("0.01")
_FOUR = Decimal("0.0001")


def _q(value: Decimal | None, exp: Decimal = _CENT) -> Decimal | None:
    return None if value is None else value.quantize(exp)


def _text(value) -> str | None:
    text = str(value or "").strip()
    return text or None


def parse(payload: bytes, filename: str) -> list[dict]:
    """Read an export into a list of book dictionaries, one per owner code."""
    rows = fmt.load_rows(payload, filename)
    header_at, col = fmt.find_header(rows)

    def cell(row: list, key: str):
        idx = col.get(key)
        return row[idx] if idx is not None and idx < len(row) else None

    # Which source column each field bound to, so the UI can show the mapping
    # and a mis-binding is visible before anything is written.
    header_row = rows[header_at]
    resolved = {
        key: str(header_row[idx]).strip()
        for key, idx in sorted(col.items(), key=lambda kv: kv[1])
        if idx < len(header_row) and header_row[idx] is not None
    }

    raw: list[dict] = []
    skipped_no_period = 0
    for row in rows[header_at + 1:]:
        if not any(c is not None and str(c).strip() for c in row):
            continue
        kr_name = _text(cell(row, "kr_name"))
        obj_name = _text(cell(row, "obj_name"))
        if not kr_name and not obj_name:
            continue

        annual = fmt.is_yes(cell(row, "annual_flag"))
        period = ANNUAL if annual else fmt.parse_period(cell(row, "period"))
        if period is None:
            skipped_no_period += 1
            continue

        direction, recognized = fmt.direction_of(cell(row, "scale"))
        row_warnings: list[str] = []

        def number(key: str) -> Decimal | None:
            value = cell(row, key)
            parsed = fmt.num(value)
            if parsed is None and _text(value) is not None and key in col:
                row_warnings.append(
                    f"{kr_name or obj_name}: '{resolved.get(key, key)}' value "
                    f"'{_text(value)}' is not a number; left empty.")
            return parsed

        def checked(key: str, reader):
            value = cell(row, key)
            parsed = reader(value)
            if parsed is None and _text(value) is not None:
                row_warnings.append(
                    f"{kr_name or obj_name}: '{resolved.get(key, key)}' value "
                    f"'{_text(value)}' is not recognised; left empty.")
            return parsed

        raw.append({
            "warnings": row_warnings,
            "product_name": _text(cell(row, "product_name")),
            "person": _text(cell(row, "person")),
            "kr_id": _text(cell(row, "kr_id")),  # an ID is kept whole (text column)
            "kr_type": checked("kr_type", fmt.kr_type_of),
            "goal_status": _text(cell(row, "goal_status")),
            "obj_description": _text(cell(row, "obj_description")),
            "obj_progress_manual": number("obj_progress_manual"),
            "fact_date": checked("fact_date", fmt.parse_date),
            "start": number("start"),
            "kpi_min": number("kpi_min"),
            "kpi_min_progress": number("kpi_min_progress"),
            "kpi_max": number("kpi_max"),
            "kpi_max_progress": number("kpi_max_progress"),
            "owner_code": _text(cell(row, "owner_code")),
            "company": _text(cell(row, "company")),
            "division": _text(cell(row, "division")),
            "kr_owner": _text(cell(row, "kr_owner")),
            "obj_no": _text(cell(row, "obj_no")) or obj_name or "—",
            "obj_name": obj_name or "—",
            "obj_weight": number(f"w{period}"),
            "goal_year": fmt.parse_year(cell(row, "goal_date")),
            "kr_name": kr_name or "—",
            "kr_weight": number("kr_weight"),
            "period": period,
            "unit": _text(cell(row, "unit")),
            "direction": direction,
            "direction_recognized": recognized,
            "methodology": _text(cell(row, "kr_description")),
            "reference_comments": _text(cell(row, "kr_comment")),
            "target": number("target"),
            "result": number("fact"),
            "kr_progress": number("kr_progress"),
        })

    if not raw:
        raise ValueError("No key-result rows found in this file.")

    # Percent-vs-fraction is a property of the whole column, so it is decided
    # once across the file rather than per book.
    progress_scale = fmt.fraction_scale([r["kr_progress"] for r in raw])
    for r, frac in zip(raw, fmt.as_fraction([r["kr_progress"] for r in raw])):
        r["imported_attainment"] = _q(frac, _FOUR)
    # The goal's manual progress is shown as a percent; a column written as
    # fractions (0.85) is turned into percents (85) the same way.
    for r, frac in zip(raw, fmt.as_fraction([r["obj_progress_manual"] for r in raw])):
        r["obj_progress_manual"] = None if frac is None else frac * 100

    # A group is a product ("Название продукта"), else the person in "ФИО".
    # Files with neither column keep the old key: owner code, then company.
    by_book: dict[tuple[str, str], list[dict]] = defaultdict(list)
    skipped_no_group = 0
    for r in raw:
        if r["product_name"]:
            key = ("product", r["product_name"])
        elif r["person"]:
            key = ("person", r["person"])
        else:
            if "product_name" in col or "person" in col:
                # The export names a product or a person for every group; a row with
                # neither cannot be placed (and departments are not product names).
                skipped_no_group += 1
                continue
            key = ("owner", r["owner_code"] or r["company"] or "—")
        by_book[key].append(r)

    books = [
        _build_book(key, rows_, progress_scale, resolved, grouped_by=kind,
                    has_status="goal_status" in col)
        for (kind, key), rows_ in by_book.items()
    ]
    product_groups = {key for kind, key in by_book if kind == "product"}
    for book in books:
        # a person named exactly like a product of the same file needs its own key,
        # or one decision would be applied to both groups
        if book["grouped_by"] == "person" and book["group_key"] in product_groups:
            book["group_key"] = "person:" + book["group_key"]
    if product_groups:
        for book in books:
            if book["grouped_by"] == "person":
                book["warnings"].append(
                    f"Rows of {book['group_key']} have no 'Название продукта'; they "
                    f"are grouped by the person's name instead.")
    if not books:
        raise ValueError("No row names a product ('Название продукта') or a person ('ФИО').")
    if skipped_no_group:
        for book in books:
            book["warnings"].append(
                f"{skipped_no_group} row(s) had neither 'Название продукта' nor 'ФИО' "
                f"and were skipped.")
    if skipped_no_period:
        for book in books:
            book["warnings"].append(
                f"{skipped_no_period} row(s) in the file had no readable "
                f"'Период выполнения КР' and were skipped."
            )
    return books


def _build_book(source_key: str, rows: list[dict], progress_scale: int,
                resolved: dict, grouped_by: str = "owner", has_status: bool = False) -> dict:
    warnings: list[str] = []
    for r in rows:
        for w in r["warnings"]:
            if w not in warnings:
                warnings.append(w)

    years = Counter(r["goal_year"] for r in rows if r["goal_year"])
    year = years.most_common(1)[0][0] if years else None
    if len(years) > 1:
        listed = ", ".join(str(y) for y, _ in years.most_common())
        warnings.append(
            f"Rows disagree on the year ({listed}); importing everything as "
            f"{year}. Change it above if that is wrong."
        )

    owners = Counter(r["kr_owner"] for r in rows if r["kr_owner"])
    persons = Counter(r["person"] for r in rows if r["person"])
    if grouped_by == "owner":
        label = next((r["division"] or r["company"] for r in rows
                      if r["division"] or r["company"]), None)
    else:
        # Grouped by product or person: the group value is the label; department
        # columns are HR data and are not carried into the book.
        label = source_key
    owner_code = next((r["owner_code"] for r in rows if r["owner_code"]), None)
    if grouped_by == "owner" and not rows[0]["owner_code"]:
        warnings.append(
            "This book has no 'Технический код участника'; it was grouped by "
            "company name instead and cannot be remembered for future imports."
        )

    # Objective weight per (source goal, period): repeated on every row, so the
    # first non-null wins rather than being summed.
    obj_weight: dict[tuple[str, int], Decimal] = {}
    for r in rows:
        k = (r["obj_no"], r["period"])
        if r["obj_weight"] is not None:
            obj_weight.setdefault(k, r["obj_weight"])

    # KR share denominator, per goal AND per period.
    share_total: dict[tuple[str, int], Decimal] = defaultdict(Decimal)
    share_count: dict[tuple[str, int], int] = defaultdict(int)
    for r in rows:
        k = (r["obj_no"], r["period"])
        share_total[k] += r["kr_weight"] or Decimal(0)
        share_count[k] += 1

    # Weights are computed against the ORIGINAL goal, before any RUN collapse.
    for r in rows:
        k = (r["obj_no"], r["period"])
        goal_w = obj_weight.get(k) or Decimal(0)
        total = share_total[k]
        if total > 0:
            share = (r["kr_weight"] or Decimal(0)) / total
        else:
            share = Decimal(1) / Decimal(share_count[k] or 1)
        r["weight"] = _q(goal_w * share)

    run_goals = {
        obj_no for obj_no in {r["obj_no"] for r in rows}
        if _is_run_goal(obj_no, rows)
    }

    goals: dict[str, dict] = {}
    order: list[str] = []
    for r in rows:
        collapsed = r["obj_no"] in run_goals
        goal_name = RUN_GOAL if collapsed else r["obj_name"].strip()
        goal = goals.get(goal_name)
        if goal is None:
            goal = goals[goal_name] = {
                "name": goal_name,
                "is_run": collapsed,
                "source_names": [],
                "description": None,
                "source_progress": {},
                "metrics": {},
                "metric_order": [],
            }
            order.append(goal_name)
        if goal["description"] is None and r["obj_description"]:
            goal["description"] = r["obj_description"]
        if r["obj_progress_manual"] is not None:
            goal["source_progress"].setdefault(str(r["period"]), _fl(r["obj_progress_manual"]))
        if r["obj_name"] not in goal["source_names"]:
            goal["source_names"].append(r["obj_name"])

        metric_name = r["kr_name"].strip()
        metric = goal["metrics"].get(metric_name)
        is_new = metric is None
        if is_new:
            metric = goal["metrics"][metric_name] = {
                "name": metric_name,
                "unit": r["unit"],
                "direction": r["direction"],
                "direction_recognized": r["direction_recognized"],
                "methodology": r["methodology"],
                "reference_comments": r["reference_comments"],
                "source_goal": r["obj_name"],
                "kr_type": r["kr_type"],
                "start_value": _fl(_q(r["start"], _FOUR)),
                "kpi_points": {},
                "periods": {},
                "conflicts": [],
            }
            goal["metric_order"].append(metric_name)
        if metric["kr_type"] is None and r["kr_type"]:
            metric["kr_type"] = r["kr_type"]
        if metric["start_value"] is None and r["start"] is not None:
            metric["start_value"] = _fl(_q(r["start"], _FOUR))
        if not is_new:
            # Same key result in another period: quarter-varying values come from
            # each row, but metric-level fields must agree. First row wins; a
            # disagreement is reported rather than silently overwritten.
            for field in ("unit", "direction", "methodology", "reference_comments"):
                if r[field] is not None and metric[field] != r[field]:
                    metric["conflicts"].append({
                        "field": field, "kept": metric[field], "ignored": r[field],
                    })

        period = str(r["period"])
        if period in metric["periods"]:
            metric["conflicts"].append({
                "field": f"period {period}", "kept": "first row",
                "ignored": "duplicate row for the same period",
            })
            continue
        metric["periods"][period] = {
            "weight": _fl(r["weight"]),
            "target": _fl(_q(r["target"], _FOUR)),
            "result": _fl(_q(r["result"], _FOUR)),
            "imported_attainment": _fl(r["imported_attainment"]),
            "source_kr_id": r["kr_id"],
            "result_date": r["fact_date"],
        }
        points = _kpi_points(r)
        if points:
            metric["kpi_points"][period] = points

    goal_list = []
    for name in order:
        g = goals[name]
        goal_list.append({
            "name": g["name"],
            "is_run": g["is_run"],
            "source_names": g["source_names"],
            "description": g["description"],
            "source_progress": g["source_progress"],
            "metrics": [g["metrics"][m] for m in g["metric_order"]],
        })

    _drop_shared_ids(goal_list, warnings)

    periods = sorted({r["period"] for r in rows})
    weight_sums = {
        str(p): _fl(_q(sum(
            (Decimal(str(m["periods"][str(p)]["weight"]))
             for g in goal_list for m in g["metrics"]
             if str(p) in m["periods"] and m["periods"][str(p)]["weight"] is not None),
            Decimal(0),
        )))
        for p in periods
    }

    unrecognized = sum(
        1 for g in goal_list for m in g["metrics"] if not m["direction_recognized"]
    )
    if unrecognized:
        warnings.append(
            f"{unrecognized} key result(s) have an unrecognized 'Тип шкалы МКР'; "
            f"they are being imported as standard (higher is better)."
        )

    # Draft unless every goal is "согласована" in the goals system. Files without
    # the status column are not drafts (nothing says so).
    # A blank status is not "согласована" either.
    draft = has_status and any(fmt.norm(r["goal_status"]) != "согласована" for r in rows)

    if persons:
        cpo = persons.most_common(1)[0][0]
    else:
        cpo = owners.most_common(1)[0][0] if owners else ""
    return {
        "source_key": source_key if grouped_by != "owner" else rows[0]["owner_code"],
        "group_key": source_key,
        "grouped_by": grouped_by,
        "owner_code": owner_code,
        "draft": draft,
        "label": label,
        "suggested_name": label or source_key,
        "cpo_name": cpo,
        "year": year,
        "periods": periods,
        "goals": goal_list,
        "weight_sums": weight_sums,
        "progress_as_percent": progress_scale == 100,
        "resolved_columns": resolved,
        "warnings": warnings,
    }


def _drop_shared_ids(goal_list: list[dict], warnings: list[str]) -> None:
    """An "ID KP" used by more than one key result cannot identify either of them,
    so it is dropped and those key results are matched by name instead."""
    owners: dict[str, set[int]] = defaultdict(set)
    metrics = [m for g in goal_list for m in g["metrics"]]
    for i, m in enumerate(metrics):
        for values in m["periods"].values():
            if values.get("source_kr_id"):
                owners[values["source_kr_id"]].add(i)
    shared = sorted(k for k, who in owners.items() if len(who) > 1)
    for m in metrics:
        for values in m["periods"].values():
            if values.get("source_kr_id") in shared:
                values["source_kr_id"] = None
    if shared:
        warnings.append(
            f"'ID KP' {', '.join(shared)} is used by several key results; they are "
            f"matched by name instead.")


def _kpi_points(r: dict) -> dict | None:
    """KPI scale points of one row: value and coefficient (progress / 100)."""
    out: dict = {}
    for side in ("min", "max"):
        value, progress = r[f"kpi_{side}"], r[f"kpi_{side}_progress"]
        if value is not None and progress is not None:
            out[side] = _fl(_q(value, _FOUR))
            out[f"{side}_coef"] = _fl(_q(progress / Decimal(100), _FOUR))
    return out or None


def _is_run_goal(obj_no: str, rows: list[dict]) -> bool:
    """RUN classification, evaluated against a goal's own rows.

    Two goal-level tests on the objective title, plus a row-level one: a goal
    whose title is the same as its key result's title is a bare KPI line rather
    than a real objective, so it belongs in RUN too.
    """
    own = [r for r in rows if r["obj_no"] == obj_no]
    if not own:
        return False
    name = fmt.norm(own[0]["obj_name"])
    if any(name.startswith(p) for p in _RUN_PREFIXES):
        return True
    return any(fmt.norm(r["kr_name"]) == fmt.norm(r["obj_name"]) for r in own)


def _fl(value: Decimal | None) -> float | None:
    return None if value is None else float(value)


# --------------------------------------------------------------------------
# Diff
# --------------------------------------------------------------------------

_METRIC_FIELDS = ("unit", "direction", "methodology", "reference_comments", "kr_type")
_PERIOD_FIELDS = ("weight", "target", "result", "imported_attainment")

# MetricQuarter / Metric column names per period field, quarterly vs annual.
_QUARTER_COL = {
    "weight": "weight", "target": "target_value", "result": "result_value",
    "imported_attainment": "imported_attainment",
}
_ANNUAL_COL = {
    "weight": "year_weight", "target": "year_target", "result": "year_result",
    "imported_attainment": "year_imported_attainment",
}


def diff(db: Session, book: dict, product_id: int | None, year: int) -> dict:
    """Classify everything in a book as new / changed / unchanged, plus orphans.

    `product_id` None means the book will create a new product, so everything is
    new by definition and there is nothing to orphan.
    """
    goals_out: list[dict] = []
    counts = {"new": 0, "changed": 0, "unchanged": 0, "orphan": 0}

    existing_goals: dict[str, ArchGoal] = {}
    if product_id is not None:
        for g in db.scalars(select(ArchGoal).where(
                ArchGoal.product_id == product_id, ArchGoal.year == year)):
            existing_goals[g.name.strip().casefold()] = g

    seen_metric_ids: set[int] = set()

    for goal in book["goals"]:
        db_goal = existing_goals.get(goal["name"].strip().casefold())
        metrics_out: list[dict] = []

        db_metrics: dict[str, Metric] = {}
        if db_goal is not None:
            for m in db.scalars(select(Metric).where(
                    Metric.arch_goal_id == db_goal.id, Metric.year == year)):
                db_metrics[m.name.strip().casefold()] = m

        for metric in goal["metrics"]:
            by_id = (metric_by_source_ids(db, product_id, year, metric)
                     if product_id is not None else None)
            db_metric = by_id or db_metrics.get(metric["name"].strip().casefold())
            if db_metric is None:
                metrics_out.append({**_metric_stub(metric), "status": "new",
                                    "changes": []})
                counts["new"] += 1
                continue
            seen_metric_ids.add(db_metric.id)
            changes = _identity_changes(db, metric, db_metric, goal["name"])
            changes += _metric_changes(db, metric, db_metric)
            status = "changed" if changes else "unchanged"
            metrics_out.append({**_metric_stub(metric), "status": status,
                                "changes": changes})
            counts[status] += 1

        goals_out.append({
            "name": goal["name"],
            "is_run": goal["is_run"],
            "source_names": goal["source_names"],
            "status": "new" if db_goal is None else "existing",
            "metrics": metrics_out,
        })

    orphans = _orphans(db, book, product_id, year, seen_metric_ids, existing_goals)
    counts["orphan"] = len(orphans)

    return {"goals": goals_out, "orphans": orphans, "counts": counts}


def _metric_stub(metric: dict) -> dict:
    return {
        "name": metric["name"],
        "source_goal": metric["source_goal"],
        "direction_recognized": metric["direction_recognized"],
        "periods": metric["periods"],
        "conflicts": metric["conflicts"],
    }


def source_ids(metric: dict) -> set[str]:
    """The goals system's "ID KP" values of a parsed metric (one per period row)."""
    return {v["source_kr_id"] for v in metric["periods"].values() if v.get("source_kr_id")}


def metric_by_source_ids(db: Session, product_id: int, year: int,
                         metric: dict) -> Metric | None:
    """The stored metric of this product and year holding any of the metric's ids.

    Ids are per period row, so a key result keeps matching after it was renamed
    or moved to another goal in the goals system."""
    ids = source_ids(metric)
    if not ids:
        return None
    by_quarter = db.scalars(
        select(Metric).join(MetricQuarter, MetricQuarter.metric_id == Metric.id)
        .where(Metric.product_id == product_id, Metric.year == year,
               MetricQuarter.source_kr_id.in_(ids))
        .order_by(Metric.id)).first()
    if by_quarter is not None:
        return by_quarter
    return db.scalars(
        select(Metric).where(Metric.product_id == product_id, Metric.year == year,
                             Metric.year_source_kr_id.in_(ids))
        .order_by(Metric.id)).first()


def _identity_changes(db: Session, metric: dict, db_metric: Metric,
                      goal_name: str) -> list[dict]:
    """A metric matched by id may carry a new name or sit under another goal."""
    changes: list[dict] = []
    if db_metric.name.strip().casefold() != metric["name"].strip().casefold():
        changes.append({"field": "name", "from": db_metric.name, "to": metric["name"]})
    db_goal = db.get(ArchGoal, db_metric.arch_goal_id)
    if db_goal is not None and db_goal.name.strip().casefold() != goal_name.strip().casefold():
        changes.append({"field": "goal", "from": db_goal.name, "to": goal_name})
    return changes


def _metric_changes(db: Session, metric: dict, db_metric: Metric) -> list[dict]:
    """Field-level changes. Only a non-blank file value can count as a change,
    mirroring the write rule that blanks never overwrite existing data."""
    changes: list[dict] = []
    for field in _METRIC_FIELDS:
        new = metric.get(field)
        if new is None:
            continue
        old = getattr(db_metric, field)
        if (old or None) != new:
            changes.append({"field": field, "from": old, "to": new})
    new_start = metric.get("start_value")
    if new_start is not None:
        old_start = None if db_metric.start_value is None else float(db_metric.start_value)
        if old_start is None or abs(old_start - new_start) > 1e-6:
            changes.append({"field": "start_value", "from": old_start, "to": new_start})

    quarters = {q.quarter: q for q in db_metric.quarters}
    for period_key, values in metric["periods"].items():
        period = int(period_key)
        annual = period == ANNUAL
        source = db_metric if annual else quarters.get(period)
        cols = _ANNUAL_COL if annual else _QUARTER_COL
        for field in _PERIOD_FIELDS:
            new = values.get(field)
            if new is None:
                continue
            old = None if source is None else getattr(source, cols[field])
            old_f = None if old is None else float(old)
            if old_f is None or abs(old_f - new) > 1e-6:
                label = "Y" if annual else f"Q{period}"
                changes.append({"field": f"{label} {field}",
                                "from": old_f, "to": new})
    return changes


def _orphans(db: Session, book: dict, product_id: int | None, year: int,
             seen_metric_ids: set[int], existing_goals: dict[str, ArchGoal]) -> list[dict]:
    """Metrics the DB holds for a period the file covers, but the file omits.

    Scoped to (product, year, period) on purpose: a file covering only Q2 says
    nothing about Q3, so Q3 metrics must not be reported as missing. Orphans are
    never written or deleted — only surfaced, because leaving them in place
    silently changes what the period's weights sum to.
    """
    if product_id is None or not existing_goals:
        return []
    file_periods = set(book["periods"])
    out: list[dict] = []
    for goal in existing_goals.values():
        for m in db.scalars(select(Metric).where(
                Metric.arch_goal_id == goal.id, Metric.year == year)):
            if m.id in seen_metric_ids:
                continue
            present: list[str] = []
            for q in m.quarters:
                if q.quarter in file_periods and q.weight is not None:
                    present.append(f"Q{q.quarter}")
            if ANNUAL in file_periods and m.year_weight is not None:
                present.append("Y")
            if present:
                out.append({"goal": goal.name, "name": m.name,
                            "periods": present})
    return out


def existing_quarters(db: Session, metric_id: int) -> dict[int, MetricQuarter]:
    """Quarter rows of a metric, keyed by quarter. Used by the apply step."""
    return {q.quarter: q for q in db.scalars(
        select(MetricQuarter).where(MetricQuarter.metric_id == metric_id))}
