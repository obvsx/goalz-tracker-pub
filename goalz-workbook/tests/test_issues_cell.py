"""The Issues column: data problems to check, then reviewer remarks."""
from __future__ import annotations

import re
import unittest

import helpers  # noqa: F401
from demo import chain_workbook
from fixtures_kit import Folder
from pages.issues import issues_cell
from pages.product import render_product
from pages.symbols import DATA_PROBLEM, REMARK
from workbook import Workbook

import render

USER_EXAMPLE = "name: паспорт метрик says Целевое состояние (ORG-DEMO0001:acc); unit: Карта says %, паспорт метрик says оценка"


def word(iss):
    return iss.get("verdict_word", "open")


class IssuesCellTest(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(issues_cell([], [], [], word), "")

    def test_problem_parts_become_numbered_icons(self):
        out = issues_cell([USER_EXAMPLE], [], [], word, uid="iss-FY-K04")
        self.assertIn('aria-describedby="iss-FY-K04-1" aria-label="data problem 1: name">%s 1</button>' % DATA_PROBLEM, out)
        self.assertIn('aria-describedby="iss-FY-K04-2" aria-label="data problem 2: unit">%s 2</button>' % DATA_PROBLEM, out)
        self.assertIn('<span class="iss-pop" id="iss-FY-K04-2" role="tooltip">'
                      'unit: Карта says %, паспорт метрик says оценка</span>', out)
        self.assertIn('</span><span class="iss-sep">,</span><span class="iss-wrap">', out)  # "⚑ 1, ⚑ 2"
        self.assertIn('<p>%s 2. unit: Карта says %%, паспорт метрик says оценка</p>' % DATA_PROBLEM, out)  # on paper

    def test_no_prefix_is_source(self):
        self.assertIn('aria-label="data problem 1: source">%s 1</button>' % DATA_PROBLEM,
                      issues_cell(["RUN KPI has no target"], [], [], word))

    def test_order_and_verdict(self):
        out = issues_cell(["unit mismatch"], [{"rule": "target_text_mismatch", "message": "Q4 '- 12 611' vs -12611"}],
                          [{"issue_id": "I3", "category": "target", "text": "Why lower?", "verdict_word": "fixed",
                            "evidence": "P2 row 12"}], word)
        self.assertLess(out.index(DATA_PROBLEM), out.index(REMARK))
        self.assertIn('aria-label="data problem 2: target text">%s 2</button>' % DATA_PROBLEM, out)
        self.assertIn(">target_text_mismatch: Q4 &#x27;- 12 611&#x27; vs -12611</span>", out)
        self.assertIn('class="iss iss-remark iss-v-fixed"', out)
        self.assertIn('aria-label="remark 3: target · fixed">%s 3</button>' % REMARK, out)
        self.assertIn(">I3 · fixed — Why lower? (evidence: P2 row 12)</span>", out)

    def test_objective_prefix(self):
        self.assertIn(">%s G01·1</button>" % DATA_PROBLEM, issues_cell(["weight: card 0.4"], [], [], word, prefix="G01"))

    def test_repeated_labels_merge_into_one_badge(self):
        out = issues_cell(["RUN KPI has no target", "Period not stated"], [], [], word, uid="u")
        self.assertEqual(out.count("<button"), 1)
        self.assertIn('id="u-1" role="tooltip">RUN KPI has no target\nPeriod not stated</span>', out)

    def test_source_problem_finding_not_repeated(self):
        out = issues_cell(["unit: Карта says %"], [{"rule": "source_problem", "message": "Items: unit: Карта says %"}], [], word)
        self.assertEqual(out.count("<button"), 1)


class IssuesOnPagesTest(Folder, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.wb_path = chain_workbook(self.path("Test_2026.xlsx"))

    def test_compare_page(self):
        text = render.render_compare(self.wb_path, "P1", "P2")
        self.assertNotIn('class="wb-sp"', text)
        strip = re.search(r'<(details|div) class="wb-checks.*?</(details|div)>', text, re.S).group(0)
        a_findings = [f for f in Workbook.load(self.wb_path).rows("Checks") if f.get("iteration_id") == "P1"]
        for f in a_findings:
            self.assertNotIn(f["message"], strip)

    def test_goals_tab_has_issues_column(self):
        text = render_product(self.wb_path)
        self.assertIn('<th class="left pg-iss-col">Issues</th>', text)


if __name__ == "__main__":
    unittest.main()
