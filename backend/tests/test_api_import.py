from decimal import Decimal

from app.models import ArchGoal, Metric, MetricQuarter, Product, ProductSourceKey
from tests.test_importing import _csv, _row


def _analyze(client, rows, filename="export.csv"):
    resp = client.post("/api/import/analyze",
                       files={"file": (filename, _csv(rows), "text/csv")})
    assert resp.status_code == 200, resp.text
    return resp.json()


def _decide(book, action, **kw):
    return {"group_key": book["group_key"], "action": action,
            "year": book["year"] or 2026, **kw}


def test_analyze_rejects_other_extensions(client, db):
    resp = client.post("/api/import/analyze",
                       files={"file": ("notes.txt", b"hello", "text/plain")})
    assert resp.status_code == 400


def test_analyze_reports_unreadable_file(client, db):
    resp = client.post("/api/import/analyze",
                       files={"file": ("x.csv", b"a;b;c\n1;2;3\n", "text/csv")})
    assert resp.status_code == 422
    assert "header" in resp.json()["detail"].lower()


def test_analyze_returns_books_and_products(client, db):
    db.add(Product(name="ACME / Retail", cpo_name="Ivanov I.", sort_order=1))
    db.commit()
    body = _analyze(client, [_row()])
    book = body["books"][0]
    assert book["source_key"] == "OWN-1"
    # No remembered mapping yet, so the name match is only a suggestion.
    assert book["suggestion"]["basis"] == "name"
    assert body["products"][0]["name"] == "ACME / Retail"


def test_apply_creates_product_goals_and_quarters(client, db):
    body = _analyze(client, [
        _row(kr_name="Выручка", kr_weight="60"),
        _row(kr_name="Отток", kr_weight="40", scale="меньше - лучше"),
    ])
    book = body["books"][0]
    resp = client.post("/api/import/apply", json={
        "books": body["books"],
        "decisions": [_decide(book, "create", name="ACME")],
    })
    assert resp.status_code == 200, resp.text
    result = resp.json()["books"][0]
    assert result["created_product"] is True
    assert (result["goals_created"], result["metrics_created"]) == (1, 2)

    product = db.get(Product, result["product_id"])
    assert product.name == "ACME"
    goal = db.scalars(select_goals(product.id)).one()
    metrics = {m.name: m for m in db.scalars(select_metrics(goal.id))}
    assert set(metrics) == {"Выручка", "Отток"}
    assert metrics["Отток"].direction == "lower_better"
    q2 = {q.quarter: q for q in metrics["Выручка"].quarters}[2]
    assert q2.weight == Decimal("60.00")          # goal weight 100 * 60/100
    assert q2.imported_attainment == Decimal("1.2000")


def select_goals(product_id):
    from sqlalchemy import select
    return select(ArchGoal).where(ArchGoal.product_id == product_id)


def select_metrics(goal_id):
    from sqlalchemy import select
    return select(Metric).where(Metric.arch_goal_id == goal_id)


def test_apply_remembers_source_key_and_reimport_automaps(client, db):
    body = _analyze(client, [_row()])
    book = body["books"][0]
    client.post("/api/import/apply", json={
        "books": body["books"],
        "decisions": [_decide(book, "create", name="ACME")],
    })
    mapping = db.scalars(select_source_keys()).one()
    assert mapping.source_key == "OWN-1"

    # Re-analyzing the same file now resolves the book without a decision...
    again = _analyze(client, [_row()])
    assert again["books"][0]["suggestion"]["basis"] == "remembered"
    assert again["books"][0]["suggestion"]["product_id"] == mapping.product_id

    # ...and applying it again changes nothing.
    resp = client.post("/api/import/preview", json={
        "books": again["books"],
        "decisions": [_decide(again["books"][0], "map",
                              product_id=mapping.product_id)],
    })
    counts = resp.json()["books"][0]["counts"]
    assert counts == {"new": 0, "changed": 0, "unchanged": 1, "orphan": 0}


def select_source_keys():
    from sqlalchemy import select
    return select(ProductSourceKey)


def test_apply_preserves_hand_written_fields_and_product_name(client, db):
    body = _analyze(client, [_row(descr="")])
    book = body["books"][0]
    applied = client.post("/api/import/apply", json={
        "books": body["books"],
        "decisions": [_decide(book, "create", name="ACME")],
    }).json()["books"][0]
    pid = applied["product_id"]

    # Hand edits: rename the product, write a methodology, set a manual override.
    product = db.get(Product, pid)
    product.name = "ACME (renamed by hand)"
    goal = db.scalars(select_goals(pid)).one()
    metric = db.scalars(select_metrics(goal.id)).one()
    metric.methodology = "Ручная методика"
    quarter = {q.quarter: q for q in metric.quarters}[2]
    quarter.manual_attainment = Decimal("0.5")
    db.commit()

    # Re-import the same file, mapped to the same product.
    again = _analyze(client, [_row(descr="")])
    client.post("/api/import/apply", json={
        "books": again["books"],
        "decisions": [_decide(again["books"][0], "map", product_id=pid)],
    })
    db.expire_all()
    assert db.get(Product, pid).name == "ACME (renamed by hand)"
    metric = db.scalars(select_metrics(goal.id)).one()
    assert metric.methodology == "Ручная методика"
    assert {q.quarter: q for q in metric.quarters}[2].manual_attainment == Decimal("0.5")


def test_apply_restores_a_hand_edited_target_and_preview_says_so(client, db):
    body = _analyze(client, [_row(target="100")])
    book = body["books"][0]
    applied = client.post("/api/import/apply", json={
        "books": body["books"],
        "decisions": [_decide(book, "create", name="ACME")],
    }).json()["books"][0]
    pid = applied["product_id"]

    goal = db.scalars(select_goals(pid)).one()
    metric = db.scalars(select_metrics(goal.id)).one()
    quarter = {q.quarter: q for q in metric.quarters}[2]
    quarter.target_value = Decimal("999")
    db.commit()

    again = _analyze(client, [_row(target="100")])
    decisions = [_decide(again["books"][0], "map", product_id=pid)]
    preview = client.post("/api/import/preview", json={
        "books": again["books"], "decisions": decisions}).json()
    changes = preview["books"][0]["goals"][0]["metrics"][0]["changes"]
    assert {"field": "Q2 target", "from": 999.0, "to": 100.0} in changes

    client.post("/api/import/apply", json={
        "books": again["books"], "decisions": decisions})
    db.expire_all()
    metric = db.scalars(select_metrics(goal.id)).one()
    assert {q.quarter: q for q in metric.quarters}[2].target_value == Decimal("100.0000")


def test_skip_writes_nothing(client, db):
    body = _analyze(client, [_row()])
    resp = client.post("/api/import/apply", json={
        "books": body["books"],
        "decisions": [_decide(body["books"][0], "skip")],
    })
    assert resp.json()["books"] == []
    assert db.scalars(select_products()).all() == []
    assert db.scalars(select_source_keys()).all() == []


def select_products():
    from sqlalchemy import select
    return select(Product)


def test_preview_flags_a_repoint_to_another_product(client, db):
    body = _analyze(client, [_row()])
    client.post("/api/import/apply", json={
        "books": body["books"],
        "decisions": [_decide(body["books"][0], "create", name="ACME")],
    })
    other = Product(name="Other", cpo_name="X", sort_order=9)
    db.add(other); db.commit()

    again = _analyze(client, [_row()])
    preview = client.post("/api/import/preview", json={
        "books": again["books"],
        "decisions": [_decide(again["books"][0], "map", product_id=other.id)],
    }).json()
    assert "re-point" in preview["books"][0]["repoint"]


def test_unrecognized_scale_does_not_flip_an_existing_direction(client, db):
    # An existing lower_better metric must not be silently flipped by a file
    # whose scale wording could not be recognized.
    body = _analyze(client, [_row(scale="меньше - лучше")])
    applied = client.post("/api/import/apply", json={
        "books": body["books"],
        "decisions": [_decide(body["books"][0], "create", name="ACME")],
    }).json()["books"][0]
    pid = applied["product_id"]
    goal = db.scalars(select_goals(pid)).one()
    assert db.scalars(select_metrics(goal.id)).one().direction == "lower_better"

    again = _analyze(client, [_row(scale="не меньше плана")])
    client.post("/api/import/apply", json={
        "books": again["books"],
        "decisions": [_decide(again["books"][0], "map", product_id=pid)],
    })
    db.expire_all()
    assert db.scalars(select_metrics(goal.id)).one().direction == "lower_better"


def test_apply_writes_annual_fields_for_annual_rows(client, db):
    body = _analyze(client, [
        _row(kr_name="Выручка", period="Q2", wq2="40", wy="100"),
        _row(kr_name="EBITDA", period="", annual="да", obj_no="2",
             obj_name="Годовая", wq2="0", wy="100"),
    ])
    applied = client.post("/api/import/apply", json={
        "books": body["books"],
        "decisions": [_decide(body["books"][0], "create", name="ACME")],
    }).json()["books"][0]
    goals = {g.name: g for g in db.scalars(select_goals(applied["product_id"]))}
    ebitda = db.scalars(select_metrics(goals["Годовая"].id)).one()
    assert ebitda.year_weight == Decimal("100.00")
    assert ebitda.quarters == []          # annual rows create no quarter row


def test_missing_product_on_map_is_404(client, db):
    body = _analyze(client, [_row()])
    resp = client.post("/api/import/preview", json={
        "books": body["books"],
        "decisions": [_decide(body["books"][0], "map", product_id=4242)],
    })
    assert resp.status_code == 404


def test_decision_without_a_matching_book_is_rejected(client, db):
    body = _analyze(client, [_row()])
    resp = client.post("/api/import/apply", json={
        "books": body["books"],
        "decisions": [{"group_key": "nope", "action": "create", "year": 2026}],
    })
    assert resp.status_code == 400
