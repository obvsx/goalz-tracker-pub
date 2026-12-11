"""Non-destructive migration: add ON DELETE CASCADE/SET NULL to existing FKs.

For each (table, column) pair below, this script:
  1. Looks up the existing FK constraint name via information_schema.
  2. Drops that constraint.
  3. Re-adds an equivalent FK with the desired ON DELETE rule.

No tables or data are dropped. Safe to re-run.
"""
from __future__ import annotations

from sqlalchemy import text

from app.db import engine

# (table, column, referenced_table, referenced_column, on_delete_rule)
FK_SPECS = [
    ("arch_goal", "product_id", "product", "id", "CASCADE"),
    ("metric", "product_id", "product", "id", "CASCADE"),
    ("metric", "arch_goal_id", "arch_goal", "id", "CASCADE"),
    ("metric", "prev_year_metric_id", "metric", "id", "SET NULL"),
    ("metric_quarter", "metric_id", "metric", "id", "CASCADE"),
    ("metric_history_point", "metric_id", "metric", "id", "CASCADE"),
    ("metric_link", "metric_a_id", "metric", "id", "CASCADE"),
    ("metric_link", "metric_b_id", "metric", "id", "CASCADE"),
]

FIND_CONSTRAINT_SQL = text(
    """
    SELECT tc.constraint_name
    FROM information_schema.table_constraints tc
    JOIN information_schema.key_column_usage kcu
      ON tc.constraint_name = kcu.constraint_name
     AND tc.constraint_schema = kcu.constraint_schema
    WHERE tc.constraint_type = 'FOREIGN KEY'
      AND tc.table_schema = 'public'
      AND tc.table_name = :table_name
      AND kcu.column_name = :column_name
    """
)


def main() -> None:
    with engine.begin() as conn:
        for table, column, ref_table, ref_column, rule in FK_SPECS:
            row = conn.execute(
                FIND_CONSTRAINT_SQL, {"table_name": table, "column_name": column}
            ).fetchone()
            if row is None:
                print(f"WARNING: no existing FK constraint found for {table}.{column}; skipping")
                continue
            constraint_name = row[0]

            conn.execute(
                text(f'ALTER TABLE "{table}" DROP CONSTRAINT "{constraint_name}"')
            )
            new_constraint_name = f"{table}_{column}_fkey"
            conn.execute(
                text(
                    f'ALTER TABLE "{table}" ADD CONSTRAINT "{new_constraint_name}" '
                    f'FOREIGN KEY ("{column}") REFERENCES "{ref_table}" ("{ref_column}") '
                    f'ON DELETE {rule}'
                )
            )
            print(
                f"{table}.{column}: dropped '{constraint_name}', "
                f"added '{new_constraint_name}' ON DELETE {rule}"
            )
    print("Migration complete.")


if __name__ == "__main__":
    main()
