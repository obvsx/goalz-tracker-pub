"""Migration: add the annual (Year) weight column.

Adds metric.year_weight, the year-period sibling of metric_quarter.weight, so the
Setup grid can hold a weight for the annual period alongside Q1–Q4. Existing
data is untouched. Safe to re-run.
"""
from __future__ import annotations

from sqlalchemy import text

from app.db import engine
import app.models  # noqa: F401  (register tables)


def main() -> None:
    with engine.begin() as conn:
        conn.execute(text(
            'ALTER TABLE "metric" '
            'ADD COLUMN IF NOT EXISTS year_weight numeric(6,2)'
        ))
    print("Migration complete: metric.year_weight added.")


if __name__ == "__main__":
    main()
