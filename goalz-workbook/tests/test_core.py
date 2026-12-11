"""xlsx, schema, field spec, iteration file parser."""
from __future__ import annotations

import os
import unittest
import zipfile

import helpers
from helpers import TmpDir
from iterfile import IterFileError, extract_marked, parse_iteration
from schema import MODEL_SHEETS, FORMS, load_spec, normalise
from workbook import Workbook
from xlsx import Sheet, read_workbook, write_workbook


class XlsxTest(TmpDir, unittest.TestCase):
    def test_roundtrip_text_numbers_cyrillic(self):
        p = os.path.join(self.dir, "a.xlsx")
        write_workbook(p, [Sheet("Issue checks", ["a", "b"], [["Выручка ", "0.1"], ["", "12"], ["x<&>\"", "-12.34567890123456"]], numeric={"b"})])
        got = read_workbook(p)[0]
        self.assertEqual(got.name, "Issue checks")
        self.assertEqual(got.rows, [["Выручка ", "0.1"], ["", "12"], ["x<&>\"", "-12.34567890123456"]])

    def test_sheet_order_and_hidden_state(self):
        p = os.path.join(self.dir, "a.xlsx")
        write_workbook(p, [Sheet("B", ["x"], []), Sheet("A", ["y"], [], state="hidden"), Sheet("C", ["z"], [])])
        self.assertEqual([s.name for s in read_workbook(p)], ["B", "A", "C"])
        from xlsx import read_sheets_raw
        self.assertEqual([st for _, st, _ in read_sheets_raw(p)], ["visible", "hidden", "visible"])

    def test_header_bold_and_frozen(self):
        p = os.path.join(self.dir, "a.xlsx")
        write_workbook(p, [Sheet("S", ["h"], [["v"]])])
        with zipfile.ZipFile(p) as z:
            sheet = z.read("xl/worksheets/sheet1.xml").decode()
            styles = z.read("xl/styles.xml").decode()
        self.assertIn('ySplit="1"', sheet)
        self.assertIn('state="frozen"', sheet)
        self.assertIn('<c r="A1" s="1"', sheet)
        self.assertIn("<b/>", styles)

    def test_atomic_write_leaves_no_tmp(self):
        p = os.path.join(self.dir, "a.xlsx")
        write_workbook(p, [Sheet("S", ["h"], [])])
        self.assertFalse(os.path.exists(p + ".tmp"))

    def test_error_cell_text_and_shared_strings(self):
        p = os.path.join(self.dir, "e.xlsx")
        write_workbook(p, [Sheet("S", ["h"], [["x"]])])
        # rewrite sheet1 with an error cell, a shared string with rich runs, a boolean, sparse columns
        with zipfile.ZipFile(p) as z:
            parts = {n: z.read(n) for n in z.namelist()}
        ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
        parts["xl/worksheets/sheet1.xml"] = ('<worksheet xmlns="%s"><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c>'
                                             '<c r="C1" t="e"><v>#REF!</v></c></row><row r="2"><c r="B2" t="b"><v>1</v></c>'
                                             '<c r="C2"><v>12.0</v></c></row></sheetData></worksheet>' % ns).encode()
        parts["xl/sharedStrings.xml"] = ('<sst xmlns="%s"><si><r><t>Вы</t></r><r><t>ручка</t></r></si></sst>' % ns).encode()
        rels = parts["xl/_rels/workbook.xml.rels"].decode().replace(
            "</Relationships>", '<Relationship Id="rId99" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/></Relationships>')
        parts["xl/_rels/workbook.xml.rels"] = rels.encode()
        with zipfile.ZipFile(p, "w") as z:
            for n, b in parts.items():
                z.writestr(n, b)
        s = read_workbook(p)[0]
        self.assertEqual(s.header, ["Выручка", "", "#REF!"])
        self.assertEqual(s.rows, [["", "TRUE", "12"]])

    def test_reads_openpyxl_file(self):
        try:
            import openpyxl
        except ImportError:
            self.skipTest("openpyxl not installed")
        p = os.path.join(self.dir, "o.xlsx")
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "renamed"
        ws.append(["key", "value"])
        ws.append(["Выручка", 0.1])
        ws.append(["n", 12])
        wb.save(p)
        s = read_workbook(p)[0]
        self.assertEqual((s.name, s.header, s.rows), ("renamed", ["key", "value"], [["Выручка", "0.1"], ["n", "12"]]))


class SchemaTest(unittest.TestCase):
    def setUp(self):
        self.spec = load_spec()
        self.num = self.spec.sheet("Plan").column("weight")
        self.pct = self.spec.sheet("Items").column("threshold_min")
        self.dir = self.spec.sheet("Items").column("direction")
        self.date = self.spec.sheet("Iterations").column("source_date")
        self.came = self.spec.sheet("Items").column("came_from")

    def test_sheet_order(self):
        self.assertEqual([s.name for s in self.spec.sheets],
                         ["About", "Iterations", "Settings", "Items", "Plan", "Facts", "Issues", "Issue checks", "Checks", "Fields"])

    def test_items_columns_match_spec(self):
        self.assertEqual(self.spec.sheet("Items").names, [
            "iteration_id", "item_id", "kind", "parent_id", "scope", "annual_link", "link_kind", "name", "unit",
            "direction", "kr_type", "deviation", "aggregation", "aggregation_detail", "methodology", "formula",
            "data_source", "responsible_unit", "lag_days", "benchmark", "baseline", "baseline_text", "threshold_min",
            "threshold_target", "threshold_max", "system_id", "change_kind", "came_from", "changed_fields",
            "match_basis", "confidence", "change_note", "in_semaforo", "prev_year_item", "source", "source_problem"])
        self.assertIn("filled_by", self.spec.sheet("Iterations").names)
        self.assertIn("skill_version", self.spec.sheet("Iterations").names)

    def test_russian_numbers(self):
        c = self.num
        self.assertEqual(normalise(c, "4,19"), ("4.19", None))
        self.assertEqual(normalise(c, "1 278"), ("1278", None))
        self.assertEqual(normalise(c, "12 000 000"), ("12000000", None))
        self.assertEqual(normalise(c, "12 000"), ("12000", None))
        self.assertEqual(normalise(c, "-425"), ("-425", None))
        self.assertEqual(normalise(c, "0.0500"), ("0.05", None))
        self.assertIsNotNone(normalise(c, "1,278.5")[1])
        self.assertIsNotNone(normalise(c, "ТОП-1")[1])
        self.assertIsNotNone(normalise(c, "#REF!")[1])

    def test_percent_sign_stripped(self):
        self.assertEqual(normalise(self.pct, "75%"), ("75", None))

    def test_enum_case_and_space_insensitive(self):
        self.assertEqual(normalise(self.dir, " Higher_Better "), ("higher_better", None))
        self.assertEqual(normalise(self.spec.sheet("Plan").column("period"), "fy"), ("FY", None))

    def test_enum_rejects_unknown_lists_allowed(self):
        err = normalise(self.dir, "больше-лучше")[1]
        self.assertIn("higher_better", err)

    def test_dates(self):
        self.assertEqual(normalise(self.date, "46022"), ("2025-12-31", None))
        self.assertEqual(normalise(self.date, "30.06.2026"), ("2026-06-30", None))
        self.assertIsNotNone(normalise(self.date, "31.02.2026")[1])

    def test_id_list(self):
        self.assertEqual(normalise(self.came, "G03.KR2; g04.kr1"), ("G03.KR2;G04.KR1", None))
        self.assertIsNotNone(normalise(self.came, "G3.KR2")[1])


class FieldSpecContentTest(unittest.TestCase):
    def setUp(self):
        self.spec = load_spec()
        self.model = [s for s in self.spec.sheets if s.written_by == "model"]

    def test_model_sheets(self):
        self.assertEqual([s.name for s in self.model], MODEL_SHEETS)

    def test_every_model_column_documented(self):
        for sh in self.model:
            for c in sh.columns:
                for k in ("meaning", "leave_as"):
                    self.assertTrue(c[k].strip(), "%s.%s.%s" % (sh.name, c.name, k))
                self.assertTrue(c.look_in, "%s.%s.look_in" % (sh.name, c.name))

    def test_enum_columns_have_examples(self):
        for sh in self.model:
            for c in sh.columns:
                if c.type == "enum" and c.name != "your_verdict":
                    self.assertTrue(any(v in c.values for _, v in c.examples), "%s.%s" % (sh.name, c.name))

    def test_look_in_keys_are_forms(self):
        for sh in self.model:
            for c in sh.columns:
                self.assertLessEqual(set(c.look_in), set(FORMS) | {"any"}, "%s.%s" % (sh.name, c.name))

    def test_known_variants_mapped(self):
        d = self.spec.sheet("Items").column("direction").fill_only_if
        for v in ["Больше-лучше", "Больше - лучше", "Меньше-лучше", "Прямой", "Обратный", "Фиксированный"]:
            self.assertIn(v, d)
        self.assertIn("Нарастающим итогом", self.spec.sheet("Items").column("aggregation").fill_only_if)
        self.assertIn("отлонение", self.spec.sheet("Items").column("deviation").fill_only_if)
        for w in ("утверждено", "подписано", "согласовано"):
            self.assertIn(w, self.spec.sheet("Iterations").column("signed").look_in["any"])


class WorkbookTest(TmpDir, unittest.TestCase):
    def test_new_workbook(self):
        self.new()
        wb = Workbook.load(self.wb)
        self.assertEqual(wb.about(), {"product": "Test", "year": "2026", "format_version": "2"})
        total = sum(len(s.columns) for s in load_spec().sheets if s.written_by == "model")
        self.assertEqual(len(wb.rows("Fields")), total)
        with self.assertRaises(FileExistsError):
            helpers.create(self.wb, "Test", 2026)

    def test_preserves_unknown_sheet_and_column(self):
        self.new()
        sheets = read_workbook(self.wb)
        for s in sheets:
            if s.name == "Issues":
                s.header.append("my_note")
        sheets.append(Sheet("Mine", ["a"], [["1"]]))
        write_workbook(self.wb, sheets)
        wb = Workbook.load(self.wb)
        wb.save(self.wb)
        got = read_workbook(self.wb)
        self.assertIn("Mine", [s.name for s in got])
        self.assertIn("my_note", [s for s in got if s.name == "Issues"][0].header)


class IterFileTest(unittest.TestCase):
    def test_parses_sections_with_line_numbers(self):
        rows = parse_iteration("[Iterations]\niteration_id,type\nP1,plan\n\n[Items]\niteration_id,item_id\nP1,G01\n")
        self.assertEqual(rows["Items"][0].line, 7)
        self.assertEqual(rows["Items"][0].values["item_id"], "G01")

    def test_tolerates_model_quirks(self):
        text = "﻿```csv\r\n[Iterations]\r\niteration_id;type\r\nP1;plan\r\n```\r\n"
        v = parse_iteration(text)["Iterations"][0].values
        self.assertEqual((v["iteration_id"], v["type"]), ("P1", "plan"))

    def test_quoted_multiline_text(self):
        t = '[Plan]\niteration_id,item_id,period,target_text\nP1,G01,FY,"1) a: 12, b\n2) c: 9,1"\nP1,G02,FY,x\n'
        rows = parse_iteration(t)["Plan"]
        self.assertEqual(rows[0].values["target_text"], "1) a: 12, b\n2) c: 9,1")
        self.assertEqual((rows[0].line, rows[1].line), (3, 5))

    def test_unknown_section_rejected(self):
        with self.assertRaises(IterFileError) as cm:
            parse_iteration("[Checks]\na\n1\n")
        self.assertIn("line 1", cm.exception.errors[0])
        self.assertIn("[Iterations]", cm.exception.errors[0])

    def test_unknown_column_rejected(self):
        with self.assertRaises(IterFileError) as cm:
            parse_iteration("[Items]\niteration_id,colour\nP1,red\n")
        self.assertTrue(any("colour" in e and "line 2" in e for e in cm.exception.errors))

    def test_row_wider_than_header_rejected(self):
        with self.assertRaises(IterFileError):
            parse_iteration("[Items]\niteration_id,item_id\nP1,G01,extra\n")

    def test_extract_marked(self):
        self.assertEqual(extract_marked("blah\n=== BEGIN ===\n[Iterations]\n=== END ===\nbye"), "[Iterations]\n")
        with self.assertRaises(IterFileError):
            extract_marked("no markers")


if __name__ == "__main__":
    unittest.main()
