"""Process status across all products: are a quarter's results in, and is the
next year's goal setup finished. One row per product, two traffic lights.

Lights: "green" done, "red" started but incomplete, "grey" nothing there yet.

For a product whose goals came from the goal workbook kit (a `product_year` row
with source "kit"), the goals light is green only when the year is approved
(signed) *and* the weight and target checks pass. Other products keep the
weights/targets check and say so.
"""
from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app import scoring
from app.db import get_session
from app.models import Metric, Product, ProductYear

router = APIRouter(prefix="/api")


def last_closed_quarter(today: date) -> tuple[int, int]:
    q = (today.month - 1) // 3  # quarters fully behind us this year
    return (today.year - 1, 4) if q == 0 else (today.year, q)


def _weighted(w: Decimal | None) -> bool:
    return w is not None and w > 0


_QUARTER_END = {1: (3, 31), 2: (6, 30), 3: (9, 30), 4: (12, 31)}


def results_due(year: int, quarter: int, due_days: int | None) -> date | None:
    """The same rule as the kit: quarter end + the workbook's results_due_days (0 when not stated)."""
    if quarter not in _QUARTER_END:
        return None
    m, d = _QUARTER_END[quarter]
    return date(year, m, d) + timedelta(days=due_days or 0)


def results_light(metrics: list[Metric], quarter: int, due: date | None = None,
                  today: date | None = None) -> dict:
    rows = [q for m in metrics for q in m.quarters
            if q.quarter == quarter and _weighted(q.weight)]
    done = sum(1 for q in rows
               if q.result_value is not None or q.manual_attainment is not None)
    if not rows:
        return {"light": "grey", "state": "none", "note": "no goals set for this quarter"}
    if done == 0 and due is not None and today is not None and today <= due:
        return {"light": "grey", "state": "none", "note": f"not due until {due.strftime('%d.%m.%Y')}"}
    light = "green" if done == len(rows) else "red"
    state = "ok" if done == len(rows) else ("missing" if done == 0 else "partial")
    return {"light": light, "state": state, "note": f"{done}/{len(rows)} results in"}


def goals_light(metrics: list[Metric], year_row: ProductYear | None = None) -> dict:
    """Kit and goals-system export products: approved and checks pass. Others: the checks only."""
    out = _checks_light(metrics)
    if year_row is not None and year_row.source == "export":
        # a goals-system export: its approval status, then the checks
        if not year_row.approved:
            light = "grey" if out["light"] == "grey" else "red"
            return {"light": light, "note": f"DRAFT — not approved in the goals system; {out['note']}"}
        return {"light": out["light"], "note": f"approved in the goals system · {out['note']}"}
    if year_row is None or year_row.source != "kit":
        if out["light"] != "grey":
            out["note"] += " · not from kit: weights/targets check only"
        return out
    if not year_row.approved:
        drafts = []
        if year_row.periods_json:
            import json
            drafts = [p for p, v in json.loads(year_row.periods_json).items() if v.get("draft")]
        note = "DRAFT — not signed" + (f" ({', '.join(drafts)})" if drafts else "")
        light = "grey" if out["light"] == "grey" else "red"
        return {"light": light, "note": f"{note}; {out['note']}"}
    signed = f"{year_row.plan_iteration} signed {_ddmm(year_row.signed_date)}"
    return {"light": out["light"], "note": f"{signed} · {out['note']}"}


def _ddmm(iso: str | None) -> str:
    if not iso or len(iso) != 10:
        return iso or ""
    y, m, d = iso.split("-")
    return f"{d}.{m}.{y}"


def _checks_light(metrics: list[Metric]) -> dict:
    if not metrics:
        return {"light": "grey", "note": "no goals yet"}

    def has_target(m: Metric) -> bool:
        return m.year_target is not None or any(
            q.target_value is not None for q in m.quarters)

    # Annual weights drive the year; fall back to Q1 weights when none are set.
    yearly = [m for m in metrics if _weighted(m.year_weight)]
    if yearly:
        weights = {m.id: m.year_weight for m in yearly}
    else:
        weights = {m.id: q.weight for m in metrics for q in m.quarters
                   if q.quarter == 1 and _weighted(q.weight)}
    weighted = [m for m in metrics if m.id in weights]
    total = sum(weights.values(), Decimal("0"))
    targeted = sum(1 for m in weighted if has_target(m))

    problems = []
    if abs(total - 100) > scoring.WEIGHT_SUM_TOLERANCE:  # 33.33 × 3 is a full 100, as on the dashboard
        problems.append(f"weights sum to {total.normalize():f}")
    if not weighted or targeted < len(weighted):
        problems.append(f"{targeted}/{len(weighted)} targets set")
    if problems:
        return {"light": "red", "note": ", ".join(problems)}
    return {"light": "green", "note": f"{len(weighted)} metrics, weights 100"}


_STATE_OF_LIGHT = {"green": "ok", "red": "partial", "grey": "none"}


def _with_state(light: dict) -> dict:
    """Every light also says ok / partial / missing / none (✓ ◐ ✗ ○ on the page)."""
    light.setdefault("state", _STATE_OF_LIGHT.get(light["light"], "none"))
    return light


def default_goals_year(db: Session, today: date) -> int:
    """Next year's goals once any exist (metrics or a kit import); until then this year's, so a
    just-imported approval of the current year shows on the home page."""
    nxt = today.year + 1
    has_next = db.scalar(select(Metric.id).where(Metric.year == nxt).limit(1)) is not None or \
        db.scalar(select(ProductYear.id).where(ProductYear.year == nxt).limit(1)) is not None
    return nxt if has_next else today.year


@router.get("/status")
def get_status(year: int | None = None, quarter: int | None = None,
               goals_year: int | None = None,
               db: Session = Depends(get_session)):
    picked = year is not None and quarter is not None
    if not picked:
        year, quarter = last_closed_quarter(date.today())
    if goals_year is None:
        # A period picked on the page judges the goals of its own year (or the next
        # year's once they exist), not the goals of today's year.
        goals_year = default_goals_year(db, date(year, 1, 1) if picked else date.today())

    metrics = db.scalars(
        select(Metric).where(Metric.year.in_({year, goals_year}))
        .options(selectinload(Metric.quarters))
    ).all()
    by_key: dict[tuple[int, int], list[Metric]] = {}
    for m in metrics:
        by_key.setdefault((m.product_id, m.year), []).append(m)

    products = db.scalars(select(Product).order_by(Product.sort_order, Product.name)).all()
    year_rows = {(r.product_id, r.year): r for r in db.scalars(
        select(ProductYear).where(ProductYear.year.in_({year, goals_year})))}
    today = date.today()

    def due(product_id: int):
        row = year_rows.get((product_id, year))
        return results_due(year, quarter, row.results_due_days if row is not None else None)
    return {
        "year": year,
        "quarter": quarter,
        "goals_year": goals_year,
        "results_label": f"Q{quarter} results",
        "goals_label": f"{goals_year} goals",
        "products": [
            {
                "id": p.id,
                "name": p.name,
                "cpo_name": p.cpo_name,
                "results": _with_state(results_light(by_key.get((p.id, year), []), quarter,
                                                     due(p.id), today)),
                "goals": _with_state(goals_light(by_key.get((p.id, goals_year), []),
                                                 year_rows.get((p.id, goals_year)))),
            }
            for p in products
        ],
    }
