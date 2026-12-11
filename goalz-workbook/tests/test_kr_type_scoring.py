"""Typed KR scoring: each item's Items.kr_type picks its formula, exactly as the web app does."""
from __future__ import annotations

import datetime as _dt
import re
import unittest
from decimal import Decimal

from helpers import TmpDir, it_row, item, iteration_text, plan
from append import append
from shared import load_scoring
from workbook import Workbook

POINTS = dict(min_value="2", min_coef="0.5", target_coef="1", max_value="6", max_coef="1.2")


def fact(fid, item_id, value, period="FY"):
    return {"iteration_id": fid, "item_id": item_id, "period": period, "fact_value": value, "source": "synthetic"}


def sections(types: dict, formula: str = ""):
    """G01 with KR1 (0.4), KR2 (0.3) and KR3 (0.3), each typed from `types` (missing = blank)."""
    its = [item("P1", "G01", name="Goal one")]
    pl = []
    for kr, w in (("KR1", "0.4"), ("KR2", "0.3"), ("KR3", "0.3")):
        its.append(item("P1", "G01." + kr, name="Line " + kr, kr_type=types.get(kr, "")))
        pl.append(plan("P1", "G01." + kr, weight=w, target="4", **POINTS))
    out = {"Iterations": [it_row("P1", signed="yes", signed_date="14.02.2026")], "Items": its, "Plan": pl}
    if formula:
        out["Settings"] = [{"key": "formula", "value": formula, "set_in": "P1"}]
    return out


class KrTypeScoringTest(TmpDir, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.new()

    def build(self, types, facts, formula=""):
        self.assertEqual(append(self.wb, iteration_text(sections(types, formula))), [])
        rows = [fact("F1", "G01." + k, v) for k, v in facts.items()]
        self.assertEqual(append(self.wb, iteration_text({"Iterations": [it_row("F1", "fact")], "Facts": rows})), [])
        import render
        d = render.score_period(Workbook.load(self.wb), "F1", "FY")
        return d, {r["item"]["item_id"][4:]: r for r in d["rows"]}

    def test_binary_done_and_not_done(self):
        _d, r = self.build({"KR1": "binary", "KR2": "binary", "KR3": "binary"}, {"KR1": "1", "KR2": "0"})
        self.assertEqual(r["KR1"]["att"], Decimal("1"))      # done, whatever the target of 4
        self.assertEqual(r["KR2"]["att"], Decimal("0"))      # not done
        self.assertEqual(r["KR3"]["att"], Decimal("0"))      # no result = not done
        self.assertEqual(r["KR1"]["input"].formula, "binary")
        self.assertIsNone(r["KR1"]["input"].points)

    def test_kpi_scores_on_its_points(self):
        _d, r = self.build({"KR1": "kpi"}, {"KR1": "5", "KR2": "5"})
        self.assertEqual(r["KR1"]["input"].formula, "scale_points")
        self.assertEqual(r["KR1"]["att"], Decimal("1.1"))    # halfway from target (1) to max (1.2)
        self.assertEqual(r["KR2"]["att"], Decimal("1.25"))   # untyped neighbour: plain ratio 5/4

    def test_missing_or_metric_type_keeps_workbook_formula(self):
        _d, r = self.build({"KR1": "metric", "KR2": "unknown"}, {"KR1": "5", "KR2": "5", "KR3": "5"},
                           formula="deviation")
        for k in ("KR1", "KR2", "KR3"):
            self.assertEqual(r[k]["input"].formula, "deviation", k)
            self.assertEqual(r[k]["att"], Decimal("1.25"), k)

    def test_kpi_without_min_or_max_keeps_workbook_formula(self):
        S = load_scoring()
        pts = ((None, None), (Decimal(4), Decimal(1)), (None, None))
        self.assertEqual(S.formula_for("kpi", None, pts), (None, None))
        self.assertEqual(S.formula_for("kpi", "scale_points", pts), ("scale_points", pts))

    def test_same_choice_as_web_app(self):
        """The kit's choice is scoring.formula_for, the very function the app's dashboard calls."""
        S = load_scoring()
        pts = ((Decimal(2), Decimal("0.5")), (Decimal(4), Decimal(1)), (Decimal(6), Decimal("1.2")))
        self.assertEqual(S.formula_for("binary", "scale_points", pts), ("binary", None))
        self.assertEqual(S.formula_for("kpi", None, pts), ("scale_points", pts))
        self.assertEqual(S.formula_for("metric", "ratio", pts), ("ratio", None))
        self.assertEqual(S.formula_for(None, None, pts), (None, None))

    def test_totals_use_typed_scores(self):
        d, r = self.build({"KR1": "binary"}, {"KR1": "1", "KR2": "4", "KR3": "2"})
        self.assertEqual(d["total"], Decimal("0.4") * 1 + Decimal("0.3") * 1 + Decimal("0.3") * Decimal("0.5"))

    def test_page_shows_per_item_score(self):
        self.build({"KR1": "binary", "KR2": "binary", "KR3": "kpi"}, {"KR1": "1", "KR2": "0", "KR3": "5"})
        from pages.product import render_product
        text = render_product(self.wb, _dt.date(2026, 12, 9))
        sec = re.search(r'<section data-tab-panel="results".*?</section>', text, re.S).group(0)
        fy = re.search(r'<div data-period-panel="FY" hidden>(.*?)(?=<div data-period-panel=|</section>)', sec, re.S).group(1)
        row = lambda k: re.search(r'<tr[^>]*>(?:(?!</tr>).)*?Line %s.*?</tr>' % k, fy, re.S).group(0)
        self.assertIn("100,00 %", row("KR1"))
        self.assertIn(">done<", row("KR1"))
        self.assertIn(">0,00 %<", row("KR2"))
        self.assertIn(">not done<", row("KR2"))
        self.assertIn("110,00 %", row("KR3"))
        self.assertIn("KPI points", row("KR3"))

    def test_snapshot_carries_kr_type(self):
        import snapshot
        self.build({"KR1": "binary", "KR2": "kpi"}, {"KR1": "1"})
        snap = snapshot.build_snapshot(Workbook.load(self.wb), allow_draft=True, now="2026-12-09T10:00:00")
        types = {i["item_id"]: i.get("kr_type") for i in snap["items"]}
        self.assertEqual(types["G01.KR1"], "binary")
        self.assertEqual(types["G01.KR2"], "kpi")
        self.assertIsNone(types["G01.KR3"])


if __name__ == "__main__":
    unittest.main()
