"""Bring a database made by an older version up to date: python migrate.py

Runs the migrate_*.py scripts in the order they were written. Each only adds or widens columns
and is safe to re-run. A fresh database needs none of them: the app creates its tables on start.
"""
import runpy
import sys
from pathlib import Path

ORDER = [
    "migrate_cascade.py",
    "migrate_manual_attainment.py",
    "migrate_submetrics.py",
    "migrate_year_weight.py",
    "migrate_benchmark_text.py",
    "migrate_benchmark_year_result.py",
    "migrate_import_fields.py",
    "migrate_export_import.py",
    "migrate_kit_snapshot.py",
]

if __name__ == "__main__":
    here = Path(__file__).resolve().parent
    missing = sorted({p.name for p in here.glob("migrate_*.py")} - set(ORDER))
    if missing:
        sys.exit("not in ORDER: %s" % ", ".join(missing))
    for name in ORDER:
        print("==", name)
        runpy.run_path(str(here / name), run_name="__main__")
