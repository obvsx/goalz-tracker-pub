"""readiness.py: the checklist per period, worst cell and the two lights."""
from __future__ import annotations

import datetime as _dt
import os
import unittest

from helpers import EXAMPLES, TmpDir, it_row, item, iteration_text, needs_kino, plan
from append import append
from workbook import Workbook
import readiness
from readiness import Cell, ROWS

KRS = ("G01.KR1", "G01.KR2", "G01.KR3", "G02.KR1", "G02.KR2")
TODAY = _dt.date(2026, 12, 9)


def build(wb_path, signed="yes", g02kr2_target_q1=""):
    """Two objectives, five KRs; P1 signed (FY, Q1, Q2); P2 a Q2 draft; F1 has 4 of 5 Q1 facts."""
    extras = {
        "G01.KR1": dict(unit="шт.", baseline="5", methodology="count", direction="higher_better",
                        data_source="BI", responsible_unit="Sales"),
        "G01.KR2": dict(unit="%", methodology="share", direction="higher_better"),
        "G01.KR3": dict(unit="млн", direction="higher_better"),
        "G02.KR1": dict(unit="шт.", direction="higher_better"),
        "G02.KR2": dict(direction="unknown"),
    }
    items = [item("P1", "G01", name="One"), item("P1", "G02", name="Two")]
    items += [item("P1", k, name=k, **extras[k]) for k in KRS]
    rows = []
    for period in ("Q1", "Q2", "FY"):
        for k in KRS:
            t = g02kr2_target_q1 if (k == "G02.KR2" and period == "Q1") else "10"
            rows.append(plan("P1", k, period, weight="20", target=t))
    sd = "2026-02-14" if signed == "yes" else ""
    errs = append(wb_path, iteration_text({"Iterations": [it_row("P1", signed=signed, signed_date=sd, weight_scale="percent")],
                                           "Items": items, "Plan": rows}))
    assert errs == [], errs
    p2_items = []
    for r in [item("P2", "G01", name="One"), item("P2", "G01.KR1", name="G01.KR1", **extras["G01.KR1"])]:
        r.update(scope="Q2", link_kind="same", annual_link=r["item_id"], change_kind="same", match_basis="same_name", confidence="high")
        p2_items.append(r)
    errs = append(wb_path, iteration_text({
        "Iterations": [it_row("P2", scope="Q2", based_on="P1", stage="submitted", stage_date="2026-04-02", weight_scale="percent")],
        "Items": p2_items, "Plan": [plan("P2", "G01.KR1", "Q2", weight="20", target="12")]}))
    assert errs == [], errs
    facts = [{"iteration_id": "F1", "item_id": k, "period": "Q1", "fact_value": "9", "source": "synthetic"} for k in KRS[:4]]
    errs = append(wb_path, iteration_text({"Iterations": [it_row("F1", "fact")], "Facts": facts}))
    assert errs == [], errs
    wb = Workbook.load(wb_path)
    wb.add_rows("About", [{"key": "results_due_days", "value": "30"}])
    wb.save(wb_path)
    return Workbook.load(wb_path)


def st(cell):
    return cell.state, cell.text


class ReadinessTest(TmpDir, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.new()

    def test_rows_q1_q2(self):
        t = readiness.readiness(build(self.wb), TODAY)
        self.assertEqual(list(t), list(ROWS))
        q1 = {r: st(t[r]["Q1"]) for r in ROWS}
        q2 = {r: st(t[r]["Q2"]) for r in ROWS}
        self.assertEqual(q1["versions"], ("info", "1 (P1)"))
        self.assertEqual(q2["versions"], ("info", "2 (P1–P2)"))
        self.assertEqual(q1["draft"], ("ok", "none"))
        self.assertEqual(q2["draft"], ("partial", "P2 draft"))
        self.assertEqual(q1["signed"], ("ok", "P1 14.02.2026"))
        self.assertEqual(q2["signed"], ("ok", "P1 14.02.2026"))
        self.assertEqual(q1["stage"], ("na", "not recorded"))
        self.assertEqual(q2["stage"], ("info", "P2 submitted 02.04.2026"))
        self.assertEqual(q1["weights_objectives"], ("ok", "100"))
        self.assertEqual(q1["weights_krs"], ("ok", "2/2 obj"))
        self.assertEqual(q1["targets"], ("partial", "4/5"))
        self.assertEqual(t["targets"]["Q1"].missing_items, ("G02.KR2",))
        self.assertEqual(q2["targets"], ("ok", "5/5"))
        self.assertEqual(q1["units"], ("partial", "4/5"))
        self.assertEqual(q1["no_empty_objectives"], ("ok", "2/2"))
        self.assertEqual(q1["baseline"], ("partial", "1/5"))
        self.assertEqual(q1["methodology"], ("partial", "2/5"))
        self.assertEqual(q1["direction"], ("partial", "4/5"))
        self.assertEqual(q1["source_owner"], ("partial", "1/5"))
        self.assertEqual(q1["scale"], ("info", "default rules"))
        self.assertEqual(q1["results"], ("missing", "late since 01.05.2026 · 4/5"))
        self.assertEqual(t["results"]["Q1"].missing_items, ("G02.KR2",))
        self.assertEqual(q2["results"], ("missing", "late since 31.07.2026 · 0/5"))
        self.assertEqual(q1["issues"], ("ok", "0"))
        self.assertEqual(t["targets"]["Q3"].state, "na")

    def test_not_due_and_late(self):
        wb = build(self.wb)
        before = readiness.readiness(wb, _dt.date(2026, 7, 1))["results"]["Q2"]
        self.assertEqual(st(before), ("na", "not due until 30.07.2026"))
        after = readiness.readiness(wb, _dt.date(2026, 8, 1))["results"]["Q2"]
        self.assertEqual(st(after), ("missing", "late since 31.07.2026 · 0/5"))
        q3 = readiness.readiness(wb, _dt.date(2026, 8, 1))["results"]["Q3"]
        self.assertEqual(q3.state, "na")

    def test_worst_prefers_missing(self):
        table = {r: {} for r in ROWS}
        table["targets"]["Q1"] = Cell("partial", "4/5")
        table["units"]["Q1"] = Cell("missing", "0/5")
        table["results"]["Q1"] = Cell("missing", "0/5")
        table["signed"]["Q1"] = Cell("ok", "P1")
        self.assertEqual(readiness.worst(table, "Q1")[0], "units")
        table["units"]["Q1"] = Cell("partial", "4/5")
        table["results"]["Q1"] = Cell("ok", "5/5")
        self.assertEqual(readiness.worst(table, "Q1")[0], "targets")
        self.assertIsNone(readiness.worst(table, "Q2"))

    def test_worst_on_fixture(self):
        t = readiness.readiness(build(self.wb), TODAY)
        self.assertEqual(readiness.worst(t, "Q1")[0], "results")

    def test_goals_light_requires_signed_fy(self):
        wb = build(self.wb, g02kr2_target_q1="10")
        self.assertEqual(readiness.goals_light(wb)[0], "ok")
        os.remove(self.wb)
        self.new()
        state, note = readiness.goals_light(build(self.wb, signed="no", g02kr2_target_q1="10"))
        self.assertNotEqual(state, "ok")
        self.assertIn("not signed", note)

    def test_goals_light_targets_gap(self):
        state, note = readiness.goals_light(build(self.wb))
        self.assertEqual(state, "partial")
        self.assertIn("4/5 targets", note)

    def test_goals_light_none(self):
        self.assertEqual(readiness.goals_light(Workbook.load(self.wb))[0], "none")

    def test_results_light(self):
        wb = build(self.wb)
        self.assertEqual(readiness.results_light(wb, "Q1", TODAY), ("partial", "4 of 5 entered"))
        self.assertEqual(readiness.results_light(wb, "Q2", TODAY)[0], "missing")

    @needs_kino
    def test_v1_workbook_readiness_runs(self):
        wb = Workbook.load(os.path.join(EXAMPLES, "Kino_2026.xlsx"))
        t = readiness.readiness(wb, TODAY)
        self.assertEqual(set(t), set(ROWS))
        for r in ROWS:
            self.assertEqual(set(t[r]), set(readiness.PERIODS), r)
            for c in t[r].values():
                self.assertTrue(c.text, r)
                self.assertNotEqual(c.text.strip(), "—", r)
        self.assertEqual(t["targets"]["Q1"].state, "na")  # Kino sets the year only


if __name__ == "__main__":
    unittest.main()
