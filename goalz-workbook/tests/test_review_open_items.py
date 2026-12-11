"""Open items from docs/review-2026-12-11.md §3 (nice to have), fixed after the review."""
from __future__ import annotations

import datetime as _dt
import unittest

from fixtures_kit import Folder, chain_workbook
from helpers import it_row, item, iteration_text, plan
from iterfile import parse_iteration
from pages.product import render_product


class FooterDateTest(Folder, unittest.TestCase):
    def test_product_footer_follows_today(self):
        wb_path = chain_workbook(self.path("Test_2026.xlsx"))
        text = render_product(wb_path, _dt.date(2026, 3, 31))
        self.assertIn('<p class="pg-foot">Written 31.03.2026 from Test_2026.xlsx.', text)


class QuotedStructureLinesTest(unittest.TestCase):
    """A cell text resolved from =Sheet!A1 may hold lines like [Plan] or ```; they stay text."""

    METHOD = "Count users.\n[Plan]\n```\nsql: select 1\n```\n[Items]\nsay \"hi\"; then, stop"

    def test_round_trip_keeps_the_text(self):
        text = iteration_text({"Iterations": [it_row()],
                               "Items": [item("P1", "K1", name="Users", methodology=self.METHOD)],
                               "Plan": [plan("P1", "K1", weight="1", target="10")]})
        secs = parse_iteration(text)
        self.assertEqual(secs["Items"][0].values["methodology"], self.METHOD)
        self.assertEqual(len(secs["Plan"]), 1)

    def test_fence_around_the_csv_is_still_ignored(self):
        text = "```csv\n" + iteration_text({"Iterations": [it_row()]}) + "\n```\n"
        self.assertEqual(len(parse_iteration(text)["Iterations"]), 1)

    def test_unclosed_quote_is_reported(self):
        text = '[Iterations]\niteration_id,type\n"P1,plan\n'
        with self.assertRaises(Exception) as cm:
            parse_iteration(text)
        self.assertIn("never closed", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
