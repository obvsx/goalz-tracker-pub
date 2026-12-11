"""Preview and apply of kit snapshots: re-pointing, orphans, corrections, drafts, approval."""
from decimal import Decimal

from sqlalchemy import select

from app.models import (
    ArchGoal, Metric, MetricHistoryPoint, MetricQuarter, Product, ProductYear, SubMetric,
)
from tests.kit_helpers import (
    analyze, dashboard, decide, fixture, import_snapshot, preview_snapshot,
)

PERIODS = {"Q1": 1, "Q2": 2, "Q3": 3, "Q4": 4, "FY": 0}


def _metric(db, product_id, sid):
    return db.scalars(select(Metric).where(Metric.product_id == product_id, Metric.source_item_id == sid)).all()


def test_round_trip_dashboard_equals_snapshot_scores(client, db):
    for name in ("signed.snapshot.json", "rules.snapshot.json"):
        snap = fixture(name)
        res = import_snapshot(client, name)
        for period, scores in snap["scores"].items():
            if scores is None:
                continue
            d = dashboard(client, res["product_id"], snap["year"], PERIODS[period])
            assert d["weighted_result"] == round(float(scores["weighted_uncorrected"]), 4), (name, period)
            assert d["semaforo_result"] == round(float(scores["sema_kr"]), 4), (name, period)
            assert d["semaforo_result_obj"] == round(float(scores["sema_obj"]), 4), (name, period)
            assert d["semaforo_color"] == scores["sema_kr_color"], (name, period)
            assert d["semaforo_color_obj"] == scores["sema_obj_color"], (name, period)


def test_owner_becomes_cpo_and_approval_is_stored(client, db):
    res = import_snapshot(client, "rules.snapshot.json")
    product = db.get(Product, res["product_id"])
    assert product.cpo_name == "A. Example"
    row = db.scalars(select(ProductYear)).one()
    assert (row.source, row.approved, row.plan_iteration, row.signed_date) == ("kit", True, "P1", "2026-02-14")
    assert "1 correction ×0,9 for Q1 will not be applied; scores will differ from the kit page." in res["notes"]


def test_moved_kr_is_repointed_and_keeps_history(client, db):
    first = import_snapshot(client, "moves_v1.snapshot.json")
    pid = first["product_id"]
    [old] = _metric(db, pid, "G02.KR3")
    db.add(MetricHistoryPoint(metric_id=old.id, year=2025, quarter=4, value=Decimal("70")))
    db.add(SubMetric(metric_id=old.id, name="part", sort_order=0))
    db.commit()
    old_id = old.id

    prev = preview_snapshot(client, "moves_v2.snapshot.json")
    by_sid = {m["source_item_id"]: m for g in prev["goals"] for m in g["metrics"]}
    assert by_sid["G04.KR4"]["match"] == "repointed"
    assert by_sid["G04.KR4"]["changes"][0] == {"field": "re-pointed", "from": "G02.KR3", "to": "G04.KR4"}

    res = import_snapshot(client, "moves_v2.snapshot.json", action="map")
    assert res["metrics_repointed"] == 1
    db.expire_all()
    [moved] = _metric(db, pid, "G04.KR4")
    assert moved.id == old_id
    assert db.get(ArchGoal, moved.arch_goal_id).name == "Four"
    assert db.scalars(select(MetricHistoryPoint).where(MetricHistoryPoint.metric_id == old_id)).one().value == Decimal("70")
    assert db.scalars(select(SubMetric).where(SubMetric.metric_id == old_id)).one().name == "part"
    q1 = db.scalars(select(MetricQuarter).where(MetricQuarter.metric_id == old_id, MetricQuarter.quarter == 1)).one()
    assert q1.result_value == Decimal("80")  # a result typed earlier survives an import without one
    assert _metric(db, pid, "G02.KR3") == []
    retention = db.scalars(select(Metric).where(Metric.product_id == pid, Metric.name == "Retention")).all()
    assert len(retention) == 1  # no duplicate


def test_split_predecessor_is_kept_with_history(client, db):
    first = import_snapshot(client, "moves_v1.snapshot.json")
    pid = first["product_id"]
    prev = preview_snapshot(client, "moves_v2.snapshot.json")
    assert [o["name"] for o in prev["orphans"]] == ["Sales"]
    assert prev["orphans"][0]["note"] == "split or merged into G01.KR2 + G01.KR3 — kept with history, weight cleared for Q1"
    import_snapshot(client, "moves_v2.snapshot.json", action="map")
    db.expire_all()
    [kept] = _metric(db, pid, "G01.KR1")
    assert kept.quarters[0].weight is None  # no longer counts…
    assert kept.quarters[0].result_value == Decimal("12")  # …but keeps what it had
    d = dashboard(client, pid, 2026, 1)
    assert d["weight_sum"] == 100.0


def test_correction_named_in_preview(client, db):
    prev = preview_snapshot(client, "rules.snapshot.json", action="create", name="Rules")
    assert prev["kit"]["corrections"] == [
        "1 correction ×0,9 for Q1 will not be applied; scores will differ from the kit page."]
    assert prev["kit"]["approval"] == "Approved version P1 · signed 14.02.2026"
    assert prev["kit"]["rules"] == "scale points · cap 140 % · objective cap 120 % · correction coefficient (not applied in the app)"
    assert prev["kit"]["rules_diff"]["from"] == "app defaults (not from kit)"


def test_draft_needs_the_tick(client, db):
    body = analyze(client, "draft.snapshot.json").json()
    book = body["books"][0]
    resp = client.post("/api/import/apply", json={"books": body["books"], "decisions": [decide(book, "create")]})
    assert resp.status_code == 422
    assert "DRAFT" in resp.json()["detail"]
    assert db.scalars(select(Product)).all() == []  # nothing written
    resp = client.post("/api/import/apply", json={"books": body["books"],
                                                  "decisions": [decide(book, "create", accept_draft=True)]})
    assert resp.status_code == 200, resp.text
    pid = resp.json()["books"][0]["product_id"]
    d = dashboard(client, pid, 2026, 1)
    assert d["approval"]["period"]["draft"] is True
    assert d["approval"]["periods"]["Q1"]["draft"] is True
    status = client.get("/api/status?year=2026&quarter=1&goals_year=2026").json()
    row = next(p for p in status["products"] if p["id"] == pid)
    assert row["goals"]["light"] != "green"
    assert row["goals"]["note"].startswith("DRAFT")


def test_older_approval_never_replaces_newer(client, db):
    import_snapshot(client, "moves_v2.snapshot.json")
    prev = preview_snapshot(client, "moves_v1.snapshot.json")
    assert "will not replace it" in prev["kit"]["older_approval"]
    # Review A2: applying it used to overwrite the plan with the older targets while the
    # newer approval label stayed. It is refused now, and nothing is written.
    before = sorted((m.source_item_id, str(q.target_value)) for m in db.scalars(select(Metric))
                    for q in m.quarters)
    body = analyze(client, "moves_v1.snapshot.json").json()
    book = body["books"][0]
    resp = client.post("/api/import/apply", json={"books": body["books"], "decisions": [
        decide(book, "map", product_id=book["suggestion"]["product_id"])]})
    assert resp.status_code == 422
    assert "newer approval" in resp.json()["detail"]
    db.expire_all()
    after = sorted((m.source_item_id, str(q.target_value)) for m in db.scalars(select(Metric))
                   for q in m.quarters)
    assert after == before
    row = db.scalars(select(ProductYear)).one()
    db.refresh(row)
    assert (row.plan_iteration, row.signed_date) == ("P2", "2026-03-10")


def test_extra_decimals_do_not_show_as_changed_on_reimport(client, db):
    """A value with more decimals than the column keeps (Numeric(18, 4)) is stored rounded; the
    next import of the same file must not list it as changed again."""
    import json
    from tests.kit_helpers import fixture_bytes
    snap = json.loads(fixture_bytes("signed.snapshot.json"))
    kr = next(it for it in snap["items"] if it["item_id"] == "G01.KR1")
    kr["periods"]["Q1"]["target"] = "10.123456"
    kr["periods"]["Q1"]["fact"] = "9.00005"
    payload = json.dumps(snap).encode()

    def run(path):
        body = analyze(client, payload=payload).json()
        book = body["books"][0]
        pid = (book.get("suggestion") or {}).get("product_id")
        kw = {"product_id": pid} if pid else {}
        action = "map" if pid else "create"
        resp = client.post(path, json={"books": body["books"], "decisions": [decide(book, action, **kw)]})
        assert resp.status_code == 200, resp.text
        return resp.json()["books"][0]

    res = run("/api/import/apply")
    [m] = _metric(db, res["product_id"], "G01.KR1")
    q1 = next(q for q in m.quarters if q.quarter == 1)
    assert q1.target_value == Decimal("10.1235") and q1.result_value == Decimal("9.0001")
    prev = run("/api/import/preview")
    by_sid = {x["source_item_id"]: x for g in prev["goals"] for x in g["metrics"]}
    assert by_sid["G01.KR1"]["changes"] == []


def test_objectives_keep_the_source_order(client, db):
    """The app shows objectives in the kit's order (not A→Z); a re-import with a new order wins."""
    import json
    from tests.kit_helpers import fixture_bytes
    res = import_snapshot(client, "moves_v1.snapshot.json")
    pid, year = res["product_id"], fixture("moves_v1.snapshot.json")["year"]

    def names():
        return [g["name"] for g in dashboard(client, pid, year, 1)["groups"]]

    assert names() == ["One", "Two", "Four"]
    snap = json.loads(fixture_bytes("moves_v1.snapshot.json"))
    objectives = [it for it in snap["items"] if it["kind"] == "objective"]
    others = [it for it in snap["items"] if it["kind"] != "objective"]
    snap["items"] = objectives[::-1] + others
    body = analyze(client, payload=json.dumps(snap).encode()).json()
    book = body["books"][0]
    resp = client.post("/api/import/apply", json={"books": body["books"],
                                                  "decisions": [decide(book, "map", product_id=pid)]})
    assert resp.status_code == 200, resp.text
    assert names() == ["Four", "Two", "One"]


def test_kr_type_is_imported_and_picks_the_formula(client, db):
    """The snapshot's kr_type lands on the metric, so the app scores a binary KR done / not done
    exactly as the kit page does (scoring.formula_for)."""
    import json
    snap = fixture("signed.snapshot.json")
    for it in snap["items"]:
        if it["item_id"] == "G01.KR1":
            it["kr_type"] = "binary"   # Q1: fact 9 of target 10 → done (ratio would be 90 %)
        elif it["item_id"] == "G01.KR2":
            it["kr_type"] = "unknown"  # not a type the app knows → stays untyped
    resp = analyze(client, "typed.snapshot.json", payload=json.dumps(snap).encode())
    assert resp.status_code == 200, resp.text
    body = resp.json()
    book = body["books"][0]
    resp = client.post("/api/import/apply", json={"books": body["books"], "decisions": [decide(book)]})
    assert resp.status_code == 200, resp.text
    pid = resp.json()["books"][0]["product_id"]
    (kr1,) = _metric(db, pid, "G01.KR1")
    (kr2,) = _metric(db, pid, "G01.KR2")
    assert (kr1.kr_type, kr2.kr_type) == ("binary", None)
    rows = {m["name"]: m for g in dashboard(client, pid, snap["year"], 1)["groups"] for m in g["metrics"]}
    assert rows[kr1.name]["attainment"] == 1.0
    assert rows[kr1.name]["kr_type"] == "binary"
