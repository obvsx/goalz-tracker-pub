"""Storage for the goals-system export fields, and its migration."""
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

import migrate_export_import
from app.models import ArchGoal, Metric, MetricQuarter, Product


def _seed(db):
    p = Product(name="Аудио", cpo_name="Тестов Т.", sort_order=1)
    db.add(p)
    db.flush()
    g = ArchGoal(product_id=p.id, year=2026, name="Рост", sort_order=0,
                 description="Зачем", source_progress_json='{"1": 120.0}')
    db.add(g)
    db.flush()
    m = Metric(product_id=p.id, arch_goal_id=g.id, year=2026, name="Выручка",
               kr_type="kpi", start_value=Decimal("29"), year_source_kr_id="9000",
               year_result_date="2026-12-31")
    db.add(m)
    db.flush()
    db.add(MetricQuarter(metric_id=m.id, quarter=1, source_kr_id="835677",
                         result_date="2026-03-31"))
    db.commit()
    return g.id, m.id


def test_new_columns_roundtrip(db):
    gid, mid = _seed(db)
    db.expire_all()
    g, m = db.get(ArchGoal, gid), db.get(Metric, mid)
    assert (g.description, g.source_progress_json) == ("Зачем", '{"1": 120.0}')
    assert (m.kr_type, m.start_value, m.year_source_kr_id, m.year_result_date) == (
        "kpi", Decimal("29.0000"), "9000", "2026-12-31")
    q = m.quarters[0]
    assert (q.source_kr_id, q.result_date) == ("835677", "2026-03-31")


def test_migration_is_rerunnable(db, db_engine):
    gid, mid = _seed(db)
    db.close()
    with db_engine.begin() as conn:
        for table, column, _type in migrate_export_import.COLUMNS:
            conn.execute(text(f'ALTER TABLE "{table}" DROP COLUMN IF EXISTS {column}'))
        conn.execute(text("ALTER TABLE product_source_key ALTER COLUMN source_key TYPE varchar(64)"))
    migrate_export_import.main(db_engine)
    migrate_export_import.main(db_engine)
    with db_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM metric")).scalar() == 1
        width = conn.execute(text(
            "SELECT character_maximum_length FROM information_schema.columns "
            "WHERE table_name = 'product_source_key' AND column_name = 'source_key'")).scalar()
        cols = {r[0] for r in conn.execute(text(
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'metric'"))}
    assert width is None  # text: no limit
    assert {"kr_type", "start_value", "year_source_kr_id", "year_result_date"} <= cols
    s = sessionmaker(bind=db_engine)()
    assert s.get(Metric, mid).kr_type is None
    s.close()


def test_migration_turns_id_columns_into_text(db, db_engine):
    """An ID is never cut: the narrow varchar ID columns of an older database become text."""
    db.close()
    with db_engine.begin() as conn:
        conn.execute(text("ALTER TABLE metric_quarter ALTER COLUMN source_kr_id TYPE varchar(32)"))
        conn.execute(text("ALTER TABLE metric ALTER COLUMN year_source_kr_id TYPE varchar(32)"))
        conn.execute(text("ALTER TABLE metric ALTER COLUMN source_item_id TYPE varchar(64)"))
    migrate_export_import.main(db_engine)
    migrate_export_import.main(db_engine)
    with db_engine.connect() as conn:
        types = dict(conn.execute(text(
            "SELECT column_name, data_type FROM information_schema.columns "
            "WHERE column_name IN ('source_kr_id', 'year_source_kr_id', 'source_item_id')")).all())
    assert types == {"source_kr_id": "text", "year_source_kr_id": "text", "source_item_id": "text"}


def test_migration_turns_free_text_columns_into_text(db, db_engine):
    """Names, units, keys and labels have no length limit; an older database is converted."""
    db.close()
    with db_engine.begin() as conn:
        conn.execute(text("ALTER TABLE arch_goal ALTER COLUMN name TYPE varchar(200)"))
        conn.execute(text("ALTER TABLE metric ALTER COLUMN unit TYPE varchar(40)"))
    migrate_export_import.main(db_engine)
    migrate_export_import.main(db_engine)
    with db_engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT table_name || '.' || column_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND data_type = 'character varying'")).scalars().all()
    assert sorted(rows) == sorted(migrate_export_import.FIXED_FORMAT)
