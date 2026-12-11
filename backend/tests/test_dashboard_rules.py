"""The dashboard scores kit products with their stored rules; other products as before."""
from decimal import Decimal

from app.models import ArchGoal, Metric, MetricQuarter, Product
from tests.kit_helpers import dashboard, fixture, import_snapshot


def test_scale_points_and_objective_cap_equal_the_kit(client, db):
    snap = fixture("rules.snapshot.json")
    res = import_snapshot(client, "rules.snapshot.json")
    q1 = dashboard(client, res["product_id"], 2026, 1)
    # G01 = (50·1,40 + 30·0,875) / 80 = 1,2031 → objective cap 1,20; K01 agreed 100 %.
    assert q1["weighted_result"] == 1.16 == float(snap["scores"]["Q1"]["weighted_uncorrected"])
    fy = dashboard(client, res["product_id"], 2026, 0)
    assert fy["weighted_result"] == 1.2 == float(snap["scores"]["FY"]["weighted"])
    assert q1["rules_note"] == ("scale points · cap 140 % · objective cap 120 % · "
                                "correction coefficient (not applied in the app)")
    assert q1["approval"]["period"] == {"plan": "P1", "draft": False, "signed_date": "2026-02-14",
                                        "stage": None, "results_confirmed": True}
    assert q1["source"] == "kit"
    kr1 = next(m for g in q1["groups"] for m in g["metrics"] if m["name"] == "Titles online")
    assert kr1["attainment"] == 1.4


def test_product_without_kit_rules_scores_as_before(client, db):
    p = Product(name="Hand", cpo_name="", sort_order=1)
    db.add(p)
    db.flush()
    g = ArchGoal(product_id=p.id, year=2026, name="G", sort_order=0)
    db.add(g)
    db.flush()
    for name, w, t, r in (("A", "60", "100", "200"), ("B", "40", "10", "5")):
        m = Metric(product_id=p.id, arch_goal_id=g.id, year=2026, name=name, direction="higher_better",
                   include_in_semaforo=True)
        db.add(m)
        db.flush()
        db.add(MetricQuarter(metric_id=m.id, quarter=1, weight=Decimal(w), target_value=Decimal(t),
                             result_value=Decimal(r)))
    db.commit()
    d = dashboard(client, p.id, 2026, 1)
    # default cap 150 %: (60·1,5 + 40·0,5) / 100
    assert d["weighted_result"] == 1.1
    assert (d["source"], d["approval"], d["rules_note"], d["grade"]) == (None, None, None, None)
    status = client.get("/api/status?year=2026&quarter=1&goals_year=2026").json()
    row = next(x for x in status["products"] if x["id"] == p.id)
    assert row["goals"]["note"].endswith("not from kit: weights/targets check only")
    assert (status["results_label"], status["goals_label"]) == ("Q1 results", "2026 goals")


def test_hand_edit_after_import_keeps_the_rules(client, db):
    res = import_snapshot(client, "rules.snapshot.json")
    q = db.query(MetricQuarter).join(Metric).filter(Metric.name == "Paying users", MetricQuarter.quarter == 1).one()
    q.result_value = Decimal("70")  # at the maximum point → 1,40, objective still capped at 1,20
    db.commit()
    d = dashboard(client, res["product_id"], 2026, 1)
    assert d["weighted_result"] == 1.16
    assert d["semaforo_result"] == 1.32  # (50·1,4 + 30·1,4 + 20·1) / 100
