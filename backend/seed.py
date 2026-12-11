from __future__ import annotations

import random
from decimal import Decimal

from app.db import Base, SessionLocal, engine
import app.models as m

YEAR = 2026
# Results are in for Q1–Q3; Q4 is still open in December.
RESULT_QUARTERS = (1, 2, 3)

# Goal sets the demo products draw from: (objective, [(metric, unit, direction, base target)]).
GOAL_SETS = [
    ("Growth", [("New paying users", "users", None, 12000), ("Revenue", "k€", None, 850)]),
    ("Retention", [("D30 churn", "%", "lower_better", 3.0), ("Repeat purchase rate", "%", None, 38)]),
    ("Quality", [("Crash-free sessions", "%", None, 99.5), ("Support tickets per 1k users", "tickets", "lower_better", 4.0)]),
    ("Efficiency", [("Cost per acquisition", "€", "lower_better", 42), ("Release cadence", "releases", None, 6)]),
    ("Engagement", [("Weekly active users", "users", None, 54000), ("Session length", "min", None, 11)]),
]


def _d(v) -> Decimal:
    return Decimal(str(v))


def _weights(n: int) -> list[int]:
    """n whole-number weights that sum to 100, the first ones a little bigger."""
    base, extra = divmod(100, n)
    return [base + (1 if i < extra else 0) for i in range(n)]


def run(bind=None) -> None:
    """Seeds the app's database, or the database of `bind` (an engine) when given."""
    from sqlalchemy.orm import sessionmaker
    bind = bind or engine
    Base.metadata.create_all(bind)
    db = sessionmaker(bind=bind)() if bind is not engine else SessionLocal()
    if db.query(m.Product).count() > 0:
        print("already seeded")
        return

    names = [
        ("Nimbus", "A. Ivanova"), ("Aurora", "B. Petrov"), ("Vertex", "C. Lee"),
        ("Cobalt", "D. Nowak"), ("Harbor", "E. Silva"), ("Quartz", "F. Kim"),
        ("Meridian", "G. Rossi"), ("Beacon", "H. Dubois"), ("Atlas", "I. Haas"),
        ("Pulse", "J. Marin"), ("Forge", "K. Adib"), ("Cedar", "L. Weiss"),
        ("Onyx", "M. Owusu"), ("Slate", "N. Costa"), ("Ember", "O. Yilmaz"),
    ]
    products = [m.Product(name=n, cpo_name=c, sort_order=i)
                for i, (n, c) in enumerate(names)]
    db.add_all(products)
    db.flush()

    def goal(product, name, order):
        g = m.ArchGoal(product_id=product.id, year=YEAR, name=name, sort_order=order)
        db.add(g); db.flush()
        return g

    def metric(product, g, name, unit, weight, targets, results, order=0, **kw):
        """One metric: the same weight in every quarter and for the year; `targets` per Q1–Q4,
        `results` per quarter that has one (None = not reported)."""
        mm = m.Metric(product_id=product.id, arch_goal_id=g.id, year=YEAR, name=name, unit=unit,
                      year_weight=_d(weight), sort_order=order, **kw)
        for q in (1, 2, 3, 4):
            t, r = targets[q - 1], results[q - 1] if q - 1 < len(results) else None
            mm.quarters.append(m.MetricQuarter(
                quarter=q, weight=_d(weight),
                target_value=None if t is None else _d(t),
                result_value=None if r is None else _d(r)))
        db.add(mm); db.flush()
        return mm

    # Nimbus: the hand-written example (sub-metrics, history, a link to Aurora).
    nimbus = products[0]
    growth, reten = goal(nimbus, "Growth", 1), goal(nimbus, "Retention", 2)
    mau = metric(nimbus, growth, "MAU", "users", 35,
                 [1200000, 1300000, 1400000, 1500000], [1150000, 1240000, 1200000],
                 year_target=_d(1500000), has_submetrics=True)
    # MAU is composed of a few platform sub-metrics (informational, no rollup)
    for sub_name, sub_val, sub_tgt in [
        ("iOS MAU", 620000, 700000),
        ("Android MAU", 480000, 560000),
        ("Web MAU", 100000, 140000),
    ]:
        sm = m.SubMetric(metric_id=mau.id, name=sub_name)
        sm.quarters.append(m.SubMetricQuarter(quarter=3, value=_d(sub_val), target=_d(sub_tgt)))
        db.add(sm)
    db.flush()
    metric(nimbus, growth, "Activation", "%", 25, [40, 42, 45, 47], [39, 43, 41], order=1,
           year_target=_d(47), attainment_cap=_d(140))
    churn = metric(nimbus, reten, "D30 churn", "%", 25, [2.9, 2.7, 2.5, 2.4], [3.0, 2.8, 3.1],
                   year_target=_d(2.4), direction="lower_better", attainment_cap=_d(140))
    metric(nimbus, reten, "NPS", "score", 15, [36, 38, 40, 42], [35, 41, 44], order=1,
           year_target=_d(42), include_in_semaforo=False)
    db.add(m.MetricHistoryPoint(metric_id=mau.id, year=YEAR - 1, quarter=4, value=_d(1100000)))

    # Aurora: one objective; its churn is linked to Nimbus's.
    aurora = products[1]
    a_ret = goal(aurora, "Retention", 1)
    a_churn = metric(aurora, a_ret, "D30 churn", "%", 100, [2.3, 2.2, 2.0, 2.0], [2.4, 2.1, 2.4],
                     year_target=_d(2.0), direction="lower_better")
    db.add(m.MetricLink(metric_a_id=churn.id, metric_b_id=a_churn.id))

    # The other products: two or three objectives each from GOAL_SETS, with results around
    # target (a fixed random seed, so every seed run gives the same demo). Slate keeps a gap
    # (a metric without targets) and Ember has no goals yet, so the home page shows those states.
    rnd = random.Random(2026)
    for idx, product in enumerate(products[2:], start=2):
        if product.name == "Ember":
            continue
        sets = rnd.sample(GOAL_SETS, 3 if idx % 3 == 0 else 2)
        rows = [(gi, gname, mi, spec) for gi, (gname, specs) in enumerate(sets)
                for mi, spec in enumerate(specs)]
        weights = _weights(len(rows))
        goals = {}
        for (gi, gname, mi, (mname, unit, direction, base)), w in zip(rows, weights):
            g = goals.get(gi) or goals.setdefault(gi, goal(product, gname, gi + 1))
            scale = rnd.uniform(0.6, 1.6)
            step = -0.03 if direction == "lower_better" else 0.04
            targets = [round(base * scale * (1 + step * q), 2) for q in range(4)]
            results = [round(t * rnd.uniform(0.82, 1.12), 2) for t in targets[:len(RESULT_QUARTERS)]]
            if product.name == "Slate" and gi == 0 and mi == 1:
                targets = [None] * 4
            metric(product, g, mname, unit, w, targets, results, order=mi,
                   year_target=None if targets[3] is None else _d(targets[3]),
                   **({"direction": direction} if direction else {}))
    db.commit()
    print("seeded 15 products")


if __name__ == "__main__":
    run()
