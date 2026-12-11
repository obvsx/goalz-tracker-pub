"""Migration: schema the /import tool needs.

Two independent additions, both safe to re-run:

1. product_source_key — maps "Технический код участника" from the source export
   onto a Goalz-tracker product. Unique on source_key with a plain FK to product, so one
   code always resolves to exactly one product while one product may accumulate
   several codes (several source books rolling up into one product).

2. imported_attainment — the progress the export reports for itself, kept beside
   the value Goalz-tracker computes from target/fact. Quarterly on metric_quarter, annual
   on metric, mirroring how weight/target/result are split across the two tables.

Existing data is untouched.
"""
from __future__ import annotations

from sqlalchemy import text

from app.db import engine
import app.models  # noqa: F401  (register tables)


def main() -> None:
    with engine.begin() as conn:
        conn.execute(text(
            'CREATE TABLE IF NOT EXISTS "product_source_key" ('
            '  id serial PRIMARY KEY,'
            '  product_id integer NOT NULL'
            '    REFERENCES "product" (id) ON DELETE CASCADE,'
            '  source_key varchar(64) NOT NULL UNIQUE,'
            '  label varchar(200)'
            ')'
        ))
        conn.execute(text(
            'CREATE INDEX IF NOT EXISTS ix_product_source_key_product_id '
            'ON "product_source_key" (product_id)'
        ))
        conn.execute(text(
            'ALTER TABLE "metric_quarter" '
            'ADD COLUMN IF NOT EXISTS imported_attainment numeric(8,4)'
        ))
        conn.execute(text(
            'ALTER TABLE "metric" '
            'ADD COLUMN IF NOT EXISTS year_imported_attainment numeric(8,4)'
        ))
    print("Migration complete: product_source_key table, "
          "metric_quarter.imported_attainment, metric.year_imported_attainment.")


if __name__ == "__main__":
    main()
