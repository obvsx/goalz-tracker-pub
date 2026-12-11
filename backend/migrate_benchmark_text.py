"""Change metric.benchmark from NUMERIC to free-form text (text).

The benchmark is a purely informational reference note (e.g. "top-3 in market",
"~15%", an industry figure) and never enters scoring, so it should not be limited
to digits. Existing numeric values are preserved as their text form.

Idempotent: the USING cast is a no-op if the column is already text. Run:
    python -m migrate_benchmark_text
"""
from __future__ import annotations

from sqlalchemy import text

from app.db import engine

DDL = "ALTER TABLE metric ALTER COLUMN benchmark TYPE text USING benchmark::text"


def run() -> None:
    with engine.begin() as conn:
        conn.execute(text(DDL))
    print("Migration applied: metric.benchmark is now text")


if __name__ == "__main__":
    run()
