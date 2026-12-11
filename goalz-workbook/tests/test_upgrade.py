"""Workbook format 2: the new columns, `upgrade` and version-1 workbooks."""
from __future__ import annotations

import io
import os
import unittest
from contextlib import redirect_stdout

from helpers import FORMAT2_COLUMNS as NEW_COLUMNS, TmpDir, format1_workbook
from check import run_checks
from schema import load_spec
from upgrade import upgrade
from workbook import Workbook
from xlsx import read_workbook



def file_headers(path):
    return {sh.name: list(sh.header) for sh in read_workbook(path)}


class SpecTest(unittest.TestCase):
    def test_spec_has_new_columns(self):
        spec = load_spec()
        self.assertEqual(spec.format_version, 2)
        for sheet, cols in NEW_COLUMNS.items():
            for c in cols:
                self.assertIn(c, spec.sheet(sheet).names, (sheet, c))
        meaning = spec.sheet("About").column("key").meaning
        for k in ("owner", "goals_due", "results_due_days"):
            self.assertIn(k, meaning)
        self.assertEqual(spec.sheet("Iterations").column("stage").values, ["draft", "submitted", "returned", "signed"])
        self.assertIn("P2+", spec.sheet("Items").column("change_note").fill_only_if)
        self.assertIn("agreed_attainment", spec.sheet("Facts").column("agreed_reason").fill_only_if)


class UpgradeTest(TmpDir, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.v1 = format1_workbook(self.dir)

    def test_example_is_format_1(self):
        self.assertEqual(Workbook.load(self.v1).about()["format_version"], "1")
        self.assertNotIn("stage", file_headers(self.v1)["Iterations"])

    def test_upgrade_v1_keeps_data(self):
        before = Workbook.load(self.v1)
        old_headers = file_headers(self.v1)
        done = upgrade(self.v1)
        self.assertIn("format_version 1 → 2", done)
        self.assertIn("Fields sheet rewritten", done)
        after = Workbook.load(self.v1)
        self.assertEqual(after.about()["format_version"], "2")
        for sheet in ("Iterations", "Items", "Plan", "Facts", "Settings", "Issues", "Issue checks"):
            cols = [c for c in old_headers.get(sheet, []) if c]
            self.assertEqual(len(before.rows(sheet)), len(after.rows(sheet)), sheet)
            for a, b in zip(before.rows(sheet), after.rows(sheet)):
                self.assertEqual({c: a.get(c, "") for c in cols}, {c: b.get(c, "") for c in cols}, sheet)
        new_headers = file_headers(self.v1)
        for sheet, cols in NEW_COLUMNS.items():
            for c in cols:
                self.assertIn(c, new_headers[sheet], (sheet, c))
                self.assertTrue(all(r[c] == "" for r in after.rows(sheet)), (sheet, c))
        fields = {(r["sheet"], r["field"]) for r in after.rows("Fields")}
        self.assertIn(("Iterations", "stage"), fields)

    def test_upgrade_idempotent(self):
        self.assertTrue(upgrade(self.v1))
        with open(self.v1, "rb") as f:
            first = f.read()
        self.assertEqual(upgrade(self.v1), [])
        with open(self.v1, "rb") as f:
            self.assertEqual(f.read(), first)

    def test_v1_loads_without_upgrade(self):
        wb = Workbook.load(self.v1)
        findings = run_checks(wb)
        self.assertNotIn("check_error", [f.rule for f in findings])
        self.assertEqual(wb.iterations()[0]["stage"], "")
        self.assertEqual(wb.rows("Items")[0]["in_semaforo"], "")

    def test_cli(self):
        import goalz
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(goalz.main(["upgrade", self.v1]), 0)
        self.assertIn("format_version 1 → 2", buf.getvalue())
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(goalz.main(["upgrade", self.v1]), 0)
        self.assertIn("already format 2", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
