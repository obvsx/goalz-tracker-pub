from decimal import Decimal

from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.dashboard import build_dashboard, build_timeline
from app.db import get_session
from app.models import ArchGoal, Metric, MetricQuarter, Product, SubMetricQuarter
from app.schemas import (
    ArchGoalNamePatch, DashboardOut, ManualAttainmentPatch, MetricClampsPatch,
    MetricHasSubmetricsPatch, MetricInvertedPatch, MetricMethodologyPatch,
    MetricNamePatch, MetricSemaforoPatch, MetricYearPatch, ProductIdentityPatch,
    ProductOut, QuarterPatch, SubMetricQuarterPatch, TimelineOut,
)

router = APIRouter(prefix="/api")


@router.get("/products", response_model=list[ProductOut])
def list_products(db: Session = Depends(get_session)):
    rows = db.scalars(select(Product).order_by(Product.sort_order)).all()
    return [ProductOut(id=p.id, name=p.name, cpo_name=p.cpo_name) for p in rows]


@router.get("/dashboard", response_model=DashboardOut)
def get_dashboard(product_id: int, year: int, quarter: int,
                  db: Session = Depends(get_session)):
    try:
        return build_dashboard(db, product_id, year, quarter)
    except ValueError:
        raise HTTPException(status_code=404, detail="product not found")


@router.get("/export.xlsx")
def export_xlsx(year: int, product_id: int | None = None,
                db: Session = Depends(get_session)):
    """The year as a formatted workbook: a portfolio sheet plus one sheet per product."""
    from app.excel_export import build_workbook
    try:
        data = build_workbook(db, year, product_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="product not found")
    name = f"goalz_{year}.xlsx"
    if product_id is not None:
        name = f"{db.get(Product, product_id).name}_{year}.xlsx"
    disposition = f"attachment; filename=\"goalz_{year}.xlsx\"; filename*=UTF-8''{quote(name)}"
    return Response(
        data, headers={"Content-Disposition": disposition},
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@router.get("/timeline", response_model=TimelineOut)
def get_timeline(product_id: int, year: int, db: Session = Depends(get_session)):
    try:
        return build_timeline(db, product_id, year)
    except ValueError:
        raise HTTPException(status_code=404, detail="product not found")


def _dec(v: float | None) -> Decimal | None:
    return None if v is None else Decimal(str(v))


@router.put("/quarter/{quarter_id}")
def patch_quarter(quarter_id: int, patch: QuarterPatch,
                  db: Session = Depends(get_session)):
    mq = db.get(MetricQuarter, quarter_id)
    if mq is None:
        raise HTTPException(status_code=404, detail="quarter not found")
    data = patch.model_dump(exclude_unset=True)
    if "weight" in data:
        mq.weight = _dec(patch.weight)
    if "target_value" in data:
        mq.target_value = _dec(patch.target_value)
    if "result_value" in data:
        mq.result_value = _dec(patch.result_value)
    db.commit()
    return {"ok": True}


@router.put("/quarter/{quarter_id}/manual-attainment")
def set_manual_attainment(quarter_id: int, patch: ManualAttainmentPatch,
                          db: Session = Depends(get_session)):
    mq = db.get(MetricQuarter, quarter_id)
    if mq is None:
        raise HTTPException(status_code=404, detail="quarter not found")
    mq.manual_attainment = _dec(patch.value)
    db.commit()
    return {"ok": True}


@router.put("/metric/{metric_id}/year-manual-attainment")
def set_year_manual_attainment(metric_id: int, patch: ManualAttainmentPatch,
                               db: Session = Depends(get_session)):
    """The full-year counterpart of the quarter override (null clears it)."""
    metric = db.get(Metric, metric_id)
    if metric is None:
        raise HTTPException(status_code=404, detail="metric not found")
    metric.year_manual_attainment = _dec(patch.value)
    db.commit()
    return {"ok": True}


@router.put("/metric/{metric_id}/semaforo")
def set_metric_semaforo(metric_id: int, patch: MetricSemaforoPatch,
                        db: Session = Depends(get_session)):
    metric = db.get(Metric, metric_id)
    if metric is None:
        raise HTTPException(status_code=404, detail="metric not found")
    metric.include_in_semaforo = patch.include_in_semaforo
    db.commit()
    return {"ok": True}


@router.put("/metric/{metric_id}/inverted")
def set_metric_inverted(metric_id: int, patch: MetricInvertedPatch,
                        db: Session = Depends(get_session)):
    metric = db.get(Metric, metric_id)
    if metric is None:
        raise HTTPException(status_code=404, detail="metric not found")
    metric.direction = "lower_better" if patch.inverted else "higher_better"
    db.commit()
    return {"ok": True}


@router.put("/metric/{metric_id}/year")
def set_metric_year(metric_id: int, patch: MetricYearPatch,
                    db: Session = Depends(get_session)):
    metric = db.get(Metric, metric_id)
    if metric is None:
        raise HTTPException(status_code=404, detail="metric not found")
    data = patch.model_dump(exclude_unset=True)
    if "year_weight" in data:
        metric.year_weight = _dec(patch.year_weight)
    if "year_target" in data:
        metric.year_target = _dec(patch.year_target)
    if "year_result" in data:
        metric.year_result = _dec(patch.year_result)
    if "benchmark" in data:
        b = patch.benchmark.strip() if patch.benchmark else None
        metric.benchmark = b or None
    db.commit()
    return {"ok": True}


@router.put("/metric/{metric_id}/clamps")
def set_metric_clamps(metric_id: int, patch: MetricClampsPatch,
                      db: Session = Depends(get_session)):
    metric = db.get(Metric, metric_id)
    if metric is None:
        raise HTTPException(status_code=404, detail="metric not found")
    data = patch.model_dump(exclude_unset=True)
    if "attainment_cap" in data:
        metric.attainment_cap = _dec(patch.attainment_cap)
    if "attainment_floor" in data:
        metric.attainment_floor = _dec(patch.attainment_floor)
    db.commit()
    return {"ok": True}


@router.put("/metric/{metric_id}/name")
def set_metric_name(metric_id: int, patch: MetricNamePatch,
                    db: Session = Depends(get_session)):
    metric = db.get(Metric, metric_id)
    if metric is None:
        raise HTTPException(status_code=404, detail="metric not found")
    metric.name = patch.name.strip()
    db.commit()
    return {"ok": True}


@router.put("/metric/{metric_id}/methodology")
def set_metric_methodology(metric_id: int, patch: MetricMethodologyPatch,
                           db: Session = Depends(get_session)):
    metric = db.get(Metric, metric_id)
    if metric is None:
        raise HTTPException(status_code=404, detail="metric not found")
    text = (patch.methodology or "").strip()
    metric.methodology = text or None
    db.commit()
    return {"ok": True}


@router.put("/product/{product_id}/identity")
def set_product_identity(product_id: int, patch: ProductIdentityPatch,
                         db: Session = Depends(get_session)):
    """Rename a product / set its CPO. Leaves sort_order alone, unlike the
    generic admin PUT, so editing the name never reshuffles the product list."""
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="product not found")
    product.name = patch.name.strip()
    product.cpo_name = patch.cpo_name.strip()
    db.commit()
    return {"ok": True}


@router.put("/arch-goal/{goal_id}/name")
def set_arch_goal_name(goal_id: int, patch: ArchGoalNamePatch,
                       db: Session = Depends(get_session)):
    goal = db.get(ArchGoal, goal_id)
    if goal is None:
        raise HTTPException(status_code=404, detail="arch-goal not found")
    goal.name = patch.name.strip()
    db.commit()
    return {"ok": True}


@router.put("/metric/{metric_id}/has-submetrics")
def set_metric_has_submetrics(metric_id: int, patch: MetricHasSubmetricsPatch,
                              db: Session = Depends(get_session)):
    metric = db.get(Metric, metric_id)
    if metric is None:
        raise HTTPException(status_code=404, detail="metric not found")
    metric.has_submetrics = patch.has_submetrics
    db.commit()
    return {"ok": True}


@router.put("/submetric-quarter/{sq_id}")
def patch_submetric_quarter(sq_id: int, patch: SubMetricQuarterPatch,
                            db: Session = Depends(get_session)):
    sq = db.get(SubMetricQuarter, sq_id)
    if sq is None:
        raise HTTPException(status_code=404, detail="sub-metric quarter not found")
    data = patch.model_dump(exclude_unset=True)
    if "value" in data:
        sq.value = _dec(patch.value)
    if "target" in data:
        sq.target = _dec(patch.target)
    db.commit()
    return {"ok": True}
