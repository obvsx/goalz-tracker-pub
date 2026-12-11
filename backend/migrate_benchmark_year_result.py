"""Add metric.benchmark and metric.year_result columns.

benchmark    — external reference value (informational, never scored).
year_result  — the Full-Year (FY) actual, sibling of the annual weight/target.

Idempotent: uses ADD COLUMN IF NOT EXISTS. Run:  python -m migrate_benchmark_year_result
"""
from __future__ import annotations

from sqlalchemy import text

from app.db import engine

DDL = [
    "ALTER TABLE metric ADD COLUMN IF NOT EXISTS benchmark NUMERIC(18, 4)",
    "ALTER TABLE metric ADD COLUMN IF NOT EXISTS year_result NUMERIC(18, 4)",
]


def run() -> None:
    with engine.begin() as conn:
        for stmt in DDL:
            conn.execute(text(stmt))
    print("Migration applied: metric.benchmark, metric.year_result")


if __name__ == "__main__":
    run()
