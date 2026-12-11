"""Goals & changes tab: default version, draft notice, summary strip, warnings, restructured items."""
from __future__ import annotations

import datetime as _dt
import json
import re
import unittest

import changes as CH
from fixtures_kit import Folder, chain_workbook, single_workbook
from pages.product import render_product
from workbook import Workbook

TODAY = _dt.date(2026, 12, 9)


def goals_panel(text, version, compare):
    m = re.search(r'<div data-goals="%s\|%s" hidden>(.*?)(?=<div data-goals=|</section>)' % (version, compare), text, re.S)
    assert m, (version, compare)
    return m.group(1)


def config(text):
    return json.loads(re.search(r'<script type="application/json" id="pg-config">(.*?)</script>', text, re.S).group(1))


class GoalsTabTest(Folder, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.wb_path = chain_workbook(self.path("Test_2026.xlsx"))
        self.text = render_product(self.wb_path, TODAY)
        self.wb = Workbook.load(self.wb_path)

    def test_default_version_and_draft_notice(self):
        cfg = config(self.text)
        self.assertEqual(cfg["defaults"]["version"], "P1")  # the latest signed version
        self.assertEqual(cfg["versions"], ["P1", "P2", "P3"])
        self.assertEqual(cfg["ancestors"]["P3"], ["P2", "P1"])
        self.assertIn("Newer draft P3 exists (not signed)", self.text)
        self.assertIn('data-action="view-version" data-to-tab="goals" data-version="P3" data-compare="P1"', self.text)

    def test_version_picker_words(self):
        self.assertIn("goals version 1 (P1) · ✓ signed 14.02.2026 · goals_v1.xlsx", self.text)
        self.assertIn("goals version 2 (P2) · DRAFT · submitted · goals_v2.xlsx", self.text)

    def test_summary_counts_equal_summarise(self):
        s = CH.summarise(self.wb, "P1", "P2")
        strip = goals_panel(self.text, "P2", "P1")
        for key, word in (("split", "split"), ("moved", "moved"), ("changed", "changed")):
            self.assertIn('data-filter="%s" aria-pressed="false">%d %s<' % (key, s[key], word), strip)
        self.assertIn('data-filter="eased" aria-pressed="false">⚠ %d targets eased<' % s["eased"], strip)
        self.assertEqual(s["eased"], 2)
        self.assertLess(strip.index('data-filter="changed"'), strip.index('class="rule"'))
        self.assertLess(strip.index('class="rule"'), strip.index('data-filter="eased"'))

    def test_eased_text_with_and_without_reason(self):
        fy = goals_panel(self.text, "P2", "P1")
        self.assertIn("⚠ target eased: 9,000 → 8,000 (higher is better) <span class=\"why\">— Launch moved to Q3</span>", fy)
        self.assertIn("⚠ target eased: 14,00 → 12,00 (higher is better) <span class=\"why\">— no reason given</span>", fy)

    def test_track_changes_markup(self):
        fy = goals_panel(self.text, "P2", "P1")
        self.assertIn('<del class="tc tc-old"><span class="sr-only">was </span>9,000</del>', fy)
        self.assertIn('<ins class="tc tc-down"><span class="sr-only">now </span>8,000</ins><span class="tc-arrow" aria-hidden="true">▼</span>', fy)
        self.assertIn('<a class="mv-icon chg-only" href="#it-P2P1-FY-from-G02_KR3" aria-label="moved from G02.KR3"', fy)
        self.assertIn('<a class="mv-icon chg-only" href="#it-P2P1-FY-from-G01_KR1" aria-label="split from G01.KR1"', fy)
        self.assertRegex(fy, r'id="it-P2P1-FY-from-G02_KR3"')
        self.assertIn("matched by similar wording, please confirm it's the same goal", fy)

    def test_restructured_compare_step_by_step(self):
        p = goals_panel(self.text, "P3", "P1")
        self.assertIn("restructured between P1 and P3 — compare step by step", p)
        self.assertIn('data-action="compare" data-compare="P2"', p)
        self.assertIn('data-filter="restructured"', p)

    def test_removed_item_is_a_ghost_row(self):
        wb = Workbook.load(self.wb_path)
        p = goals_panel(self.text, "P2", "P1")
        self.assertNotIn('data-kind="removed"', p)  # G01.KR1 was split, G02.KR3 moved: nothing removed
        self.assertIn('data-item="G04.KR4" data-kind="moved"', p)
        self.assertTrue(wb)

    def test_single_version(self):
        path = single_workbook(self.path("One_2026.xlsx"), product="One")
        text = render_product(path, TODAY)
        cfg = config(text)
        self.assertEqual(cfg["ancestors"], {"P1": []})
        self.assertIn('data-goals="P1|"', text)
        self.assertIn("only one version, nothing to compare", text)
        self.assertNotIn("Newer draft", text)


if __name__ == "__main__":
    unittest.main()
