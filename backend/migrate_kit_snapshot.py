"""Migration: storage for goal-workbook (kit) snapshots.

Adds metric.source_item_id and the full-year scale points / agreed attainment,
metric_quarter scale points and agreed_reason, and creates the product_year
table. No tables or data are dropped. Safe to re-run.
"""
from __future__ import annotations

from sqlalchemy import text

from app.db import Base, engine
import app.models  # noqa: F401  (register tables)

COLUMNS = [
    ("metric", "source_item_id", "varchar(64)"),
    ("metric", "year_min_value", "numeric(18,4)"),
    ("metric", "year_max_value", "numeric(18,4)"),
    ("metric", "year_min_coef", "numeric(8,4)"),
    ("metric", "year_target_coef", "numeric(8,4)"),
    ("metric", "year_max_coef", "numeric(8,4)"),
    ("metric", "year_manual_attainment", "numeric(8,4)"),
    ("metric", "year_agreed_reason", "text"),
    ("metric_quarter", "min_value", "numeric(18,4)"),
    ("metric_quarter", "max_value", "numeric(18,4)"),
    ("metric_quarter", "min_coef", "numeric(8,4)"),
    ("metric_quarter", "target_coef", "numeric(8,4)"),
    ("metric_quarter", "max_coef", "numeric(8,4)"),
    ("metric_quarter", "agreed_reason", "text"),
    ("product_year", "results_due_days", "integer"),
]


def main(bind=None) -> None:
    bind = bind or engine
    # New tables only (product_year); existing tables are left alone. First, so the
    # columns below can also be added to a product_year made by an earlier run.
    Base.metadata.create_all(bind)
    with bind.begin() as conn:
        for table, column, sql_type in COLUMNS:
            conn.execute(text(
                f'ALTER TABLE "{table}" ADD COLUMN IF NOT EXISTS {column} {sql_type}'
            ))
    print("Migration complete: kit snapshot columns and product_year table.")


if __name__ == "__main__":
    main()
