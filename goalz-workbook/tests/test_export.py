"""export.py: writes <Product>_<Year>.snapshot.json; refuses unsigned goals unless --draft."""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stdout

from helpers import ROOT, TmpDir
from export import export
from snapshot import build_snapshot
from workbook import Workbook
from test_readiness import build

NOW = "2026-12-09T10:00:00"


class ExportTest(TmpDir, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.new()
        self.out = os.path.join(self.dir, "Test_2026.snapshot.json")

    def cli(self, *args):
        return subprocess.run([sys.executable, os.path.join(ROOT, "export.py")] + list(args),
                              capture_output=True, text=True, cwd=self.dir)

    def test_signed_writes_file(self):
        build(self.wb)
        r = self.cli(self.wb)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(os.path.exists(self.out))
        self.assertIn("wrote Test_2026.snapshot.json · approved", r.stdout)
        self.assertNotIn(self.dir, r.stdout)  # the printed path is relative

    def test_unsigned_refused_nothing_written(self):
        build(self.wb, signed="no")
        r = self.cli(self.wb)
        self.assertEqual(r.returncode, 2)
        self.assertIn("--draft", r.stderr)
        self.assertFalse(os.path.exists(self.out))

    def test_draft_written_and_marked(self):
        build(self.wb)
        r = self.cli(self.wb, "--draft")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("DRAFT (Q2 unsigned)", r.stdout)
        data = json.load(open(self.out, encoding="utf-8"))
        self.assertTrue(data["periods"]["Q2"]["draft"])

    def test_unreadable_workbook(self):
        bad = os.path.join(self.dir, "Bad_2026.xlsx")
        with open(bad, "w") as f:
            f.write("not a zip")
        self.assertEqual(self.cli(bad).returncode, 1)
        self.assertEqual(self.cli(os.path.join(self.dir, "Missing_2026.xlsx")).returncode, 1)

    def test_out_dir(self):
        build(self.wb)
        out = os.path.join(self.dir, "for-app")
        code, msg = export(self.wb, out_dir=out, now=NOW)
        self.assertEqual(code, 0, msg)
        self.assertTrue(os.path.exists(os.path.join(out, "Test_2026.snapshot.json")))

    def test_round_trip_equals_build(self):
        build(self.wb)
        code, _msg = export(self.wb, now=NOW)
        self.assertEqual(code, 0)
        text = open(self.out, encoding="utf-8").read()
        self.assertIn("Test", text)
        self.assertEqual(json.loads(text), build_snapshot(Workbook.load(self.wb), now=NOW))
        self.assertEqual(list(json.loads(text)), sorted(json.loads(text)))  # sorted keys

    def test_goalz_export_alias(self):
        import goalz
        build(self.wb)
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = goalz.main(["export", self.wb, "--draft"])
        self.assertEqual(code, 0, buf.getvalue())
        self.assertIn("DRAFT", buf.getvalue())
        self.assertTrue(os.path.exists(self.out))


if __name__ == "__main__":
    unittest.main()
