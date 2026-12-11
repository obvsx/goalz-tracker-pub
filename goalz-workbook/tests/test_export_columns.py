"""The goals-system export ("Цели" sheet) as a goals file for the kit.

The kit already has the columns the web app reads from that export: kr_type,
baseline and system_id. These tests pin how the spec tells the model to fill
them from the export, and that the values validate.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(HERE)
sys.path.insert(0, KIT)

import schema  # noqa: E402


def _items_col(name):
    return next(c for c in schema.load_spec().sheet("Items").columns if c.name == name)


class ExportColumns(unittest.TestCase):
    def test_kr_type_accepts_kpi(self):
        col = _items_col("kr_type")
        self.assertEqual(schema.normalise(col, "KPI"), ("kpi", None))
        self.assertEqual(schema.normalise(col, "binary"), ("binary", None))
        self.assertIn("'Тип КР'", col.look_in["company_export"])
        self.assertIn("KPI → kpi", col.fill_only_if)

    def test_system_id_reads_latin_id_kp_one_per_quarter(self):
        col = _items_col("system_id")
        where = col.look_in["company_export"]
        self.assertIn("'ID KP'", where)
        self.assertIn(";", where)
        self.assertEqual(schema.normalise(col, "835677;835682"), ("835677;835682", None))

    def test_baseline_reads_start_value_column(self):
        self.assertIn("'Начальное значение МКР'", _items_col("baseline").look_in["company_export"])

    def test_parse_plan_rule_for_the_export(self):
        with open(os.path.join(KIT, "skills", "parse-plan.md"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn("Статус согласования цели", text)
        self.assertIn("ID KP", text)
        self.assertIn("never copy 'ФИО'", text)


if __name__ == "__main__":
    unittest.main()
