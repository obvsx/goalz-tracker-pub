from decimal import Decimal

from sqlalchemy import select

from app.models import Product, ArchGoal, Metric, MetricQuarter


def test_health(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_index_served(client):
    resp = client.get("/")
    assert resp.status_code == 200


def _seed(db):
    p = Product(name="Nimbus", cpo_name="A. Ivanova", sort_order=1)
    db.add(p); db.flush()
    ag = ArchGoal(product_id=p.id, year=2026, name="Growth", sort_order=1)
    db.add(ag); db.flush()
    m = Metric(product_id=p.id, arch_goal_id=ag.id, year=2026, name="MAU", sort_order=1)
    mq = MetricQuarter(quarter=3, weight=Decimal("100"),
                       target_value=Decimal("100"), result_value=Decimal("80"))
    m.quarters.append(mq)
    db.add(m); db.commit()
    return p, mq


def test_list_products(client, db):
    _seed(db)
    resp = client.get("/api/products")
    assert resp.status_code == 200
    assert resp.json()[0]["name"] == "Nimbus"


def test_get_dashboard(client, db):
    p, _ = _seed(db)
    resp = client.get(f"/api/dashboard?product_id={p.id}&year=2026&quarter=3")
    assert resp.status_code == 200
    body = resp.json()
    assert body["weighted_result"] == 0.8
    assert body["groups"][0]["metrics"][0]["attainment"] == 0.8


def test_dashboard_exposes_both_semaforos(client, db):
    p, _ = _seed(db)
    body = client.get(f"/api/dashboard?product_id={p.id}&year=2026&quarter=3").json()
    # Both figures are present and equal — the invariant the pair rests on.
    assert body["semaforo_result_obj"] == body["semaforo_result"] == 0.8
    assert body["semaforo_color_obj"] == body["semaforo_color"] == "red"
    # Each objective carries its own band for the goal spine.
    assert body["groups"][0]["semaforo_color"] == "red"
    # A fully planned book reports no setup gaps.
    assert (body["unscored_count"], body["unscored_weight_share"]) == (0, 0.0)


def test_dashboard_reports_unscored_setup_gaps(client, db):
    p, _ = _seed(db)
    goal = db.scalars(select(ArchGoal).where(ArchGoal.product_id == p.id)).one()
    weighted_no_target = Metric(product_id=p.id, arch_goal_id=goal.id, year=2026,
                                name="Unplanned", sort_order=2)
    weighted_no_target.quarters.append(MetricQuarter(quarter=3, weight=Decimal("100")))
    db.add(weighted_no_target); db.commit()

    body = client.get(f"/api/dashboard?product_id={p.id}&year=2026&quarter=3").json()
    assert body["unscored_count"] == 1
    assert body["unscored_weight_share"] == 0.5
    # It scores 0%, dragging the semáforo, and both figures still agree.
    assert body["semaforo_result"] == body["semaforo_result_obj"] == 0.4


def test_dashboard_missing_product_404(client, db):
    resp = client.get("/api/dashboard?product_id=9999&year=2026&quarter=3")
    assert resp.status_code == 404


def test_set_product_identity(client, db):
    p, _ = _seed(db)
    resp = client.put(f"/api/product/{p.id}/identity",
                      json={"name": "Nimbus Core", "cpo_name": "B. Petrov"})
    assert resp.status_code == 200
    db.expire_all()
    fresh = db.get(Product, p.id)
    assert (fresh.name, fresh.cpo_name) == ("Nimbus Core", "B. Petrov")
    # The whole point of a narrow endpoint: renaming must not reset sort_order,
    # which the generic admin PUT would do (ProductIn.sort_order defaults to 0).
    assert fresh.sort_order == 1


def test_set_product_identity_missing_404(client, db):
    resp = client.put("/api/product/9999/identity",
                      json={"name": "Ghost", "cpo_name": ""})
    assert resp.status_code == 404


def test_patch_quarter_result(client, db):
    p, mq = _seed(db)
    resp = client.put(f"/api/quarter/{mq.id}", json={"result_value": 90})
    assert resp.status_code == 200
    dash = client.get(f"/api/dashboard?product_id={p.id}&year=2026&quarter=3").json()
    assert dash["groups"][0]["metrics"][0]["result"] == 90.0


def test_clamps_round_trip_and_clear(client, db):
    p, _ = _seed(db)
    metric_id = db.scalars(select(Metric)).first().id

    # default state: both null, surfaced as null on the row
    rows = client.get(f"/api/dashboard?product_id={p.id}&year=2026&quarter=3").json()
    row = rows["groups"][0]["metrics"][0]
    assert row["attainment_cap"] is None
    assert row["attainment_floor"] is None

    # set both
    resp = client.put(f"/api/metric/{metric_id}/clamps",
                      json={"attainment_cap": 150, "attainment_floor": 60})
    assert resp.status_code == 200
    rows = client.get(f"/api/dashboard?product_id={p.id}&year=2026&quarter=3").json()
    row = rows["groups"][0]["metrics"][0]
    assert row["attainment_cap"] == 150
    assert row["attainment_floor"] == 60

    # clearing one leaves the other alone
    resp = client.put(f"/api/metric/{metric_id}/clamps", json={"attainment_cap": None})
    assert resp.status_code == 200
    rows = client.get(f"/api/dashboard?product_id={p.id}&year=2026&quarter=3").json()
    row = rows["groups"][0]["metrics"][0]
    assert row["attainment_cap"] is None
    assert row["attainment_floor"] == 60


def test_clamps_unknown_metric_is_404(client):
    assert client.put("/api/metric/999999/clamps", json={"attainment_cap": 150}).status_code == 404


def test_clamps_negative_cap_is_rejected(client, db):
    _seed(db)
    metric_id = db.scalars(select(Metric)).first().id

    resp = client.put(f"/api/metric/{metric_id}/clamps", json={"attainment_cap": -50})
    assert resp.status_code == 422
