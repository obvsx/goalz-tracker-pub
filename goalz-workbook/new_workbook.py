"""Create an empty goal workbook: python3 new_workbook.py <product> <year> [--dir D]"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from schema import load_spec  # noqa: E402
from workbook import Workbook  # noqa: E402


def fields_rows(spec) -> list:
    rows = []
    for s in spec.sheets:
        if s.written_by != "model":
            continue
        for c in s.columns:
            rows.append({
                "sheet": s.name,
                "field": c.name,
                "type": c.type,
                "allowed": " | ".join(c.values),
                "required": "yes" if c.required else "",
                "meaning": c.meaning,
                "look_in": "\n".join("%s: %s" % (k, v) for k, v in c.look_in.items()),
                "fill_only_if": c.fill_only_if,
                "leave_as": c.leave_as,
                "examples": "\n".join("%s → %s" % (a or "…", b or "(empty)") for a, b in c.examples),
                "dont_confuse": c.dont_confuse,
            })
    return rows


def workbook_name(product: str, year) -> str:
    return "%s_%s.xlsx" % (product, year)


def create(path: str, product: str, year: int) -> None:
    if os.path.exists(path):
        raise FileExistsError(path)
    spec = load_spec()
    wb = Workbook()
    wb.add_rows("About", [{"key": "product", "value": product},
                          {"key": "year", "value": str(year)},
                          {"key": "format_version", "value": str(spec.format_version)}])
    wb.add_rows("Fields", fields_rows(spec))
    wb.save(path)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Create an empty goal workbook")
    ap.add_argument("product")
    ap.add_argument("year", type=int)
    ap.add_argument("--dir", default=".")
    a = ap.parse_args(argv)
    path = os.path.join(a.dir, workbook_name(a.product, a.year))
    try:
        create(path, a.product, a.year)
    except FileExistsError:
        print("exists, not overwritten: %s" % path)
        return 1
    print("created %s" % path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
