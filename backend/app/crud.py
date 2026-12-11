from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

_DECIMAL_FIELDS = {
    "weight", "target_value", "result_value", "value", "target",
    "year_target", "attainment_cap", "attainment_floor",
}


def _coerce(data: dict[str, Any]) -> dict[str, Any]:
    out = dict(data)
    for k in _DECIMAL_FIELDS:
        if k in out and out[k] is not None:
            out[k] = Decimal(str(out[k]))
    return out


def create(db: Session, model, data: dict[str, Any]):
    obj = model(**_coerce(data))
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return obj


def update(db: Session, model, obj_id: int, data: dict[str, Any]):
    obj = db.get(model, obj_id)
    if obj is None:
        return None
    for k, v in _coerce(data).items():
        setattr(obj, k, v)
    db.commit()
    db.refresh(obj)
    return obj


def delete(db: Session, model, obj_id: int) -> bool:
    obj = db.get(model, obj_id)
    if obj is None:
        return False
    db.delete(obj)
    db.commit()
    return True
