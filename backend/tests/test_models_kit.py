"""Storage for kit approvals, scoring rules and scale points; the migration is re-runnable."""
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

import migrate_kit_snapshot
from app.models import ArchGoal, Metric, MetricQuarter, Product, ProductYear


def _seed(session):
    p = Product(name="Old", cpo_name="C", sort_order=1)
    session.add(p)
    session.flush()
    g = ArchGoal(product_id=p.id, year=2026, name="G", sort_order=0)
    session.add(g)
    session.flush()
    m = Metric(product_id=p.id, arch_goal_id=g.id, year=2026, name="M", direction="higher_better")
    session.add(m)
    session.flush()
    session.add(MetricQuarter(metric_id=m.id, quarter=1, weight=Decimal("100"), target_value=Decimal("5")))
    session.commit()
    return p.id, m.id


def test_new_columns_and_table(db):
    pid, mid = _seed(db)
    m = db.get(Metric, mid)
    m.source_item_id = "G01.KR1"
    m.year_min_value = Decimal("75")
    q = m.quarters[0]
    q.min_value, q.max_value = Decimal("75"), Decimal("140")
    q.min_coef, q.target_coef, q.max_coef = Decimal("0.75"), Decimal("1"), Decimal("1.4")
    q.agreed_reason = "committee"
    db.add(ProductYear(product_id=pid, year=2026, source="kit", approved=True, plan_iteration="P3",
                       signed_date="2026-02-14", periods_json="{}", rules_json='{"cap": "140"}'))
    db.commit()
    db.expire_all()
    row = db.query(ProductYear).one()
    assert (row.source, row.approved, row.plan_iteration) == ("kit", True, "P3")
    assert db.get(Metric, mid).quarters[0].max_coef == Decimal("1.4000")


def test_migration_runs_twice_without_losing_rows(db, db_engine):
    pid, mid = _seed(db)
    db.close()
    # Put the database back to the shape before this step: no new columns, no product_year.
    with db_engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS product_year"))
        for table, column, _type in migrate_kit_snapshot.COLUMNS:
            conn.execute(text(f'ALTER TABLE IF EXISTS "{table}" DROP COLUMN IF EXISTS {column}'))
    migrate_kit_snapshot.main(db_engine)
    migrate_kit_snapshot.main(db_engine)
    with db_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM product")).scalar() == 1
        assert conn.execute(text("SELECT count(*) FROM metric_quarter")).scalar() == 1
        assert conn.execute(text("SELECT count(*) FROM product_year")).scalar() == 0
        cols = {r[0] for r in conn.execute(text(
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'metric_quarter'"))}
    assert {"min_value", "max_coef", "agreed_reason"} <= cols
    s = sessionmaker(bind=db_engine)()
    assert s.get(Metric, mid).source_item_id is None
    s.close()
