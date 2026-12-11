"""Reading the goals-system export template (sheet "Цели"); fictional data only."""
from decimal import Decimal
import json

from app import exportfmt as fmt
from app.importing import parse
from tests.export_helpers import export_row, export_xlsx


def _books(rows, **kw):
    return parse(export_xlsx(rows, **kw), "export.xlsx")


def _only_metric(book):
    (goal,) = book["goals"]
    (metric,) = goal["metrics"]
    return metric


def test_template_headers_bind_every_needed_column():
    rows = fmt.load_rows(export_xlsx([export_row()]), "x.xlsx")
    _, col = fmt.find_header(rows)
    for key in ("kr_id", "person", "kr_owner", "product_name", "kr_type", "goal_status",
                "kpi_min", "kpi_min_progress", "kpi_max", "kpi_max_progress", "fact_date",
                "obj_description", "obj_progress_manual", "start"):
        assert key in col, key
    assert col["person"] != col["kr_owner"]
    assert col["obj_progress_manual"] != col["obj_progress"]


def test_groups_by_product_name_else_person():
    books = _books([
        export_row(product="Аудио", kr="A", kr_id="1"),
        export_row(product="Аудио", kr="B", kr_id="2"),
        export_row(product="", kr="C", kr_id="3"),
    ])
    keys = sorted((b["group_key"], b["grouped_by"]) for b in books)
    assert keys == [("Аудио", "product"), ("Тестов Т.", "person")]
    person_book = next(b for b in books if b["grouped_by"] == "person")
    assert person_book["suggested_name"] == "Тестов Т."
    assert person_book["cpo_name"] == "Тестов Т."
    assert person_book["owner_code"] == "code-0001"
    assert any("Тестов Т." in w for w in person_book["warnings"])
    product_book = next(b for b in books if b["grouped_by"] == "product")
    assert product_book["suggested_name"] == "Аудио"
    assert product_book["source_key"] == "Аудио"


def test_same_kr_two_quarters_two_ids_is_one_metric():
    (book,) = _books([
        export_row(period="Q1", kr_id="835677", target="32", fact="35"),
        export_row(period="Q2", kr_id="835682", target="35", fact="36.53"),
    ])
    m = _only_metric(book)
    assert m["periods"]["1"]["source_kr_id"] == "835677"
    assert m["periods"]["2"]["source_kr_id"] == "835682"
    assert m["periods"]["2"]["result"] == 36.53


def test_kr_type_kpi_points_start_and_fact_date():
    (book,) = _books([export_row(kr_type="KPI", kpi_min="20", kpi_min_progress="50",
                                 kpi_max="40", kpi_max_progress="120",
                                 fact_date="31.03.2026")])
    m = _only_metric(book)
    assert m["kr_type"] == "kpi"
    assert m["start_value"] == 29.0
    assert m["kpi_points"]["1"] == {"min": 20.0, "min_coef": 0.5, "max": 40.0, "max_coef": 1.2}
    assert m["periods"]["1"]["result_date"] == "2026-03-31"


def test_kr_type_values():
    assert fmt.kr_type_of("бинарный") == "binary"
    assert fmt.kr_type_of(" Метрический ") == "metric"
    assert fmt.kr_type_of("KPI") == "kpi"
    assert fmt.kr_type_of("развитие") == "development"
    assert fmt.kr_type_of("адаптации") == "adaptation"
    assert fmt.kr_type_of("") is None
    assert fmt.kr_type_of("что-то") is None


def test_parse_date_forms():
    from datetime import date, datetime
    assert fmt.parse_date("05.10.2023") == "2023-10-05"
    assert fmt.parse_date(datetime(2026, 3, 31, 0, 0)) == "2026-03-31"
    assert fmt.parse_date(date(2026, 6, 30)) == "2026-06-30"
    assert fmt.parse_date(46112) == "2026-03-31"
    assert fmt.parse_date("") is None
    assert fmt.parse_date("скоро") is None


def test_status_not_agreed_marks_book_draft():
    (draft,) = _books([export_row(status="нет согласования")])
    assert draft["draft"] is True
    (ok,) = _books([export_row(status="Согласована")])
    assert ok["draft"] is False


def test_goal_description_and_manual_progress():
    (book,) = _books([export_row(goal_descr="Зачем эта цель", goal_progress_manual="120")])
    (goal,) = book["goals"]
    assert goal["description"] == "Зачем эта цель"
    assert goal["source_progress"] == {"1": 120.0}


def test_text_numbers_and_garbage():
    (book,) = _books([export_row(fact="36,53", wq1="50%", target="n/a")])
    m = _only_metric(book)
    assert m["periods"]["1"]["result"] == 36.53
    assert m["periods"]["1"]["weight"] == 50.0
    assert m["periods"]["1"]["target"] is None
    assert any("Выручка" in w and "n/a" in w for w in book["warnings"])


def test_instruction_sheet_first_still_reads_goals_sheet():
    plain = _books([export_row()])
    with_instr = _books([export_row()], extra_sheet_first=True)
    assert json.dumps(plain, sort_keys=True) == json.dumps(with_instr, sort_keys=True)


def test_hr_columns_not_in_book():
    (book,) = _books([export_row(tab_no="777123", position="Руководитель-секрет",
                                 div1="Отдел-секрет")])
    text = json.dumps(book, ensure_ascii=False)
    for secret in ("777123", "Руководитель-секрет", "Отдел-секрет"):
        assert secret not in text


def test_id_shared_by_two_krs_is_not_used_for_matching():
    (book,) = _books([export_row(kr="A", kr_id="7"), export_row(kr="B", kr_id="7")])
    metrics = book["goals"][0]["metrics"]
    assert [m["periods"]["1"]["source_kr_id"] for m in metrics] == [None, None]
    assert any("7" in w and "several" in w for w in book["warnings"])


def test_blank_status_is_a_draft():
    (book,) = _books([export_row(status=""), export_row(kr="B", kr_id="2", status="согласована")])
    assert book["draft"] is True
    (no_column,) = parse(export_xlsx([export_row()], drop=("status",)), "x.xlsx")
    assert no_column["draft"] is False


def test_rows_without_product_and_person_are_skipped_not_grouped_by_department():
    books = _books([export_row(product="Аудио"),
                    export_row(product="", person="", kr_owner="", kr="B", kr_id="2",
                               div1="Отдел-секрет")])
    assert [b["group_key"] for b in books] == ["Аудио"]
    assert any("1 row(s)" in w and "skipped" in w for w in books[0]["warnings"])
    assert "Отдел-секрет" not in json.dumps(books, ensure_ascii=False)


def test_unreadable_date_and_kr_type_are_warned():
    (book,) = _books([export_row(fact_date="n/a", kr_type="что-то")])
    assert any("n/a" in w for w in book["warnings"])
    assert any("что-то" in w for w in book["warnings"])


def test_unit_conflict_between_quarters_is_reported_when_q1_has_no_start():
    (book,) = _books([export_row(period="Q1", kr_id="1", start="", unit="%"),
                      export_row(period="Q2", kr_id="2", start="29", unit="шт")])
    m = _only_metric(book)
    assert any(c["field"] == "unit" for c in m["conflicts"])


def test_nan_and_infinity_are_not_numbers():
    """Deferred minor: "NaN" / "inf" text parsed as Decimal and crashed analyse with a 500."""
    from app import exportfmt
    for text in ("NaN", "nan", "inf", "-Infinity", "sNaN"):
        assert exportfmt.num(text) is None, text
    assert exportfmt.num(float("nan")) is None
    assert exportfmt.num(float("inf")) is None
    assert exportfmt.num("12,5") == Decimal("12.5")


def test_product_named_like_a_person_keeps_two_groups():
    """Deferred minor: both groups got group_key "Тестов Т.", so one decision applied to both."""
    books = _books([
        export_row(product="Тестов Т.", kr="A", kr_id="1"),
        export_row(product="", kr="B", kr_id="2"),
    ])
    assert len(books) == 2
    assert len({b["group_key"] for b in books}) == 2
    assert next(b for b in books if b["grouped_by"] == "product")["group_key"] == "Тестов Т."


def test_manual_goal_progress_is_stored_as_percent_whatever_the_file_scale():
    """Deferred minor: a fraction (0.85) was shown as "0,85 %"."""
    as_fraction = _books([export_row(kr="A", kr_id="1", goal_progress_manual="0.85")])
    as_percent = _books([export_row(kr="A", kr_id="1", goal_progress_manual="85")])
    assert as_fraction[0]["goals"][0]["source_progress"] == {"1": 85.0}
    assert as_percent[0]["goals"][0]["source_progress"] == {"1": 85.0}
