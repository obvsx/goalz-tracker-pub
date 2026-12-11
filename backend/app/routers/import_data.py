"""Import an exported goal/KR file into Goalz-tracker data.

Three steps, all driven from the browser, which holds the parsed payload between
them (the same stateless shape /evaluate uses):

    analyze  — multipart upload -> books, with a suggested product per book
    preview  — books + decisions -> per-book diff. Reads only.
    apply    — books + decisions -> writes, and reports what it wrote.

The module is named import_data because `import` is a keyword.

Write rules, in one place:

* Upsert only. Nothing is ever deleted, and a metric the file omits is left
  exactly as it is (the diff reports it as an orphan so the omission is visible).
* A blank value in the file never overwrites a value in the database, so
  hand-written methodology, benchmarks and manual overrides survive a re-import.
* An existing product is never renamed. Its name and CPO came from a human; the
  file only supplies goals, metrics and values.
* A goal workbook itself (`<Product>_<Year>.xlsx` with the kit's sheets) is turned into
  its snapshot by the kit (app/kit_workbook.py, `export --draft`), then imported as one.
* A goal workbook (kit) snapshot (`*.snapshot.json`) takes the same three steps
  through app/snapshot_import.py: it matches by the kit's item id, re-points
  moved items, stores the year's approval and scoring rules, and is authoritative
  for the plan of the periods it covers. A draft needs `accept_draft`.
* Matching is by name within (product, year) and by quarter within a metric.
  None of those has a unique constraint, so every lookup is query-then-insert
  and a same-name duplicate inside one file resolves first-wins.
"""

from __future__ import annotations

import difflib
import hashlib
import hmac
import json
import os
from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import importing, kit_workbook, snapshot_import
from app.db import get_session
from app.limits import read_upload
from app.exportfmt import ExtractionNotConfigured
from app.importing import ANNUAL
from app.models import ArchGoal, Metric, MetricQuarter, Product, ProductSourceKey, ProductYear

router = APIRouter(prefix="/api")

_ALLOWED_SUFFIXES = (".csv", ".xlsx", ".json")


# Kit books carry the approval (signed / draft) the server derived from the snapshot.
# The browser holds the book between steps, so analyze seals it and preview/apply
# refuse a book whose content changed: a client cannot flip a draft to "approved" or
# edit a number between analyze and apply. A restart changes the key; the user then
# uploads the file again.
_SEAL_KEY = (os.environ.get("GOALZ_IMPORT_KEY") or "").encode() or os.urandom(32)
_UNSEALED = ("seal", "suggestion")


def _canonical(value):
    """Numbers as a browser keeps them: JSON.parse/JSON.stringify turn 50.0 into 50,
    so whole floats are hashed as integers and a round trip keeps the seal."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, dict):
        return {k: _canonical(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_canonical(v) for v in value]
    return value


def _seal(book: dict) -> str:
    body = _canonical({k: v for k, v in book.items() if k not in _UNSEALED})
    raw = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    return hmac.new(_SEAL_KEY, raw.encode("utf-8"), hashlib.sha256).hexdigest()


def _check_seal(book: dict) -> None:
    if not hmac.compare_digest(str(book.get("seal") or ""), _seal(book)):
        raise HTTPException(
            status_code=400,
            detail=("The analysed goal workbook changed after the upload (or the server restarted). "
                    "Upload the file again."))


class Decision(BaseModel):
    """What the user chose for one book on the mapping step."""
    group_key: str
    action: str            # "create" | "map" | "skip"
    product_id: int | None = None
    year: int
    name: str = ""         # only used when action == "create"
    cpo_name: str = ""     # only used when action == "create"
    accept_draft: bool = False  # kit snapshots whose goals are not (all) signed


class ImportRequest(BaseModel):
    books: list[dict]
    decisions: list[Decision]


@router.post("/import/analyze")
def analyze(file: UploadFile = File(...),
                  db: Session = Depends(get_session)):
    name = (file.filename or "").lower()
    if not name.endswith(_ALLOWED_SUFFIXES):
        raise HTTPException(status_code=400,
                            detail="Expected a .csv, .xlsx or .snapshot.json file.")
    payload = read_upload(file)
    try:
        if name.endswith(".json"):
            books = snapshot_import.parse_snapshot(payload)
        elif name.endswith(".xlsx") and kit_workbook.is_kit_workbook(payload):
            # A goal workbook: the kit exports its snapshot (as `export --draft`), then the
            # snapshot takes the same path as an uploaded .snapshot.json.
            books = snapshot_import.parse_snapshot(
                kit_workbook.snapshot_from_workbook(payload, file.filename or name))
            for book in books:
                book["warnings"].insert(0, "Read from the goal workbook %s by the kit "
                                           "(goalz.py export --draft)." % (file.filename or name))
        else:
            books = importing.parse(payload, name)
    except (ExtractionNotConfigured, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    products = list(db.scalars(select(Product).order_by(Product.sort_order)))
    known = {
        k.source_key: k.product_id
        for k in db.scalars(select(ProductSourceKey))
    }
    for book in books:
        book["seal"] = _seal(book)
        book["suggestion"] = _suggest(book, products, known)
    return {
        "books": books,
        "products": [{"id": p.id, "name": p.name, "cpo_name": p.cpo_name}
                     for p in products],
    }


def _suggest(book: dict, products: list[Product], known: dict[str, int]) -> dict:
    """Which product this book should land on, and how confident that is.

    A remembered source key is exact and needs no decision. Otherwise a name
    match is offered as a suggestion the user still has to confirm.
    """
    def out(basis, product_id=None, candidate=None):
        return {"product_id": product_id, "basis": basis,
                "candidate_id": candidate.id if candidate else None,
                "candidate_name": candidate.name if candidate else None}

    for key in (book.get("source_key"), book.get("group_key"), _code_key(book)):
        key = key or ""
        if key and key in known:
            return out("remembered", known[key])
    wanted = _fold(book.get("suggested_name"))
    if wanted:
        for p in products:
            if _fold(p.name) == wanted:
                return out("name", p.id)
    cpo = _fold(book.get("cpo_name")) if book.get("grouped_by") == "person" else ""
    if cpo:
        for p in products:
            if _fold(p.cpo_name) == cpo:
                return out("cpo", p.id)
    best, best_ratio = None, 0.0
    for p in products:
        for text in (p.name, p.cpo_name):
            ratio = difflib.SequenceMatcher(None, wanted, _fold(text)).ratio() if wanted else 0.0
            if ratio > best_ratio:
                best, best_ratio = p, ratio
    if best is not None and best_ratio >= SIMILAR_CUTOFF:
        return out("similar", None, best)
    return out(None)


def _code_key(book: dict) -> str | None:
    """The participant code as a second remembered key, for person groups only:
    one person can own several products, so for a product group it identifies
    nothing."""
    return book.get("owner_code") if book.get("grouped_by") == "person" else None


# A similar name is offered (never pre-selected) from this SequenceMatcher ratio.
SIMILAR_CUTOFF = 0.8


def _fold(text) -> str:
    return " ".join(str(text or "").split()).casefold()


@router.post("/import/preview")
def preview(body: ImportRequest, db: Session = Depends(get_session)):
    out = []
    for book, decision in _pairs(body):
        if decision.action == "skip":
            continue
        product_id = decision.product_id if decision.action == "map" else None
        if product_id is not None and db.get(Product, product_id) is None:
            raise HTTPException(status_code=404,
                                detail=f"Product {product_id} no longer exists.")
        if snapshot_import.is_kit(book):
            result = snapshot_import.diff_kit(db, book, product_id, decision.year)
        else:
            result = importing.diff(db, book, product_id, decision.year)
        out.append({
            "group_key": decision.group_key,
            "action": decision.action,
            "product_id": product_id,
            "year": decision.year,
            "repoint": _repoint_warning(db, book, decision),
            **result,
        })
    return {"books": out}


def _repoint_warning(db: Session, book: dict, decision: Decision) -> str | None:
    """Flag a mapping that moves a remembered source key to another product —
    it silently redirects every future import of this book."""
    source_key = book.get("source_key")
    if not source_key or decision.action != "map":
        return None
    existing = db.scalar(
        select(ProductSourceKey).where(ProductSourceKey.source_key == source_key))
    if existing is None or existing.product_id == decision.product_id:
        return None
    old = db.get(Product, existing.product_id)
    return (f"This book is currently mapped to “{old.name if old else '?'}”. "
            f"Applying will re-point it, and future imports will follow the new "
            f"product.")


@router.post("/import/apply")
def apply(body: ImportRequest, db: Session = Depends(get_session)):
    pairs = [(b, d) for b, d in _pairs(body) if d.action != "skip"]
    # Refuse an unticked draft before anything is written, not halfway through.
    for book, decision in pairs:
        if (snapshot_import.is_kit(book) and snapshot_import.needs_tick(book)
                and not decision.accept_draft):
            raise HTTPException(
                status_code=422,
                detail=(f"{book.get('suggested_name')} {decision.year}: the goals are a DRAFT "
                        f"(not signed). Tick “import the draft” to import them anyway."))
        if snapshot_import.is_kit(book) and decision.action == "map":
            older = snapshot_import._older_approval(db, book, decision.product_id, decision.year)
            if older:
                # Applying would overwrite the newer plan with this file's older targets.
                raise HTTPException(status_code=422, detail=older + " Import the newer workbook instead.")
        if (not snapshot_import.is_kit(book) and book.get("draft")
                and not decision.accept_draft):
            raise HTTPException(
                status_code=422,
                detail=(f"{book.get('suggested_name')} {decision.year}: these goals are not "
                        f"approved in the goals system; tick “import the draft” to import "
                        f"them."))
    results = []
    for book, decision in pairs:
        results.append(_apply_book(db, book, decision))
    return {"books": results}


def _pairs(body: ImportRequest):
    """Zip books to their decisions, erroring on a decision with no book."""
    by_key = {b.get("group_key"): b for b in body.books}
    for decision in body.decisions:
        book = by_key.get(decision.group_key)
        if book is None:
            raise HTTPException(
                status_code=400,
                detail=f"No parsed book matches “{decision.group_key}”.")
        _check_seal(book)
        yield book, decision


def _apply_kit_book(db: Session, book: dict, decision: Decision) -> dict:
    if snapshot_import.needs_tick(book) and not decision.accept_draft:
        raise HTTPException(
            status_code=422,
            detail=(f"{book.get('suggested_name')} {decision.year}: the goals are a DRAFT "
                    f"(not signed). Tick “import the draft” to import them anyway."))
    product = _resolve_product(db, book, decision)
    _remember_source_key(db, book, product)
    counts = snapshot_import.apply_kit(db, book, product, decision.year)
    db.commit()
    return {
        "group_key": book.get("group_key"),
        "product_id": product.id,
        "product_name": product.name,
        "year": decision.year,
        "created_product": decision.action == "create",
        **counts,
    }


def _apply_book(db: Session, book: dict, decision: Decision) -> dict:
    if snapshot_import.is_kit(book):
        return _apply_kit_book(db, book, decision)
    year = decision.year
    counts = {"goals_created": 0, "metrics_created": 0, "metrics_updated": 0,
              "quarters_written": 0}

    product = _resolve_product(db, book, decision)
    _remember_source_key(db, book, product)

    for goal_index, goal in enumerate(book["goals"]):
        db_goal = _find_goal(db, product.id, year, goal["name"])
        if db_goal is None:
            db_goal = ArchGoal(product_id=product.id, year=year,
                               name=goal["name"], sort_order=goal_index)
            db.add(db_goal)
            db.flush()
            counts["goals_created"] += 1
        db_goal.sort_order = goal_index  # the source's order, also for goals made earlier

        _write_goal(db_goal, goal)
        for metric_index, metric in enumerate(goal["metrics"]):
            db_metric = importing.metric_by_source_ids(db, product.id, year, metric)
            if db_metric is not None:
                # Matched by the goals system's KR id: follow a rename or a move.
                db_metric.name = metric["name"]
                db_metric.arch_goal_id = db_goal.id
            else:
                db_metric = _find_metric(db, db_goal.id, year, metric["name"])
            if db_metric is None:
                db_metric = Metric(product_id=product.id, arch_goal_id=db_goal.id,
                                   year=year, name=metric["name"],
                                   sort_order=metric_index)
                db.add(db_metric)
                db.flush()
                counts["metrics_created"] += 1
            else:
                counts["metrics_updated"] += 1
            _write_metric(db, db_metric, metric, counts)

    if "goal_status" in (book.get("resolved_columns") or {}):
        # Only exports that state an approval status get an approval record.
        _upsert_export_year(db, book, product.id, year)
    db.commit()
    return {
        "group_key": book.get("group_key"),
        "product_id": product.id,
        "product_name": product.name,
        "year": year,
        "created_product": decision.action == "create",
        **counts,
    }


def _resolve_product(db: Session, book: dict, decision: Decision) -> Product:
    if decision.action == "map":
        product = db.get(Product, decision.product_id)
        if product is None:
            raise HTTPException(status_code=404,
                                detail=f"Product {decision.product_id} not found.")
        # Deliberately not touching name/cpo_name: the user named this product.
        return product

    name = (decision.name or book.get("suggested_name") or "—").strip()
    cpo = (decision.cpo_name or book.get("cpo_name") or "").strip()
    highest = db.scalar(select(Product.sort_order)
                        .order_by(Product.sort_order.desc()).limit(1))
    product = Product(name=name, cpo_name=cpo, sort_order=(highest or 0) + 1)
    db.add(product)
    db.flush()
    return product


def _remember_source_key(db: Session, book: dict, product: Product) -> None:
    """Persist код участника -> product so the next import maps itself."""
    label = book.get("label") or None
    keys = []
    for key in (book.get("source_key"), _code_key(book)):
        key = key or ""
        if key and key not in keys:
            keys.append(key)
    for source_key in keys:
        row = db.scalar(select(ProductSourceKey)
                        .where(ProductSourceKey.source_key == source_key))
        if row is None:
            db.add(ProductSourceKey(product_id=product.id,
                                    source_key=source_key, label=label))
            db.flush()
        else:
            row.product_id = product.id
            if label:
                row.label = label


# product_source_key.source_key width (a product name or a person's name).


def _find_goal(db: Session, product_id: int, year: int, name: str) -> ArchGoal | None:
    wanted = name.strip().casefold()
    for g in db.scalars(select(ArchGoal).where(
            ArchGoal.product_id == product_id, ArchGoal.year == year)
            .order_by(ArchGoal.id)):
        if g.name.strip().casefold() == wanted:
            return g
    return None


def _find_metric(db: Session, goal_id: int, year: int, name: str) -> Metric | None:
    wanted = name.strip().casefold()
    for m in db.scalars(select(Metric).where(
            Metric.arch_goal_id == goal_id, Metric.year == year)
            .order_by(Metric.id)):
        if m.name.strip().casefold() == wanted:
            return m
    return None


def _write_goal(db_goal: ArchGoal, goal: dict) -> None:
    """Goal description and the goals system's manual progress (blanks keep old values)."""
    if goal.get("description"):
        db_goal.description = goal["description"]
    progress = goal.get("source_progress") or {}
    if progress:
        stored = json.loads(db_goal.source_progress_json) if db_goal.source_progress_json else {}
        stored.update(progress)
        db_goal.source_progress_json = json.dumps(stored, sort_keys=True)


def _upsert_export_year(db: Session, book: dict, product_id: int, year: int) -> None:
    """The year's approval as the goals system states it ("Статус согласования цели")."""
    row = db.scalar(select(ProductYear).where(ProductYear.product_id == product_id,
                                              ProductYear.year == year))
    if row is not None and row.source == "kit":
        return  # a kit approval is the stronger record; the export does not replace it
    if row is None:
        row = ProductYear(product_id=product_id, year=year)
        db.add(row)
    draft = bool(book.get("draft"))
    row.source = "export"
    row.approved = not draft
    row.plan_iteration = "export"
    row.signed_date = None
    row.rules_json = "{}"
    row.owner = (book.get("cpo_name") or None)
    row.imported_at = datetime.now().replace(microsecond=0).isoformat()
    periods = {("FY" if int(p) == ANNUAL else f"Q{int(p)}"): {"plan": "export", "draft": draft}
               for p in book.get("periods") or []}
    stored = json.loads(row.periods_json) if row.periods_json else {}
    stored.update(periods)
    row.periods_json = json.dumps(stored, sort_keys=True)
    db.flush()


def _write_metric(db: Session, db_metric: Metric, metric: dict,
                  counts: dict) -> None:
    # Metric-level fields: a blank in the file leaves the stored value alone.
    for field in ("unit", "methodology", "reference_comments", "kr_type"):
        value = metric.get(field)
        if value:
            setattr(db_metric, field, value)
    _set(db_metric, "start_value", metric.get("start_value"))
    points_by_period = metric.get("kpi_points") or {}
    # Direction is only trusted when the file's wording was actually recognized;
    # a guess must not silently flip an existing metric's scoring.
    if metric.get("direction_recognized"):
        db_metric.direction = metric["direction"]
    elif not db_metric.direction:
        db_metric.direction = metric["direction"]

    quarters = importing.existing_quarters(db, db_metric.id)
    for period_key, values in metric["periods"].items():
        period = int(period_key)
        if period == ANNUAL:
            _set(db_metric, "year_weight", values.get("weight"))
            _set(db_metric, "year_target", values.get("target"))
            _set(db_metric, "year_result", values.get("result"))
            _set(db_metric, "year_imported_attainment",
                 values.get("imported_attainment"))
            _set_text(db_metric, "year_source_kr_id", values.get("source_kr_id"))
            _set_text(db_metric, "year_result_date", values.get("result_date"))
            _set_points(db_metric, points_by_period.get(period_key), prefix="year_")
            counts["quarters_written"] += 1
            continue
        mq = quarters.get(period)
        if mq is None:
            mq = MetricQuarter(metric_id=db_metric.id, quarter=period)
            db.add(mq)
            db.flush()
            quarters[period] = mq
        _set(mq, "weight", values.get("weight"))
        _set(mq, "target_value", values.get("target"))
        _set(mq, "result_value", values.get("result"))
        _set(mq, "imported_attainment", values.get("imported_attainment"))
        _set_text(mq, "source_kr_id", values.get("source_kr_id"))
        _set_text(mq, "result_date", values.get("result_date"))
        _set_points(mq, points_by_period.get(period_key))
        counts["quarters_written"] += 1


def _set_text(obj, field: str, value: str | None) -> None:
    if value:
        setattr(obj, field, str(value))


def _set_points(obj, points: dict | None, prefix: str = "") -> None:
    """KPI scale points: min/max value and coefficient; the target scores 100 %."""
    if not points:
        return
    for side in ("min", "max"):
        if side in points:
            _set(obj, f"{prefix}{side}_value", points[side])
            _set(obj, f"{prefix}{side}_coef", points[f"{side}_coef"])
    _set(obj, f"{prefix}target_coef", 1)


def _set(obj, field: str, value: float | None) -> None:
    """Write only when the file actually supplied a value."""
    if value is None:
        return
    setattr(obj, field, Decimal(str(value)))
