"""The compare page's version picker: with more than two goal versions the header lets the reader
choose which two are compared, and every choice has a page to open."""
from __future__ import annotations

import os
import re
import unittest

from demo import chain_workbook
from fixtures_kit import Folder
from workbook import Workbook

import goalz
import render


class VersionPickerTest(Folder, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.wb = chain_workbook(self.path("Test_2026.xlsx"))  # P1 → P2 → P3

    def test_picker_lists_every_version_and_marks_the_shown_pair(self):
        text = render.render_compare(self.wb, "P1", "P3")
        box = re.search(r'<div class="wb-picker" data-base="Test_2026" data-plans="P1 P2 P3">(.*?)</div>', text, re.S).group(1)
        a = re.search(r'<select data-cmp="a"[^>]*>(.*?)</select>', box).group(1)
        b = re.search(r'<select data-cmp="b"[^>]*>(.*?)</select>', box).group(1)
        self.assertEqual(re.findall(r'value="(P\d)"', a), ["P1", "P2", "P3"])
        self.assertIn('value="P1" selected', a)
        self.assertIn('value="P3" selected', b)

    def test_every_choice_has_a_page(self):
        its = Workbook.load(self.wb).iterations()
        names = {os.path.basename(p) for p in goalz.write_pages(self.wb, its)}
        for n in ("plan_P1", "plan_P2", "plan_P3", "compare_P1_P2", "compare_P1_P3", "compare_P2_P3"):
            self.assertIn("Test_2026_%s.html" % n, names)

    def test_no_picker_with_two_versions(self):
        self.assertNotIn('class="wb-picker"', render.render_compare(_two_versions(self), "P1", "P2"))


def _two_versions(test):
    from demo import append, it_row, item, iteration_text, ok, plan, same
    from new_workbook import create
    path = test.path("Two_2026.xlsx")
    create(path, "Two", 2026)
    ok(append(path, iteration_text({"Iterations": [it_row("P1")], "Items": [item("P1", "G01", name="One"), item("P1", "G01.KR1", name="Sales")],
                                    "Plan": [plan("P1", "G01.KR1", weight="1", target="14")]})))
    ok(append(path, iteration_text({"Iterations": [it_row("P2", based_on="P1")],
                                    "Items": [same("P2", item("P1", "G01", name="One")), same("P2", item("P1", "G01.KR1", name="Sales"))],
                                    "Plan": [plan("P2", "G01.KR1", weight="1", target="15")]})))
    return path

