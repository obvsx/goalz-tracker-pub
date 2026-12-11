from decimal import Decimal

from app.importing import ANNUAL, diff, parse
from app.models import ArchGoal, Metric, MetricQuarter, Product

HEADER = [
    "Технический код участника", "Компания", "Подразделение", "ФИО владельца КР",
    "Номер цели", "Название цели", "Дата выполнения цели",
    "ID КР", "Название КР", "Описание КР", "Комментарий к КР",
    "Единица изменения", "Тип шкалы МКР", "Начальное значение",
    "Целевое значение МКР или KPI", "Фактическое значение МКР или KPI",
    "Прогресс КР", "Вес КР", "Период выполнения КР", "Признак годового КР",
    "Вес цели Q2", "Вес цели Q3", "Вес цели Y",
]


def _row(**kw):
    base = {
        "owner": "OWN-1", "company": "ACME", "division": "ACME / Retail",
        "kr_owner": "Ivanov I.", "obj_no": "1", "obj_name": "Рост выручки",
        "date": "30.06.2026", "kr_id": "KR1", "kr_name": "Выручка",
        "descr": "", "comment": "", "unit": "млн", "scale": "больше - лучше",
        "start": "0", "target": "100", "fact": "120", "progress": "120",
        "kr_weight": "100", "period": "Q2", "annual": "нет",
        "wq2": "100", "wq3": "0", "wy": "0",
    }
    base.update(kw)
    return [base[k] for k in (
        "owner", "company", "division", "kr_owner", "obj_no", "obj_name", "date",
        "kr_id", "kr_name", "descr", "comment", "unit", "scale", "start",
        "target", "fact", "progress", "kr_weight", "period", "annual",
        "wq2", "wq3", "wy")]


def _csv(rows, encoding="cp1251"):
    lines = [";".join(HEADER)] + [";".join(r) for r in rows]
    return ("\n".join(lines) + "\n").encode(encoding)


def _only_book(rows):
    books = parse(_csv(rows), "export.csv")
    assert len(books) == 1
    return books[0]


def _metric(book, goal_name, metric_name):
    goal = next(g for g in book["goals"] if g["name"] == goal_name)
    return next(m for m in goal["metrics"] if m["name"] == metric_name)


def test_book_is_keyed_by_owner_code_not_company():
    # Same blank company, two different owner codes -> two books. Company is not
    # a usable key; the owner code is.
    book_rows = [
        _row(owner="OWN-1", company="", division="", kr_name="A"),
        _row(owner="OWN-2", company="", division="", kr_name="B"),
    ]
    books = parse(_csv(book_rows), "export.csv")
    assert sorted(b["source_key"] for b in books) == ["OWN-1", "OWN-2"]


def test_kr_share_is_per_goal_and_per_period():
    # One goal, two KRs, present in both Q2 and Q3 with different goal weights.
    # Each period must use its own denominator: a Q3 KR never dilutes a Q2 one.
    rows = [
        _row(kr_name="Выручка", kr_weight="60", period="Q2", wq2="50", wq3="80"),
        _row(kr_name="Отток", kr_weight="40", period="Q2", wq2="50", wq3="80"),
        _row(kr_name="Выручка", kr_weight="25", period="Q3", wq2="50", wq3="80"),
        _row(kr_name="Отток", kr_weight="75", period="Q3", wq2="50", wq3="80"),
    ]
    book = _only_book(rows)
    revenue = _metric(book, "Рост выручки", "Выручка")
    churn = _metric(book, "Рост выручки", "Отток")
    assert revenue["periods"]["2"]["weight"] == 30.0   # 50 * 60/100
    assert churn["periods"]["2"]["weight"] == 20.0     # 50 * 40/100
    assert revenue["periods"]["3"]["weight"] == 20.0   # 80 * 25/100
    assert churn["periods"]["3"]["weight"] == 60.0     # 80 * 75/100
    assert book["weight_sums"] == {"2": 50.0, "3": 80.0}


def test_zero_kr_weights_split_the_goal_weight_equally():
    rows = [
        _row(kr_name="A", kr_weight="0", wq2="60"),
        _row(kr_name="B", kr_weight="0", wq2="60"),
        _row(kr_name="C", kr_weight="0", wq2="60"),
    ]
    book = _only_book(rows)
    weights = [m["periods"]["2"]["weight"] for m in book["goals"][0]["metrics"]]
    assert weights == [20.0, 20.0, 20.0]


def test_same_kr_in_two_periods_is_one_metric():
    rows = [
        _row(kr_name="Выручка", period="Q2", wq2="100", wq3="100"),
        _row(kr_name="Выручка", period="Q3", target="130", wq2="100", wq3="100"),
    ]
    book = _only_book(rows)
    assert len(book["goals"][0]["metrics"]) == 1
    periods = _metric(book, "Рост выручки", "Выручка")["periods"]
    assert set(periods) == {"2", "3"}
    assert periods["3"]["target"] == 130.0


def test_run_classification_collapses_and_sums_weights():
    # Three qualifying goals: RUN prefix, КПЭ prefix, and goal name == KR name.
    # Their weights must add up on RUN, not be re-split across its KRs.
    rows = [
        _row(obj_no="1", obj_name="Рост выручки", kr_name="Выручка", wq2="50"),
        _row(obj_no="2", obj_name="RUN Поддержка", kr_name="SLA", wq2="30"),
        _row(obj_no="3", obj_name="КПЭ Доступность", kr_name="Uptime", wq2="15"),
        _row(obj_no="4", obj_name="NPS", kr_name="NPS", wq2="5"),
    ]
    book = _only_book(rows)
    run = next(g for g in book["goals"] if g["name"] == "RUN")
    assert run["is_run"] is True
    assert run["source_names"] == ["RUN Поддержка", "КПЭ Доступность", "NPS"]
    assert sum(m["periods"]["2"]["weight"] for m in run["metrics"]) == 50.0
    # Untouched goal keeps its own weight; the product total is unchanged.
    assert book["weight_sums"]["2"] == 100.0


def test_annual_rows_use_year_weight_and_period_zero():
    rows = [
        _row(kr_name="Выручка", period="Q2", wq2="40", wy="100"),
        _row(kr_name="EBITDA", period="", annual="да", obj_no="2",
             obj_name="Годовая", wq2="0", wy="100"),
    ]
    book = _only_book(rows)
    assert ANNUAL in book["periods"]
    ebitda = _metric(book, "Годовая", "EBITDA")
    assert ebitda["periods"][str(ANNUAL)]["weight"] == 100.0


def test_scale_direction_and_unrecognized_warning():
    rows = [
        _row(kr_name="Выручка", scale="больше - лучше", kr_weight="50"),
        _row(kr_name="Отток", scale="меньше - лучше", kr_weight="30"),
        _row(kr_name="Прочее", scale="не меньше плана", kr_weight="20"),
    ]
    book = _only_book(rows)
    assert _metric(book, "Рост выручки", "Выручка")["direction"] == "higher_better"
    assert _metric(book, "Рост выручки", "Отток")["direction"] == "lower_better"
    odd = _metric(book, "Рост выручки", "Прочее")
    assert odd["direction_recognized"] is False
    assert any("Тип шкалы" in w for w in book["warnings"])


def test_progress_is_normalized_to_a_fraction():
    book = _only_book([_row(progress="120")])
    assert _metric(book, "Рост выручки", "Выручка")["periods"]["2"][
        "imported_attainment"] == 1.2


def test_long_names_are_kept_whole():
    """Names are never cut (the real data already had a 200-character objective name)."""
    book = _only_book([_row(kr_name="Д" * 1000)])
    metric = book["goals"][0]["metrics"][0]
    assert metric["name"] == "Д" * 1000
    assert not any("shortened" in w for w in book["warnings"])


def test_utf8_file_is_not_mojibaked():
    # cp1251 decodes almost any byte sequence without raising, so a UTF-8 file
    # must be tried first or it silently turns to mojibake.
    book = parse(_csv([_row()], encoding="utf-8"), "export.csv")[0]
    assert book["goals"][0]["name"] == "Рост выручки"


def test_year_conflict_is_flagged_not_split():
    rows = [
        _row(kr_name="A", date="30.06.2026", kr_weight="50"),
        _row(kr_name="B", date="31.03.2027", kr_weight="50"),
    ]
    book = _only_book(rows)
    assert book["year"] == 2026          # most common wins
    assert any("disagree on the year" in w for w in book["warnings"])


# --------------------------------------------------------------------------
# diff
# --------------------------------------------------------------------------

def _seed_product(db):
    p = Product(name="ACME", cpo_name="Ivanov I.", sort_order=1)
    db.add(p); db.flush()
    ag = ArchGoal(product_id=p.id, year=2026, name="Рост выручки", sort_order=1)
    db.add(ag); db.flush()
    m = Metric(product_id=p.id, arch_goal_id=ag.id, year=2026, name="Выручка",
               unit="млн", direction="higher_better", methodology="Ручная методика",
               sort_order=1)
    m.quarters.append(MetricQuarter(quarter=2, weight=Decimal("100"),
                                    target_value=Decimal("100"),
                                    result_value=Decimal("120")))
    db.add(m); db.commit()
    return p, ag, m


def test_diff_reports_new_and_unchanged(db):
    p, _, _ = _seed_product(db)
    book = _only_book([_row(kr_name="Выручка", target="100", fact="120")])
    out = diff(db, book, p.id, 2026)
    metric = out["goals"][0]["metrics"][0]
    # imported_attainment is new (the seeded row has none), so this reads as a
    # change rather than unchanged — but target/result/weight must not.
    fields = [c["field"] for c in metric["changes"]]
    assert "Q2 target" not in fields and "Q2 result" not in fields
    assert "Q2 weight" not in fields
    assert "Q2 imported_attainment" in fields


def test_diff_reports_changed_fields_with_old_and_new(db):
    p, _, _ = _seed_product(db)
    book = _only_book([_row(kr_name="Выручка", target="150", fact="130")])
    out = diff(db, book, p.id, 2026)
    changes = {c["field"]: (c["from"], c["to"])
               for c in out["goals"][0]["metrics"][0]["changes"]}
    assert changes["Q2 target"] == (100.0, 150.0)
    assert changes["Q2 result"] == (120.0, 130.0)


def test_diff_blank_file_value_is_not_a_change(db):
    # The seeded metric has a hand-written methodology; the file is silent about
    # it, so it must not show up as a change (nor be overwritten on apply).
    p, _, _ = _seed_product(db)
    book = _only_book([_row(kr_name="Выручка", descr="")])
    out = diff(db, book, p.id, 2026)
    fields = [c["field"] for c in out["goals"][0]["metrics"][0]["changes"]]
    assert "methodology" not in fields


def test_diff_orphans_are_scoped_to_periods_present_in_the_file(db):
    p, ag, _ = _seed_product(db)
    # A metric that only exists in Q3, while the file covers Q2 only.
    m3 = Metric(product_id=p.id, arch_goal_id=ag.id, year=2026, name="Только Q3",
                sort_order=2)
    m3.quarters.append(MetricQuarter(quarter=3, weight=Decimal("10")))
    db.add(m3); db.commit()

    q2_only = _only_book([_row(kr_name="Выручка", period="Q2")])
    out = diff(db, q2_only, p.id, 2026)
    assert out["orphans"] == []           # Q3 is simply not covered by the file

    # Now a file that does cover Q3 but omits that metric -> it is an orphan.
    covers_q3 = _only_book([
        _row(kr_name="Выручка", period="Q2", wq2="100", wq3="100"),
        _row(kr_name="Выручка", period="Q3", wq2="100", wq3="100"),
    ])
    out = diff(db, covers_q3, p.id, 2026)
    assert [o["name"] for o in out["orphans"]] == ["Только Q3"]
    assert out["counts"]["orphan"] == 1


def test_diff_new_product_is_all_new(db):
    book = _only_book([_row()])
    out = diff(db, book, None, 2026)
    assert out["counts"]["new"] == 1
    assert out["orphans"] == []
    assert out["goals"][0]["status"] == "new"
