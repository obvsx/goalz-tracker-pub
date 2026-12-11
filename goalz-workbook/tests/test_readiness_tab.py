"""Readiness table: one flat list, merged same-value cells, aria-labels, link targets."""
from __future__ import annotations

import datetime as _dt
import re
import unittest

import readiness as R
from helpers import TmpDir
from pages.readiness_tab import readiness_table
from test_readiness import build

TODAY = _dt.date(2026, 12, 9)


class ReadinessTabTest(TmpDir, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.new()
        self.html = readiness_table(R.readiness(build(self.wb), TODAY), "Test_2026.html")

    def test_row_order_and_labels(self):
        labels = re.findall(r'<th class="lbl left" scope="row">([^<]+)</th>', self.html)
        self.assertEqual(labels, [R.LABELS[r].replace("&", "&amp;") for r in R.ROWS])
        self.assertEqual(labels[3], "Review stage")  # right after "Signed version"

    def test_same_value_written_once(self):
        row = re.search(r'<tr data-row="issues">.*?</tr>', self.html).group(0)
        self.assertIn('colspan="5"', row)
        self.assertIn("0", row)
        row = re.search(r'<tr data-row="targets">.*?</tr>', self.html).group(0)
        self.assertEqual(row.count("<td "), 5)

    def test_aria_labels(self):
        self.assertIn('aria-label="Target values, Q1: partial, 4 of 5"', self.html)
        self.assertIn('aria-label="Signed version, Q1: complete, P1 14.02.2026"', self.html)
        self.assertRegex(self.html, r'aria-label="Results entered, Q1: missing, 4 of 5"')

    def test_marks_and_words(self):
        row = re.search(r'<tr data-row="targets">.*?</tr>', self.html).group(0)
        self.assertIn('<span class="st-mark" aria-hidden="true">◐</span>4/5', row)
        self.assertIn('<span class="st-mark" aria-hidden="true">✓</span>5/5', row)
        draft = re.search(r'<tr data-row="draft">.*?</tr>', self.html).group(0)
        self.assertIn("none", draft)
        self.assertNotRegex(re.sub(r"<[^>]+>", " ", self.html), r"\s—\s")  # no bare dash for "nothing"

    def test_link_targets(self):
        self.assertIn('href="Test_2026.html#tab=goals&amp;period=Q1&amp;missing=targets"', self.html)
        self.assertIn('href="Test_2026.html#tab=results&amp;period=Q2&amp;missing=results"', self.html)
        self.assertIn('href="Test_2026.html#tab=goals&amp;period=Q2"', self.html)  # version rows → goals tab


if __name__ == "__main__":
    unittest.main()
