"""Per-period facts, the in_semaforo flag and agreed attainment in scoring."""
from __future__ import annotations

import os
import unittest
from decimal import Decimal

from helpers import EXAMPLES, TmpDir, it_row, iteration_text, needs_kino, p1_sections, plan
from append import append
from workbook import Workbook


def fact(fid, item_id, period, value, **kw):
    r = {"iteration_id": fid, "item_id": item_id, "period": period, "fact_value": value, "source": "synthetic"}
    r.update(kw)
    return r


def quarterly_p1():
    s = p1_sections()
    for q in ("Q1", "Q2"):
        s["Plan"] += [plan("P1", "G01.KR1", q, weight="0.7", target="4"), plan("P1", "G01.KR2", q, weight="0.3", target="9")]
    return s


class ScoringFlagsTest(TmpDir, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.new()

    def _append(self, sections):
        self.assertEqual(append(self.wb, iteration_text(sections)), [])

    def _facts(self, fid, rows, **it_kw):
        self._append({"Iterations": [it_row(fid, "fact", **it_kw)], "Facts": rows})

    def test_fact_iteration_for_latest_per_period(self):
        self._append(quarterly_p1())
        self._facts("F1", [fact("F1", "G01.KR1", "Q1", "3")])
        self._facts("F2", [fact("F2", "G01.KR1", "Q2", "4"), fact("F2", "G01.KR1", "Q1", "3.5")], signed="yes")
        wb = Workbook.load(self.wb)
        self.assertEqual(wb.fact_iteration_for("Q1"), "F2")
        self.assertEqual(wb.fact_iteration_for("Q2"), "F2")
        self.assertIsNone(wb.fact_iteration_for("Q3"))
        self.assertTrue(wb.results_confirmed("Q1"))
        self.assertIsNone(wb.results_confirmed("Q3"))

    def test_fact_iteration_for_keeps_older_period(self):
        self._append(quarterly_p1())
        self._facts("F1", [fact("F1", "G01.KR1", "Q1", "3")])
        self._facts("F2", [fact("F2", "G01.KR1", "Q2", "4")])
        wb = Workbook.load(self.wb)
        self.assertEqual(wb.fact_iteration_for("Q1"), "F1")
        self.assertFalse(wb.results_confirmed("Q1"))

    def test_in_semaforo_no_excludes_kr(self):
        import render
        s = p1_sections()
        s["Items"][2]["in_semaforo"] = "no"
        self._append(s)
        self._facts("F1", [fact("F1", "G01.KR1", "FY", "3"), fact("F1", "G01.KR2", "FY", "9")])
        d = render.score_period(Workbook.load(self.wb), "F1", "FY")
        att = {r["item"]["item_id"]: r["att"] for r in d["rows"]}
        self.assertEqual(att["G01.KR1"], Decimal("0.7500"))
        self.assertEqual(d["sema_kr"], att["G01.KR1"])
        self.assertEqual(d["total"], att["G01.KR1"])
        self.assertFalse(next(r for r in d["rows"] if r["item"]["item_id"] == "G01.KR2")["input"].include_in_semaforo)

    def test_in_semaforo_empty_is_by_kind(self):
        import render
        self.assertTrue(render.in_semaforo({"kind": "kr", "in_semaforo": ""}))
        self.assertTrue(render.in_semaforo({"kind": "kpi"}))
        self.assertFalse(render.in_semaforo({"kind": "monitoring", "in_semaforo": ""}))
        self.assertFalse(render.in_semaforo({"kind": "kr", "in_semaforo": "no"}))

    def test_agreed_attainment_overrides(self):
        import render
        s = p1_sections()
        s["Plan"][0].update(target_value="100", target_text="100")
        self._append(s)
        self._facts("F1", [fact("F1", "G01.KR1", "FY", "50", agreed_attainment="100", agreed_reason="committee 4"),
                           fact("F1", "G01.KR2", "FY", "9")])
        d = render.score_period(Workbook.load(self.wb), "F1", "FY")
        row = next(r for r in d["rows"] if r["item"]["item_id"] == "G01.KR1")
        self.assertEqual(row["att"], Decimal("1"))
        self.assertIs(row["agreed"], True)
        self.assertEqual(row["agreed_reason"], "committee 4")
        self.assertEqual(d["total"], Decimal("1"))
        other = next(r for r in d["rows"] if r["item"]["item_id"] == "G01.KR2")
        self.assertIs(other["agreed"], False)

    @needs_kino
    def test_v1_workbook_scores_unchanged(self):
        # recorded with the scoring code before format 2 (Kino example, F1, FY)
        import render
        d = render.score_period(Workbook.load(os.path.join(EXAMPLES, "Kino_2026.xlsx")), "F1", "FY")
        q = lambda x: x.quantize(Decimal("0.0000001"))  # noqa: E731
        self.assertEqual(q(d["total"]), Decimal("0.8548380"))
        self.assertEqual(q(d["sema_kr"]), Decimal("0.8548380"))
        self.assertEqual(q(d["sema_obj"]), Decimal("0.8548380"))
        self.assertEqual(q(d["final"]), Decimal("0.8120961"))

    def test_score_against_plan_in_force_today(self):
        import render
        self._append(quarterly_p1())
        self._facts("F1", [fact("F1", "G01.KR1", "Q1", "4"), fact("F1", "G01.KR2", "Q1", "9")])
        s = quarterly_p1()
        s["Iterations"] = [it_row("P2", based_on="P1")]
        for r in s["Items"] + s["Plan"]:
            r["iteration_id"] = "P2"
        for r in s["Items"]:
            r.update(change_kind="same", match_basis="same_name", confidence="high")
        for p in s["Plan"]:
            if p["item_id"] == "G01.KR1" and p["period"] == "Q1":
                p.update(target_value="8", target_text="8")
        self._append(s)
        wb = Workbook.load(self.wb)
        at_fact = render.score_period(wb, "F1", "Q1")
        today = render.score_period(wb, "F1", "Q1", at_fact=False)
        self.assertEqual(at_fact["plan_iteration"], "P1")
        self.assertEqual(today["plan_iteration"], "P2")
        self.assertEqual(at_fact["sema_kr"], Decimal("1"))
        self.assertLess(today["sema_kr"], Decimal("1"))


if __name__ == "__main__":
    unittest.main()
