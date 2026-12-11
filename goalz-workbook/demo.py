"""A fictional demo portfolio for the landing page, plus the row builders the page tests use.

    python3 goalz.py demo <folder> [--today 2026-10-20]     then open <folder>/goalz.html

Three made-up products in Russian (Афиша, Доставка, Кошелёк), quarterly goals and results for
Q1–Q3 2026: signed and draft versions, a split, a move, eased targets with and without a reason,
an agreed attainment, an off-target key result, a half-entered quarter, and the goals file the
Доставка team "sent" (`входящие/`, kept in `sources/`) so the source → workbook → pages path can be
followed. No real data; nothing leaves the folder.
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from append import append  # noqa: E402
from iterfile import render_iteration  # noqa: E402
from new_workbook import create  # noqa: E402
from workbook import Workbook  # noqa: E402


# ---------------------------------------------------------------- row builders (also used by tests/helpers.py)

def iteration_text(sections: dict) -> str:
    return render_iteration(sections)


def it_row(iid="P1", type_="plan", **kw):
    r = {"iteration_id": iid, "type": type_, "scope": "FY", "form": "other", "origin": "harness", "signed": "no",
         "weight_basis": "of_total", "weight_scale": "fraction"}
    r.update(kw)
    return r


def item(iid, item_id, kind=None, **kw):
    if kind is None:
        kind = "kr" if ".KR" in item_id else {"G": "objective", "K": "kpi", "C": "correction", "M": "monitoring"}[item_id[0]]
    r = {"iteration_id": iid, "item_id": item_id, "kind": kind, "source": "src.xlsx › S › 1"}
    if kind == "kr":
        r["parent_id"] = item_id.split(".")[0]
    r.update(kw)
    return r


def plan(iid, item_id, period="FY", weight="", target="", **kw):
    r = {"iteration_id": iid, "item_id": item_id, "period": period, "weight": weight, "target_value": target,
         "target_text": target, "source": "src.xlsx › S › 1"}
    r.update(kw)
    return r


def ok(errs):
    assert errs == [], errs


def same(iid, row, **kw):
    r = dict(row, iteration_id=iid, change_kind="same", match_basis="same_name", confidence="high")
    r.update(kw)
    return r


def chain_workbook(path: str, product="Test", year=2026):
    """P1 (signed) → P2 (draft: G01.KR1 split into KR2+KR3, G02.KR3 moved to G04.KR4, G04.KR1 target
    9 → 8 eased with a reason, G04.KR2 14 → 12 eased without one) → P3 (all same, not signed)."""
    if not os.path.exists(path):
        create(path, product, year)
    p1_items = [item("P1", "G01", name="One"), item("P1", "G01.KR1", name="Sales", unit="шт.", direction="higher_better"),
                item("P1", "G02", name="Two"), item("P1", "G02.KR3", name="Retention", unit="%", direction="higher_better"),
                item("P1", "G04", name="Four"), item("P1", "G04.KR1", name="MAU", unit="млн", direction="higher_better"),
                item("P1", "G04.KR2", name="Orders", unit="тыс.", direction="higher_better")]
    p1_plan = [plan("P1", "G01.KR1", weight="0.4", target="14"), plan("P1", "G02.KR3", weight="0.2", target="78"),
               plan("P1", "G04.KR1", weight="0.2", target="9"), plan("P1", "G04.KR2", weight="0.2", target="14")]
    ok(append(path, iteration_text({"Iterations": [it_row("P1", signed="yes", signed_date="2026-02-14", source_file="goals_v1.xlsx")],
                                    "Items": p1_items, "Plan": p1_plan})))
    p2_items = [same("P2", item("P1", "G01", name="One")),
                dict(item("P2", "G01.KR2", name="Sales online", unit="шт.", direction="higher_better"),
                     change_kind="split", came_from="G01.KR1", match_basis="similar_meaning", confidence="low"),
                dict(item("P2", "G01.KR3", name="Sales offline", unit="шт.", direction="higher_better"),
                     change_kind="split", came_from="G01.KR1", match_basis="similar_meaning", confidence="low"),
                same("P2", item("P1", "G02", name="Two")),
                same("P2", item("P1", "G04", name="Four")),
                same("P2", item("P1", "G04.KR1", name="MAU", unit="млн", direction="higher_better"),
                     change_note="Launch moved to Q3"),
                same("P2", item("P1", "G04.KR2", name="Orders", unit="тыс.", direction="higher_better")),
                dict(item("P2", "G04.KR4", name="Retention", unit="%", direction="higher_better"),
                     change_kind="moved", came_from="G02.KR3", match_basis="same_name", confidence="high")]
    p2_plan = [plan("P2", "G01.KR2", weight="0.2", target="7"), plan("P2", "G01.KR3", weight="0.2", target="7"),
               plan("P2", "G04.KR1", weight="0.2", target="8"), plan("P2", "G04.KR2", weight="0.2", target="12"),
               plan("P2", "G04.KR4", weight="0.2", target="78")]
    ok(append(path, iteration_text({"Iterations": [it_row("P2", based_on="P1", source_file="goals_v2.xlsx", stage="submitted",
                                                          stage_date="2026-03-02")],
                                    "Items": p2_items, "Plan": p2_plan})))
    p3_items = []
    for r in Workbook.load(path).items("P2"):
        r = same("P3", r, came_from="")
        r.pop("changed_fields", None)
        p3_items.append(r)
    p3_plan = [dict(p, iteration_id="P3") for p in p2_plan]
    ok(append(path, iteration_text({"Iterations": [it_row("P3", based_on="P2", source_file="goals_v3.xlsx")],
                                    "Items": p3_items, "Plan": p3_plan})))
    return path


def single_workbook(path: str, product="Test", year=2026, signed="yes", facts=True, agreed=False):
    """P1 only (FY): G01 with two KRs; F1 with both facts (one agreed at 100 % when asked)."""
    if not os.path.exists(path):
        create(path, product, year)
    items = [item("P1", "G01", name="Goal one"), item("P1", "G01.KR1", name="Sales", unit="шт.", direction="higher_better"),
             item("P1", "G01.KR2", name="MAU", unit="млн", direction="higher_better", methodology="monthly actives")]
    rows = [plan("P1", "G01.KR1", weight="0.7", target="100"), plan("P1", "G01.KR2", weight="0.3", target="9")]
    ok(append(path, iteration_text({"Iterations": [it_row("P1", signed=signed, signed_date="2026-02-14" if signed == "yes" else "")],
                                    "Items": items, "Plan": rows})))
    if facts:
        f1 = {"iteration_id": "F1", "item_id": "G01.KR1", "period": "FY", "fact_value": "50", "source": "synthetic"}
        if agreed:
            f1.update(agreed_attainment="100", agreed_reason="committee decision 4")
        f2 = {"iteration_id": "F1", "item_id": "G01.KR2", "period": "FY", "fact_value": "9", "source": "synthetic"}
        ok(append(path, iteration_text({"Iterations": [it_row("F1", "fact", signed="yes")], "Facts": [f1, f2]})))
    return path




# ---------------------------------------------------------------- the public demo (fictional, in Russian)
#
# Three made-up products as of autumn 2026. Every name and number is invented; no real company,
# person or report is behind them. The test builders above stay as they are (tests depend on them).

PERIODS = ("Q1", "Q2", "Q3", "Q4", "FY")
DEMO_YEAR = 2026
SOURCE_NAME = "Доставка_цели_2026.xlsx"
SOURCE_SHEET = "Цели 2026"


def _about(path: str, **values) -> None:
    wb = Workbook.load(path)
    rows = [r for r in wb.rows("About") if r["key"] not in values]
    rows += [{"key": k, "value": v} for k, v in values.items()]
    wb.replace_rows("About", rows)
    wb.save(path)


def _passport(name: str, first_target: str, **extra) -> dict:
    """The metric passport fields every demo KR has (fictional): baseline (the made-up 2025 value),
    methodology, data source and owner unit, so the readiness checklist is not red for no reason
    (review 2026-12-11, K8). `extra` overrides any of them; an empty string leaves a gap on purpose."""
    base = "%g" % round(float(first_target) * 0.9, 2)
    out = {"baseline": base, "methodology": "%s: значение за период по данным продуктовой аналитики" % name,
           "data_source": "демо: продуктовая аналитика", "responsible_unit": "демо: команда продукта"}
    out.update(extra)
    return out


def _goals(iid: str, objectives: list, src_of=lambda kr_id: "демо: файл целей", **it_kw):
    """objectives: [(obj_id, name, [(kr_id, name, unit, direction, weight, {period: target}, extra), …]), …]"""
    items, rows = [], []
    for oid, oname, krs in objectives:
        items.append(item(iid, oid, name=oname, source=src_of(oid)))
        for kr_id, name, unit, direction, weight, targets, extra in krs:
            first = next(iter(targets.values()))
            items.append(dict(item(iid, kr_id, name=name, unit=unit, direction=direction, source=src_of(kr_id)),
                              **_passport(name, first, **extra)))
            for period, target in targets.items():
                rows.append(plan(iid, kr_id, period, weight=weight, target=target, source=src_of(kr_id)))
    return {"Iterations": [it_row(iid, weight_scale="percent", **it_kw)], "Items": items, "Plan": rows}


def _facts(path: str, fid: str, period_values: dict, signed="yes", note="", agreed=None) -> None:
    """period_values: {period: {kr_id: value}}; agreed: {(period, kr_id): (attainment %, reason)}."""
    rows = []
    for period, values in period_values.items():
        for kr_id, value in values.items():
            r = {"iteration_id": fid, "item_id": kr_id, "period": period, "fact_value": value,
                 "source": "демо: отчёт за %s" % period}
            if agreed and (period, kr_id) in agreed:
                r["agreed_attainment"], r["agreed_reason"] = agreed[(period, kr_id)]
            rows.append(r)
    ok(append(path, iteration_text({"Iterations": [it_row(fid, "fact", signed=signed, note=note)], "Facts": rows})))


def _q(*targets) -> dict:
    return dict(zip(PERIODS, targets))


# Доставка: the goals come from a source file (in the demo folder), signed; Q1–Q3 results in,
# one KR off target, one agreed attainment.
DOSTAVKA = [
    ("G01", "Рост заказов", [
        ("G01.KR1", "Заказы в месяц", "тыс.", "higher_better", "30", _q("420", "460", "500", "560", "485"), {}),
        ("G01.KR2", "Активные клиенты (MAU)", "тыс.", "higher_better", "20", _q("900", "950", "1000", "1100", "1100"), {}),
    ]),
    ("G02", "Качество", [
        ("G02.KR1", "Время доставки", "мин", "lower_better", "25", _q("38", "36", "35", "34", "35"),
         {"methodology": "медиана по всем заказам месяца"}),
        ("G02.KR2", "Доля опозданий", "%", "lower_better", "10", _q("8", "7", "6", "6", "6"), {}),
    ]),
    ("G03", "Монетизация", [
        ("G03.KR1", "Выручка", "млн ₽", "higher_better", "15", _q("310", "340", "365", "420", "1435"), {}),
    ]),
]


def source_goals_file(path: str) -> str:
    """The goals file the Доставка team "sent": one row per key result, quarterly targets and the year."""
    from xlsx import Sheet, write_workbook
    header = ["Цель", "Ключевой результат", "Ед. изм.", "Как лучше", "Вес, %", "Q1", "Q2", "Q3", "Q4", "Год"]
    rows = []
    for _oid, oname, krs in DOSTAVKA:
        for _kr, name, unit, direction, weight, t, _x in krs:
            rows.append([oname, name, unit, "меньше — лучше" if direction == "lower_better" else "больше — лучше",
                         weight, t["Q1"], t["Q2"], t["Q3"], t["Q4"], t["FY"]])
    write_workbook(path, [Sheet(SOURCE_SHEET, header, rows, {"Вес, %", "Q1", "Q2", "Q3", "Q4", "Год"})])
    return path


def _dostavka_ref(item_id: str) -> str:
    order = [kr[0] for _o, _n, krs in DOSTAVKA for kr in krs]
    if item_id in order:
        row = order.index(item_id) + 2  # row 1 is the header
    else:  # an objective: its first key result's row
        row = next(order.index(krs[0][0]) for o, _n, krs in DOSTAVKA if o == item_id) + 2
    return "%s › %s › %d" % (SOURCE_NAME, SOURCE_SHEET, row)


def dostavka(path: str) -> None:
    create(path, "Доставка", DEMO_YEAR)
    _about(path, owner="М. Орлова", goals_due="2026-02-01", results_due_days="30")
    ok(append(path, iteration_text(_goals("P1", DOSTAVKA, _dostavka_ref, source_file=SOURCE_NAME,
                                          source_date="2026-02-02", received_date="2026-02-03", stage="signed",
                                          stage_date="2026-02-16", signed="yes", signed_date="2026-02-16"))))
    _facts(path, "F1", {"Q1": {"G01.KR1": "431", "G01.KR2": "1040", "G02.KR1": "41", "G02.KR2": "9.1", "G03.KR1": "305"}})
    _facts(path, "F2", {"Q2": {"G01.KR1": "452", "G01.KR2": "990", "G02.KR1": "36.5", "G02.KR2": "11.2", "G03.KR1": "352"}},
           agreed={("Q2", "G02.KR2"): ("100", "Сбой у партнёрской курьерской службы в мае; решение комитета по целям от 14.07.2026")})
    _facts(path, "F3", {"Q3": {"G01.KR1": "395", "G01.KR2": "1060", "G02.KR1": "33", "G02.KR2": "5.8", "G03.KR1": "371"}})


# Кошелёк: signed quarterly goals; Q1 and Q2 confirmed (the Q2 file restates one Q1 value),
# Q3 half in and preliminary.
KOSHELEK = [
    ("G01", "Рост аудитории", [
        ("G01.KR1", "MAU", "млн", "higher_better", "30", _q("2.4", "2.6", "2.8", "3", "3"), {}),
        ("G01.KR2", "Новые пользователи", "тыс.", "higher_better", "20", _q("180", "190", "200", "220", "790"), {}),
    ]),
    ("G02", "Монетизация", [
        ("G02.KR1", "Конверсия в оплату", "%", "higher_better", "30", _q("3.5", "3.8", "4", "4.2", "4"),
         {"methodology": "доля MAU с хотя бы одной оплатой за квартал"}),
        ("G02.KR2", "Выручка", "млн ₽", "higher_better", "20", _q("85", "92", "100", "115", "392"), {}),
    ]),
]


def koshelek(path: str) -> None:
    create(path, "Кошелёк", DEMO_YEAR)
    _about(path, owner="Д. Белов", goals_due="2026-02-01", results_due_days="30")
    ok(append(path, iteration_text(_goals("P1", KOSHELEK, source_file="Кошелёк_цели_v2.xlsx", received_date="2026-01-28",
                                          stage="signed", stage_date="2026-02-10", signed="yes", signed_date="2026-02-10"))))
    _facts(path, "F1", {"Q1": {"G01.KR1": "2.5", "G01.KR2": "214", "G02.KR1": "3.1", "G02.KR2": "83"}})
    _facts(path, "F2", {"Q2": {"G01.KR1": "2.55", "G01.KR2": "175", "G02.KR1": "3.9", "G02.KR2": "95"},
                        "Q1": {"G02.KR2": "86"}},
           note="выручка за Q1 уточнена по данным бухгалтерии")
    _facts(path, "F3", {"Q3": {"G01.KR1": "2.9", "G02.KR1": "4.1"}}, signed="no", note="предварительные данные")


# Афиша: P1 signed; P2 (submitted, not signed) splits ticket sales, moves retention, eases the
# MAU target with a reason and the revenue target without one. Results Q1–Q3 against P1.
AFISHA_P1 = [
    ("G01", "Рост аудитории", [
        ("G01.KR1", "MAU", "млн", "higher_better", "30", _q("3.2", "3.5", "3.8", "4", "4"), {}),
        ("G01.KR2", "Продажи билетов", "тыс.", "higher_better", "30", _q("520", "560", "640", "700", "2420"), {}),
    ]),
    ("G02", "Удержание", [
        ("G02.KR3", "Возврат через 30 дней", "%", "higher_better", "20", _q("34", "35", "36", "37", "36"), {}),
    ]),
    ("G03", "Монетизация", [
        ("G03.KR1", "Выручка", "млн ₽", "higher_better", "20", _q("95", "105", "118", "130", "448"), {}),
    ]),
]


def afisha(path: str) -> None:
    create(path, "Афиша", DEMO_YEAR)
    _about(path, owner="К. Лебедева", goals_due="2026-02-01", results_due_days="30")
    ok(append(path, iteration_text(_goals("P1", AFISHA_P1, source_file="Афиша_цели_2026.xlsx", received_date="2026-01-30",
                                          stage="signed", stage_date="2026-02-12", signed="yes", signed_date="2026-02-12"))))
    _facts(path, "F1", {"Q1": {"G01.KR1": "3.3", "G01.KR2": "610", "G02.KR3": "31", "G03.KR1": "97"}})
    _facts(path, "F2", {"Q2": {"G01.KR1": "3.4", "G01.KR2": "540", "G02.KR3": "35.5", "G03.KR1": "99"}})
    _facts(path, "F3", {"Q3": {"G01.KR1": "3.5", "G01.KR2": "600", "G02.KR3": "36.4", "G03.KR1": "104"}},
           signed="no", note="предварительные данные")
    same_kw = {"change_kind": "same", "match_basis": "same_name", "confidence": "high"}
    p2 = "P2"
    items = [dict(item(p2, "G01", name="Рост аудитории"), **same_kw),
             dict(item(p2, "G01.KR1", name="MAU", unit="млн", direction="higher_better"), **same_kw,
                  change_note="Запуск в двух новых городах перенесён на 2027 год"),
             dict(item(p2, "G01.KR3", name="Продажи билетов в приложении", unit="тыс.", direction="higher_better"),
                  change_kind="split", came_from="G01.KR2", match_basis="similar_meaning", confidence="low"),
             dict(item(p2, "G01.KR4", name="Продажи билетов на сайте", unit="тыс.", direction="higher_better"),
                  change_kind="split", came_from="G01.KR2", match_basis="similar_meaning", confidence="low"),
             dict(item(p2, "G01.KR5", name="Возврат через 30 дней", unit="%", direction="higher_better"),
                  change_kind="moved", came_from="G02.KR3", match_basis="same_name", confidence="high"),
             dict(item(p2, "G02", name="Удержание"), **same_kw),
             dict(item(p2, "G03", name="Монетизация"), **same_kw),
             dict(item(p2, "G03.KR1", name="Выручка", unit="млн ₽", direction="higher_better"), **same_kw)]
    targets = {"G01.KR1": ("25", {"Q3": "3.5", "Q4": "3.6", "FY": "3.6"}),
               "G01.KR3": ("15", {"Q3": "420", "Q4": "460", "FY": "1650"}),
               "G01.KR4": ("15", {"Q3": "220", "Q4": "240", "FY": "770"}),
               "G01.KR5": ("20", {"Q3": "36", "Q4": "37", "FY": "36"}),
               "G03.KR1": ("25", {"Q3": "110", "Q4": "120", "FY": "420"})}
    rows = [plan(p2, k, period, weight=w, target=t, source="демо: файл целей v2")
            for k, (w, ts) in targets.items() for period, t in ts.items()]
    for r in items:
        r["source"] = "демо: файл целей v2"
        if r["kind"] == "kr":
            first = targets[r["item_id"]][1]["Q3"] if r["item_id"] in targets else "1"
            r.update({k: v for k, v in _passport(r["name"], first).items() if not r.get(k)})
    ok(append(path, iteration_text({"Iterations": [it_row(p2, based_on="P1", weight_scale="percent",
                                                          source_file="Афиша_цели_2026_v2.xlsx", received_date="2026-07-08",
                                                          stage="submitted", stage_date="2026-07-10")],
                                    "Items": items, "Plan": rows})))


DEMO = (("Афиша", afisha), ("Доставка", dostavka), ("Кошелёк", koshelek))


def build_demo(folder: str, year: int = DEMO_YEAR) -> list:
    """Writes the demo workbooks into `folder` (which must not hold them yet), plus the Доставка
    team's goals file in `входящие/` and its kept copy in `sources/`; returns the workbook paths."""
    import shutil
    os.makedirs(folder, exist_ok=True)
    paths = []
    for product, make in DEMO:
        path = os.path.join(folder, "%s_%d.xlsx" % (product, year))
        if os.path.exists(path):
            raise FileExistsError("%s exists already; use an empty folder for the demo" % path)
        paths.append(path)
    inbox = os.path.join(folder, "входящие")
    sources = os.path.join(folder, "sources")
    os.makedirs(inbox, exist_ok=True)
    os.makedirs(sources, exist_ok=True)
    src = source_goals_file(os.path.join(inbox, SOURCE_NAME))
    shutil.copy2(src, os.path.join(sources, SOURCE_NAME))  # as `goalz.py start` keeps it
    for (_product, make), path in zip(DEMO, paths):
        make(path)
    return paths
