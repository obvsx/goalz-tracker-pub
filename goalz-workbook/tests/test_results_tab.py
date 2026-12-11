"""Results tab: the page's scores are score_period's; agreed marker; empty states; filters."""
from __future__ import annotations

import datetime as _dt
import re
import unittest

from fixtures_kit import Folder, single_workbook
from pages import common as C
from pages.product import render_product
from test_readiness import build
from workbook import Workbook

TODAY = _dt.date(2026, 12, 9)


def panel(text, tab, period):
    m = re.search(r'<section data-tab-panel="%s".*?</section>' % tab, text, re.S)
    sec = m.group(0)
    m = re.search(r'<div data-period-panel="%s" hidden>(.*?)(?=<div data-period-panel=|</section>)' % period, sec, re.S)
    return m.group(1)


class ResultsTabTest(Folder, unittest.TestCase):
    def test_scores_equal_score_period(self):
        import render
        wb_path = self.path("Test_2026.xlsx")
        from new_workbook import create
        create(wb_path, "Test", 2026)
        wb = build(wb_path)
        text = render_product(wb_path, TODAY)
        q1 = panel(text, "results", "Q1")
        d = render.score_period(wb, "F1", "Q1", at_fact=False)
        for v in (d["final"], d["sema_kr"], d["sema_obj"]):
            self.assertIn(C.pct(v), q1)
        for label in ("Weighted", "Semaforo (by KR)", "Semaforo (by objective)"):
            self.assertIn(label, q1)
        self.assertIn("Approved goals version 1 (P1) · ✓ signed 14.02.2026", q1)
        self.assertIn("results file 1 (F1) · preliminary", q1)
        self.assertIn("Scoring rules: <b>default rules</b>", q1)

    def test_agreed_marker_and_reason(self):
        wb_path = single_workbook(self.path("Test_2026.xlsx"), agreed=True)
        fy = panel(render_product(wb_path, TODAY), "results", "FY")
        self.assertIn('class="pg-agreed" title="committee decision 4">agreed<', fy)
        self.assertIn("Agreed attainment</b> 100,00 % — committee decision 4", fy)
        self.assertIn("100,00 %", fy)
        self.assertIn("results file 1 (F1) · confirmed", fy)

    def test_no_results_yet(self):
        wb_path = single_workbook(self.path("Test_2026.xlsx"), facts=False)
        fy = panel(render_product(wb_path, TODAY), "results", "FY")
        self.assertEqual(fy.count("no results yet for FY"), 1)
        self.assertIn("no results yet</div>", fy)  # the reason under each score, not in every cell
        self.assertNotIn("0,00 %", fy)

    def test_no_plans_empty_state(self):
        from new_workbook import create
        wb_path = self.path("Empty_2026.xlsx")
        create(wb_path, "Empty", 2026)
        text = render_product(wb_path, TODAY)
        self.assertIn("No goals in Empty_2026.xlsx yet.", text)
        self.assertIn("parse-plan", text)
        self.assertNotIn("<table class=\"pg-table\"><thead><tr><th class=\"left lbl\">Goal", text)

    def test_missing_filter_attributes(self):
        wb_path = single_workbook(self.path("Test_2026.xlsx"))
        fy = panel(render_product(wb_path, TODAY), "results", "FY")
        rows = dict(re.findall(r'<tr data-item="([^"]+)" data-kind="[^"]+" data-missing="([^"]*)"', fy))
        self.assertIn("methodology", rows["G01.KR1"].split())
        self.assertNotIn("methodology", rows["G01.KR2"].split())
        self.assertIn("baseline", rows["G01.KR2"].split())
        self.assertNotIn("results", rows["G01.KR2"].split())

    def test_period_tab_labels(self):
        wb_path = single_workbook(self.path("Test_2026.xlsx"))
        text = render_product(wb_path, TODAY)
        self.assertIn("FY · P1 ✓", text)
        wb_path2 = single_workbook(self.path("Draft_2026.xlsx"), product="Draft", signed="no")
        self.assertIn('FY · P1 <span class="pg-draft">DRAFT</span>', render_product(wb_path2, TODAY))
        self.assertTrue(Workbook.load(wb_path2).plan_in_force("FY").provisional)


if __name__ == "__main__":
    unittest.main()
