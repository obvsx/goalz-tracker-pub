"""Migration: storage for goals-system export imports.

Adds the export's KR type, start value, per-period KR ids and fact dates, goal
descriptions and the goal's manual progress, and makes every free-text column
(IDs, names, units, keys, labels) text, so nothing is ever cut. No tables or data are dropped. Safe to
re-run.

    cd backend && .venv/bin/python migrate_export_import.py
"""
from __future__ import annotations

from sqlalchemy import text

from app.db import Base, engine
import app.models  # noqa: F401  (register tables)

COLUMNS = [
    ("metric", "kr_type", "varchar(20)"),
    ("metric", "start_value", "numeric(18,4)"),
    ("metric", "year_source_kr_id", "text"),
    ("metric", "year_result_date", "varchar(10)"),
    ("metric_quarter", "source_kr_id", "text"),
    ("metric_quarter", "result_date", "varchar(10)"),
    ("arch_goal", "description", "text"),
    ("arch_goal", "source_progress_json", "text"),
]


TEXT_COLUMNS = [
    ("metric_quarter", "source_kr_id"), ("metric", "year_source_kr_id"), ("metric", "source_item_id"),
    ("product", "name"), ("product", "cpo_name"), ("product_source_key", "source_key"),
    ("product_source_key", "label"), ("arch_goal", "name"), ("metric", "name"), ("metric", "unit"),
    ("metric", "benchmark"), ("product_year", "plan_iteration"), ("product_year", "owner"),
    ("sub_metric", "name"),
]

# The only varchar columns left: values the app itself formats (dates, fixed words, a timestamp).
FIXED_FORMAT = [
    "metric.direction", "metric.kr_type", "metric.year_result_date", "metric_quarter.result_date",
    "product_year.source", "product_year.signed_date", "product_year.imported_at",
]


def main(bind=None) -> None:
    bind = bind or engine
    Base.metadata.create_all(bind)
    with bind.begin() as conn:
        for table, column, sql_type in COLUMNS:
            conn.execute(text(
                f'ALTER TABLE "{table}" ADD COLUMN IF NOT EXISTS {column} {sql_type}'
            ))
        # Nothing a user or a source file writes is ever cut: IDs, names, units, keys and
        # labels are text, whatever their length. Only fixed-format columns stay varchar.
        for table, column in TEXT_COLUMNS:
            conn.execute(text(f'ALTER TABLE "{table}" ALTER COLUMN {column} TYPE text'))
    print("Migration complete: goals-system export columns.")


if __name__ == "__main__":
    main()
