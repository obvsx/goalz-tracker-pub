"""Migration: add sub-metrics support.

  1. Creates the new sub_metric / sub_metric_quarter tables (via create_all).
  2. Adds the metric.has_submetrics column to existing databases.

No tables or data are dropped. Safe to re-run.
"""
from __future__ import annotations

from sqlalchemy import text

from app.db import Base, engine
import app.models  # noqa: F401  (register tables before create_all)


def main() -> None:
    # New tables (sub_metric, sub_metric_quarter) — create_all only adds what's missing.
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        conn.execute(text(
            'ALTER TABLE "metric" '
            'ADD COLUMN IF NOT EXISTS has_submetrics boolean NOT NULL DEFAULT false'
        ))
    print("Migration complete: sub_metric tables ensured, metric.has_submetrics added.")


if __name__ == "__main__":
    main()
