"""Guided intake: proposals read from the file, the new-workbook / next-version decision, duplicates and
look-alike names, and `start` never creating a workbook silently."""
from __future__ import annotations

import io
import json
import os
import shutil
import unittest
from contextlib import redirect_stdout

from fixtures_kit import Folder, single_workbook
from helpers import KNOWN, known_source, needs_known
from intake import intake, latin, product_from_name, read_source

FACTS = os.path.join(KNOWN, "sources", "Avto_facts_Q1.xlsx")


def run(*args):
    import goalz
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = goalz.main(list(args))
    return code, buf.getvalue()


@needs_known
class IntakeTest(Folder, unittest.TestCase):
    """The KPI card of known/ ("plan_form") has "Отчетный период | 2026 год" in row 6."""
    def goals_file(self, name="Audio_goals_2026.xlsx"):
        dst = self.path(os.path.join("inbox", name))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy(known_source("plan_form"), dst)
        return dst

    def test_reads_period_year_and_title_with_their_cells(self):
        r = read_source(self.goals_file())
        self.assertEqual(r["period"]["value"], "2026 год")
        self.assertIn("› 6", r["period"]["from"])
        self.assertEqual(r["year"]["value"], "2026")
        self.assertIn("2026", r["title"]["value"])
        self.assertIsNone(r["organisation"])  # a header row "Организация | ФИО | …" is not a value
        self.assertEqual(r["kind_guess"], "plan")

    def test_product_from_file_name(self):
        self.assertEqual(product_from_name("Доставка_цели_2026.xlsx"), "Доставка")
        self.assertEqual(product_from_name("Avto_facts_Q1.xlsx"), "Avto")
        self.assertIsNone(product_from_name("goals_v2.xlsx"))
        self.assertEqual(latin("Авто"), latin("Avto"))

    def test_new_workbook_is_said_explicitly(self):
        rep = intake(self.dir, self.goals_file())
        self.assertEqual((rep["proposed"]["product"], rep["proposed"]["year"], rep["proposed"]["kind"]),
                         ("Audio", 2026, "plan"))
        self.assertEqual(rep["action"], "new_workbook")
        self.assertEqual(rep["workbook"], "Audio_2026.xlsx")
        self.assertEqual(rep["message"], "There is no workbook for Audio 2026 in this folder yet — "
                                         "I will create a new file Audio_2026.xlsx.")

    def test_existing_workbook_gets_the_next_version(self):
        single_workbook(self.path("Audio_2026.xlsx"), product="Audio", year=2026)
        rep = intake(self.dir, self.goals_file())
        self.assertEqual(rep["action"], "new_version")
        self.assertEqual(rep["next_version"], "P2")
        self.assertTrue(rep["message"].startswith("Audio_2026.xlsx exists (P1"), rep["message"])
        self.assertTrue(rep["message"].endswith("this file becomes P2."), rep["message"])
        self.assertEqual(rep["later_version_of"], "P1")
        facts = intake(self.dir, FACTS, kind="facts", product="Audio", year=2026)
        self.assertEqual((facts["action"], facts["next_version"]), ("new_version", "F2"))

    def test_similar_name_and_other_year_ask_first(self):
        single_workbook(self.path("Audeo_2026.xlsx"), product="Audeo", year=2026)
        single_workbook(self.path("Audio_2025.xlsx"), product="Audio", year=2025)
        rep = intake(self.dir, self.goals_file())
        self.assertEqual([s["workbook"] for s in rep["similar_names"]], ["Audeo_2026.xlsx"])
        self.assertEqual(rep["same_product_other_years"], ["Audio_2025.xlsx"])
        self.assertIn("Audeo_2026.xlsx", rep["confirm_first"])
        cyr = intake(self.dir, self.goals_file(), product="Аудио")  # the same name in Cyrillic
        self.assertIn("Audio_2025.xlsx", [s["workbook"] for s in cyr["similar_names"]])

    def test_results_without_goals(self):
        rep = intake(self.dir, FACTS)
        self.assertEqual(rep["proposed"]["kind"], "facts")
        self.assertEqual(rep["action"], "needs_goals_first")

    def test_unknown_product_is_asked(self):
        src = self.goals_file("goals_2026_v1.xlsx")
        rep = intake(self.dir, src)
        self.assertIsNone(rep["proposed"]["product"])
        self.assertEqual(rep["action"], "ask")

    def test_status_source_prints_json(self):
        code, out = run("status", self.path("Audio_2026.xlsx"), "--source", self.goals_file(), "--plan")
        self.assertEqual(code, 0, out)
        rep = json.loads(out)
        self.assertEqual(rep["proposed"]["kind_from"], "given")
        self.assertEqual(rep["action"], "new_workbook")
        self.assertEqual(run("status", self.dir, "--source")[0], 2)

    def test_start_says_new_workbook_and_next_version(self):
        src = self.goals_file()
        wb = self.path("Audio_2026.xlsx")
        code, out = run("start", wb, src, "--plan")
        self.assertEqual(code, 0, out)
        self.assertIn("created a new file Audio_2026.xlsx", out)
        run("reset", wb)
        code, out = run("start", wb, src, "--plan")
        self.assertIn("Audio_2026.xlsx exists (no versions yet); this file becomes P1.", out)
        run("reset", wb)

    def test_start_refuses_look_alike_and_duplicates(self):
        single_workbook(self.path("Audeo_2026.xlsx"), product="Audeo", year=2026)
        src = self.goals_file()
        wb = self.path("Audio_2026.xlsx")
        code, out = run("start", wb, src, "--plan")
        self.assertEqual(code, 1)
        self.assertIn("NOT started", out)
        self.assertIn("Audeo_2026.xlsx", out)
        self.assertFalse(os.path.exists(wb))
        code, out = run("start", wb, src, "--plan", "--new")
        self.assertEqual(code, 0, out)
        run("reset", wb)
        # results for a product without a workbook: nothing is created
        code, out = run("start", self.path("Zeta_2026.xlsx"), FACTS, "--facts")
        self.assertEqual(code, 1)
        self.assertFalse(os.path.exists(self.path("Zeta_2026.xlsx")))

    def test_same_file_in_another_workbook_is_found(self):
        os.makedirs(self.path("sources"))
        src = self.goals_file()
        shutil.copy(src, self.path(os.path.join("sources", "kept.xlsx")))
        wb = single_workbook(self.path("Audio_2026.xlsx"), product="Audio", year=2026)
        from workbook import Workbook
        w = Workbook.load(wb)
        w.rows("Iterations")[0]["source_file"] = "kept.xlsx"
        w.save(wb)
        rep = intake(self.dir, src, product="Video")
        self.assertEqual(rep["action"], "already_imported")
        self.assertIn("already in Audio_2026.xlsx as P1", rep["message"])
        code, out = run("start", self.path("Video_2026.xlsx"), src, "--plan")
        self.assertEqual(code, 1)
        self.assertIn("already in Audio_2026.xlsx as P1", out)


if __name__ == "__main__":
    unittest.main()
