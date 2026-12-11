"""Shared test helpers. Importing this puts the kit folder on sys.path."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from iterfile import render_iteration  # noqa: E402
from new_workbook import create  # noqa: E402
from demo import it_row, item, iteration_text, plan  # noqa: E402,F401  (the row builders live in the kit's demo)

EXAMPLES = os.path.join(ROOT, "examples")
KNOWN = os.path.join(ROOT, "known")
def known_source(role: str) -> str:
    """Path of a masked source form in known/ by its role ("plan_form", "admin_form"); the file
    names live in known/sources.json, which is maintainer-only like the rest of known/."""
    import json
    with open(os.path.join(KNOWN, "sources.json"), encoding="utf-8") as f:
        return os.path.join(KNOWN, "sources", json.load(f)[role])


def needs_known(obj):
    import unittest
    return unittest.skipUnless(os.path.exists(os.path.join(KNOWN, "sources.json")), "known/ not present (public copy)")(obj)


# The list of words that must never be published lives outside the kit (tools/private/, not published).
FORBIDDEN = os.path.join(os.path.dirname(ROOT), "tools", "private", "forbidden-words.txt")


def forbidden_words() -> list:
    if not os.path.exists(FORBIDDEN):
        return []
    with open(FORBIDDEN, encoding="utf-8") as f:
        return [ln.strip() for ln in f if ln.strip() and not ln.startswith("#")]
# The committed format-1 example (not shipped in the bundle, where examples are rebuilt).
KINO_V1 = os.path.join(EXAMPLES, "Kino_2026.xlsx")


# The columns format 2 added; a format-1 workbook has none of them.
FORMAT2_COLUMNS = {
    "Iterations": ["received_date", "stage", "stage_date"],
    "Items": ["prev_year_item", "in_semaforo", "change_note"],
    "Facts": ["agreed_attainment", "agreed_reason"],
}


def format1_workbook(folder: str) -> str:
    """A format-1 workbook built from the fictional demo: the first demo workbook with the
    format-2 columns, their Fields rows and format_version 2 taken out. Returns its path."""
    from demo import build_demo
    from xlsx import read_workbook, write_workbook
    src = build_demo(os.path.join(folder, "demo"))[0]
    sheets = read_workbook(src)
    for sh in sheets:
        drop = [i for i, h in enumerate(sh.header) if h in FORMAT2_COLUMNS.get(sh.name, [])]
        if drop:
            sh.header = [h for i, h in enumerate(sh.header) if i not in drop]
            sh.rows = [[v for i, v in enumerate(r) if i not in drop] for r in sh.rows]
        if sh.name == "About":
            k, v = sh.header.index("key"), sh.header.index("value")
            for r in sh.rows:
                if r[k] == "format_version":
                    r[v] = "1"
        if sh.name == "Fields":
            si, fi = sh.header.index("sheet"), sh.header.index("field")
            sh.rows = [r for r in sh.rows if r[fi] not in FORMAT2_COLUMNS.get(r[si], [])]
    dst = os.path.join(folder, os.path.basename(src))
    write_workbook(dst, sheets)
    return dst


def needs_kino(obj):
    import unittest
    return unittest.skipUnless(os.path.exists(KINO_V1), "committed example workbook not present (bundle)")(obj)


class TmpDir:
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="gwtest-")
        self.wb = os.path.join(self.dir, "Test_2026.xlsx")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def new(self):
        create(self.wb, "Test", 2026)
        return self.wb


def p1_sections(**it_kw):
    """P1: G01 with two KRs (0.7/0.3 of total)."""
    return {
        "Iterations": [it_row("P1", **it_kw)],
        "Items": [item("P1", "G01", name="Goal one"), item("P1", "G01.KR1", name="Sales", unit="шт."),
                  item("P1", "G01.KR2", name="MAU", unit="млн")],
        "Plan": [plan("P1", "G01.KR1", weight="0.7", target="4"), plan("P1", "G01.KR2", weight="0.3", target="9")],
    }


def p2_sections(**changes):
    s = p1_sections()
    s["Iterations"] = [it_row("P2", based_on="P1")]
    for r in s["Items"] + s["Plan"]:
        r["iteration_id"] = "P2"
    for r in s["Items"]:
        r.update(change_kind="same", match_basis="same_name", confidence="high")
    return s
