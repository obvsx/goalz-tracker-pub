"""Long texts by cell reference: the model writes =sheet!cell, the script copies the exact cell text."""
from __future__ import annotations

import io
import os
import re
import tempfile
import unittest
from contextlib import redirect_stdout

from helpers import known_source, needs_known
from cellref import CellReader, is_ref, resolve_rows
from workbook import Workbook
from xlsx import Sheet, write_workbook

import goalz

HERE = os.path.dirname(os.path.abspath(__file__))
KNOWN = os.path.join(os.path.dirname(HERE), "known")
LONG = "Метод расчета: интегральный показатель рассчитывается, как среднее по кварталам.\nИсточник: отчёт."


class ReaderTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.src = os.path.join(self.dir, "src.xlsx")
        write_workbook(self.src, [Sheet("паспорт метрик", ["Метрика", "Вид", "Порядок расчёта"],
                                        [["MAU", "KR", LONG], ["DAU", "KR", ""]])])
        self.r = CellReader(self.src)

    def test_exact_text(self):
        self.assertEqual(self.r.text("паспорт метрик!C2"), (LONG, None))

    def test_sheet_name_is_forgiving_about_case_and_spaces(self):
        self.assertEqual(self.r.text(" Паспорт  метрик ! $C$2")[0], LONG)

    def test_empty_cell_and_missing_sheet_are_refused(self):
        self.assertIn("is empty", self.r.text("паспорт метрик!C3")[1])
        self.assertIn("no sheet", self.r.text("Карта!A1")[1])
        self.assertIn("not a cell reference", self.r.text("паспорт метрик")[1])

    def test_resolve_rows(self):
        rows = [{"item_id": "G01.KR1", "methodology": "=паспорт метрик!C2", "name": "=not a field we touch!A1"},
                {"item_id": "G01.KR2", "methodology": "plain text stays"}]
        self.assertEqual(resolve_rows(rows, self.r), [])
        self.assertEqual(rows[0]["methodology"], LONG)
        self.assertEqual(rows[0]["name"], "=not a field we touch!A1")
        self.assertEqual(rows[1]["methodology"], "plain text stays")

    def test_several_cells_join(self):
        rows = [{"item_id": "X", "formula": "=паспорт метрик!A2 + паспорт метрик!A3"}]
        self.assertEqual(resolve_rows(rows, self.r), [])
        self.assertEqual(rows[0]["formula"], "MAU\n\nDAU")

    def test_any_error_changes_nothing(self):
        rows = [{"item_id": "A", "methodology": "=паспорт метрик!C2"}, {"item_id": "B", "methodology": "=паспорт метрик!C3"}]
        errs = resolve_rows(rows, self.r)
        self.assertEqual(len(errs), 1)
        self.assertIn("[Items] B: methodology: cell паспорт метрик!C3 is empty", errs[0])
        self.assertEqual(rows[0]["methodology"], "=паспорт метрик!C2")

    def test_formula_text_is_not_a_reference(self):
        """K7 (review 2026-12-11): a spreadsheet formula written as the KR's formula stays as text."""
        self.assertFalse(is_ref("=SUM(Лист1!B2:B5)"))
        self.assertFalse(is_ref("=Лист1!B2:B5"))
        rows = [{"item_id": "X", "formula": "=SUM(паспорт метрик!B2:B5)/4"}]
        self.assertEqual(resolve_rows(rows, self.r), [])
        self.assertEqual(rows[0]["formula"], "=SUM(паспорт метрик!B2:B5)/4")

    def test_quoted_sheet_name(self):
        """K7: Excel quotes sheet names with spaces: ='паспорт метрик'!C2."""
        self.assertEqual(self.r.text("'паспорт метрик'!C2"), (LONG, None))
        rows = [{"item_id": "X", "methodology": "='паспорт метрик'!C2"}]
        self.assertEqual(resolve_rows(rows, self.r), [])
        self.assertEqual(rows[0]["methodology"], LONG)

    def test_is_ref(self):
        self.assertTrue(is_ref("=Лист1!B4"))
        self.assertFalse(is_ref("= 2 + 2"))
        self.assertFalse(is_ref("Выручка!"))


@needs_known
class SubmitTest(unittest.TestCase):
    """End to end: a long text (formula) given as a reference lands in the workbook as the cell's text."""

    def run_cmd(self, *args):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = goalz.main(list(args))
        return code, buf.getvalue()

    def _sections(self, name):
        text = open(os.path.join(KNOWN, "answers", name), encoding="utf-8").read()
        return {m.group(1): m.group(0) for m in re.finditer(r"\[(\w+)\][^\[]*", text)}

    def test_reference_is_copied_on_submit(self):
        d = tempfile.mkdtemp()
        wb = os.path.join(d, "Avto_2026.xlsx")
        src = known_source("admin_form")
        self.assertEqual(self.run_cmd("start", wb, src, "--plan")[0], 0)
        reader = CellReader(src)
        sheet, (row, col), text = next((n, k, v) for n, cells in reader.sheets.items()
                                       for k, v in sorted(cells.items()) if len(str(v)) > 40)
        ref = "%s!%s%d" % (sheet, "ABCDEFGHIJKLMNOPQRSTUVWXYZ"[col], row + 1)
        s = self._sections("avto_P1.csv")
        lines = s["Items"].splitlines()
        header = next(i for i, ln in enumerate(lines) if ln.startswith("iteration_id,"))
        cols = lines[header].split(",")
        mi = cols.index("formula")
        import csv
        first = next(csv.reader([lines[header + 1]]))
        item_id = first[cols.index("item_id")]
        first[mi] = "=" + ref
        out = io.StringIO()
        csv.writer(out, lineterminator="").writerow(first)
        lines[header + 1] = out.getvalue()
        for part in (s["Iterations"] + s["Settings"], "\n".join(lines) + "\n" + s["Plan"]):
            p = os.path.join(d, "part.csv")
            open(p, "w", encoding="utf-8").write(part)
            code, msg = self.run_cmd("submit", wb, p)
            self.assertEqual(code, 0, msg)
        self.assertEqual(self.run_cmd("finish", wb)[0], 0)
        got = {r["item_id"]: r for r in Workbook.load(wb).items("P1")}[item_id]["formula"]
        self.assertEqual(got, str(text).strip())

    def test_bad_reference_refuses_the_part(self):
        d = tempfile.mkdtemp()
        wb = os.path.join(d, "Avto_2026.xlsx")
        self.run_cmd("start", wb, known_source("admin_form"), "--plan")
        s = self._sections("avto_P1.csv")
        p = os.path.join(d, "part.csv")
        open(p, "w", encoding="utf-8").write(s["Iterations"] + s["Settings"])
        self.assertEqual(self.run_cmd("submit", wb, p)[0], 0)
        items = re.sub(r"(\n[^\n]*?,)([^,\n]*)$", r"\1\2", s["Items"])
        lines = items.splitlines()
        header = next(i for i, ln in enumerate(lines) if ln.startswith("iteration_id,"))
        cols = lines[header].split(",")
        import csv
        row = next(csv.reader([lines[header + 1]]))
        row[cols.index("formula")] = "=Нет такого листа!A1"
        out = io.StringIO()
        csv.writer(out, lineterminator="").writerow(row)
        lines[header + 1] = out.getvalue()
        open(p, "w", encoding="utf-8").write("\n".join(lines) + "\n" + s["Plan"])
        code, msg = self.run_cmd("submit", wb, p)
        self.assertEqual(code, 1)
        self.assertIn("no sheet 'Нет такого листа'", msg)
        self.assertIn("NOT accepted", msg)


if __name__ == "__main__":
    unittest.main()
