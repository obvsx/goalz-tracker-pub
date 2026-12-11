"""Bring a workbook up to the current format: python3 upgrade.py <workbook>

Adds the empty columns of the current spec (they appear through the spec headers when the
workbook is saved), rewrites the Fields sheet and sets format_version. Data is unchanged.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from new_workbook import fields_rows  # noqa: E402
from schema import load_spec  # noqa: E402
from workbook import Workbook  # noqa: E402


def upgrade(path: str) -> list:
    """Returns what was done; [] when the workbook is already at the current format."""
    spec = load_spec()
    wb = Workbook.load(path)
    about = wb.about()
    try:
        current = int(about.get("format_version") or 1)
    except ValueError:
        current = 1
    if current >= spec.format_version:
        return []
    done = ["format_version %d → %d" % (current, spec.format_version)]
    rows = wb.rows("About")
    for r in rows:
        if r["key"] == "format_version":
            r["value"] = str(spec.format_version)
            break
    else:
        wb.add_rows("About", [{"key": "format_version", "value": str(spec.format_version)}])
    from xlsx import read_workbook
    in_file = {sh.name: set(sh.header) for sh in read_workbook(path)}
    added = []
    for s in spec.sheets:
        seen = in_file.get(s.name, set())
        missing = [c for c in s.names if c not in seen]
        if missing:
            added.append("%s: %s" % (s.name, ", ".join(missing)))
    wb.replace_rows("Fields", fields_rows(spec))
    done.append("Fields sheet rewritten")
    if added:
        done.append("columns added: " + "; ".join(added))
    wb.save(path)
    return done


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 1:
        print(__doc__)
        return 2
    path = argv[0]
    if not os.path.exists(path):
        print("no workbook: %s" % path)
        return 1
    done = upgrade(path)
    if not done:
        print("already format %d" % load_spec().format_version)
    for line in done:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
