"""One glyph, one meaning; per-band semaforo shapes; no inner scroll, small text or side stripes."""
from __future__ import annotations

import os
import re
import unittest
from decimal import Decimal

from helpers import ROOT
from pages.symbols import BAND_SHAPE, CHANGE_ARROW, STATE_MARK, legend_html
from shared import load_scoring

CSS_FILES = [os.path.join(ROOT, "views", n) for n in ("workbook.css", "pages.css", "changes.css")]


def css_rules(text):
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", text):
        yield m.group(1).strip(), m.group(2)


class SymbolsTest(unittest.TestCase):
    def test_registry(self):
        self.assertEqual(BAND_SHAPE, {"green": "★", "grey": "●", "orange": "◆", "red": "■"})
        self.assertEqual(STATE_MARK, {"ok": "✓", "partial": "◐", "missing": "✗", "none": "○"})
        self.assertEqual(CHANGE_ARROW, {"up": "▲", "down": "▼"})
        self.assertEqual(len(set(BAND_SHAPE.values())), 4)

    def test_every_band_has_its_own_shape(self):
        import render
        S = load_scoring()
        got = {}
        for att in ("1.20", "1.00", "0.90", "0.50"):
            html = render._badge(Decimal(att), S)
            got[S.semaforo_color(Decimal(att))] = html
        for color, shape in BAND_SHAPE.items():
            self.assertIn(">%s<" % shape, got[color], color)
            for other, s in BAND_SHAPE.items():
                if other != color:
                    self.assertNotIn(">%s<" % s, got[color])

    def test_num_change_uses_arrows_not_band_shapes(self):
        from pages.diff import num_change
        up, down = num_change("9.1", "9.5", str), num_change("10.1", "9.8", str)
        self.assertIn("▲", up)
        self.assertIn("▼", down)
        for s in (up, down):
            self.assertNotIn("★", s)
            self.assertNotIn("■", s)
            self.assertIn('<span class="sr-only">was </span>', s)
            self.assertIn('<span class="sr-only">now </span>', s)
        for s in (num_change("9.1", "9.1", str), num_change("", "9.5", str)):
            self.assertNotIn("▲", s)
            self.assertNotIn("▼", s)

    def test_legend(self):
        body = ('<span class="pg-band band-red">■</span> <del class="tc tc-old">a</del> '
                '<tr class="row-new"> <div class="iss iss-problem">⚑ x</div> ⚠ ✓')
        text = legend_html(body)
        self.assertTrue(text.startswith('<footer class="pg-legend" id="legend"'))
        for glyph in ("★", "●", "◆", "■", "▲", "▼", "⚠", "✓", "◐", "✗", "○", "⚑", "\U0001F4AC"):
            self.assertIn(glyph, text)
        for sample in ('class="tc tc-del"', 'class="tc tc-up"', 'class="tc tc-down"', 'class="tc tc-added"',
                       "lg-row-new", "lg-row-removed", "lg-row-moved-from", "lg-row-moved-to", "badge-new", "badge-removed"):
            self.assertIn(sample, text)

    def test_legend_shows_only_what_the_page_has(self):
        text = legend_html('<span class="pg-band band-red">■</span> ✓')
        self.assertIn("★", text)
        self.assertNotIn('class="tc', text)
        self.assertNotIn("lg-row-new", text)
        self.assertNotIn("\U0001F4AC", text)
        self.assertEqual(legend_html(""), "")

    def test_pages_end_with_the_legend_and_link_to_it(self):
        import render
        from demo import chain_workbook
        from fixtures_kit import Folder
        f = Folder()
        f.setUp()
        try:
            path = chain_workbook(f.path("Test_2026.xlsx"))
            text = render.render_compare(path, "P1", "P2")
            self.assertIn('href="#legend"', text)
            foot = text[text.index('<footer class="pg-legend"'):]
            for grp in ("Changes between versions", "Whole rows"):
                self.assertIn(grp, foot)
        finally:
            f.tearDown()

    def test_no_hardcoded_glyphs_outside_registry(self):
        skip = {os.path.join(ROOT, "pages", "symbols.py")}
        for dirpath, dirnames, filenames in os.walk(ROOT):
            rel = os.path.relpath(dirpath, ROOT).split(os.sep)[0]
            if rel in ("tests", "vendor", "examples") or rel.startswith("."):
                continue
            for name in filenames:
                path = os.path.join(dirpath, name)
                if not name.endswith(".py") or path in skip:
                    continue
                text = open(path, encoding="utf-8").read()
                for glyph in ("▲", "▼", "★", "■", "↑", "⚑", "\U0001F4AC", "<svg", "viewBox"):
                    self.assertNotIn(glyph, text, "%s types %s; take it from pages/symbols.py" % (os.path.relpath(path, ROOT), glyph))

    def test_glyphs_are_text_not_emoji(self):
        for value in list(BAND_SHAPE.values()) + list(CHANGE_ARROW.values()):
            self.assertNotIn("\ufe0f", value)
        self.assertEqual(BAND_SHAPE["green"], "\u2605")
        self.assertEqual(BAND_SHAPE["red"], "\u25a0")

    def test_css_no_inner_scroll_small_text_or_stripes(self):
        for path in CSS_FILES:
            text = open(path, encoding="utf-8").read()
            for sel, decl in css_rules(text):
                if re.search(r"overflow(-x|-y)?\s*:\s*(auto|scroll)", decl):
                    self.assertRegex(sel, r"^(html|body)(\s*,\s*(html|body))*$", "%s: inner scroll in %s" % (os.path.basename(path), sel))
                for m in re.finditer(r"font-size\s*:\s*(\d+(\.\d+)?)px", decl):
                    self.assertGreaterEqual(float(m.group(1)), 11, "%s: %s font-size %spx" % (os.path.basename(path), sel, m.group(1)))
                for m in re.finditer(r"border-(left|right)\s*:\s*(\d+(\.\d+)?)px", decl):
                    self.assertLessEqual(float(m.group(2)), 1, "%s: %s side stripe" % (os.path.basename(path), sel))
                self.assertNotRegex(decl, r"max-height\s*:", "%s: %s capped height" % (os.path.basename(path), sel))
                self.assertNotRegex(decl, r"inset\s+\d+px\s+0\s+0", "%s: %s inset stripe" % (os.path.basename(path), sel))


if __name__ == "__main__":
    unittest.main()
