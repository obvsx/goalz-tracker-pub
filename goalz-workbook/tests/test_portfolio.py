"""Portfolio page and folder output: rows per product and year, lights, worst cell, stage phrases."""
from __future__ import annotations

import datetime as _dt
import io
import os
import re
import unittest
from contextlib import redirect_stdout

from fixtures_kit import HAVE_BROWSER, Folder, chain_workbook, single_workbook
from new_workbook import create
from pages.portfolio import render_portfolio
from pages.product import render_product
from test_readiness import build
from workbook import Workbook

TODAY = _dt.date(2026, 12, 9)


def set_stage(path, iid, stage, date):
    wb = Workbook.load(path)
    for r in wb.rows("Iterations"):
        if r["iteration_id"] == iid:
            r.update(stage=stage, stage_date=date)
    wb.save(path)


class PortfolioTest(Folder, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.a25 = single_workbook(self.path("Alfa_2025.xlsx"), product="Alfa", year=2025)
        self.a26 = chain_workbook(self.path("Alfa_2026.xlsx"), product="Alfa", year=2026)
        self.b26 = self.path("Beta_2026.xlsx")
        create(self.b26, "Beta", 2026)
        build(self.b26)

    def test_two_products_two_years_three_rows(self):
        text = render_portfolio(self.dir, TODAY)
        self.assertTrue(text.startswith('<meta charset="utf-8">'))
        ids = re.findall(r'<details class="pf-row" data-open-id="([^"]+)"', text)
        self.assertEqual(ids, ["prod:Alfa_2025", "prod:Alfa_2026", "prod:Beta_2026"])
        self.assertIn('href="Alfa_2025.html"', text)
        self.assertIn('data-state-key="goalz:portfolio:%s"' % os.path.basename(self.dir), text)

    def test_switcher_and_breadcrumb_keep_the_year(self):
        text = render_product(self.a25, TODAY)
        self.assertIn('<span class="here" aria-current="page">Alfa 2025</span>', text)
        self.assertIn('<a href="Alfa_2026.html">Alfa 2026</a>', text)
        self.assertIn('<a href="Beta_2026.html">Beta 2026</a>', text)

    def test_light_names(self):
        text = render_portfolio(self.dir, TODAY)
        self.assertIn("<span>2026 goals</span>", text)
        self.assertIn("<span>2025 goals</span>", text)
        self.assertIn("<span>Q3 results</span>", text)
        self.assertIn('data-period="Q3" aria-pressed="true"', text)  # the last closed quarter

    def test_worst_cell(self):
        text = render_portfolio(self.dir, TODAY)
        row = re.search(r'data-open-id="prod:Beta_2026".*?</summary>', text, re.S).group(0)
        self.assertIn('data-period-panel="Q1" hidden>✗ Q1 results entered late since 01.05.2026 · 4/5</span>', row)
        self.assertRegex(row, r'data-gaps="[^"]*Q1')

    def test_stage_phrases(self):
        set_stage(self.a26, "P3", "submitted", "2026-12-01")
        set_stage(self.b26, "P2", "returned", "2026-04-15")
        text = render_portfolio(self.dir, TODAY)
        self.assertIn("P3 submitted 01.12.2026, waiting for you", text)
        self.assertIn("P2 returned with comments 15.04.2026, waiting for the product team", text)
        self.assertIn("P1 signed 14.02.2026", text)

    def test_goalz_portfolio_command(self):
        import goalz
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = goalz.main(["portfolio", self.dir, "--today", "2026-12-09"])
        self.assertEqual(code, 0, buf.getvalue())
        self.assertTrue(os.path.exists(self.path("goalz.html")))
        for name in ("index.html", "Alfa_2025.html", "Alfa_2026.html", "Beta_2026.html"):  # one file by default
            self.assertFalse(os.path.exists(self.path(name)), name)
        self.assertIn("Open goalz.html to see the portfolio", buf.getvalue().replace(self.dir + os.sep, ""))

    def test_pages_flag_also_writes_the_separate_files(self):
        import goalz
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = goalz.main(["portfolio", self.dir, "--today", "2026-12-09", "--pages"])
        self.assertEqual(code, 0, buf.getvalue())
        for name in ("goalz.html", "index.html", "Alfa_2025.html", "Alfa_2026.html", "Beta_2026.html"):
            self.assertTrue(os.path.exists(self.path(name)), name)
        self.assertIn("Open index.html to see the portfolio", buf.getvalue().replace(self.dir + os.sep, ""))

    def test_portfolio_writes_iteration_pages(self):
        import goalz
        buf = io.StringIO()
        with redirect_stdout(buf):
            goalz.main(["portfolio", self.dir, "--today", "2026-12-09", "--pages"])
        for name in ("Alfa_2026_plan_P1.html", "Alfa_2026_compare_P1_P2.html", "Alfa_2026_compare_P2_P3.html"):
            self.assertTrue(os.path.exists(self.path(name)), name)
            self.assertIn(name, buf.getvalue())

    def test_refresh_rebuilds_existing_index(self):
        import goalz
        with redirect_stdout(io.StringIO()):
            goalz.main(["portfolio", self.dir, "--today", "2026-12-09"])
            before = os.path.getmtime(self.path("goalz.html"))
            os.utime(self.path("goalz.html"), (before - 100, before - 100))
            code = goalz.main(["refresh", self.a26, "--today", "2026-12-09"])
        self.assertEqual(code, 0)
        self.assertGreater(os.path.getmtime(self.path("goalz.html")), before - 100)

    def test_empty_folder(self):
        empty = self.path("empty")
        os.makedirs(empty)
        self.assertIn("No workbooks in this folder.", render_portfolio(empty, TODAY))


@unittest.skipUnless(HAVE_BROWSER, "Playwright not installed")
class PortfolioBrowserTest(Folder, unittest.TestCase):
    def test_fifteen_products_expanded_sticky_headers_do_not_overlap(self):
        from playwright.sync_api import sync_playwright
        base = single_workbook(self.path("P00_2026.xlsx"), product="P00")
        import shutil
        for i in range(1, 15):
            name = "P%02d_2026.xlsx" % i
            shutil.copy(base, self.path(name))
            wb = Workbook.load(self.path(name))
            for r in wb.rows("About"):
                if r["key"] == "product":
                    r["value"] = "P%02d" % i
            wb.save(self.path(name))
        with open(self.path("index.html"), "w", encoding="utf-8") as f:
            f.write(render_portfolio(self.dir, TODAY))
        with sync_playwright() as p:
            browser = p.chromium.launch()
            pg = browser.new_page(viewport={"width": 1280, "height": 800})
            pg.goto("file://" + self.path("index.html"))
            pg.click('[data-action="expand-all"]')
            self.assertEqual(pg.eval_on_selector_all("details.pf-row", "d => d.filter(x => x.open).length"), 15)
            pg.evaluate("window.scrollTo(0, document.body.scrollHeight / 2)")
            pg.wait_for_timeout(100)
            bar_bottom = pg.evaluate("document.querySelector('.pg-bar').getBoundingClientRect().bottom")
            tops = pg.eval_on_selector_all(
                "table.pg-check thead th",
                "ths => ths.map(t => t.getBoundingClientRect()).filter(r => r.bottom > 0 && r.top < innerHeight).map(r => r.top)")
            self.assertTrue(tops)
            self.assertGreaterEqual(min(tops), bar_bottom - 1)
            # state survives a reload: everything still open
            pg.reload()
            self.assertEqual(pg.eval_on_selector_all("details.pf-row", "d => d.filter(x => x.open).length"), 15)
            pg.click('[data-action="collapse-all"]')
            self.assertEqual(pg.eval_on_selector_all("details.pf-row", "d => d.filter(x => x.open).length"), 0)
            browser.close()


if __name__ == "__main__":
    unittest.main()
