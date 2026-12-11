def test_create_product(client, db):
    resp = client.post("/api/admin/product",
                       json={"name": "Aurora", "cpo_name": "B. Petrov", "sort_order": 2})
    assert resp.status_code == 200
    pid = resp.json()["id"]
    assert client.get("/api/products").json()[-1]["name"] == "Aurora"

    upd = client.put(f"/api/admin/product/{pid}",
                     json={"name": "Aurora 2", "cpo_name": "B. Petrov", "sort_order": 2})
    assert upd.status_code == 200
    assert client.get("/api/products").json()[-1]["name"] == "Aurora 2"

    dele = client.delete(f"/api/admin/product/{pid}")
    assert dele.status_code == 200


def test_full_setup_via_admin(client, db):
    pid = client.post("/api/admin/product",
                      json={"name": "Nimbus", "cpo_name": "A. Ivanova"}).json()["id"]
    gid = client.post("/api/admin/arch-goal",
                      json={"product_id": pid, "year": 2026, "name": "Growth"}).json()["id"]
    mid = client.post("/api/admin/metric",
                      json={"product_id": pid, "arch_goal_id": gid, "year": 2026,
                            "name": "MAU"}).json()["id"]
    client.post("/api/admin/quarter",
                json={"metric_id": mid, "quarter": 3, "weight": 100,
                      "target_value": 100, "result_value": 75})
    dash = client.get(f"/api/dashboard?product_id={pid}&year=2026&quarter=3").json()
    assert dash["weighted_result"] == 0.75


def test_grid_returns_all_periods(client, db):
    pid = client.post("/api/admin/product",
                      json={"name": "Grid", "cpo_name": "A"}).json()["id"]
    gid = client.post("/api/admin/arch-goal",
                      json={"product_id": pid, "year": 2026, "name": "G"}).json()["id"]
    mid = client.post("/api/admin/metric",
                      json={"product_id": pid, "arch_goal_id": gid, "year": 2026,
                            "name": "MAU"}).json()["id"]
    # only Q2 has a row; the other quarters must still come back as blank periods
    client.post("/api/admin/quarter",
                json={"metric_id": mid, "quarter": 2, "weight": 40, "target_value": 100})
    grid = client.get(f"/api/admin/grid?product_id={pid}&year=2026").json()
    m = grid["goals"][0]["metrics"][0]
    assert len(m["quarters"]) == 4
    assert m["quarters"][1]["weight"] == 40.0 and m["quarters"][1]["target"] == 100.0
    assert m["quarters"][0]["quarter_id"] is None  # Q1 not materialized yet
    assert m["year_weight"] is None and m["year_target"] is None


def test_metric_year_patch(client, db):
    pid = client.post("/api/admin/product",
                      json={"name": "Yr", "cpo_name": "A"}).json()["id"]
    gid = client.post("/api/admin/arch-goal",
                      json={"product_id": pid, "year": 2026, "name": "G"}).json()["id"]
    mid = client.post("/api/admin/metric",
                      json={"product_id": pid, "arch_goal_id": gid, "year": 2026,
                            "name": "Rev"}).json()["id"]
    r = client.put(f"/api/metric/{mid}/year", json={"year_weight": 25, "year_target": 5000})
    assert r.status_code == 200
    m = client.get(f"/api/admin/grid?product_id={pid}&year=2026").json()["goals"][0]["metrics"][0]
    assert m["year_weight"] == 25.0 and m["year_target"] == 5000.0
    # a partial patch touches only the field sent
    client.put(f"/api/metric/{mid}/year", json={"year_target": 6000})
    m = client.get(f"/api/admin/grid?product_id={pid}&year=2026").json()["goals"][0]["metrics"][0]
    assert m["year_weight"] == 25.0 and m["year_target"] == 6000.0


def test_delete_nonempty_cascades(client, db):
    from decimal import Decimal
    pid = client.post("/api/admin/product", json={"name": "DelP", "cpo_name": "Z"}).json()["id"]
    gid = client.post("/api/admin/arch-goal", json={"product_id": pid, "year": 2026, "name": "G"}).json()["id"]
    mid = client.post("/api/admin/metric", json={"product_id": pid, "arch_goal_id": gid, "year": 2026, "name": "M"}).json()["id"]
    client.post("/api/admin/quarter", json={"metric_id": mid, "quarter": 3, "weight": 100, "target_value": 10, "result_value": 5})
    # deleting the arch-goal (has a metric, which has a quarter) must succeed, not 500
    resp = client.delete(f"/api/admin/arch-goal/{gid}")
    assert resp.status_code == 200
    # dashboard for that product/year now has no groups
    dash = client.get(f"/api/dashboard?product_id={pid}&year=2026&quarter=3").json()
    assert dash["groups"] == []
    # deleting the product also succeeds
    assert client.delete(f"/api/admin/product/{pid}").status_code == 200


def test_delete_metric_with_link_cascades(client, db):
    from decimal import Decimal
    pid = client.post("/api/admin/product", json={"name": "LP", "cpo_name": "Z"}).json()["id"]
    gid = client.post("/api/admin/arch-goal", json={"product_id": pid, "year": 2026, "name": "G"}).json()["id"]
    m1 = client.post("/api/admin/metric", json={"product_id": pid, "arch_goal_id": gid, "year": 2026, "name": "M1"}).json()["id"]
    m2 = client.post("/api/admin/metric", json={"product_id": pid, "arch_goal_id": gid, "year": 2026, "name": "M2"}).json()["id"]
    client.post("/api/admin/link", json={"metric_a_id": m1, "metric_b_id": m2})
    assert client.delete(f"/api/admin/metric/{m1}").status_code == 200
