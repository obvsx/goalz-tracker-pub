"""Migration: add manual attainment override support.

Adds the metric_quarter.manual_attainment column to existing databases.
No tables or data are dropped. Safe to re-run.
"""
from __future__ import annotations

from sqlalchemy import text

from app.db import engine
import app.models  # noqa: F401  (register tables)


def main() -> None:
    with engine.begin() as conn:
        conn.execute(text(
            'ALTER TABLE "metric_quarter" '
            'ADD COLUMN IF NOT EXISTS manual_attainment numeric(8,4)'
        ))
    print("Migration complete: metric_quarter.manual_attainment added.")


if __name__ == "__main__":
    main()
