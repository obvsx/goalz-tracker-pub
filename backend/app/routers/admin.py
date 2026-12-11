from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import crud
from app.dashboard import group_rank
from app.db import get_session
from app.models import (
    ArchGoal, Metric, MetricHistoryPoint, MetricLink, MetricQuarter, Product,
    SubMetric, SubMetricQuarter,
)
from app.schemas import (
    ArchGoalIn, GridGoal, GridMetric, GridOut, GridPeriod, HistoryPointIn, MetricIn,
    MetricLinkIn, MetricQuarterIn, ProductIn, ProductOut, SubMetricIn, SubMetricQuarterIn,
)

router = APIRouter(prefix="/api/admin")


def _f(v) -> float | None:
    return None if v is None else float(v)


@router.get("/grid", response_model=GridOut)
def get_grid(product_id: int, year: int, db: Session = Depends(get_session)):
    """Setup grid: every metric with all four quarters plus the annual period,
    for both weight and target. Metrics with no quarter rows still appear (their
    cells are blank and materialize a quarter row on first edit)."""
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="product not found")

    goals = db.scalars(
        select(ArchGoal).where(ArchGoal.product_id == product_id, ArchGoal.year == year)
        .order_by(ArchGoal.sort_order, ArchGoal.id)
    ).all()

    out_goals: list[GridGoal] = []
    for g in goals:
        metrics = db.scalars(
            select(Metric).where(Metric.arch_goal_id == g.id, Metric.year == year)
            .order_by(Metric.sort_order, Metric.id)
        ).all()
        out_metrics: list[GridMetric] = []
        for m in metrics:
            qmap = {mq.quarter: mq for mq in db.scalars(
                select(MetricQuarter).where(MetricQuarter.metric_id == m.id)
            ).all()}
            quarters = [
                GridPeriod(
                    quarter_id=qmap[q].id if q in qmap else None,
                    weight=_f(qmap[q].weight) if q in qmap else None,
                    target=_f(qmap[q].target_value) if q in qmap else None,
                )
                for q in (1, 2, 3, 4)
            ]
            out_metrics.append(GridMetric(
                id=m.id, name=m.name, unit=m.unit, quarters=quarters,
                year_weight=_f(m.year_weight), year_target=_f(m.year_target),
                year_result=_f(m.year_result), benchmark=m.benchmark,
                year_target_mirrors_q4=m.year_target_mirrors_q4,
            ))
        # Same in-goal order as the other pages: biggest weight first. A metric's
        # weight varies by period here, so rank by its largest period weight;
        # unweighted metrics sort last (stable within, preserving sort_order).
        def _rep_weight(gm: GridMetric) -> float | None:
            ws = [w for w in [*(q.weight for q in gm.quarters), gm.year_weight] if w is not None]
            return max(ws) if ws else None
        out_metrics.sort(key=lambda gm: (_rep_weight(gm) is None, -(_rep_weight(gm) or 0.0)))
        out_goals.append(GridGoal(id=g.id, name=g.name, metrics=out_metrics))

    # Goals in the shared display order: source order, then RUN, then MONITORING.
    out_goals.sort(key=lambda gg: group_rank(gg.name))

    return GridOut(
        product=ProductOut(id=product.id, name=product.name, cpo_name=product.cpo_name),
        year=year, goals=out_goals,
    )

_ENTITIES = {
    "product": (Product, ProductIn),
    "arch-goal": (ArchGoal, ArchGoalIn),
    "metric": (Metric, MetricIn),
    "quarter": (MetricQuarter, MetricQuarterIn),
    "history-point": (MetricHistoryPoint, HistoryPointIn),
    "link": (MetricLink, MetricLinkIn),
    "submetric": (SubMetric, SubMetricIn),
    "submetric-quarter": (SubMetricQuarter, SubMetricQuarterIn),
}


def _register(path: str, model, schema):
    @router.post(f"/{path}", name=f"create_{path}")
    def _create(body: schema, db: Session = Depends(get_session)):  # type: ignore
        obj = crud.create(db, model, body.model_dump())
        return {"id": obj.id}

    @router.put(f"/{path}/{{obj_id}}", name=f"update_{path}")
    def _update(obj_id: int, body: schema, db: Session = Depends(get_session)):  # type: ignore
        obj = crud.update(db, model, obj_id, body.model_dump())
        if obj is None:
            raise HTTPException(status_code=404, detail="not found")
        return {"id": obj.id}

    @router.delete(f"/{path}/{{obj_id}}", name=f"delete_{path}")
    def _delete(obj_id: int, db: Session = Depends(get_session)):
        if not crud.delete(db, model, obj_id):
            raise HTTPException(status_code=404, detail="not found")
        return {"ok": True}


for _path, (_model, _schema) in _ENTITIES.items():
    _register(_path, _model, _schema)
