"""append.py: validation, parts, versioning, plan in force, issue capture."""
from __future__ import annotations

import os
import subprocess
import sys
import unittest

from helpers import ROOT, TmpDir, it_row, item, iteration_text, p1_sections, p2_sections, plan
from append import append, append_part, changed_fields, commit, draft_path
from workbook import PlanRef, Workbook


def find(wb_path, iid, item_id):
    return [r for r in Workbook.load(wb_path).items(iid) if r["item_id"] == item_id][0]


class AppendTest(TmpDir, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.new()
        self.p1 = iteration_text(p1_sections())

    def test_valid_p1_appends(self):
        self.assertEqual(append(self.wb, self.p1), [])
        self.assertEqual(len(Workbook.load(self.wb).rows("Items")), 3)

    def test_duplicate_iteration_rejected_file_unchanged(self):
        append(self.wb, self.p1)
        before = open(self.wb, "rb").read()
        errs = append(self.wb, self.p1)
        self.assertTrue(any("already" in e for e in errs), errs)
        self.assertEqual(open(self.wb, "rb").read(), before)

    def test_iteration_number_must_be_next(self):
        s = p1_sections()
        s["Iterations"][0]["iteration_id"] = "P2"
        for r in s["Items"] + s["Plan"]:
            r["iteration_id"] = "P2"
        self.assertTrue(any("next P iteration is P1" in e for e in append(self.wb, iteration_text(s))))

    def test_all_errors_collected_with_lines(self):
        text = ("[Iterations]\niteration_id,type,scope,form,origin,signed\nP1,plan,FY,other,harness,no\n\n"
                "[Items]\niteration_id,item_id,kind,parent_id,direction,source\n"
                "P1,G01,objective,,sideways,s\nP1,G02.KR1,kr,G02,,s\n")
        errs = append(self.wb, text)
        self.assertTrue(any(e.startswith("line 7 [Items] direction") for e in errs), errs)
        self.assertTrue(any(e.startswith("line 8 [Items]") for e in errs), errs)

    def test_kind_must_match_id(self):
        s = p1_sections()
        s["Items"][1]["kind"] = "kpi"
        self.assertTrue(any("must be kind kr" in e for e in append(self.wb, iteration_text(s))))

    def test_plan_row_for_unknown_item(self):
        s = p1_sections()
        s["Plan"].append(plan("P1", "G05.KR1", weight="0.1"))
        self.assertTrue(any("G05.KR1 has no" in e for e in append(self.wb, iteration_text(s))))

    def test_facts_in_plan_iteration_rejected(self):
        s = p1_sections()
        s["Facts"] = [{"iteration_id": "P1", "item_id": "G01.KR1", "period": "FY", "fact_value": "3", "source": "x"}]
        self.assertTrue(any("[Facts] not allowed" in e for e in append(self.wb, iteration_text(s))))

    def test_settings_validated_by_key(self):
        s = p1_sections()
        s["Settings"] = [{"key": "cap", "value": "140%", "set_in": "P1"}, {"key": "grades", "value": "A:125-150;B:111-124,9", "set_in": "P1"},
                         {"key": "formula", "value": "magic", "set_in": "P1"}]
        errs = append(self.wb, iteration_text(s))
        self.assertEqual(len(errs), 1, errs)
        self.assertIn("magic", errs[0])

    def test_issue_capture_and_check_needs_evidence(self):
        append(self.wb, self.p1)
        self.assertEqual(append(self.wb, "[Issues]\nissue_id,raised_in,scope,category,text\nI01,P1,G01.KR1,ambition,too low\n"), [])
        self.assertTrue(append(self.wb, "[Issues]\nissue_id,raised_in,scope,category,text\nI01,P1,set,other,again\n"))
        s = p2_sections()
        s["Issue checks"] = [{"issue_id": "I01", "checked_in": "P2", "verdict": "fixed", "confidence": "high"}]
        self.assertTrue(any("evidence" in e for e in append(self.wb, iteration_text(s))))
        s["Issue checks"][0]["evidence"] = "G01.KR1 FY target_value 4 → 6"
        self.assertEqual(append(self.wb, iteration_text(s)), [])

    def test_cli_stdin_markers(self):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "append.py"), self.wb, "-"],
                           input="here you go\n=== BEGIN ===\n%s=== END ===\n" % self.p1, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("appended P1: 3 items, 2 plan rows", r.stdout)

    def test_cli_failure_exit_1(self):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "append.py"), self.wb, "-"], input="no markers", capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)

    def test_parts_commit(self):
        s = p1_sections()
        self.assertEqual(append_part(self.wb, iteration_text({"Iterations": s["Iterations"]})), [])
        self.assertEqual(append_part(self.wb, iteration_text({"Items": s["Items"][:2], "Plan": s["Plan"][:1]})), [])
        self.assertEqual(append_part(self.wb, iteration_text({"Items": s["Items"][2:], "Plan": s["Plan"][1:]})), [])
        self.assertEqual(commit(self.wb), [])
        self.assertFalse(os.path.exists(draft_path(self.wb)))
        self.assertEqual(len(Workbook.load(self.wb).plan("P1")), 2)

    def test_part_repeating_iterations_rejected(self):
        s = p1_sections()
        append_part(self.wb, iteration_text({"Iterations": s["Iterations"]}))
        self.assertTrue(append_part(self.wb, iteration_text({"Iterations": s["Iterations"]})))

    def test_failed_commit_keeps_draft(self):
        s = p1_sections()
        s["Items"][0]["kind"] = "kr"
        append_part(self.wb, iteration_text(s))
        self.assertTrue(commit(self.wb))
        self.assertTrue(os.path.exists(draft_path(self.wb)))


class VersioningTest(TmpDir, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.new()
        self.assertEqual(append(self.wb, iteration_text(p1_sections(signed="yes"))), [])

    def test_same_with_target_change_becomes_changed(self):
        s = p2_sections()
        s["Plan"][0]["target_value"] = s["Plan"][0]["target_text"] = "6"
        self.assertEqual(append(self.wb, iteration_text(s)), [])
        row = find(self.wb, "P2", "G01.KR1")
        self.assertEqual((row["change_kind"], row["changed_fields"]), ("changed", "target_value;target_text"))

    def test_changed_without_diff_becomes_same(self):
        s = p2_sections()
        s["Items"][2]["change_kind"] = "changed"
        s["Plan"][1]["target_value"] = "9.0"  # numerically equal
        self.assertEqual(append(self.wb, iteration_text(s)), [])
        self.assertEqual(find(self.wb, "P2", "G01.KR2")["change_kind"], "same")

    def test_missing_item_is_error(self):
        s = p2_sections()
        del s["Items"][2]
        del s["Plan"][1]
        self.assertTrue(any("G01.KR2 missing" in e for e in append(self.wb, iteration_text(s))))

    def test_removed_row_must_be_identity_only(self):
        s = p2_sections()
        s["Items"][2].update(change_kind="removed", unit="млн")
        del s["Plan"][1]
        self.assertTrue(any("unit" in e and "removed" in e for e in append(self.wb, iteration_text(s))))
        s["Items"][2]["unit"] = ""
        self.assertEqual(append(self.wb, iteration_text(s)), [])

    def test_new_cannot_reuse_retired_id(self):
        s = p2_sections()
        s["Items"][2].update(change_kind="removed")
        for k in ("unit",):
            s["Items"][2][k] = ""
        del s["Plan"][1]
        self.assertEqual(append(self.wb, iteration_text(s)), [])
        s3 = p2_sections()
        for r in s3["Items"] + s3["Plan"]:
            r["iteration_id"] = "P3"
        s3["Iterations"] = [it_row("P3", based_on="P2")]
        s3["Items"][2].update(change_kind="new", match_basis="", confidence="")
        self.assertTrue(any("used before" in e for e in append(self.wb, iteration_text(s3))))

    def test_split_and_merge_came_from(self):
        s = p2_sections()
        s["Items"][2] = item("P2", "G01.KR3", change_kind="split", came_from="G01.KR2", match_basis="similar_meaning", confidence="low")
        s["Items"].append(item("P2", "G01.KR4", change_kind="split", came_from="G01.KR2;G01.KR1", match_basis="similar_meaning", confidence="low"))
        s["Plan"] = [plan("P2", "G01.KR1", weight="0.7"), plan("P2", "G01.KR3", weight="0.15"), plan("P2", "G01.KR4", weight="0.15")]
        errs = append(self.wb, iteration_text(s))
        self.assertTrue(any("split needs exactly one" in e for e in errs), errs)
        s["Items"][3].update(change_kind="merged")
        self.assertEqual(append(self.wb, iteration_text(s)), [])

    def test_moved_requires_parent_change(self):
        s = p2_sections()
        s["Items"].append(item("P2", "G02", match_basis="", confidence="", change_kind="new", name="Goal two"))
        s["Items"][2] = item("P2", "G01.KR3", change_kind="moved", came_from="G01.KR2", match_basis="same_name", confidence="high", name="MAU")
        s["Plan"][1]["item_id"] = "G01.KR3"
        self.assertTrue(any("parent did not change" in e for e in append(self.wb, iteration_text(s))))
        s["Items"][2] = item("P2", "G02.KR1", change_kind="moved", came_from="G01.KR2", match_basis="same_name", confidence="high", name="MAU", unit="млн")
        s["Plan"][1]["item_id"] = "G02.KR1"
        self.assertEqual(append(self.wb, iteration_text(s)), [])
        self.assertEqual(find(self.wb, "P2", "G02.KR1")["changed_fields"], "")

    def test_quarter_iteration_only_checks_its_scope(self):
        s = {"Iterations": [it_row("P2", scope="Q3", based_on="P1")],
             "Items": [item("P2", "K01", scope="Q3", link_kind="quarter_only", change_kind="new", name="Q3 only")],
             "Plan": [plan("P2", "K01", period="Q3", weight="1", target="5")]}
        self.assertEqual(append(self.wb, iteration_text(s)), [])

    def test_quarter_item_needs_link_kind(self):
        s = {"Iterations": [it_row("P2", scope="Q3", based_on="P1")],
             "Items": [item("P2", "K01", scope="Q3", change_kind="new")], "Plan": []}
        self.assertTrue(any("link_kind" in e for e in append(self.wb, iteration_text(s))))

    def test_fact_based_on_is_latest_signed(self):
        s = p2_sections()
        s["Iterations"][0]["signed"] = "no"
        self.assertEqual(append(self.wb, iteration_text(s)), [])
        f = {"Iterations": [it_row("F1", "fact", based_on="P2")],
             "Facts": [{"iteration_id": "F1", "item_id": "G01.KR1", "period": "FY", "fact_value": "3", "source": "synthetic"}]}
        self.assertEqual(append(self.wb, iteration_text(f)), [])
        wb = Workbook.load(self.wb)
        self.assertEqual(wb.iteration("F1")["based_on"], "P1")
        self.assertFalse(wb.plan_in_force("FY").provisional)

    def test_fact_for_item_not_in_force_rejected(self):
        f = {"Iterations": [it_row("F1", "fact")],
             "Facts": [{"iteration_id": "F1", "item_id": "G01.KR1", "period": "Q2", "fact_value": "3", "source": "x"}]}
        self.assertTrue(any("no Q2 plan row" in e for e in append(self.wb, iteration_text(f))))


class PlanInForceTest(TmpDir, unittest.TestCase):
    def test_unsigned_is_provisional_and_quarter_overlay(self):
        self.new()
        append(self.wb, iteration_text(p1_sections()))
        self.assertTrue(Workbook.load(self.wb).plan_in_force("Q1").provisional)
        wb = Workbook.load(self.wb)
        wb.rows("Iterations")[0]["signed"] = "yes"
        wb.save(self.wb)
        q3 = {"Iterations": [it_row("P2", scope="Q3", based_on="P1", signed="yes")],
              "Items": [item("P2", "K01", scope="Q3", link_kind="quarter_only", change_kind="new")],
              "Plan": [plan("P2", "K01", period="Q3", weight="1", target="5")]}
        self.assertEqual(append(self.wb, iteration_text(q3)), [])
        wb = Workbook.load(self.wb)
        self.assertEqual(wb.plan_in_force("Q3"), PlanRef("P1", "P2", False))
        self.assertEqual(wb.plan_in_force("Q2"), PlanRef("P1", None, False))


class ChangedFieldsTest(unittest.TestCase):
    def test_numbers_compare_numerically_and_order(self):
        a = {"item_id": "G01.KR1", "name": "A", "unit": "x"}
        b = {"item_id": "G01.KR1", "name": "B", "unit": "x"}
        self.assertEqual(changed_fields(a, [{"period": "FY", "weight": "4", "target_value": "1"}], b,
                                        [{"period": "FY", "weight": "4.0", "target_value": "2"}]), ["name", "target_value"])


if __name__ == "__main__":
    unittest.main()
