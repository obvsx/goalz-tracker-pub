"""Track changes by whole words and codes, with the user's change colours (spec piece 2)."""
from __future__ import annotations

import unittest

import helpers  # noqa: F401  (puts the kit on sys.path)
from pages.diff import anchor_id, num_change, text_diff


def fmt(v):
    return v


class TextDiffTest(unittest.TestCase):
    def test_codes_stay_whole(self):
        out = text_diff("Цель UNIT-DEMO0001:acc", "Цель BRAND-DEMO0002:acc")
        self.assertIn('<del class="tc tc-old"><span class="sr-only">was </span>UNIT-DEMO0001:acc</del>', out)
        self.assertIn('<ins class="tc tc-text"><span class="sr-only">now </span>BRAND-DEMO0002:acc</ins>', out)
        self.assertNotIn("DEMO0001XX33", out)

    def test_deleted_only(self):
        self.assertEqual(text_diff("Доля рынка, %", "Доля рынка"),
                         'Доля рынка<del class="tc tc-del"><span class="sr-only">removed </span>, %</del>')

    def test_text_inserted_is_blue(self):
        out = text_diff("Доля", "Доля рынка")
        self.assertIn('<ins class="tc tc-text">', out)
        self.assertNotIn("<del", out)

    def test_format_only_is_unchanged(self):
        self.assertNotIn("<del", text_diff("Доля  рынка", "Доля рынка"))

    def test_adjacent_words_are_one_run(self):
        out = text_diff("ключевым драйвером роста", "главным фактором роста")
        self.assertEqual(out.count("<del"), 1)
        self.assertEqual(out.count("<ins"), 1)


class NumChangeTest(unittest.TestCase):
    def test_number_up_down(self):
        up, down = num_change("946", "1200", fmt), num_change("946", "468", fmt)
        self.assertIn('class="tc tc-up"', up)
        self.assertIn("▲", up)
        self.assertIn("tc-old", up)
        self.assertIn('class="tc tc-down"', down)
        self.assertIn("▼", down)
        self.assertEqual(down, '<del class="tc tc-old"><span class="sr-only">was </span>946</del> '
                               '<span class="nw"><ins class="tc tc-down"><span class="sr-only">now </span>468</ins>'
                               '<span class="tc-arrow" aria-hidden="true">▼</span></span>')

    def test_value_appeared(self):
        self.assertEqual(num_change("", "10", fmt),
                         '<ins class="tc tc-added"><span class="sr-only">added </span>10</ins>')

    def test_value_gone(self):
        self.assertIn('class="tc tc-del"', num_change("10", "", fmt))

    def test_zero_is_a_value(self):
        out = num_change("0", "5", fmt)
        self.assertIn("tc-up", out)
        self.assertNotIn("tc-added", out)

    def test_format_only_is_unchanged(self):
        self.assertNotIn("<del", num_change("-12611", "-12611.0", fmt, "- 12 611", "-12611"))
        self.assertEqual(num_change("12", "12.0", fmt), "12.0")

    def test_non_numeric_text_target(self):
        out = num_change("", "", fmt, "не ниже 75 %", "не ниже 80 %")
        self.assertIn("tc-old", out)
        self.assertIn("tc-text", out)
        self.assertNotIn("▲", out)

    def test_both_empty(self):
        self.assertEqual(num_change("", "", fmt), "")


class AnchorTest(unittest.TestCase):
    def test_anchor_id(self):
        self.assertEqual(anchor_id("FY", "G04.KR2"), "it-FY-G04_KR2")
        self.assertEqual(anchor_id("Q1", "UNIT-DEMO0001:acc"), "it-Q1-UNIT-DEMO0001_acc")


if __name__ == "__main__":
    unittest.main()


class NoClashWithAppClassesTest(unittest.TestCase):
    def test_track_change_classes_are_not_the_import_page_ones(self):
        # The app's import page wraps a change line in .chg; the marks inside it are the
        # shared del.tc / ins.tc, defined once in the app stylesheet the kit inlines.
        import os
        from shared import goalz_css
        app = goalz_css()
        self.assertIn("del.tc {", app)
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                               "views", "changes.css"), encoding="utf-8") as f:
            self.assertNotIn("del.tc {", f.read())
        out = num_change("1", "2", fmt) + text_diff("a b", "a c")
        self.assertNotIn('class="chg', out)
