"""Regression tests for the review of 2026-12-11 (docs/review-2026-12-11.md), kit items K1–K8.
Fictional data only."""
from __future__ import annotations

import unittest
from decimal import Decimal

from demo import append, it_row, item, iteration_text, ok, plan
from fixtures_kit import Folder
from new_workbook import create
from workbook import Workbook

import render


def fy_only_objective_workbook(path):
    """G01 has a weight only on FY (0.4); its KRs have Q1 and FY rows, 0.5 / 0.5 of G01."""
    create(path, "Mix", 2026)
    items = [item("P1", "G01", name="One"), item("P1", "G01.KR1", name="MAU"),
             item("P1", "G01.KR2", name="DAU"), item("P1", "K01", name="EBIT", kind="kpi")]
    rows = [plan("P1", "G01", "FY", weight="0.4", target="")]
    for per in ("Q1", "FY"):
        rows += [plan("P1", "G01.KR1", per, weight="0.5", target="14"),
                 plan("P1", "G01.KR2", per, weight="0.5", target="3"),
                 plan("P1", "K01", per, weight="0.6", target="10")]
    ok(append(path, iteration_text({"Iterations": [it_row("P1", weight_basis="mixed", weight_scale="fraction")],
                                    "Items": items, "Plan": rows})))
    return path


class K1FyObjectiveWeightTest(Folder, unittest.TestCase):
    def test_kr_is_scored_with_the_fy_objective_weight_in_a_quarter(self):
        wb = Workbook.load(fy_only_objective_workbook(self.path("Mix_2026.xlsx")))
        d = render.score_period(wb, None, "Q1", latest=True)
        w = {r["item"]["item_id"]: r["weight"] for r in d["rows"]}
        self.assertAlmostEqual(w["G01.KR1"], 20.0)
        self.assertAlmostEqual(w["G01.KR2"], 20.0)
        self.assertEqual(d["weight_sum"], Decimal("100"))


def two_scale_workbook(path, p2_scale="percent", p2_w="30", p1_w="0.3"):
    """P1 in fractions, P2 based on P1 in percent; G01.KR1 weight p1_w → p2_w (the same share by default)."""
    from demo import same
    create(path, "Scale", 2026)
    i1 = [item("P1", "G01", name="One"), item("P1", "G01.KR1", name="MAU"), item("P1", "G01.KR2", name="DAU")]
    ok(append(path, iteration_text({"Iterations": [it_row("P1", signed="yes", signed_date="2026-02-01")], "Items": i1,
                                    "Plan": [plan("P1", "G01.KR1", weight=p1_w, target="10"),
                                             plan("P1", "G01.KR2", weight="0.7", target="5")]})))
    i2 = [same("P2", dict(r, iteration_id="P2")) for r in i1]
    w2 = "70" if p2_scale == "percent" else "0.7"
    ok(append(path, iteration_text({"Iterations": [it_row("P2", based_on="P1", weight_scale=p2_scale)], "Items": i2,
                                    "Plan": [plan("P2", "G01.KR1", weight=p2_w, target="10"),
                                             plan("P2", "G01.KR2", weight=w2, target="5")]})))
    return path


def kr_row(text, item_id):
    import re
    return re.search(r'<tr [^>]*id="[^"]*%s"[^>]*>.*?</tr>' % item_id.replace(".", "_"), text, re.S).group(0)


class K2PercentWeightsTest(Folder, unittest.TestCase):
    def test_small_percent_weight_is_not_multiplied(self):
        path = self.path("Pct_2026.xlsx")
        create(path, "Pct", 2026)
        ok(append(path, iteration_text({
            "Iterations": [it_row("P1", weight_scale="percent")],
            "Items": [item("P1", "G01", name="One"), item("P1", "G01.KR1", name="MAU"), item("P1", "G01.KR2", name="DAU")],
            "Plan": [plan("P1", "G01.KR1", weight="0.5", target="1"), plan("P1", "G01.KR2", weight="99.5", target="1")]})))
        row = kr_row(render.render_plan(path, "P1"), "G01.KR1")
        self.assertIn("0,5 %", row)
        self.assertNotIn("50,0 %", row)


class K4K5WeightScaleChangeTest(Folder, unittest.TestCase):
    def test_same_share_in_another_scale_is_not_a_change(self):
        import changes as CH
        wb = Workbook.load(two_scale_workbook(self.path("Scale_2026.xlsx")))
        kinds = {c.item_id: c.kind for c in CH.item_changes(wb, "P1", "P2")}
        self.assertEqual(kinds["G01.KR1"], "same")

    def test_visible_share_change_is_a_change(self):
        """K4: the pages show the scorecard share; a change of that share is a change."""
        import changes as CH
        path = self.path("Mix_2026.xlsx")
        create(path, "Mix", 2026)
        from demo import same
        i1 = [item("P1", "G01", name="One"), item("P1", "G01.KR1", name="MAU"), item("P1", "G02", name="Two"),
              item("P1", "G02.KR1", name="DAU")]
        mixed = dict(weight_basis="within_objective")
        ok(append(path, iteration_text({"Iterations": [it_row("P1", signed="yes", signed_date="2026-02-01", **mixed)],
                                        "Items": i1, "Plan": [plan("P1", "G01", weight="0.5"), plan("P1", "G02", weight="0.5"),
                                                              plan("P1", "G01.KR1", weight="1", target="3"),
                                                              plan("P1", "G02.KR1", weight="1", target="3")]})))
        i2 = [same("P2", dict(r, iteration_id="P2")) for r in i1]
        ok(append(path, iteration_text({"Iterations": [it_row("P2", based_on="P1", **mixed)], "Items": i2,
                                        "Plan": [plan("P2", "G01", weight="0.6"), plan("P2", "G02", weight="0.4"),
                                                 plan("P2", "G01.KR1", weight="1", target="3"),
                                                 plan("P2", "G02.KR1", weight="1", target="3")]})))
        kinds = {c.item_id: c.kind for c in CH.item_changes(Workbook.load(path), "P1", "P2")}
        self.assertEqual(kinds["G01.KR1"], "changed")

    def test_compare_page_formats_each_side_in_its_own_scale(self):
        text = render.render_compare(two_scale_workbook(self.path("Scale_2026.xlsx"), p2_w="40"), "P1", "P2")
        row = kr_row(text, "G01.KR1")
        self.assertIn("30,0 %", row)
        self.assertIn("40,0 %", row)
        self.assertNotIn("3 000", row)
        self.assertNotIn("0,3 %", row)

    def test_goals_tab_formats_old_weight_in_its_own_scale(self):
        import datetime as _dt
        from pages.product import render_product
        text = render_product(two_scale_workbook(self.path("Scale_2026.xlsx"), p2_w="40"), _dt.date(2026, 12, 9))
        panel = text[text.index('data-goals="P2|P1"'):]
        self.assertIn(">30 %<", panel)
        self.assertIn(">40 %<", panel)
        self.assertNotIn("0,3 %", panel)
        self.assertNotIn("3 000", panel)


if __name__ == "__main__":
    unittest.main()


def three_versions(path):
    """P1 → P2 (G01.KR1 target 10 → 12, G01.KR2 removed) → P3 (all same as P2)."""
    from demo import same
    create(path, "Three", 2026)
    i1 = [item("P1", "G01", name="One"), item("P1", "G01.KR1", name="MAU"), item("P1", "G01.KR2", name="DAU"),
          item("P1", "G01.KR3", name="WAU")]
    ok(append(path, iteration_text({"Iterations": [it_row("P1", signed="yes", signed_date="2026-02-01")], "Items": i1,
                                    "Plan": [plan("P1", "G01.KR1", weight="0.4", target="10"),
                                             plan("P1", "G01.KR2", weight="0.3", target="5"),
                                             plan("P1", "G01.KR3", weight="0.3", target="7")]})))
    i2 = [same("P2", dict(i1[0])), same("P2", dict(i1[1]), change_kind="changed", changed_fields="target_value"),
          same("P2", dict(i1[2]), change_kind="removed"), same("P2", dict(i1[3]))]
    ok(append(path, iteration_text({"Iterations": [it_row("P2", based_on="P1")], "Items": i2,
                                    "Plan": [plan("P2", "G01.KR1", weight="0.7", target="12"),
                                             plan("P2", "G01.KR3", weight="0.3", target="7")]})))
    i3 = [same("P3", dict(r)) for r in i2 if r.get("change_kind") != "removed"]
    ok(append(path, iteration_text({"Iterations": [it_row("P3", based_on="P2")], "Items": i3,
                                    "Plan": [plan("P3", "G01.KR1", weight="0.7", target="12"),
                                             plan("P3", "G01.KR3", weight="0.3", target="7")]})))
    return path


class K3NonAdjacentCompareTest(Folder, unittest.TestCase):
    def test_changed_row_is_marked_changed_across_versions(self):
        text = render.render_compare(three_versions(self.path("Three_2026.xlsx")), "P1", "P3")
        self.assertIn("row-changed", kr_row(text, "G01.KR1").split(">")[0])
        self.assertIn("row-same", kr_row(text, "G01.KR3").split(">")[0])


class K6NonNumberCellTest(Folder, unittest.TestCase):
    def broken(self):
        path = fy_only_objective_workbook(self.path("Mix_2026.xlsx"))
        wb = Workbook.load(path)
        for p in wb.rows("Plan"):
            if p["item_id"] == "G01.KR1":
                p["target_value"] = "n/a"
                p["min_value"] = "about 3"
        wb.save(path)
        return path

    def test_refresh_pages_survive_a_word_in_a_number_cell(self):
        import datetime as _dt
        from pages.product import render_product
        text = render_product(self.broken(), _dt.date(2026, 12, 9))
        self.assertIn("G01.KR1", text)

    def test_export_survives_a_word_in_a_number_cell(self):
        import export
        export.export(self.broken(), draft=True, out_dir=self.path(""), now="2026-12-11T10:00:00")

    def test_score_ignores_the_word(self):
        d = render.score_period(Workbook.load(self.broken()), None, "Q1", latest=True)
        row = {r["item"]["item_id"]: r for r in d["rows"]}["G01.KR1"]
        self.assertIsNone(row["input"].target)


class K8DemoTest(Folder, unittest.TestCase):
    """K8: the demo must not look broken."""

    @classmethod
    def setUpClass(cls):
        import datetime as _dt
        import os
        import tempfile
        from demo import build_demo
        from pages.product import render_product
        cls._tmp = tempfile.mkdtemp()
        paths = build_demo(os.path.join(cls._tmp, "demo"))
        cls.paths = {os.path.basename(p).split("_")[0]: p for p in paths}
        cls.afisha = render_product(cls.paths["Афиша"], _dt.date(2026, 10, 20))

    @classmethod
    def tearDownClass(cls):
        import shutil
        shutil.rmtree(cls._tmp, ignore_errors=True)

    def test_passport_fields_filled_so_readiness_is_not_red(self):
        import readiness
        for name, p in self.paths.items():
            wb = Workbook.load(p)
            for it in wb.items("P1"):
                if it["kind"] == "kr":
                    for f in ("baseline", "methodology", "data_source", "responsible_unit"):
                        self.assertTrue((it.get(f) or "").strip(), (name, it["item_id"], f))

    def test_draft_banner_once(self):
        self.assertEqual(self.afisha.count("Newer draft P2 exists"), 1)

    def test_first_version_note_does_not_say_only_one_version(self):
        self.assertNotIn("only one version", self.afisha)
        self.assertIn("first version: nothing earlier to compare", self.afisha)

    def test_legend_samples_stay_visible_when_changes_are_off(self):
        from pages.shell import kit_css
        css = kit_css()
        self.assertIn(":not(.lg-sample *)", css)
        self.assertIn("minmax(300px, 400px)", css)


class StateWordsMatchTheApp(unittest.TestCase):
    def test_kit_and_app_use_the_same_state_words(self):
        """Review A9: the lights legend had three wordings (kit, app shell, app portfolio)."""
        import os
        import re
        from pages.symbols import STATE_WORD
        kit = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        shell_js = os.path.join(kit, "..", "frontend", "shell.js")
        if not os.path.exists(shell_js):
            self.skipTest("the web app is not next to the kit")
        shell = open(shell_js, encoding="utf-8").read()
        m = re.search(r"const STATE_WORD = \{([^}]*)\}", shell)
        app = dict(re.findall(r'(\w+): "([^"]*)"', m.group(1)))
        self.assertEqual(app, {k: STATE_WORD[k] for k in ("ok", "partial", "missing", "none")})
        src = open(os.path.join(kit, "pages", "portfolio.py"), encoding="utf-8").read()
        self.assertNotIn("partly done", src)


class ValueIsEscaped(unittest.TestCase):
    def test_text_in_a_number_cell_is_escaped(self):
        """Security review: a word in a number cell (now survivable, K6) reached the page raw."""
        from pages import common
        self.assertEqual(common.value('<img src=x onerror=alert(1)>'), "&lt;img src=x onerror=alert(1)&gt;")
        self.assertEqual(common.value("12.5"), common.value(Decimal("12.5")))
