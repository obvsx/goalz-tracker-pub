"""snapshot.py: the approved snapshot the web app imports."""
from __future__ import annotations

import os
import unittest
from decimal import Decimal

from helpers import EXAMPLES, TmpDir, iteration_text, needs_kino, p1_sections
from append import append
from workbook import Workbook
import snapshot
from snapshot import NotApproved, build_snapshot
from test_readiness import build

NOW = "2026-12-09T10:00:00"


def walk(v):
    yield v
    if isinstance(v, dict):
        for x in v.values():
            yield from walk(x)
    elif isinstance(v, list):
        for x in v:
            yield from walk(x)


class SnapshotTest(TmpDir, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.new()

    def test_snapshot_signed_example(self):
        import render
        wb = build(self.wb)
        s = build_snapshot(wb, now=NOW)
        self.assertEqual((s["format"], s["version"]), ("goalz-snapshot", 1))
        self.assertIs(s["approved"], True)
        self.assertIs(s["draft"], False)
        self.assertEqual(s["periods"]["FY"]["plan"], "P1")
        self.assertEqual(s["periods"]["Q1"]["signed_date"], "2026-02-14")
        self.assertEqual(s["periods"]["Q1"]["fact_iteration"], "F1")
        self.assertIs(s["periods"]["Q1"]["results_confirmed"], False)
        self.assertEqual(s["plan"], {"iteration_id": "P1", "signed": True, "signed_date": "2026-02-14", "draft": False})
        kinds = {i["item_id"]: i["kind"] for i in s["items"]}
        self.assertEqual(kinds["G01"], "objective")
        self.assertEqual([i["item_id"] for i in s["items"]], ["G01", "G02", "G01.KR1", "G01.KR2", "G01.KR3", "G02.KR1", "G02.KR2"])
        d = render.score_period(wb, "F1", "Q1", at_fact=False)
        self.assertEqual(s["scores"]["Q1"]["sema_kr"], str(d["sema_kr"].quantize(Decimal("0.0001"))))
        self.assertEqual(s["scores"]["Q1"]["weighted"], str(d["final"].quantize(Decimal("0.0001"))))
        self.assertIsNone(s["scores"]["Q2"])  # no facts yet
        self.assertIsNone(s["scores"]["Q3"])  # no goals for Q3
        kr = next(i for i in s["items"] if i["item_id"] == "G01.KR1")
        self.assertEqual(kr["periods"]["Q1"]["weight"], "20")
        self.assertEqual(kr["periods"]["Q1"]["target"], "10")
        self.assertEqual(kr["periods"]["Q1"]["fact"], "9")
        self.assertEqual(kr["periods"]["Q1"]["attainment"], "0.9000")
        self.assertEqual(kr["periods"]["Q2"]["target"], "10")  # the signed P1, not the P2 draft
        self.assertEqual(kr["in_semaforo"], "yes")

    def test_snapshot_rules_only_non_default(self):
        s = p1_sections(signed="yes")
        s["Settings"] = [{"key": "formula", "value": "scale_points", "source": "src.xlsx › S › 2", "set_in": "P1"},
                         {"key": "cap", "value": "140", "source": "src.xlsx › S › 2", "set_in": "P1"},
                         {"key": "floor", "value": "0", "source": "src.xlsx › S › 2", "set_in": "P1"}]
        self.assertEqual(append(self.wb, iteration_text(s)), [])
        snap = build_snapshot(Workbook.load(self.wb), now=NOW)
        self.assertEqual(snap["rules"], {"formula": "scale_points", "cap": "140"})

    def test_snapshot_default_rules_empty(self):
        self.assertEqual(append(self.wb, iteration_text(p1_sections(signed="yes"))), [])
        self.assertEqual(build_snapshot(Workbook.load(self.wb), now=NOW)["rules"], {})

    def test_snapshot_not_approved_raises(self):
        wb = build(self.wb, signed="no")
        with self.assertRaises(NotApproved) as cm:
            build_snapshot(wb, now=NOW)
        self.assertIn("Test_2026.xlsx", str(cm.exception))
        self.assertIn("--draft", str(cm.exception))

    def test_snapshot_draft_marks_periods(self):
        s = build_snapshot(build(self.wb), allow_draft=True, now=NOW)
        self.assertIs(s["periods"]["Q2"]["draft"], True)
        self.assertEqual(s["periods"]["Q2"]["plan"], "P2")
        self.assertEqual(s["periods"]["Q2"]["stage"], "submitted")
        for p in ("Q1", "Q3", "Q4", "FY"):
            self.assertIs(s["periods"][p]["draft"], False, p)
        self.assertIs(s["draft"], True)
        self.assertEqual(snapshot.draft_periods(s), ["Q2"])
        kr = next(i for i in s["items"] if i["item_id"] == "G01.KR1")
        self.assertEqual(kr["periods"]["Q2"]["target"], "12")  # the draft overlay

    def test_snapshot_unsigned_draft(self):
        s = build_snapshot(build(self.wb, signed="no"), allow_draft=True, now=NOW)
        self.assertIs(s["approved"], False)
        self.assertIs(s["plan"]["draft"], True)
        self.assertTrue(all(s["periods"][p]["draft"] for p in ("Q1", "Q2", "FY")))

    def test_snapshot_no_floats(self):
        s = build_snapshot(build(self.wb), allow_draft=True, now=NOW)
        self.assertFalse([v for v in walk(s) if isinstance(v, float)])

    def test_snapshot_deterministic(self):
        wb = build(self.wb)
        self.assertEqual(build_snapshot(wb, now=NOW), build_snapshot(Workbook.load(self.wb), now=NOW))

    @needs_kino
    def test_kino_example_draft(self):
        s = build_snapshot(Workbook.load(os.path.join(EXAMPLES, "Kino_2026.xlsx")), allow_draft=True, now=NOW)
        self.assertEqual(s["periods"]["FY"]["plan"], "P2")
        self.assertIsNone(s["periods"]["Q1"]["plan"])
        self.assertEqual(s["rules"]["formula"], "deviation")
        self.assertNotIn("M02", [i["item_id"] for i in s["items"]])  # removed in P2


if __name__ == "__main__":
    unittest.main()
