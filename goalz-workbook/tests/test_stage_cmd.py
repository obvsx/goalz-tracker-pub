"""goalz.py stage: record a plan version's review stage."""
from __future__ import annotations

import datetime as _dt
import io
import unittest
from contextlib import redirect_stdout

from helpers import TmpDir, it_row, iteration_text, p1_sections
from append import append
from workbook import Workbook


class StageCmdTest(TmpDir, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.new()
        self.assertEqual(append(self.wb, iteration_text(p1_sections())), [])
        f = {"iteration_id": "F1", "item_id": "G01.KR1", "period": "FY", "fact_value": "3", "source": "synthetic"}
        self.assertEqual(append(self.wb, iteration_text({"Iterations": [it_row("F1", "fact")], "Facts": [f]})), [])

    def run_cmd(self, *args):
        import goalz
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = goalz.main(list(args))
        return code, buf.getvalue()

    def p1(self):
        return Workbook.load(self.wb).iteration("P1")

    def test_returned_sets_stage_and_date(self):
        code, out = self.run_cmd("stage", self.wb, "P1", "returned")
        self.assertEqual(code, 0, out)
        it = self.p1()
        self.assertEqual(it["stage"], "returned")
        self.assertEqual(it["stage_date"], _dt.date.today().isoformat())
        self.assertEqual(it["signed"], "no")

    def test_signed_also_signs(self):
        code, out = self.run_cmd("stage", self.wb, "p1", "signed")
        self.assertEqual(code, 0, out)
        it = self.p1()
        self.assertEqual((it["stage"], it["signed"]), ("signed", "yes"))
        self.assertEqual(it["signed_date"], _dt.date.today().isoformat())
        self.assertNotIn("stage_signed_mismatch", [r["rule"] for r in Workbook.load(self.wb).rows("Checks")])

    def test_signed_keeps_existing_signed_date(self):
        wb = Workbook.load(self.wb)
        wb.rows("Iterations")[0]["signed_date"] = "2026-02-14"
        wb.save(self.wb)
        self.assertEqual(self.run_cmd("stage", self.wb, "P1", "signed")[0], 0)
        self.assertEqual(self.p1()["signed_date"], "2026-02-14")

    def _unchanged_after(self, *args):
        with open(self.wb, "rb") as f:
            before = f.read()
        code, out = self.run_cmd(*args)
        with open(self.wb, "rb") as f:
            self.assertEqual(f.read(), before)
        return code, out

    def test_fact_iteration_refused(self):
        code, out = self._unchanged_after("stage", self.wb, "F1", "signed")
        self.assertEqual(code, 2)
        self.assertIn("results iteration", out)

    def test_unknown_iteration_refused(self):
        code, out = self._unchanged_after("stage", self.wb, "P9", "returned")
        self.assertEqual(code, 2)
        self.assertIn("no iteration P9", out)

    def test_unknown_stage_refused(self):
        code, out = self._unchanged_after("stage", self.wb, "P1", "approved")
        self.assertEqual(code, 2)
        self.assertIn("unknown stage", out)


if __name__ == "__main__":
    unittest.main()
