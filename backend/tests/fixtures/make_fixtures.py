"""Rebuild the kit snapshot fixtures with the goal workbook kit's own export.

    python3 backend/tests/fixtures/make_fixtures.py

The workbooks are small and fictional; they are built in a temp folder and only
the snapshots are kept. Re-run after a change to the snapshot format.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.abspath(os.path.join(HERE, "..", "..", "..", "goalz-workbook"))
sys.path.insert(0, os.path.join(KIT, "tests"))
sys.path.insert(0, KIT)

from helpers import it_row, item, iteration_text, plan  # noqa: E402
from append import append  # noqa: E402
from export import export  # noqa: E402
from new_workbook import create  # noqa: E402
from test_readiness import build  # noqa: E402
from workbook import Workbook  # noqa: E402

NOW = "2026-12-09T10:00:00"


def ok(errs):
    assert errs == [], errs


def write(wb_path, name, draft=False):
    out = tempfile.mkdtemp()
    code, msg = export(wb_path, draft=draft, out_dir=out, now=NOW)
    assert code == 0, msg
    src = os.path.join(out, os.listdir(out)[0])
    shutil.move(src, os.path.join(HERE, name))
    shutil.rmtree(out)
    print(name, "·", msg.split("·")[-1].strip())


def rules_workbook(path):
    """Scale points 75/100/140 %, cap 140, objective cap 120; a correction item ×0.9 for Q1;
    an agreed attainment; a KPI line and a monitoring line."""
    create(path, "Rules", 2026)
    wb = Workbook.load(path)
    wb.add_rows("About", [{"key": "owner", "value": "A. Example"}])
    wb.save(path)
    items = [item("P1", "G01", name="Grow"),
             item("P1", "G01.KR1", name="Titles online", unit="шт.", direction="higher_better"),
             item("P1", "G01.KR2", name="Paying users", unit="тыс.", direction="higher_better"),
             item("P1", "K01", name="Uptime", unit="%", direction="higher_better"),
             item("P1", "M01", name="NPS watch", unit="п.п.", direction="higher_better"),
             item("P1", "C01", name="Correction", kind="correction")]
    pts = dict(min_coef="0.75", target_coef="1", max_coef="1.4")
    rows = []
    for period in ("Q1", "FY"):
        rows += [plan("P1", "G01.KR1", period, weight="0.5", target="100", min_value="75", max_value="140", **pts),
                 plan("P1", "G01.KR2", period, weight="0.3", target="50", min_value="40", max_value="70", **pts),
                 plan("P1", "K01", period, weight="0.2", target="99", min_value="95", max_value="100", **pts),
                 plan("P1", "M01", period, target="40")]
    rows.append(plan("P1", "C01", "Q1"))
    settings = [{"key": "formula", "value": "scale_points", "source": "src.xlsx › S › 2", "set_in": "P1"},
                {"key": "cap", "value": "140", "source": "src.xlsx › S › 2", "set_in": "P1"},
                {"key": "objective_cap", "value": "120", "source": "src.xlsx › S › 2", "set_in": "P1"},
                {"key": "correction_applies", "value": "yes", "source": "src.xlsx › S › 2", "set_in": "P1"}]
    ok(append(path, iteration_text({"Iterations": [it_row("P1", signed="yes", signed_date="2026-02-14")],
                                    "Items": items, "Plan": rows, "Settings": settings})))
    facts = []
    for period, k1, k2, up in (("Q1", "160", "45", "98"), ("FY", "120", "65", "99.5")):
        facts += [{"iteration_id": "F1", "item_id": "G01.KR1", "period": period, "fact_value": k1, "source": "synthetic"},
                  {"iteration_id": "F1", "item_id": "G01.KR2", "period": period, "fact_value": k2, "source": "synthetic"},
                  {"iteration_id": "F1", "item_id": "K01", "period": period, "fact_value": up, "source": "synthetic"},
                  {"iteration_id": "F1", "item_id": "M01", "period": period, "fact_value": "38", "source": "synthetic"}]
    facts[2].update(agreed_attainment="100", agreed_reason="committee decision 4")
    facts.append({"iteration_id": "F1", "item_id": "C01", "period": "Q1", "fact_value": "0.9", "source": "synthetic"})
    ok(append(path, iteration_text({"Iterations": [it_row("F1", "fact", signed="yes")], "Facts": facts})))


def same(iid, row, **kw):
    r = dict(row, iteration_id=iid, change_kind="same", match_basis="same_name", confidence="high")
    r.update(kw)
    return r


def moves_v1(path):
    create(path, "Moves", 2026)
    items = [item("P1", "G01", name="One"), item("P1", "G01.KR1", name="Sales", unit="шт."),
             item("P1", "G02", name="Two"), item("P1", "G02.KR1", name="Churn", unit="%"),
             item("P1", "G02.KR3", name="Retention", unit="%"),
             item("P1", "G04", name="Four"), item("P1", "G04.KR1", name="MAU", unit="млн")]
    rows = [plan("P1", "G01.KR1", "Q1", weight="0.4", target="14"), plan("P1", "G02.KR1", "Q1", weight="0.2", target="5"),
            plan("P1", "G02.KR3", "Q1", weight="0.2", target="78"), plan("P1", "G04.KR1", "Q1", weight="0.2", target="9")]
    ok(append(path, iteration_text({"Iterations": [it_row("P1", signed="yes", signed_date="2026-02-14")],
                                    "Items": items, "Plan": rows})))
    facts = [{"iteration_id": "F1", "item_id": k, "period": "Q1", "fact_value": v, "source": "synthetic"}
             for k, v in (("G01.KR1", "12"), ("G02.KR1", "5"), ("G02.KR3", "80"), ("G04.KR1", "9"))]
    ok(append(path, iteration_text({"Iterations": [it_row("F1", "fact", signed="yes")], "Facts": facts})))


def moves_v2(path):
    """P2 (signed later): G01.KR1 split into KR2 + KR3; G02.KR3 moved to G04.KR4."""
    p1 = {r["item_id"]: r for r in Workbook.load(path).items("P1")}
    items = [same("P2", p1["G01"]),
             dict(item("P2", "G01.KR2", name="Sales online", unit="шт."), change_kind="split", came_from="G01.KR1",
                  match_basis="similar_meaning", confidence="low"),
             dict(item("P2", "G01.KR3", name="Sales offline", unit="шт."), change_kind="split", came_from="G01.KR1",
                  match_basis="similar_meaning", confidence="low"),
             same("P2", p1["G02"]), same("P2", p1["G02.KR1"]), same("P2", p1["G04"]), same("P2", p1["G04.KR1"]),
             dict(item("P2", "G04.KR4", name="Retention", unit="%"), change_kind="moved", came_from="G02.KR3",
                  match_basis="same_name", confidence="high")]
    rows = [plan("P2", "G01.KR2", "Q1", weight="0.2", target="7"), plan("P2", "G01.KR3", "Q1", weight="0.2", target="7"),
            plan("P2", "G02.KR1", "Q1", weight="0.2", target="5"), plan("P2", "G04.KR1", "Q1", weight="0.2", target="9"),
            plan("P2", "G04.KR4", "Q1", weight="0.2", target="78")]
    ok(append(path, iteration_text({"Iterations": [it_row("P2", based_on="P1", signed="yes", signed_date="2026-03-10")],
                                    "Items": items, "Plan": rows})))


def main():
    tmp = tempfile.mkdtemp(prefix="goalz-fixtures-")
    try:
        p = os.path.join(tmp, "Test_2026.xlsx")
        create(p, "Test", 2026)
        build(p)
        write(p, "signed.snapshot.json")
        p = os.path.join(tmp, "Draft", "Test_2026.xlsx")
        os.makedirs(os.path.dirname(p))
        create(p, "Test", 2026)
        build(p, signed="no")
        write(p, "draft.snapshot.json", draft=True)
        p = os.path.join(tmp, "Rules_2026.xlsx")
        rules_workbook(p)
        write(p, "rules.snapshot.json")
        p = os.path.join(tmp, "Moves_2026.xlsx")
        moves_v1(p)
        write(p, "moves_v1.snapshot.json")
        moves_v2(p)
        write(p, "moves_v2.snapshot.json")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
