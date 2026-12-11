"""The page shell: charset first, one state key, relative links; state kept across reloads (browser)."""
from __future__ import annotations

import datetime as _dt
import os
import re
import unittest

from fixtures_kit import HAVE_BROWSER, Folder, chain_workbook
from pages.shell import page, state_js

TODAY = _dt.date(2026, 12, 9)


def write_product(wb_path):
    from pages.product import render_product
    out = os.path.splitext(wb_path)[0] + ".html"
    with open(out, "w", encoding="utf-8") as f:
        f.write(render_product(wb_path, TODAY))
    return out


class ShellTest(unittest.TestCase):
    def test_page_frame(self):
        text = page("T", [("Portfolio", "index.html"), ("Kino 2026", None), ("{period}", "Q3")],
                    [("Kino 2026", None), ("Avto 2026", "Avto_2026.html")],
                    [("Q1", "Q1"), ("Q2", "Q2"), ("Q3", "Q3"), ("Q4", "Q4"), ("FY", "FY")], "Q3",
                    [("results", "Results"), ("goals", "Goals & changes")], "<p>body</p>", "goalz:Kino_2026")
        self.assertEqual(text.splitlines()[0], '<meta charset="utf-8">')
        self.assertEqual(text.count("data-state-key="), 1)
        self.assertIn('data-state-key="goalz:Kino_2026"', text)
        for href in re.findall(r'href="([^"]*)"', text):
            self.assertFalse(href.startswith(("/", "http:", "https:", "file:")), href)
        self.assertIn('<a href="index.html">Portfolio</a>', text)
        self.assertIn('data-period-label>Q3<', text)
        self.assertIn('<a href="Avto_2026.html">Avto 2026</a>', text)
        self.assertNotIn('class="pg-legend"', text)  # nothing on this page needs explaining …
        self.assertNotIn('href="#legend"', text)  # … so no link to a legend either
        self.assertNotRegex(text, r'(src|href)="(https?:)?//')

    def test_state_script_uses_one_key(self):
        js = state_js()
        calls = re.findall(r"STORE\.(?:get|set|remove)\(([^,)]*)", js)
        self.assertTrue(calls)
        self.assertEqual(set(c.strip() for c in calls), {"KEY"})
        # localStorage only in the stand-alone store (goalz.html brings its own, one key per file)
        self.assertEqual(set(re.findall(r"localStorage\.(?:get|set|remove)Item\(([^,)]*)", js)), {"k"})
        self.assertIn("getAttribute('data-state-key')", js)
        self.assertIn("scroll", js)


class ProductPageFrameTest(Folder, unittest.TestCase):
    def test_product_page_frame(self):
        out = write_product(chain_workbook(self.path("Kino_2026.xlsx"), "Kino"))
        text = open(out, encoding="utf-8").read()
        self.assertTrue(text.startswith('<meta charset="utf-8">\n'))
        self.assertEqual(text.count("data-state-key="), 1)
        self.assertIn('data-state-key="goalz:Kino_2026"', text)
        self.assertIn('<a href="index.html">Portfolio</a>', text)
        for tab in ("Results", "Goals &amp; changes", "Readiness"):
            self.assertIn(">%s</button>" % tab, text)
        self.assertNotIn("<link ", text)


@unittest.skipUnless(HAVE_BROWSER, "Playwright not installed")
class ShellBrowserTest(Folder, unittest.TestCase):
    def test_reload_keeps_state_and_hash_overrides_once(self):
        from playwright.sync_api import sync_playwright
        out = write_product(chain_workbook(self.path("Kino_2026.xlsx"), "Kino"))
        url = "file://" + out
        with sync_playwright() as p:
            browser = p.chromium.launch()
            pg = browser.new_page()
            pg.goto(url)
            pg.click('[data-tab="goals"]')
            pg.click('[data-period="FY"]')
            pg.reload()
            self.assertEqual(pg.get_attribute('[data-tab="goals"]', "aria-selected"), "true")
            self.assertEqual(pg.get_attribute('[data-period="FY"]', "aria-pressed"), "true")
            self.assertFalse(pg.is_hidden('[data-tab-panel="goals"]'))
            # keyboard: 1 → Q1, T → next tab
            pg.keyboard.press("1")
            self.assertEqual(pg.get_attribute('[data-period="Q1"]', "aria-pressed"), "true")
            pg.keyboard.press("y")
            # a link from the portfolio wins once and shows the chip
            pg.goto(url + "#tab=results&period=FY&missing=methodology")
            pg.reload()
            self.assertEqual(pg.get_attribute('[data-tab="results"]', "aria-selected"), "true")
            self.assertTrue(pg.is_visible("#pg-chip"))
            self.assertIn("filtered: missing methodology", pg.inner_text("#pg-chip"))
            visible = pg.eval_on_selector_all('[data-tab-panel="results"] [data-period-panel="FY"] tr[data-item]',
                                              "rows => rows.filter(r => !r.hidden).map(r => r.dataset.item)")
            self.assertEqual(sorted(visible), ["G01.KR1", "G02.KR3", "G04.KR1", "G04.KR2"])  # none has methodology
            # closing the chip returns to the saved state (goals tab)
            pg.click('#pg-chip button')
            self.assertEqual(pg.get_attribute('[data-tab="goals"]', "aria-selected"), "true")
            self.assertTrue(pg.is_hidden("#pg-chip"))
            browser.close()
