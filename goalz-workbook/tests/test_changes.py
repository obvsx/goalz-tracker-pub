"""changes.py: field diffs, direction-aware warnings and version chains."""
from __future__ import annotations

import os
import unittest

from helpers import EXAMPLES, TmpDir, it_row, item, iteration_text, needs_kino, plan
from append import append
from workbook import Workbook
import changes
from changes import RESTRUCTURED, diff_items, normalise_text, predecessors, same_value, summarise


def kr(**kw):
    r = {"item_id": "G01.KR1", "kind": "kr", "parent_id": "G01", "name": "Sales", "unit": "млн", "direction": "higher_better"}
    r.update(kw)
    return r


def prow(period="FY", **kw):
    r = {"item_id": "G01.KR1", "period": period, "weight": "0.5", "target_value": "14", "target_text": "14"}
    r.update(kw)
    return r


class DiffTest(unittest.TestCase):
    def test_normalise_text(self):
        self.assertEqual(normalise_text("  Ёлка \n в  ЛЕСУ "), "елка в лесу")

    def test_whitespace_and_case_not_a_change(self):
        self.assertEqual(diff_items(kr(name="MAU  в YYY"), [prow()], kr(name="mau в yyy"), [prow()]), [])

    def test_number_format_not_a_change(self):
        self.assertTrue(same_value("12", "12.0"))
        self.assertEqual(diff_items(kr(), [prow(target_value="12")], kr(), [prow(target_value="12.0")]), [])

    def test_eased_higher_better(self):
        got = diff_items(kr(), [prow(target_value="14")], kr(), [prow(target_value="12")])
        self.assertEqual([(c.field, c.period, c.old, c.new, c.flags) for c in got],
                         [("target_value", "FY", "14", "12", ("eased",))])

    def test_tightened_higher_better(self):
        got = diff_items(kr(), [prow(target_value="12")], kr(), [prow(target_value="14")])
        self.assertEqual(got[0].flags, ("tightened",))

    def test_eased_lower_better(self):
        got = diff_items(kr(direction="lower_better"), [prow(target_value="12")], kr(direction="lower_better"), [prow(target_value="14")])
        self.assertEqual(got[0].flags, ("eased",))

    def test_unknown_direction_no_flag(self):
        got = diff_items(kr(direction="unknown"), [prow(target_value="14")], kr(direction="unknown"), [prow(target_value="12")])
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0].flags, ())

    def test_fixed_direction_no_flag(self):
        got = diff_items(kr(direction="fixed"), [prow(target_value="14")], kr(direction="fixed"), [prow(target_value="12")])
        self.assertEqual(got[0].flags, ())

    def test_unit_change_suppresses_eased(self):
        got = diff_items(kr(unit="млн"), [prow(target_value="14")], kr(unit="тыс."), [prow(target_value="12")])
        flags = {c.field: c.flags for c in got}
        self.assertEqual(flags["unit"], ("unit",))
        self.assertEqual(flags["target_value"], ("unit",))
        self.assertFalse(any("eased" in c.flags or "tightened" in c.flags for c in got))

    def test_min_value_eased(self):
        got = diff_items(kr(), [prow(min_value="10")], kr(), [prow(min_value="8")])
        self.assertEqual([(c.field, c.flags) for c in got], [("min_value", ("eased",))])

    def test_threshold_min_lowered_is_eased(self):
        got = diff_items(kr(direction="lower_better", threshold_min="75"), [prow()],
                         kr(direction="lower_better", threshold_min="70"), [prow()])
        self.assertEqual([(c.field, c.flags) for c in got], [("threshold_min", ("eased",))])

    def test_weight_is_plain(self):
        got = diff_items(kr(), [prow(weight="0.5")], kr(), [prow(weight="0.4")])
        self.assertEqual([(c.field, c.flags) for c in got], [("weight", ())])

    def test_name_reworded_and_methodology(self):
        got = diff_items(kr(name="Sales", methodology="sum of A"), [prow()], kr(name="Sales on partner surfaces", methodology="sum of B"), [prow()])
        self.assertEqual({c.field: c.flags for c in got}, {"name": ("reworded",), "methodology": ("methodology",)})

    def test_target_text_only_when_no_number(self):
        self.assertEqual(diff_items(kr(), [prow(target_text="14 млн")], kr(), [prow(target_text="14 млн шт.")]), [])
        got = diff_items(kr(), [prow(target_value="", target_text="ТОП-3")], kr(), [prow(target_value="", target_text="ТОП-1")])
        self.assertEqual([c.field for c in got], ["target_text"])


def it_plan(iid, based_on="", **kw):
    return it_row(iid, based_on=based_on, **kw)


def same(iid, row):
    r = dict(row, iteration_id=iid)
    r.update(change_kind="same", match_basis="same_name", confidence="high")
    return r


class ChainTest(TmpDir, unittest.TestCase):
    """P1 → P2 (G02.KR3 moved to G04.KR4; G01.KR1 split into G01.KR2 + G01.KR3) → P3 (all same)."""

    def setUp(self):
        super().setUp()
        self.new()
        p1_items = [item("P1", "G01", name="One"), item("P1", "G01.KR1", name="Sales", unit="шт.", direction="higher_better"),
                    item("P1", "G02", name="Two"), item("P1", "G02.KR3", name="Retention", unit="%", direction="higher_better"),
                    item("P1", "G04", name="Four"), item("P1", "G04.KR1", name="MAU", unit="млн", direction="higher_better")]
        p1_plan = [plan("P1", "G01.KR1", weight="0.4", target="14"), plan("P1", "G02.KR3", weight="0.3", target="78"),
                   plan("P1", "G04.KR1", weight="0.3", target="9")]
        self.assertEqual(append(self.wb, iteration_text({"Iterations": [it_plan("P1")], "Items": p1_items, "Plan": p1_plan})), [])
        p2_items = [same("P2", item("P1", "G01", name="One")),
                    dict(item("P2", "G01.KR2", name="Sales online", unit="шт.", direction="higher_better"),
                         change_kind="split", came_from="G01.KR1", match_basis="similar_meaning", confidence="low"),
                    dict(item("P2", "G01.KR3", name="Sales offline", unit="шт.", direction="higher_better"),
                         change_kind="split", came_from="G01.KR1", match_basis="similar_meaning", confidence="low"),
                    same("P2", item("P1", "G02", name="Two")),
                    same("P2", item("P1", "G04", name="Four")),
                    same("P2", item("P1", "G04.KR1", name="MAU", unit="млн", direction="higher_better")),
                    dict(item("P2", "G04.KR4", name="Retention", unit="%", direction="higher_better"),
                         change_kind="moved", came_from="G02.KR3", match_basis="same_name", confidence="high")]
        p2_plan = [plan("P2", "G01.KR2", weight="0.2", target="7"), plan("P2", "G01.KR3", weight="0.2", target="7"),
                   plan("P2", "G04.KR1", weight="0.3", target="8"), plan("P2", "G04.KR4", weight="0.3", target="78")]
        self.assertEqual(append(self.wb, iteration_text({"Iterations": [it_plan("P2", "P1")], "Items": p2_items, "Plan": p2_plan})), [])
        p3_items = [same("P3", dict(r, iteration_id="P3")) for r in Workbook.load(self.wb).items("P2")]
        for r in p3_items:
            r.pop("changed_fields", None)
            r["came_from"] = ""
        p3_plan = [dict(p, iteration_id="P3") for p in p2_plan]
        self.assertEqual(append(self.wb, iteration_text({"Iterations": [it_plan("P3", "P2")], "Items": p3_items, "Plan": p3_plan})), [])
        self.w = Workbook.load(self.wb)

    def test_predecessors_chain_moved(self):
        m = predecessors(self.w, "P1", "P3")
        self.assertEqual(m["G04.KR4"], "G02.KR3")
        self.assertEqual(m["G04.KR1"], "G04.KR1")

    def test_predecessors_split_is_restructured(self):
        m = predecessors(self.w, "P1", "P3")
        self.assertEqual(m["G01.KR2"], RESTRUCTURED)
        self.assertEqual(m["G01.KR3"], RESTRUCTURED)

    def test_predecessors_same_version(self):
        m = predecessors(self.w, "P2", "P2")
        self.assertEqual(m["G04.KR4"], "G04.KR4")

    def test_chain_not_connected_raises(self):
        wb = Workbook.load(self.wb)
        for r in wb.rows("Iterations"):
            if r["iteration_id"] == "P2":
                r["based_on"] = ""
        with self.assertRaises(ValueError) as cm:
            predecessors(wb, "P1", "P3")
        self.assertEqual(str(cm.exception), "P3 is not based on P1 (chain: P3 ← P2)")

    def test_item_changes_direct_and_chained(self):
        direct = {c.item_id: c for c in changes.item_changes(self.w, "P1", "P2")}
        self.assertEqual(direct["G01.KR2"].kind, "split")
        self.assertEqual(direct["G01.KR2"].came_from, ("G01.KR1",))
        self.assertTrue(direct["G01.KR2"].low_confidence)
        self.assertEqual(direct["G04.KR4"].kind, "moved")
        self.assertEqual(direct["G04.KR1"].kind, "changed")
        self.assertEqual([(c.field, c.flags) for c in direct["G04.KR1"].changes], [("target_value", ("eased",))])
        self.assertNotIn("G01.KR1", [c.item_id for c in direct.values() if c.kind == "removed"])
        chained = {c.item_id: c for c in changes.item_changes(self.w, "P1", "P3")}
        self.assertEqual(chained["G01.KR2"].kind, RESTRUCTURED)
        self.assertEqual(chained["G04.KR4"].kind, "moved")

    def test_summarise(self):
        s = summarise(self.w, "P1", "P2")
        self.assertEqual((s["split"], s["moved"], s["changed"], s["new"], s["removed"], s["eased"]), (2, 1, 1, 0, 0, 1))
        self.assertEqual(summarise(self.w, "P2", "P3")["changed"], 0)


class KinoExampleTest(unittest.TestCase):
    @needs_kino
    def test_summarise_kino_p1_p2(self):
        # checked by hand against the compare page: 14 changed rows (weights, targets, names of
        # G01/G01.KR5, objective summaries), G02.KR3 moved to G04.KR4, G03.KR3 new, M02 removed.
        # Kino's directions are 'unknown', so no target is called eased.
        wb = Workbook.load(os.path.join(EXAMPLES, "Kino_2026.xlsx"))
        s = summarise(wb, "P1", "P2")
        self.assertEqual({k: s[k] for k in ("changed", "moved", "split", "merged", "new", "removed", "eased", "methodology", "unit")},
                         {"changed": 14, "moved": 1, "split": 0, "merged": 0, "new": 1, "removed": 1,
                          "eased": 0, "methodology": 0, "unit": 0})


if __name__ == "__main__":
    unittest.main()
