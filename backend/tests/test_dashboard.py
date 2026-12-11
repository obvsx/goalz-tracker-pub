from decimal import Decimal

from app.dashboard import build_dashboard
from app.models import Product, ArchGoal, Metric, MetricQuarter


def test_metric_round_trip(db):
    p = Product(name="Nimbus", cpo_name="A. Ivanova", sort_order=1)
    db.add(p)
    db.flush()
    ag = ArchGoal(product_id=p.id, year=2026, name="Growth", sort_order=1)
    db.add(ag)
    db.flush()
    m = Metric(product_id=p.id, arch_goal_id=ag.id, year=2026, name="MAU",
               unit="users", direction="higher_better")
    m.quarters.append(MetricQuarter(quarter=3, weight=Decimal("40"),
                                    target_value=Decimal("1400000"),
                                    result_value=Decimal("1200000")))
    db.add(m)
    db.flush()
    got = db.get(Metric, m.id)
    assert got.name == "MAU"
    assert got.quarters[0].weight == Decimal("40")


def _seed_one(db):
    p = Product(name="Nimbus", cpo_name="A. Ivanova", sort_order=1)
    db.add(p); db.flush()
    ag = ArchGoal(product_id=p.id, year=2026, name="Growth", sort_order=1)
    db.add(ag); db.flush()
    m1 = Metric(product_id=p.id, arch_goal_id=ag.id, year=2026, name="MAU",
                direction="higher_better", sort_order=1)
    m1.quarters.append(MetricQuarter(quarter=3, weight=Decimal("60"),
                                     target_value=Decimal("100"), result_value=Decimal("100")))
    m2 = Metric(product_id=p.id, arch_goal_id=ag.id, year=2026, name="Activation",
                direction="higher_better", sort_order=2, include_in_semaforo=False)
    m2.quarters.append(MetricQuarter(quarter=3, weight=Decimal("40"),
                                     target_value=Decimal("100"), result_value=Decimal("50")))
    db.add_all([m1, m2]); db.flush()
    return p


def test_build_dashboard_scores(db):
    p = _seed_one(db)
    out = build_dashboard(db, p.id, 2026, 3)
    assert out.weighted_result == 0.8             # (60*1.0 + 40*0.5) / 100
    assert out.semaforo_result == 1.0             # only MAU counts, renormalized
    assert out.semaforo_color == "grey"
    assert out.weight_sum == 100.0
    assert out.weights_valid is True
    assert out.groups[0].name == "Growth"
    assert out.groups[0].subtotal == 0.8
    assert out.groups[0].metrics[0].attainment == 1.0


def test_multi_group_aggregation(db):
    from decimal import Decimal
    from app.models import Product, ArchGoal, Metric, MetricQuarter
    p = Product(name="Multi", cpo_name="X", sort_order=1); db.add(p); db.flush()
    g1 = ArchGoal(product_id=p.id, year=2026, name="Growth", sort_order=1)
    g2 = ArchGoal(product_id=p.id, year=2026, name="Retention", sort_order=2)
    db.add_all([g1, g2]); db.flush()
    m1 = Metric(product_id=p.id, arch_goal_id=g1.id, year=2026, name="A", sort_order=1)
    m1.quarters.append(MetricQuarter(quarter=3, weight=Decimal("50"),
                                     target_value=Decimal("100"), result_value=Decimal("100")))
    m2 = Metric(product_id=p.id, arch_goal_id=g2.id, year=2026, name="B", sort_order=1)
    m2.quarters.append(MetricQuarter(quarter=3, weight=Decimal("50"),
                                     target_value=Decimal("100"), result_value=Decimal("50")))
    db.add_all([m1, m2]); db.flush()
    out = build_dashboard(db, p.id, 2026, 3)
    assert len(out.groups) == 2
    assert out.weighted_result == 0.75        # (50*1.0 + 50*0.5) / 100 across both groups
    assert out.weight_sum == 100.0
    assert out.weights_valid is True


def test_year_target_mirrors_q4(db):
    from decimal import Decimal
    from app.models import Product, ArchGoal, Metric, MetricQuarter
    p = Product(name="Mirror", cpo_name="X"); db.add(p); db.flush()
    g = ArchGoal(product_id=p.id, year=2026, name="G", sort_order=1); db.add(g); db.flush()
    m = Metric(product_id=p.id, arch_goal_id=g.id, year=2026, name="Rev",
               year_target_mirrors_q4=True, sort_order=1)
    m.quarters.append(MetricQuarter(quarter=3, weight=Decimal("100"),
                                    target_value=Decimal("100"), result_value=Decimal("90")))
    m.quarters.append(MetricQuarter(quarter=4, weight=Decimal("0"),
                                    target_value=Decimal("500"), result_value=None))
    db.add(m); db.flush()
    out = build_dashboard(db, p.id, 2026, 3)
    assert out.groups[0].metrics[0].year_target == 500.0   # mirrors Q4 target


def test_off_target_and_color(db):
    from decimal import Decimal
    from app.models import Product, ArchGoal, Metric, MetricQuarter
    p = Product(name="OT", cpo_name="X"); db.add(p); db.flush()
    g = ArchGoal(product_id=p.id, year=2026, name="G", sort_order=1); db.add(g); db.flush()
    low = Metric(product_id=p.id, arch_goal_id=g.id, year=2026, name="Low", sort_order=1)
    low.quarters.append(MetricQuarter(quarter=3, weight=Decimal("50"),
                                      target_value=Decimal("100"), result_value=Decimal("50")))
    high = Metric(product_id=p.id, arch_goal_id=g.id, year=2026, name="High", sort_order=2)
    high.quarters.append(MetricQuarter(quarter=3, weight=Decimal("50"),
                                       target_value=Decimal("100"), result_value=Decimal("95")))
    db.add_all([low, high]); db.flush()
    rows = build_dashboard(db, p.id, 2026, 3).groups[0].metrics
    assert rows[0].off_target is True and rows[0].attainment_color == "red"
    assert rows[1].off_target is False and rows[1].attainment_color == "orange"


def test_link_conflict(db):
    from decimal import Decimal
    from app.models import Product, ArchGoal, Metric, MetricQuarter, MetricLink
    pa = Product(name="PA", cpo_name="X"); pb = Product(name="PB", cpo_name="Y")
    db.add_all([pa, pb]); db.flush()
    ga = ArchGoal(product_id=pa.id, year=2026, name="G", sort_order=1)
    gb = ArchGoal(product_id=pb.id, year=2026, name="G", sort_order=1)
    db.add_all([ga, gb]); db.flush()
    ma = Metric(product_id=pa.id, arch_goal_id=ga.id, year=2026, name="Churn", sort_order=1)
    ma.quarters.append(MetricQuarter(quarter=3, weight=Decimal("100"),
                                     target_value=Decimal("2.5"), result_value=Decimal("2.5")))
    mb = Metric(product_id=pb.id, arch_goal_id=gb.id, year=2026, name="Churn", sort_order=1)
    mb.quarters.append(MetricQuarter(quarter=3, weight=Decimal("100"),
                                     target_value=Decimal("2.0"), result_value=Decimal("2.0")))
    db.add_all([ma, mb]); db.flush()
    db.add(MetricLink(metric_a_id=ma.id, metric_b_id=mb.id)); db.flush()
    row = build_dashboard(db, pa.id, 2026, 3).groups[0].metrics[0]
    assert len(row.links) == 1
    assert row.links[0].conflict is True
    assert row.links[0].target == 2.0


def test_sparkline_history_and_prev_link(db):
    from decimal import Decimal
    from app.models import Product, ArchGoal, Metric, MetricQuarter, MetricHistoryPoint
    p = Product(name="Spark", cpo_name="X"); db.add(p); db.flush()
    g25 = ArchGoal(product_id=p.id, year=2025, name="G", sort_order=1)
    g26 = ArchGoal(product_id=p.id, year=2026, name="G", sort_order=1)
    db.add_all([g25, g26]); db.flush()
    prev = Metric(product_id=p.id, arch_goal_id=g25.id, year=2025, name="MAU", sort_order=1)
    for q, v in [(1, 5), (2, 6), (3, 7), (4, 8)]:
        prev.quarters.append(MetricQuarter(quarter=q, weight=Decimal("100"),
                                           target_value=Decimal("10"), result_value=Decimal(str(v))))
    db.add(prev); db.flush()
    cur = Metric(product_id=p.id, arch_goal_id=g26.id, year=2026, name="MAU",
                 prev_year_metric_id=prev.id, sort_order=1)
    for q, v in [(1, 9), (2, 10), (3, 11)]:
        cur.quarters.append(MetricQuarter(quarter=q, weight=Decimal("100"),
                                          target_value=Decimal("10"), result_value=Decimal(str(v))))
    db.add(cur); db.flush()
    db.add(MetricHistoryPoint(metric_id=cur.id, year=2024, quarter=4, value=Decimal("4")))
    db.flush()
    spark = build_dashboard(db, p.id, 2026, 3).groups[0].metrics[0].sparkline
    # window(2026,3): (2024,4)=manual 4, 2025 Q1-Q4 from prev link 5,6,7,8, 2026 Q1-Q3 own 9,10,11
    assert [pt.value for pt in spark] == [4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 11.0]
