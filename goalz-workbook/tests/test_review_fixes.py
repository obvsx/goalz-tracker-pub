"""Regression tests for the review of 2026-12-10 (docs/review-2026-12-10.md). Fictional data only."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal

from helpers import TmpDir, it_row, item, iteration_text, plan
from append import append
from workbook import Workbook

NOW = "2026-12-10T10:00:00"


def fact(fid, item_id, period, value, **kw):
    r = {"iteration_id": fid, "item_id": item_id, "period": period, "fact_value": value, "source": "synthetic"}
    r.update(kw)
    return r


def basic_sections(pid="P1", periods=("Q1", "Q2", "Q3", "Q4", "FY"), signed="yes", signed_date="2026-02-14", **it_kw):
    """G01 (KR1, KR2) and G02 (KR1, KR2), weights 0.3/0.3/0.2/0.2, a row per period."""
    items = [item(pid, "G01", name="Reach"), item(pid, "G01.KR1", name="Visits", direction="higher_better"),
             item(pid, "G01.KR2", name="Signups", direction="higher_better"),
             item(pid, "G02", name="Quality"), item(pid, "G02.KR1", name="Score", direction="higher_better"),
             item(pid, "G02.KR2", name="Uptime", direction="higher_better")]
    w = {"G01.KR1": "0.3", "G01.KR2": "0.3", "G02.KR1": "0.2", "G02.KR2": "0.2"}
    t = {"G01.KR1": "10", "G01.KR2": "20", "G02.KR1": "4", "G02.KR2": "99"}
    rows = [plan(pid, k, p, weight=w[k], target=t[k]) for p in periods for k in w]
    return {"Iterations": [it_row(pid, signed=signed, signed_date=signed_date if signed == "yes" else "", **it_kw)],
            "Items": items, "Plan": rows}


class Base(TmpDir):
    def setUp(self):
        super().setUp()
        self.new()

    def add(self, sections):
        self.assertEqual(append(self.wb, iteration_text(sections)), [])

    def facts(self, fid, rows, **kw):
        self.add({"Iterations": [it_row(fid, "fact", **kw)], "Facts": rows})

    def load(self):
        return Workbook.load(self.wb)


class FactsMergeTest(Base, unittest.TestCase):
    """B1: a later results file that restates one value keeps the other results of the period."""

    def setUp(self):
        super().setUp()
        self.add(basic_sections())
        self.facts("F1", [fact("F1", "G01.KR1", "Q1", "10"), fact("F1", "G01.KR2", "Q1", "20"),
                          fact("F1", "G02.KR1", "Q1", "4"), fact("F1", "G02.KR2", "Q1", "99")])
        self.facts("F2", [fact("F2", "G02.KR1", "Q1", "4.5")])

    def test_facts_in_force_latest_row_wins(self):
        wb = self.load()
        f = wb.facts_in_force("Q1")
        self.assertEqual(sorted(f), ["G01.KR1", "G01.KR2", "G02.KR1", "G02.KR2"])
        self.assertEqual(f["G02.KR1"]["fact_value"], "4.5")
        self.assertEqual(f["G02.KR1"]["iteration_id"], "F2")
        self.assertEqual(f["G01.KR1"]["iteration_id"], "F1")
        self.assertEqual(sorted(wb.facts_in_force("Q1", upto="F1")), sorted(f))
        self.assertEqual(wb.facts_in_force("Q1", upto="F1")["G02.KR1"]["fact_value"], "4")

    def test_score_and_snapshot_use_merged_results(self):
        import render
        from readiness import results_light
        from snapshot import build_snapshot
        import datetime as dt
        wb = self.load()
        d = render.score_period(wb, "F2", "Q1", at_fact=False)
        self.assertGreater(d["final"], Decimal("1"))  # all four on or above target, not 22 %
        self.assertEqual(results_light(wb, "Q1", dt.date(2026, 12, 10)), ("ok", "4 of 4 entered"))
        s = build_snapshot(wb, now=NOW)
        facts = {i["item_id"]: i["periods"]["Q1"]["fact"] for i in s["items"] if i.get("periods", {}).get("Q1")
                 and i["kind"] == "kr"}
        self.assertEqual(facts, {"G01.KR1": "10", "G01.KR2": "20", "G02.KR1": "4.5", "G02.KR2": "99"})
        self.assertEqual(s["scores"]["Q1"]["weighted"], str(d["final"].quantize(Decimal("0.0001"))))

    def test_empty_row_never_hides_earlier_value(self):
        self.facts("F3", [fact("F3", "G01.KR1", "Q1", "", comment="no data yet")])
        self.assertEqual(self.load().facts_in_force("Q1")["G01.KR1"]["fact_value"], "10")


class AmbiguousNumberTest(Base, unittest.TestCase):
    """B3: "1,234" is not silently read as 1.234."""

    def test_normalise_rejects_ambiguous_comma(self):
        from schema import normalise_number
        for raw in ("1,234", "12,345", "-123,456"):
            v, e = normalise_number(raw)
            self.assertIsNotNone(e, raw)
            self.assertIn("ambiguous", e)
        for raw, want in (("4,19", "4.19"), ("0,125", "0.125"), ("1,2345", "1.2345"), ("1 234,5", "1234.5"),
                          ("1234,567", "1234.567")):
            self.assertEqual(normalise_number(raw), (want, None), raw)

    def test_append_rejects_and_check_flags(self):
        s = basic_sections(periods=("FY",))
        s["Plan"][0]["target_value"] = "1,234"
        errs = append(self.wb, iteration_text(s))
        self.assertTrue(any("ambiguous" in e for e in errs), errs)
        # a value typed in Excel later is flagged by check
        self.add(basic_sections(periods=("FY",)))
        wb = self.load()
        wb.data["Plan"][0]["target_value"] = "1,234"
        wb.save(self.wb)
        from check import run_checks
        found = run_checks(Workbook.load(self.wb), os.path.join(self.dir, "sources"))
        self.assertTrue(any("ambiguous" in f.message for f in found), [f.message for f in found])

    def test_provenance_accepts_either_reading_of_text_source(self):
        from check import numbers_in
        self.assertIn(1234.0, numbers_in("target 1,234 units"))
        self.assertIn(1.234, numbers_in("target 1,234 units"))


class PastQuartersTest(Base, unittest.TestCase):
    """B2: a mid-year signed version that restates only Q3/Q4/FY keeps Q1 and Q2 scored against P1."""

    def setUp(self):
        super().setUp()
        self.add(basic_sections())
        self.facts("F1", [fact("F1", k, "Q1", v) for k, v in
                          (("G01.KR1", "10"), ("G01.KR2", "20"), ("G02.KR1", "4"), ("G02.KR2", "99"))])
        p2 = basic_sections("P2", periods=("Q3", "Q4", "FY"), signed_date="2026-07-01", based_on="P1")
        for r in p2["Items"]:
            r.update(change_kind="same", match_basis="same_name", confidence="high")
        self.add(p2)

    def test_q1_falls_back_to_p1(self):
        import render
        wb = self.load()
        self.assertEqual(wb.plan_in_force("Q1").fy, "P1")
        self.assertEqual(wb.plan_in_force("Q3").fy, "P2")
        self.assertEqual(wb.plan_in_force("FY").fy, "P2")
        self.assertEqual(wb.plan_in_force("Q1", latest=True).fy, "P1")
        d = render.score_period(wb, "F1", "Q1", at_fact=False)
        self.assertEqual(d["final"], Decimal("1"))

    def test_snapshot_and_page_keep_q1(self):
        from snapshot import build_snapshot
        from pages.product import render_product
        s = build_snapshot(self.load(), now=NOW)
        self.assertEqual(s["periods"]["Q1"]["plan"], "P1")
        self.assertEqual(s["scores"]["Q1"]["weighted"], "1.0000")
        html = render_product(self.wb)
        self.assertNotIn("No goals for Q1", html)


def source_xlsx(path, target="100"):
    from xlsx import Sheet, write_workbook
    write_workbook(path, [Sheet("Goals", ["Goal", "Target"], [["Visits", target]], {"Target"})])
    return path


class SmallFixesTest(Base, unittest.TestCase):
    def test_light_uses_the_same_due_date_as_the_checklist(self):
        """B6: quarter end + results_due_days for the light too."""
        import datetime as dt
        from readiness import results_light, results_due
        wb = self.load()
        wb.data["About"].append({"key": "results_due_days", "value": "30"})
        wb.save(self.wb)
        self.add(basic_sections())
        wb = self.load()
        self.assertEqual(results_due(wb, "Q3"), dt.date(2026, 10, 30))
        self.assertEqual(results_light(wb, "Q3", dt.date(2026, 10, 15)), ("none", "not due until 30.10.2026"))
        self.assertEqual(results_light(wb, "Q3", dt.date(2026, 10, 31))[0], "missing")

    def test_partial_quarter_note_and_no_red_band(self):
        """B7: 2 of 4 results on target: a note, no red headline."""
        from pages.product import render_product
        self.add(basic_sections())
        self.facts("F1", [fact("F1", "G01.KR1", "Q1", "10"), fact("F1", "G01.KR2", "Q1", "20")])
        html = render_product(self.wb)
        self.assertIn("2 of 4 results entered; the missing ones count as 0 %", html)
        q1 = html[html.index('data-period-panel="Q1"'):html.index('data-period-panel="Q2"')]
        self.assertNotIn("■", q1[:q1.index("pg-rules")])  # no red band glyph on the headline scores

    def test_returned_after_signed_unsigns(self):
        """B8: a version marked returned is no longer signed; B9: signed = yes without a stage is fine."""
        import goalz
        from check import run_checks
        from readiness import goals_light
        self.add(basic_sections(signed="no"))
        wb = self.load()
        wb.data["Iterations"][0]["signed"] = "yes"  # set in Excel, no stage
        wb.save(self.wb)
        found = run_checks(self.load(), os.path.join(self.dir, "sources"))
        self.assertNotIn("stage_signed_mismatch", [f.rule for f in found])
        with open(os.devnull, "w") as null:
            import contextlib
            with contextlib.redirect_stdout(null):
                self.assertEqual(goalz.cmd_stage(self.wb, "P1", "signed"), 0)
                self.assertEqual(goalz.cmd_stage(self.wb, "P1", "returned"), 0)
        it = self.load().iteration("P1")
        self.assertEqual((it["stage"], it["signed"], it["signed_date"]), ("returned", "no", ""))
        found = run_checks(self.load(), os.path.join(self.dir, "sources"))
        self.assertNotIn("stage_signed_mismatch", [f.rule for f in found])

    def test_excel_serial_dates_read_as_dates(self):
        """B10: 46067 typed in Excel is 2026-02-14 on pages and in the snapshot."""
        from snapshot import build_snapshot
        from pages.common import ddmm
        self.add(basic_sections())
        wb = self.load()
        wb.data["Iterations"][0]["signed_date"] = "46067"
        wb.save(self.wb)
        wb = self.load()
        self.assertEqual(wb.iteration("P1")["signed_date"], "2026-02-14")
        self.assertEqual(build_snapshot(wb, now=NOW)["plan"]["signed_date"], "2026-02-14")
        self.assertEqual(ddmm(wb.iteration("P1")["signed_date"]), "14.02.2026")

    def _start(self, src, *flags):
        import contextlib
        import io
        import goalz
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = goalz.cmd_start(self.wb, src, "plan", force="--force" in flags)
        return code, buf.getvalue()

    def _with_p1_from(self, name, target):
        sources = os.path.join(self.dir, "sources")
        os.makedirs(sources, exist_ok=True)
        source_xlsx(os.path.join(sources, name), target)
        self.add(basic_sections(source_file=name))

    def test_identical_resend_makes_no_new_version(self):
        """B12."""
        import goalz
        self._with_p1_from("goals.xlsx", "100")
        inbox = os.path.join(self.dir, "inbox")
        os.makedirs(inbox)
        code, out = self._start(source_xlsx(os.path.join(inbox, "goals.xlsx"), "100"))
        self.assertEqual(code, 1)
        self.assertIn("identical to the source of P1", out)
        self.assertIsNone(goalz.load_state(self.wb))

    def test_same_name_resend_keeps_older_source(self):
        """B11: the new file is kept under a new name; P1's evidence stays untouched."""
        import goalz
        self._with_p1_from("goals.xlsx", "100")
        inbox = os.path.join(self.dir, "inbox")
        os.makedirs(inbox)
        code, out = self._start(source_xlsx(os.path.join(inbox, "goals.xlsx"), "120"))
        self.assertEqual(code, 0, out)
        st = goalz.load_state(self.wb)
        self.assertEqual(os.path.basename(st["source"]), "goals_P2.xlsx")
        self.assertTrue(os.path.exists(os.path.join(self.dir, "sources", "goals_P2.xlsx")))
        import dump
        self.assertIn("100", "".join(dump.chunks(dump.source_blocks(os.path.join(self.dir, "sources", "goals.xlsx")))))
        goalz.cmd_reset(self.wb)

    def test_pages_always_write_index(self):
        """B19: finish/refresh write index.html, which the skill tells the user to open."""
        import goalz
        self.add(basic_sections())
        paths = goalz.write_product_pages(self.wb)
        self.assertTrue(os.path.exists(os.path.join(self.dir, "index.html")))
        self.assertIn(os.path.join(self.dir, "index.html"), paths)


class RoundTwoTest(Base, unittest.TestCase):
    def _run(self, *argv):
        import contextlib
        import io
        import goalz
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = goalz.main(list(argv))
        return code, buf.getvalue()

    def test_corrupted_workbook_refresh_is_readable(self):
        """B15."""
        with open(self.wb, "wb") as f:
            f.write(b"this is not a zip")
        code, out = self._run("refresh", self.wb)
        self.assertEqual(code, 1)
        self.assertIn("not a valid .xlsx workbook", out)
        self.assertNotIn("Traceback", out)

    def test_renamed_sheet_is_a_finding_and_no_empty_twin(self):
        """B16."""
        from xlsx import read_workbook, write_workbook
        from check import run_checks
        self.add(basic_sections())
        sheets = read_workbook(self.wb)
        for sh in sheets:
            if sh.name == "Plan":
                sh.name = "Plan (2)"
        write_workbook(self.wb, sheets)
        wb = self.load()
        found = [f for f in run_checks(wb) if f.rule == "sheet_missing"]
        self.assertEqual(len(found), 1, found)
        self.assertIn("'Plan (2)'", found[0].message)
        code, _out = self._run("refresh", self.wb)
        self.assertEqual(code, 0)
        names = [sh.name for sh in read_workbook(self.wb)]
        self.assertIn("Plan (2)", names)
        self.assertNotIn("Plan", names)

    def test_unknown_direction_marked_and_scale_mismatch_flagged(self):
        """B17 (b) and (c)."""
        from check import run_checks
        from pages.product import render_product
        s = basic_sections(periods=("Q1",))
        s["Items"][1]["direction"] = ""  # G01.KR1: direction unknown
        self.add(s)
        self.facts("F1", [fact("F1", "G01.KR1", "Q1", "10"), fact("F1", "G01.KR2", "Q1", "20"),
                          fact("F1", "G02.KR1", "Q1", "4"), fact("F1", "G02.KR2", "Q1", "0.99")])  # 99 % as a fraction
        self.assertIn("direction unknown", render_product(self.wb))
        found = [f for f in run_checks(self.load()) if f.rule == "scale_mismatch"]
        self.assertEqual([f.item_id for f in found], ["G02.KR2"])

    def test_portfolio_period_uses_workbook_year(self):
        """B18: in January 2027 the 2026 workbooks open on Q4."""
        import datetime as dt
        from pages.portfolio import default_period
        books = [("Test", 2026, self.wb)]
        self.assertEqual(default_period(books, dt.date(2027, 1, 15)), "Q4")
        self.assertEqual(default_period(books, dt.date(2026, 10, 20)), "Q3")

    def test_stage_signed_with_date(self):
        """B20."""
        self.add(basic_sections(signed="no"))
        code, out = self._run("stage", self.wb, "P1", "signed", "--date", "2026-03-15")
        self.assertEqual(code, 0, out)
        it = self.load().iteration("P1")
        self.assertEqual((it["signed"], it["signed_date"], it["stage_date"]), ("yes", "2026-03-15", "2026-03-15"))
        self.assertEqual(self._run("stage", self.wb, "P1", "signed", "--date", "15.03.2026")[0], 2)

    def test_two_semaforo_marks_are_explained(self):
        """B23: same figure, different marks → a note on the page."""
        import render
        from pages.product import render_product
        self.add(basic_sections(periods=("Q1",)))
        self.facts("F1", [fact("F1", "G01.KR1", "Q1", "15"), fact("F1", "G01.KR2", "Q1", "10"),
                          fact("F1", "G02.KR1", "Q1", "4"), fact("F1", "G02.KR2", "Q1", "99")])
        d = render.score_period(self.load(), "F1", "Q1", at_fact=False)
        self.assertNotEqual(d["sema_kr_color"], d["sema_obj_color"])
        self.assertIn("Same figure, two marks", render_product(self.wb))

    def test_light_counts_text_results_like_the_checklist(self):
        import datetime as dt
        from readiness import results_light
        self.add(basic_sections(periods=("Q1",)))
        rows = [fact("F1", k, "Q1", "10") for k in ("G01.KR1", "G01.KR2", "G02.KR1")]
        rows.append(fact("F1", "G02.KR2", "Q1", "", fact_text="launched in March"))
        self.facts("F1", rows)
        self.assertEqual(results_light(self.load(), "Q1", dt.date(2026, 12, 10)), ("ok", "4 of 4 entered"))


class DemoTest(unittest.TestCase):
    """Owner decision (a): an offline demo portfolio from fictional workbooks; the skill works in the user's folder."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="gwdemo-")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_demo_builds_a_portfolio(self):
        import contextlib
        import io
        import goalz
        from check import run_checks
        from readiness import results_light
        import datetime as dt
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(goalz.main(["demo", self.dir, "--today", "2026-10-20"]), 0)
            self.assertEqual(goalz.main(["demo", self.dir]), 1)  # never overwrites
        names = sorted(os.listdir(self.dir))
        products = ("Афиша", "Доставка", "Кошелёк")
        for product in products:
            self.assertIn("%s_2026.xlsx" % product, names)
        self.assertIn("goalz.html", names)  # one file: every page is a tab
        with open(os.path.join(self.dir, "goalz.html"), encoding="utf-8") as f:
            index = f.read()
        self.assertTrue(index.startswith('<meta charset="utf-8">'))
        for product in products:
            self.assertIn(product, index)
        # the source goals file is there, and the workbook built from it traces back to it
        self.assertTrue(os.path.exists(os.path.join(self.dir, "входящие", "Доставка_цели_2026.xlsx")))
        today = dt.date(2026, 10, 20)
        for product in products:
            wb = Workbook.load(os.path.join(self.dir, "%s_2026.xlsx" % product))
            self.assertEqual(run_checks(wb, os.path.join(self.dir, "sources"), base_dir=self.dir), [], product)
            for q in ("Q1", "Q2"):
                self.assertEqual(results_light(wb, q, today)[0], "ok", (product, q))
        kosh = Workbook.load(os.path.join(self.dir, "Кошелёк_2026.xlsx"))
        self.assertEqual(results_light(kosh, "Q3", today), ("partial", "2 of 4 entered"))
        from pages.single import view_html
        afisha = view_html(index, "Афиша_2026")
        for word in ("split", "moved", "targets eased", "Запуск в двух новых городах", "DRAFT"):
            self.assertIn(word, afisha)
        dost = view_html(index, "Доставка_2026")
        self.assertIn("agreed", dost)
        for glyph in ("★", "●", "◆", "■"):
            self.assertIn(glyph, dost + afisha)

    def test_skill_works_in_the_users_folder(self):
        with open(os.path.join(InstallTest.KIT, "SKILL.md"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn("Work in the user's folder", text)
        self.assertNotIn("Run every command from this folder", text)
        self.assertNotIn("`python3 goalz.py", text)


class InstallTest(unittest.TestCase):
    """B4: the skill works when its folder is copied or linked out of the repo."""

    KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="gwinstall-")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _copy(self, *also_skip):
        dst = os.path.join(self.dir, "skills", "goalz-workbook")
        shutil.copytree(self.KIT, dst, ignore=shutil.ignore_patterns(
            "__pycache__", "work", "dist", "known", "*.html", "*.xlsx", "trial", "sources*", *also_skip))
        return dst

    def test_public_zip_layout_selftest_passes(self):
        """The landing's skill zip has neither known/ nor examples/ (nor tests/): selftest still passes
        on the fictional demo, and the steps that need the missing folders print SKIP."""
        dst = self._copy("examples", "tests")
        r = subprocess.run([sys.executable, "-I", "selftest.py"], cwd=dst, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-2000:])
        self.assertIn("SELFTEST PASSED", r.stdout)
        self.assertIn("PASS  demo portfolio", r.stdout)
        self.assertIn("SKIP  examples build", r.stdout)
        r = subprocess.run([sys.executable, "-I", "goalz.py", "demo", os.path.join(self.dir, "demo")],
                           cwd=dst, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:])

    def test_vendor_copy_matches_repo(self):
        import shared
        for repo, name in ((shared.REPO_SCORING, "scoring.py"), (shared.REPO_CSS, "styles.css")):
            if not os.path.exists(repo):
                continue  # outside the repo: the vendored copy is all there is
            with open(repo, "rb") as a, open(os.path.join(shared.VENDOR, name), "rb") as b:
                self.assertEqual(a.read(), b.read(), "vendor/%s is stale: run python3 make_bundle.py --sync-vendor" % name)

    def test_copied_folder_selftest_passes(self):
        dst = self._copy()
        r = subprocess.run([sys.executable, "-I", "selftest.py"], cwd=dst, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-2000:])
        self.assertIn("SELFTEST PASSED", r.stdout)

    def test_copied_folder_refresh_writes_pages(self):
        dst = self._copy()
        work = os.path.join(self.dir, "mine")
        os.makedirs(work)
        wb = os.path.join(work, "Nova_2026.xlsx")
        from fixtures_kit import single_workbook
        single_workbook(wb, product="Nova")
        r = subprocess.run([sys.executable, "-I", os.path.join(dst, "goalz.py"), "refresh", wb],
                           cwd=work, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:])
        with open(os.path.join(work, "goalz.html"), encoding="utf-8") as f:
            page = f.read()
        self.assertIn('data-view="Nova_2026"', page)
        self.assertIn("--paper", page)  # the shared stylesheet is inlined

    def test_symlinked_folder_finds_repo_files(self):
        link = os.path.join(self.dir, "linked", "goalz-workbook")
        os.makedirs(os.path.dirname(link))
        os.symlink(self.KIT, link)
        code = "import sys; sys.path.insert(0, %r); import shared, os; " \
               "print(os.path.exists(shared.css_path()) and os.path.exists(shared.scoring_path()))" % link
        r = subprocess.run([sys.executable, "-I", "-c", code], cwd=self.dir, capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), "True", r.stderr)


if __name__ == "__main__":
    unittest.main()
