"""Applying a goals-system export: match by ID KP, new fields, draft, seal."""
import json
from decimal import Decimal

from sqlalchemy import select

from app.models import ArchGoal, Metric, MetricQuarter, Product, ProductYear
from tests.export_helpers import export_row, export_xlsx

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _analyze(client, rows):
    resp = client.post("/api/import/analyze",
                       files={"file": ("export.xlsx", export_xlsx(rows), XLSX)})
    assert resp.status_code == 200, resp.text
    (book,) = resp.json()["books"]
    return book


def _decision(book, product_id=None, accept_draft=False):
    if product_id is None:
        return {"group_key": book["group_key"], "action": "create", "year": 2026,
                "name": "Аудио", "accept_draft": accept_draft}
    return {"group_key": book["group_key"], "action": "map", "product_id": product_id,
            "year": 2026, "accept_draft": accept_draft}


def _post(client, step, book, decision):
    return client.post(f"/api/import/{step}", json={"books": [book], "decisions": [decision]})


def _apply(client, rows, product_id=None, accept_draft=False):
    book = _analyze(client, rows)
    resp = _post(client, "apply", book, _decision(book, product_id, accept_draft))
    assert resp.status_code == 200, resp.text
    return resp.json()["books"][0]["product_id"]


def _metrics(db):
    db.expire_all()
    return list(db.scalars(select(Metric).order_by(Metric.id)))


def test_two_quarter_ids_one_metric_in_db(client, db):
    _apply(client, [export_row(period="Q1", kr_id="835677"),
                    export_row(period="Q2", kr_id="835682", target="35", fact="36.53")])
    (m,) = _metrics(db)
    ids = {q.quarter: q.source_kr_id for q in m.quarters}
    assert ids == {1: "835677", 2: "835682"}


def test_reimport_matches_by_id_after_rename(client, db):
    pid = _apply(client, [export_row(kr="Выручка", kr_id="835677")])
    book = _analyze(client, [export_row(kr="Выручка от рекламы", kr_id="835677")])
    preview = _post(client, "preview", book, _decision(book, pid)).json()["books"][0]
    (m,) = preview["goals"][0]["metrics"]
    assert m["status"] == "changed"
    assert {"field": "name", "from": "Выручка", "to": "Выручка от рекламы"} in m["changes"]
    assert preview["orphans"] == []
    assert _post(client, "apply", book, _decision(book, pid)).status_code == 200
    (only,) = _metrics(db)
    assert only.name == "Выручка от рекламы"


def test_reimport_moves_metric_to_new_goal_by_id(client, db):
    pid = _apply(client, [export_row(goal="Рост", kr_id="1")])
    _apply(client, [export_row(goal="Прибыль", kr_id="1")], product_id=pid)
    (m,) = _metrics(db)
    assert db.get(ArchGoal, m.arch_goal_id).name == "Прибыль"


def test_new_fields_written(client, db):
    _apply(client, [export_row(kr_type="KPI", kpi_min="20", kpi_min_progress="50",
                               kpi_max="40", kpi_max_progress="120", fact_date="31.03.2026",
                               goal_descr="Зачем", goal_progress_manual="120")])
    (m,) = _metrics(db)
    assert (m.kr_type, m.start_value) == ("kpi", Decimal("29.0000"))
    q = m.quarters[0]
    assert (q.min_value, q.min_coef, q.max_value, q.max_coef, q.target_coef) == (
        Decimal("20.0000"), Decimal("0.5000"), Decimal("40.0000"), Decimal("1.2000"),
        Decimal("1.0000"))
    assert q.result_date == "2026-03-31"
    g = db.get(ArchGoal, m.arch_goal_id)
    assert g.description == "Зачем"
    assert json.loads(g.source_progress_json) == {"1": 120.0}


def test_draft_needs_tick(client, db):
    rows = [export_row(status="нет согласования")]
    book = _analyze(client, rows)
    assert book["draft"] is True
    refused = _post(client, "apply", book, _decision(book))
    assert refused.status_code == 422
    assert "not approved in the goals system" in refused.json()["detail"]
    assert db.scalars(select(Product)).first() is None
    ok = _post(client, "apply", book, _decision(book, accept_draft=True))
    assert ok.status_code == 200, ok.text
    year = db.scalars(select(ProductYear)).one()
    assert (year.source, year.approved) == ("export", False)
    assert json.loads(year.periods_json) == {"Q1": {"plan": "export", "draft": True}}


def test_approved_export_writes_product_year(client, db):
    _apply(client, [export_row(status="согласована")])
    year = db.scalars(select(ProductYear)).one()
    assert (year.source, year.approved) == ("export", True)


def test_edited_book_refused(client, db):
    book = _analyze(client, [export_row(status="нет согласования")])
    flipped = {**book, "draft": False}
    assert _post(client, "apply", flipped, _decision(flipped)).status_code == 400
    edited = json.loads(json.dumps(book))
    edited["goals"][0]["metrics"][0]["periods"]["1"]["target"] = 999999
    assert _post(client, "preview", edited, _decision(edited)).status_code == 400
    assert db.scalars(select(MetricQuarter)).first() is None


def test_blank_does_not_overwrite_start_value(client, db):
    pid = _apply(client, [export_row(start="29")])
    _apply(client, [export_row(start="")], product_id=pid)
    (m,) = _metrics(db)
    assert m.start_value == Decimal("29.0000")


def _as_browser(value):
    """What a browser's JSON.parse/JSON.stringify does to numbers: 50.0 becomes 50."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, dict):
        return {k: _as_browser(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_as_browser(v) for v in value]
    return value


def test_browser_json_roundtrip_keeps_the_seal(client, db):
    book = _as_browser(_analyze(client, [export_row(wq1="50", target="32")]))
    assert book["goals"][0]["metrics"][0]["periods"]["1"]["weight"] == 50
    assert _post(client, "preview", book, _decision(book)).status_code == 200
    assert _post(client, "apply", book, _decision(book)).status_code == 200


def test_long_ids_and_texts_are_stored_whole(client, db):
    """No ID, name or unit is cut or dropped, however long (they used to crash apply or be cut)."""
    long_id = "ID-" + "7" * 300
    unit = "единиц " * 30
    rows = [export_row(period="Q1", kr_id=long_id, unit=unit, goal="Ц" * 600, kr="К" * 1000,
                       product="П" * 400)]
    book = _analyze(client, rows)
    assert not any("ID KP" in w or "cut" in w or "shortened" in w for w in book["warnings"])
    resp = _post(client, "apply", book, {"group_key": book["group_key"], "action": "create", "year": 2026})
    assert resp.status_code == 200, resp.text
    (m,) = _metrics(db)
    assert (m.unit, m.name) == (unit.strip(), "К" * 1000)
    assert db.get(ArchGoal, m.arch_goal_id).name == "Ц" * 600
    assert db.get(Product, m.product_id).name == "П" * 400
    assert {q.source_kr_id for q in m.quarters} == {long_id}
    # and the re-import finds the KR by that ID after a rename
    _apply(client, [export_row(period="Q1", kr_id=long_id, kr="Renamed", unit="шт.", product="П" * 400)],
           product_id=m.product_id)
    (m2,) = _metrics(db)
    assert m2.id == m.id and m2.name == "Renamed"


def test_portfolio_shows_export_draft_and_approval(client, db):
    """Deferred minor: the portfolio said "not from kit" for an export and never showed DRAFT."""
    pid = _apply(client, [export_row(period="Q1", kr_id="1", status="нет согласования")], accept_draft=True)
    row = next(p for p in client.get("/api/status?year=2026&quarter=1&goals_year=2026").json()["products"]
               if p["id"] == pid)
    assert row["goals"]["note"].startswith("DRAFT — not approved in the goals system")
    assert row["goals"]["light"] == "red"
    pid2 = _apply(client, [export_row(period="Q1", kr_id="2", product="Видео", status="согласована")])
    row = next(p for p in client.get("/api/status?year=2026&quarter=1&goals_year=2026").json()["products"]
               if p["id"] == pid2)
    assert row["goals"]["note"].startswith("approved in the goals system")
