"""Plan.weight_of_total: each weight as a share of the whole scorecard; the pages show only that."""
from __future__ import annotations

import re
import unittest

from demo import append, it_row, item, iteration_text, ok, plan
from fixtures_kit import Folder
from new_workbook import create
from workbook import Workbook

import check
import render
import weights


def mixed_workbook(path, obj_weight="0.4"):
    """A KPI card: K01 0.6 of total; G01 0.4 of total, its KRs 0.5 / 0.5 of G01."""
    create(path, "Mix", 2026)
    items = [item("P1", "K01", name="EBIT"), item("P1", "G01", name="One"),
             item("P1", "G01.KR1", name="MAU"), item("P1", "G01.KR2", name="DAU")]
    rows = [plan("P1", "K01", weight="0.6", target="10"), plan("P1", "G01.KR1", weight="0.5", target="14"),
            plan("P1", "G01.KR2", weight="0.5", target="3")]
    if obj_weight:
        rows.append(plan("P1", "G01", weight=obj_weight, target=""))
    ok(append(path, iteration_text({"Iterations": [it_row("P1", weight_basis="mixed", weight_scale="fraction")],
                                    "Items": items, "Plan": rows})))
    return path


class WeightsTest(Folder, unittest.TestCase):
    def test_kr_share_of_objective_becomes_share_of_scorecard(self):
        vals, unknown = weights.of_total(Workbook.load(mixed_workbook(self.path("Mix_2026.xlsx"))), "P1")
        self.assertEqual(vals[("G01.KR1", "FY")], "0.2")
        self.assertEqual(vals[("G01.KR2", "FY")], "0.2")
        self.assertEqual(vals[("K01", "FY")], "0.6")
        self.assertEqual(vals[("G01", "FY")], "0.4")
        self.assertEqual(unknown, [])

    def test_workbook_keeps_both_columns(self):
        path = mixed_workbook(self.path("Mix_2026.xlsx"))
        check.write_checks(path)
        row = {(p["item_id"]): p for p in Workbook.load(path).plan("P1")}["G01.KR1"]
        self.assertEqual((row["weight"], row["weight_of_total"]), ("0.5", "0.2"))

    def test_objective_without_weight_is_a_finding_not_a_guess(self):
        path = mixed_workbook(self.path("Mix_2026.xlsx"), obj_weight="")
        findings = check.write_checks(path)
        self.assertIn(("G01.KR1", "weight_of_total_unknown"), {(f.item_id, f.rule) for f in findings})
        row = {(p["item_id"]): p for p in Workbook.load(path).plan("P1")}["G01.KR1"]
        self.assertEqual(row["weight_of_total"], "")

    def test_compare_page_shows_only_the_scorecard_share(self):
        text = render.render_plan(mixed_workbook(self.path("Mix_2026.xlsx")), "P1")
        kr = re.search(r'<tr [^>]*id="[^"]*G01_KR1"[^>]*>.*?</tr>', text, re.S).group(0)
        self.assertIn("20,0 %", kr)
        self.assertNotIn("50,0 %", kr)


if __name__ == "__main__":
    unittest.main()
