"""goalz.html: every page of a folder in one file, as tabs; links switch tabs; state survives a reload."""
from __future__ import annotations

import datetime as _dt
import io
import os
import re
import unittest
from contextlib import redirect_stdout

from fixtures_kit import HAVE_BROWSER, Folder, chain_workbook, single_workbook
from new_workbook import create
from pages.single import FILE_NAME, render_single, view_html, write_single
from test_readiness import build

TODAY = _dt.date(2026, 12, 9)


class SingleFileTest(Folder, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.a25 = single_workbook(self.path("Alfa_2025.xlsx"), product="Alfa", year=2025)
        self.a26 = chain_workbook(self.path("Alfa_2026.xlsx"), product="Alfa", year=2026)  # P1 → P2 → P3
        self.b26 = self.path("Beta_2026.xlsx")
        create(self.b26, "Beta", 2026)
        build(self.b26)
        self.text = render_single(self.dir, TODAY)

    def views(self):
        return re.findall(r'<template data-view="([^"]+)"', self.text)

    def test_every_page_is_a_tab(self):
        v = self.views()
        self.assertEqual(v[0], "index")
        for name in ("Alfa_2025", "Alfa_2026", "Beta_2026", "Alfa_2026_plan_P1", "Alfa_2026_plan_P3",
                     "Alfa_2026_compare_P1_P2", "Alfa_2026_compare_P1_P3", "Alfa_2026_compare_P2_P3"):
            self.assertIn(name, v)
        self.assertEqual(len(v), len(set(v)))  # stable, unique names
        nav = self.text.split('<nav class="gz-nav"', 1)[1].split("</nav>", 1)[0]
        for label in ("Portfolio", "Alfa 2025", "Alfa 2026", "Beta 2026", "Product page", "Goals P1", "P1 → P3"):
            self.assertIn(label, nav)

    def test_self_contained_one_stylesheet_charset_first(self):
        self.assertTrue(self.text.startswith('<meta charset="utf-8">'))
        self.assertEqual(self.text.count("<style>"), 1)
        self.assertNotIn("<link", self.text)
        self.assertNotIn(" src=", self.text)
        self.assertIn('data-file-key="goalz:file:%s"' % os.path.basename(self.dir), self.text)
        # each page script once, as text the file runs for the chosen page
        blocks = re.findall(r'<script type="text/plain" id="gz-js-\d+">(.*?)</script>', self.text, re.S)
        self.assertEqual(len(blocks), 3)  # product/portfolio, compare/plan (with the picker), facts
        self.assertEqual(len(set(blocks)), 3)

    def test_links_between_pages_switch_tabs(self):
        portfolio = view_html(self.text, "index")
        self.assertIn('href="#view=Alfa_2026"', portfolio)            # "open →"
        self.assertRegex(portfolio, r'href="#view=Alfa_2026&amp;[^"]*period=')  # readiness cells
        self.assertNotRegex(portfolio, r'href="[^"#]+\.html')
        product = view_html(self.text, "Alfa_2026")
        self.assertIn('href="#view=index"', product)                   # breadcrumb
        self.assertIn('href="#view=Beta_2026"', product)               # product switcher
        self.assertNotRegex(product, r'href="[^"#]+\.html')
        self.assertIn("window.goalzView", self.text)                    # the version picker switches tabs

    def test_state_in_one_key(self):
        self.assertIn("window.goalzStore", self.text)
        self.assertIn("localStorage.setItem(FILE_KEY", self.text)

    def test_command_writes_only_the_single_file(self):
        import goalz
        with redirect_stdout(io.StringIO()) as buf:
            self.assertEqual(goalz.main(["portfolio", self.dir, "--today", "2026-12-09"]), 0)
        self.assertIn(FILE_NAME, buf.getvalue())
        html_files = sorted(f for f in os.listdir(self.dir) if f.endswith(".html"))
        self.assertEqual(html_files, [FILE_NAME])

    def test_broken_workbook_does_not_stop_the_file(self):
        with open(self.path("Gamma_2026.xlsx"), "wb") as f:
            f.write(b"not a workbook")
        log = []
        write_single(self.dir, TODAY, log=log.append)
        with open(self.path(FILE_NAME), encoding="utf-8") as f:
            text = f.read()
        self.assertIn('data-view="Alfa_2026"', text)
        self.assertNotIn('data-view="Gamma_2026"', text)
        self.assertTrue(any("Gamma_2026.xlsx" in m for m in log))


@unittest.skipUnless(HAVE_BROWSER, "Playwright not installed")
class SingleFileBrowserTest(Folder, unittest.TestCase):
    def test_tabs_survive_reload_and_links_switch(self):
        from playwright.sync_api import sync_playwright
        chain_workbook(self.path("Alfa_2026.xlsx"), product="Alfa", year=2026)
        create(self.path("Beta_2026.xlsx"), "Beta", 2026)
        build(self.path("Beta_2026.xlsx"))
        path = write_single(self.dir, TODAY)
        errors = []
        with sync_playwright() as p:
            browser = p.chromium.launch()
            pg = browser.new_page(viewport={"width": 1280, "height": 800})
            pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            pg.on("pageerror", lambda e: errors.append(str(e)))
            pg.goto("file://" + path)
            self.assertEqual(pg.title(), "Portfolio · goals and results")
            pg.locator("a.pf-open").first.click()
            pg.wait_for_function("document.title.indexOf('Alfa 2026') === 0")
            pg.get_by_role("tab", name="Goals & changes").click()
            pg.locator('button[data-period="Q2"]').click()
            pg.reload()
            self.assertEqual(pg.title(), "Alfa 2026 · goals and results")
            sel = "document.querySelector('[data-tab][aria-selected=true]').getAttribute('data-tab')"
            self.assertEqual(pg.evaluate(sel), "goals")
            self.assertEqual(pg.evaluate(
                "document.querySelector('[data-period][aria-pressed=true]').getAttribute('data-period')"), "Q2")
            # a version page from the product's row, then a compare page from its picker
            pg.locator('.gz-sub:not([hidden]) a[data-view="Alfa_2026_plan_P2"]').click()
            pg.wait_for_function("document.title.indexOf('Alfa 2026_plan') >= 0 || document.title.indexOf('P2') >= 0")
            pg.reload()
            self.assertEqual(pg.evaluate("window.goalzView.current"), "Alfa_2026_plan_P2")
            pg.locator(".gz-sub:not([hidden]) select[data-gz-compare]").select_option("Alfa_2026_compare_P1_P3")
            pg.wait_for_function("window.goalzView && window.goalzView.current === 'Alfa_2026_compare_P1_P3'")
            # the compare page's own version picker switches tabs too
            pg.locator('.wb-picker select[data-cmp="a"]').select_option("P2")
            pg.wait_for_function("window.goalzView && window.goalzView.current === 'Alfa_2026_compare_P2_P3'")
            # back to the product: its tab and period are as left
            pg.get_by_role("tab", name="Alfa 2026").first.click()
            pg.wait_for_function("window.goalzView && window.goalzView.current === 'Alfa_2026'")
            self.assertEqual(pg.evaluate(sel), "goals")
            self.assertEqual(pg.evaluate("Object.keys(localStorage)"), ["goalz:file:%s" % os.path.basename(self.dir)])
            browser.close()
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
