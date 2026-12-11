"""GET /api/export.xlsx: the year as a workbook, with the app's own numbers."""
from io import BytesIO

import pytest
from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

import seed
from app.dashboard import build_dashboard
from app.excel_export import _sheet_title
from app.models import Product


@pytest.fixture
def seeded(db, db_engine, monkeypatch):
    monkeypatch.setattr(seed, "engine", db_engine)
    monkeypatch.setattr(seed, "SessionLocal", sessionmaker(bind=db_engine))
    seed.run()
    return db


def _book(resp):
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    return load_workbook(BytesIO(resp.content))


def test_whole_year_has_a_portfolio_and_a_sheet_per_product(seeded, client):
    wb = _book(client.get(f"/api/export.xlsx?year={seed.YEAR}"))
    names = [p.name for p in seeded.scalars(select(Product).order_by(Product.sort_order))]
    assert wb.sheetnames == ["Portfolio"] + names
    assert "attachment" in client.get(f"/api/export.xlsx?year={seed.YEAR}").headers["content-disposition"]

    summary = wb["Portfolio"]
    assert [summary.cell(4, c).value for c in range(1, 8)] == ["Product", "Owner", "Q1", "Q2", "Q3", "Q4", "FY"]
    first = seeded.scalars(select(Product).order_by(Product.sort_order)).first()
    assert summary.cell(5, 1).value == first.name
    assert summary.cell(5, 1).hyperlink.location == f"'{first.name}'!A1"
    q1 = build_dashboard(seeded, first.id, seed.YEAR, 1)
    assert summary.cell(5, 3).value == pytest.approx(q1.weighted_result)


def test_product_sheet_matches_the_dashboard(seeded, client):
    nimbus = seeded.scalars(select(Product).where(Product.name == "Nimbus")).one()
    wb = _book(client.get(f"/api/export.xlsx?year={seed.YEAR}&product_id={nimbus.id}"))
    assert wb.sheetnames == ["Portfolio", "Nimbus"]
    ws = wb["Nimbus"]
    assert ws["A1"].value == f"Nimbus · {seed.YEAR}"
    assert ws.freeze_panes == "D6"

    q1 = build_dashboard(seeded, nimbus.id, seed.YEAR, 1)
    col_a = [ws.cell(r, 1).value for r in range(1, ws.max_row + 1)]
    g = q1.groups[0]
    m = g.metrics[0]
    r = col_a.index("    " + m.name) + 1
    # Q1 block starts at column D: weight, plan, fact, %
    assert ws.cell(r, 4).value == pytest.approx(m.weight)
    assert ws.cell(r, 5).value == pytest.approx(m.target)
    assert ws.cell(r, 6).value == pytest.approx(m.result)
    assert ws.cell(r, 7).value == pytest.approx(m.attainment)
    assert ws.cell(r, 7).number_format == "0.0%"
    assert g.name in col_a
    # the total row
    assert ws.cell(6, 1).value == "Weighted result"
    assert ws.cell(6, 7).value == pytest.approx(q1.weighted_result)


def test_product_without_goals_says_so(seeded, client):
    ember = seeded.scalars(select(Product).where(Product.name == "Ember")).one()
    ws = _book(client.get(f"/api/export.xlsx?year={seed.YEAR}&product_id={ember.id}"))["Ember"]
    values = [ws.cell(r, 1).value for r in range(1, ws.max_row + 1)]
    assert "No goals for this year yet." in values


def test_unknown_product_is_404(seeded, client):
    assert client.get(f"/api/export.xlsx?year={seed.YEAR}&product_id=999999").status_code == 404


def test_sheet_titles_are_valid_and_unique():
    used = {"portfolio"}
    assert _sheet_title("A/B: c?", used) == "A B  c"
    long = "x" * 40
    assert _sheet_title(long, used) == "x" * 31
    assert _sheet_title(long, used) == "x" * 27 + " (2)"
    assert _sheet_title("Portfolio", used) == "Portfolio (2)"


def test_periods_without_facts_stay_blank(seeded, client):
    """The demo has no Q4 facts: Q4 shows no 0 % anywhere."""
    nimbus = seeded.scalars(select(Product).where(Product.name == "Nimbus")).one()
    wb = _book(client.get(f"/api/export.xlsx?year={seed.YEAR}&product_id={nimbus.id}"))
    q4 = build_dashboard(seeded, nimbus.id, seed.YEAR, 4)
    assert all(m.result is None for g in q4.groups for m in g.metrics)
    assert wb["Portfolio"].cell(5, 6).value is None
    ws = wb["Nimbus"]
    # Q4 block: columns P..S (4 + 3 * 4 = 16); its % column is 19
    assert all(ws.cell(r, 19).value is None for r in range(6, ws.max_row + 1))
    assert any(ws.cell(r, 17).value is not None for r in range(6, ws.max_row + 1))  # plans still shown


def test_text_that_looks_like_a_formula_stays_text(seeded, client):
    nimbus = seeded.scalars(select(Product).where(Product.name == "Nimbus")).one()
    nimbus.name = '=HYPERLINK("http://example.invalid","x")'
    nimbus.cpo_name = "@SUM(A1)"
    seeded.commit()
    wb = _book(client.get(f"/api/export.xlsx?year={seed.YEAR}&product_id={nimbus.id}"))
    cell = wb["Portfolio"].cell(5, 1)
    assert cell.data_type == "s" and cell.value.startswith("=HYPERLINK")
    assert wb["Portfolio"].cell(5, 2).data_type == "s"
