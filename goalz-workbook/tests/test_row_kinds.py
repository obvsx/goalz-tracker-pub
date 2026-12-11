"""Whole-row change kinds on the compare page and the Goals tab: NEW, REMOVED, moved from / to."""
from __future__ import annotations

import re
import unittest

from demo import append, chain_workbook, it_row, item, iteration_text, ok, plan, same
from fixtures_kit import Folder
from new_workbook import create
from pages.product import render_product
from pages.shell import kit_css

import render


def rows(text, cls):
    return re.findall(r'<tr class="[^"]*\b%s\b[^"]*"[^>]*>.*?</tr>' % cls, text, re.S)


def links_resolve(test, text):
    hrefs = set(re.findall(r'href="#(it-[^"]+)"', text))
    ids = set(re.findall(r'id="(it-[^"]+)"', text))
    test.assertTrue(hrefs, "no move links")
    test.assertEqual(hrefs - ids, set())


def removed_objective_workbook(path):
    """P1: G01 + G01.KR1, G02 + G02.KR1. P2: G02 removed, its KR moved to G01.KR2."""
    create(path, "Test", 2026)
    p1 = [item("P1", "G01", name="One"), item("P1", "G01.KR1", name="Sales"),
          item("P1", "G02", name="Two"), item("P1", "G02.KR1", name="Retention")]
    ok(append(path, iteration_text({"Iterations": [it_row("P1", signed="yes", signed_date="2026-02-14")], "Items": p1,
                                    "Plan": [plan("P1", "G01.KR1", weight="0.5", target="14"),
                                             plan("P1", "G02.KR1", weight="0.5", target="78")]})))
    p2 = [same("P2", item("P1", "G01", name="One")), same("P2", item("P1", "G01.KR1", name="Sales")),
          dict(item("P2", "G02", name="Two"), change_kind="removed", match_basis="same_name", confidence="high"),
          dict(item("P2", "G01.KR2", name="Retention"), change_kind="moved", came_from="G02.KR1",
               match_basis="same_name", confidence="high")]
    ok(append(path, iteration_text({"Iterations": [it_row("P2", based_on="P1")], "Items": p2,
                                    "Plan": [plan("P2", "G01.KR1", weight="0.5", target="14"),
                                             plan("P2", "G01.KR2", weight="0.5", target="78")]})))
    return path


class CompareRowKindsTest(Folder, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.wb_path = chain_workbook(self.path("Test_2026.xlsx"))
        self.text = render.render_compare(self.wb_path, "P1", "P2")

    def test_moved_rows(self):
        frm, to = rows(self.text, "row-moved-from"), rows(self.text, "row-moved-to")
        self.assertTrue(any("G02.KR3" in r and 'aria-label="moved to G04.KR4"' in r for r in frm))
        self.assertTrue(any("G04.KR4" in r and 'aria-label="moved from G02.KR3"' in r for r in to))
        self.assertTrue(any("G01.KR1" in r and 'aria-label="split into ' in r for r in frm))

    def test_moved_rows_show_an_icon_not_words(self):
        from pages.symbols import MOVED_ICON_SVG
        for r in rows(self.text, "row-moved-from") + rows(self.text, "row-moved-to"):
            visible = re.sub(r'<[^>]+>', " ", re.sub(r'<span class="sr-only">.*?</span>', "", r))
            for words in ("moved to", "moved from", "split into", "split from", "merged into", "merged from"):
                self.assertNotIn(words, visible)
            cell = re.search(r'<td class="left metric-name">(.*?)</td>', r, re.S).group(1)
            self.assertTrue(cell.startswith('<a class="mv-icon" href="#it-'), cell[:80])
            self.assertIn(MOVED_ICON_SVG, cell)

    def test_row_badges_sit_where_the_icon_sits(self):
        path = self.path("Badge_2026.xlsx")
        create(path, "Badge", 2026)
        p1 = [item("P1", "G01", name="One"), item("P1", "G01.KR1", name="Sales"), item("P1", "G01.KR2", name="Churn")]
        ok(append(path, iteration_text({"Iterations": [it_row("P1")], "Items": p1,
                                        "Plan": [plan("P1", "G01.KR1", weight="0.5", target="14"),
                                                 plan("P1", "G01.KR2", weight="0.5", target="3")]})))
        p2 = [same("P2", item("P1", "G01", name="One")), same("P2", item("P1", "G01.KR1", name="Sales")),
              dict(item("P2", "G01.KR2", name="Churn"), change_kind="removed", match_basis="same_name", confidence="high"),
              dict(item("P2", "G01.KR3", name="NPS"), change_kind="new")]
        ok(append(path, iteration_text({"Iterations": [it_row("P2", based_on="P1")], "Items": p2,
                                        "Plan": [plan("P2", "G01.KR1", weight="0.5", target="14"),
                                                 plan("P2", "G01.KR3", weight="0.5", target="40")]})))
        text = render.render_compare(path, "P1", "P2")
        for kind, word in (("row-new", "NEW"), ("row-removed", "REMOVED")):
            found = rows(text, kind)
            self.assertTrue(found, kind)
            for r in found:
                cell = re.search(r'<td class="left metric-name">(.*?)</td>', r, re.S).group(1)
                self.assertTrue(cell.startswith('<span class="badge badge-%s">%s</span><span class="num wb-id">' % (
                    word.lower(), word)), cell[:90])

    def test_move_links_resolve(self):
        links_resolve(self, self.text)

    def test_moved_from_removed_objective(self):
        path = removed_objective_workbook(self.path("Gone_2026.xlsx"))
        text = render.render_compare(path, "P1", "P2")
        self.assertTrue(any("G02.KR1" in r for r in rows(text, "row-moved-from")))
        links_resolve(self, text)


class GoalsTabRowKindsTest(Folder, unittest.TestCase):
    def test_goals_tab_moves(self):
        text = render_product(chain_workbook(self.path("Test_2026.xlsx")))
        self.assertTrue(any("G02.KR3" in r for r in rows(text, "row-moved-from")))
        self.assertTrue(any("G04.KR4" in r for r in rows(text, "row-moved-to")))
        links_resolve(self, text)

    def test_goals_tab_removed_objective(self):
        text = render_product(removed_objective_workbook(self.path("Gone_2026.xlsx")))
        self.assertTrue(any("G02.KR1" in r for r in rows(text, "row-moved-from")))
        links_resolve(self, text)


class FinalOnlyTest(unittest.TestCase):
    def test_final_only_hides_all_change_marks(self):
        css = kit_css()
        for prefix in ("body.final-only", "body.pg-shell:not(.st-changes)"):
            for sel in ("del.tc", ".tc-arrow", "tr.row-removed", "tr.row-moved-from", ".badge", ".mv-icon"):
                self.assertIn("%s %s" % (prefix, sel), css)
            for sel in ("ins.tc", "tr.row-new > td", "tr.row-moved-to > td"):
                self.assertIn("%s %s" % (prefix, sel), css)


if __name__ == "__main__":
    unittest.main()


class DeadMoveLinksTest(unittest.TestCase):
    def test_icon_without_target_is_no_link(self):
        from pages import diff as D
        html = ('<table><tr id="it-FY-A"><td><a class="mv-icon" href="#it-FY-A" aria-label="moved to A" title="moved to A">'
                '<svg></svg></a><a class="mv-icon" href="#it-FY-B" aria-label="moved to B" title="moved to B"><svg></svg></a>'
                '</td></tr></table>')
        out = D.drop_dead_links(html)
        self.assertIn('href="#it-FY-A"', out)
        self.assertNotIn('href="#it-FY-B"', out)
        self.assertIn('<span class="mv-icon" role="img" aria-label="moved to B" title="moved to B"><svg></svg></span>', out)
