"""check.py rules, including provenance against source files."""
from __future__ import annotations

import os
import unittest

from helpers import TmpDir, create, it_row, item, iteration_text, p1_sections, p2_sections, plan
from append import append
from check import numbers_in, run_checks, write_checks
from workbook import Workbook
from xlsx import Sheet, write_workbook


def rules(wb_path, sources=None):
    return [(f.rule, f.item_id) for f in run_checks(Workbook.load(wb_path), sources)]


class CheckTest(TmpDir, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.new()

    def _p1(self, s):
        self.assertEqual(append(self.wb, iteration_text(s)), [])

    def test_weights_of_total_fraction(self):
        s = p1_sections()
        s["Plan"][0]["weight"] = "0.6"
        self._p1(s)
        self.assertIn(("weights_sum", ""), rules(self.wb))

    def test_weights_ok_and_tolerance(self):
        s = p1_sections(weight_scale="percent")
        s["Plan"][0]["weight"], s["Plan"][1]["weight"] = "69.99", "30"
        self._p1(s)
        self.assertNotIn("weights_sum", [r for r, _ in rules(self.wb)])

    def test_weights_within_objective(self):
        s = p1_sections(weight_basis="mixed")
        s["Plan"] += [plan("P1", "G01", weight="1")]
        s["Plan"][0]["weight"], s["Plan"][1]["weight"] = "0.6", "0.3"
        self._p1(s)
        self.assertIn(("weights_sum", "G01"), rules(self.wb))

    def test_target_text_mismatch(self):
        s = p1_sections()
        s["Plan"][0].update(target_value="4.19", target_text="4,19 млн чел.")
        s["Plan"][1].update(target_value="4.2", target_text="4,19 млн чел.")
        s["Items"].append(item("P1", "G01.KR3"))
        s["Plan"].append(plan("P1", "G01.KR3", target="1", target_text="ТОП-1"))
        self._p1(s)
        found = [i for r, i in rules(self.wb) if r == "target_text_mismatch"]
        self.assertEqual(found, ["G01.KR2"])

    def test_numbers_in_text(self):
        self.assertEqual(numbers_in("5,5% в Q4 2026"), [5.5, 2026.0])
        self.assertEqual(numbers_in("ТОП-1"), [])
        self.assertEqual(numbers_in("-10% YoY; 12 000 000 шт."), [-10.0, 12000000.0])

    def test_objective_summary_mismatch(self):
        s = p1_sections()
        s["Plan"][0]["target"] = s["Plan"][0]["target_value"] = "12"
        s["Plan"][1]["target_value"] = "9.0"
        s["Plan"].append(plan("P1", "G01", target_text="1) Продажи: 12 млн шт.\n2) MAU: 9,1"))
        self._p1(s)
        self.assertEqual([i for r, i in rules(self.wb) if r == "objective_summary_mismatch"], ["G01.KR2"])

    def test_source_problem_surfaced(self):
        s = p1_sections()
        s["Plan"][0]["source_problem"] = "formula error #REF!"
        self._p1(s)
        self.assertIn(("source_problem", "G01.KR1"), rules(self.wb))

    def test_hand_edit_reported_not_fatal(self):
        self._p1(p1_sections())
        wb = Workbook.load(self.wb)
        wb.rows("Items")[1]["direction"] = "sideways"
        wb.rows("Items")[2]["kind"] = "kr"
        wb.rows("Items")[2]["parent_id"] = "G09"
        del wb.rows("Plan")[0]
        wb.rows("Plan")[0]["weight"] = "lots"
        wb.save(self.wb)
        found = {f.rule for f in write_checks(self.wb)}
        self.assertTrue({"bad_code", "kr_without_parent", "weights_sum"} <= found or {"bad_code", "kr_without_parent"} <= found, found)
        self.assertEqual(append(self.wb, "[Issues]\nissue_id,raised_in,scope,category,text\nI01,P1,set,other,x\n"), [])
        self.assertEqual(append(self.wb, iteration_text(p2_sections())), [])

    def test_checks_sheet_rewritten_not_appended(self):
        s = p1_sections()
        s["Plan"][0]["weight"] = "0.6"
        self._p1(s)
        n1 = len(write_checks(self.wb))
        write_checks(self.wb)
        self.assertEqual(len(Workbook.load(self.wb).rows("Checks")), n1)

    def test_provisional(self):
        self._p1(p1_sections())
        append(self.wb, iteration_text({"Iterations": [it_row("F1", "fact")],
                                        "Facts": [{"iteration_id": "F1", "item_id": "G01.KR1", "period": "FY", "fact_value": "1", "source": "synthetic"}]}))
        self.assertIn(("provisional", ""), rules(self.wb))

    def test_provenance(self):
        src = os.path.join(self.dir, "sources")
        os.makedirs(src)
        write_workbook(os.path.join(src, "card.xlsx"), [Sheet("Карта", ["h"], [["x"]] * 19 + [["KR-1.1", "12", "текст 4,5"]] + [["other", "77"]], all_numeric=True)])
        s = p1_sections()
        s["Plan"][0].update(target_value="12", target_text="12", source="card.xlsx › Карта › 21")
        s["Plan"][1].update(target_value="77", target_text="77", source="card.xlsx › Карта › 21")
        s["Plan"][0]["weight"] = "4.5"  # in the row's text cell only as part of "текст 4,5" → found
        s["Items"].append(item("P1", "G01.KR3"))
        s["Plan"].append(plan("P1", "G01.KR3", target="999", source="card.xlsx › Карта › 21"))
        self._p1(s)
        found = [(r, i) for r, i in rules(self.wb, src) if r.startswith("value_")]
        self.assertIn(("value_not_at_source", "G01.KR2"), found)
        self.assertIn(("value_not_in_source", "G01.KR3"), found)
        self.assertNotIn("G01.KR1", [i for _, i in found])
        # a weight that is not in the source is caught too
        msgs = [f.message for f in run_checks(Workbook.load(self.wb), src) if f.item_id == "G01.KR2"]
        self.assertTrue(any("weight 0.3" in m for m in msgs), msgs)

    def test_provenance_missing_source_file(self):
        self._p1(p1_sections())
        found = [r for r, _ in rules(self.wb, os.path.join(self.dir, "nowhere"))]
        self.assertEqual(found.count("source_unavailable"), 1)

    def test_source_unavailable_message_is_relative(self):
        self._p1(p1_sections())
        write_checks(self.wb)
        msgs = [r["message"] for r in Workbook.load(self.wb).rows("Checks")]
        found = [m for m in msgs if "not found in" in m]
        self.assertTrue(found, msgs)
        for m in msgs:
            self.assertNotIn(self.dir, m)
            self.assertNotIn(os.sep + "sources", m)
            self.assertNotIn(os.path.realpath(self.dir), m)
        self.assertTrue(any("not found in sources" in m for m in found), found)

    # ------------------------------------------------------------ format 2 rules

    def _rules_after(self, edit):
        wb = Workbook.load(self.wb)
        edit(wb)
        wb.save(self.wb)
        return [(f.rule, f.item_id) for f in write_checks(self.wb)]

    def _set_it(self, wb, iid, **kw):
        for r in wb.rows("Iterations"):
            if r["iteration_id"] == iid:
                r.update(kw)

    def test_stage_signed_mismatch(self):
        self._p1(p1_sections())
        bad = self._rules_after(lambda wb: self._set_it(wb, "P1", stage="signed", signed="no"))
        self.assertIn("stage_signed_mismatch", [r for r, _ in bad])
        good = self._rules_after(lambda wb: self._set_it(wb, "P1", stage="signed", signed="yes"))
        self.assertNotIn("stage_signed_mismatch", [r for r, _ in good])
        good = self._rules_after(lambda wb: self._set_it(wb, "P1", stage="returned", signed="no"))
        self.assertNotIn("stage_signed_mismatch", [r for r, _ in good])

    def _with_fact(self, **kw):
        self._p1(p1_sections())
        f = {"iteration_id": "F1", "item_id": "G01.KR1", "period": "FY", "fact_value": "3", "source": "synthetic"}
        f.update(kw)
        self.assertEqual(append(self.wb, iteration_text({"Iterations": [it_row("F1", "fact")], "Facts": [f]})), [])

    def test_agreed_without_reason(self):
        self._with_fact(agreed_attainment="100")
        self.assertIn(("agreed_without_reason", "G01.KR1"), rules(self.wb))

    def test_agreed_with_reason_ok(self):
        self._with_fact(agreed_attainment="100", agreed_reason="committee decision 4")
        self.assertNotIn("agreed_without_reason", [r for r, _ in rules(self.wb)])

    def test_received_before_document(self):
        self._p1(p1_sections(source_date="2026-02-10", received_date="2026-02-01"))
        self.assertIn(("received_before_document", ""), rules(self.wb))

    def test_received_after_document_ok(self):
        self._p1(p1_sections(source_date="2026-02-10", received_date="2026-02-12"))
        self.assertNotIn("received_before_document", [r for r, _ in rules(self.wb)])

    def _prev_year(self, ids):
        prev = os.path.join(self.dir, "Test_2025.xlsx")
        create(prev, "Test", 2025)
        s = p1_sections()
        s["Items"] = [r for r in s["Items"] if r["item_id"] in ids or r["kind"] == "objective"]
        s["Plan"] = [p for p in s["Plan"] if p["item_id"] in ids]
        self.assertEqual(append(prev, iteration_text(s)), [])

    def test_prev_year_item_unknown(self):
        s = p1_sections()
        s["Items"][1]["prev_year_item"] = "G01.KR1"
        s["Items"][2]["prev_year_item"] = "G01.KR7"
        self._p1(s)
        self.assertNotIn("prev_year_item_unknown", [r for r, _ in rules(self.wb)])  # no last-year workbook: skipped
        self._prev_year({"G01.KR1"})
        found = [(f.rule, f.item_id) for f in write_checks(self.wb)]
        self.assertIn(("prev_year_item_unknown", "G01.KR2"), found)
        self.assertNotIn(("prev_year_item_unknown", "G01.KR1"), found)

    def _about(self, **kw):
        wb = Workbook.load(self.wb)
        wb.add_rows("About", [{"key": k, "value": v} for k, v in kw.items()])
        wb.save(self.wb)

    def test_bad_due_days(self):
        self._p1(p1_sections())
        self._about(results_due_days="400")
        self.assertIn(("bad_due_days", ""), rules(self.wb))

    def test_due_days_ok(self):
        self._p1(p1_sections())
        self._about(results_due_days="30")
        self.assertNotIn("bad_due_days", [r for r, _ in rules(self.wb)])


if __name__ == "__main__":
    unittest.main()
