"""Requests added to piece 2: wide kit pages, column widths, clamped long cells, no raw field names."""
from __future__ import annotations

import re
import unittest

import helpers  # noqa: F401
from demo import chain_workbook
from fixtures_kit import Folder
from pages.product import render_product
from pages.shell import kit_css

import render


class LayoutClampTest(Folder, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.wb_path = chain_workbook(self.path("Test_2026.xlsx"))
        self.compare = render.render_compare(self.wb_path, "P1", "P2")
        self.product = render_product(self.wb_path)

    def test_no_raw_changed_field_names(self):
        self.assertNotIn("wb-cf", self.compare)
        self.assertNotIn("wb-cf", kit_css())
        self.assertNotIn(">Changed: ", self.product)

    def test_wide_pages(self):
        self.assertIn('class="wrap wrap-wide wb-page"', self.compare)
        self.assertNotIn('class="wrap wrap-dash', self.compare)
        self.assertIn("body.tab-goals .pg-main", kit_css())

    def test_tables_have_a_named_colgroup(self):
        from pages.columns import COMPARE_COLS, GOALS_COLS
        self.assertAlmostEqual(sum(w for _n, _l, w in COMPARE_COLS), 100)
        self.assertAlmostEqual(sum(w for _n, _l, w in GOALS_COLS), 100)
        self.assertIn("table.wb-compare[data-cols], table.pg-table[data-cols] { table-layout: fixed; width: 100%; }", kit_css())
        text = render.render_compare(chain_workbook(self.path("Cols_2026.xlsx")), "P1", "P2")
        group = re.search(r'<table class="metrics wb-compare" data-cols="compare"><colgroup>(.*?)</colgroup>', text).group(1)
        self.assertEqual(re.findall(r'<col data-col="([a-z]+)">', group),
                         [n for n, _l, _w in COMPARE_COLS])

    def test_narrow_windows_drop_columns_in_order(self):
        from pages.columns import COMPARE_COLS, columns_css, widths_without
        full = widths_without(COMPARE_COLS, ())
        self.assertEqual(full["metric"], 33.9)
        for hidden in (("issues",), ("issues", "benchmark"), ("issues", "benchmark", "meth")):
            w = widths_without(COMPARE_COLS, hidden)
            self.assertAlmostEqual(sum(w.values()), 100, places=1)
            self.assertFalse(set(hidden) & set(w))
            self.assertLessEqual(w["metric"], 50)
        self.assertEqual(widths_without(COMPARE_COLS, ("issues", "benchmark", "meth"))["metric"], 50)
        css = columns_css()
        a, b, c = (css.index("max-width: %dpx" % px) for px in (1359, 1199, 1023))
        self.assertLess(a, b)
        self.assertLess(b, c)
        self.assertIn('table[data-cols="compare"] .wb-issue-cell', css[a:b])
        self.assertIn('table[data-cols="compare"] .benchmark-col', css[b:c])
        self.assertIn('table[data-cols="compare"] .wb-meth', css[c:])

    def test_clamped_cells_have_stable_ids_and_a_button(self):
        from demo import append, it_row, item, iteration_text, ok, plan, same
        from new_workbook import create
        path = self.path("Meth_2026.xlsx")
        create(path, "Meth", 2026)
        long = "Доля активных пользователей. " * 30
        p1 = [item("P1", "G01", name="One"), item("P1", "G01.KR1", name="Sales", methodology=long, source_problem="unit: A says %")]
        ok(append(path, iteration_text({"Iterations": [it_row("P1")], "Items": p1,
                                        "Plan": [plan("P1", "G01.KR1", weight="1", target="14")]})))
        p2 = [same("P2", item("P1", "G01", name="One")),
              same("P2", item("P1", "G01.KR1", name="Sales", methodology=long + " Новое.", source_problem="unit: A says %"))]
        ok(append(path, iteration_text({"Iterations": [it_row("P2", based_on="P1")], "Items": p2,
                                        "Plan": [plan("P2", "G01.KR1", weight="1", target="15")]})))
        text = render.render_compare(path, "P1", "P2")
        ids = re.findall(r'<div class="clamp" id="(clamp-[^"]+)"', text)
        self.assertIn("clamp-FY-G01_KR1-meth", ids)
        self.assertFalse(any(i.endswith("-iss") for i in ids))  # issues are badges with popovers, not clamped
        self.assertEqual(len(ids), len(set(ids)))
        for i in ids:
            self.assertIn('<button type="button" class="clamp-btn" data-clamp="%s" hidden>show all</button>' % i, text)
        pops = re.findall(r'class="iss-pop" id="([^"]+)"', text)
        self.assertTrue(pops)
        self.assertEqual(len(pops), len(set(pops)))
        product = render_product(path)
        self.assertEqual(len(re.findall(r'\sid="([^"]+)"', product)), len(set(re.findall(r'\sid="([^"]+)"', product))))

    def test_compare_page_keeps_its_state(self):
        self.assertIn('data-state-key="goalz:Test_2026_compare_P1_P2"', self.compare)
        self.assertIn("localStorage", self.compare)

    def test_issue_popovers(self):
        css = kit_css()
        self.assertRegex(css, r"@media print \{[^}]*\.iss-pop \{ display: none")
        self.assertIn("goalzIssues", self.compare)
        self.assertIn("goalzIssues", self.product)

    def test_clamp_css_screen_only(self):
        css = kit_css()
        self.assertIn("-webkit-line-clamp: 3", css)
        self.assertRegex(css, r"@media print \{[^}]*\.clamp \{[^}]*-webkit-line-clamp: unset")


if __name__ == "__main__":
    unittest.main()


class ObjectiveIssuesTest(Folder, unittest.TestCase):
    def test_objective_issues_open_the_first_rows_issues_cell(self):
        from demo import append, it_row, item, iteration_text, ok, plan, same
        from new_workbook import create
        from pages.symbols import DATA_PROBLEM
        path = self.path("Obj_2026.xlsx")
        create(path, "Obj", 2026)
        p1 = [item("P1", "G01", name="One", source_problem="weight: card says 0.4, passport says 0.35"),
              item("P1", "G01.KR1", name="Sales", source_problem="unit: A says %")]
        ok(append(path, iteration_text({"Iterations": [it_row("P1")], "Items": p1,
                                        "Plan": [plan("P1", "G01.KR1", weight="1", target="14")]})))
        text = render.render_compare(path, "P1", "P1")
        goal = re.search(r'<td class="left goal-col[^"]*" rowspan[^>]*>.*?</td>', text, re.S).group(0)
        self.assertNotIn("iss", goal)
        first = re.search(r'<tr class="group-start[^"]*"[^>]*>.*?</tr>', text, re.S).group(0)
        cell = re.search(r'<td class="left wb-issue-cell">(.*?)</td></tr>', first, re.S).group(1)
        self.assertIn(">%s G01·1</button>" % DATA_PROBLEM, cell)
        self.assertLess(cell.index(">%s G01·1</button>" % DATA_PROBLEM), cell.index(">%s 1</button>" % DATA_PROBLEM))


class MarkupSafetyTest(unittest.TestCase):
    """append.py already rejects such ids (ID pattern); the page builders must still never let one through."""
    BAD = 'G01.KR1"><script>alert(1)</script>'

    def test_item_ids_cannot_inject_markup(self):
        from pages import diff as D
        from pages import goals
        from pages.issues import issues_cell
        outs = [render._links("moved to", [self.BAD], "FY"), goals._links("moved from", [self.BAD], "P2P1-FY", "from-"),
                D.clamped("x", D.clamp_id("FY", self.BAD, "meth")),
                D.clamped("x", self.BAD),
                issues_cell(["unit: odd"], [], [], lambda r: "", uid="pop-" + D.anchor_id("FY", self.BAD)),
                issues_cell(["unit: odd"], [], [], lambda r: "", uid=self.BAD),
                "gl-" + D.anchor_id("P2P1-FY", self.BAD)[3:]]
        for out in outs:
            self.assertNotIn("<script", out)
