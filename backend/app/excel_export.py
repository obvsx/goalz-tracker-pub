"""Excel export: the app's numbers as a formatted workbook.

One "Portfolio" sheet (every product's weighted result per period) and one sheet
per product with every objective and key result: weight, plan, fact and
attainment for Q1–Q4 and the full year. All figures come from
`build_dashboard`, so the file shows exactly what the app shows.
"""

from __future__ import annotations

import re
from datetime import date
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.hyperlink import Hyperlink
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.dashboard import build_dashboard
from app.models import Product

PERIODS = [(1, "Q1"), (2, "Q2"), (3, "Q3"), (4, "Q4"), (0, "FY")]

INK = "1F2328"
MUTED = "6E7781"
HEAD_FILL = PatternFill("solid", fgColor="EEF1F4")
GROUP_FILL = PatternFill("solid", fgColor="F6F8FA")
COLOR_FILL = {
    "green": PatternFill("solid", fgColor="D8F0DF"),
    "orange": PatternFill("solid", fgColor="FBE7C9"),
    "red": PatternFill("solid", fgColor="F8D7D5"),
}
COLOR_FONT = {"green": "1A7F37", "orange": "9A5B00", "red": "B42318"}
THIN = Side(style="thin", color="D0D7DE")
BOX = Border(top=THIN, bottom=THIN, left=THIN, right=THIN)
BOLD = Font(bold=True, color=INK)
TITLE = Font(bold=True, size=14, color=INK)
NOTE = Font(italic=True, color=MUTED)
PCT = "0.0%"
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
NUM = "#,##0.########"


def _sheet_title(name: str, used: set[str]) -> str:
    """Excel sheet names: ≤31 chars, none of []:*?/\\, unique (case-insensitive)."""
    base = re.sub(r"[\[\]:*?/\\]", " ", name).strip()[:31] or "Product"
    title, n = base, 2
    while title.lower() in used:
        suffix = f" ({n})"
        title, n = base[:31 - len(suffix)] + suffix, n + 1
    used.add(title.lower())
    return title


def _put(ws, row: int, col: int, value, *, fmt: str | None = None, font=None, fill=None,
         wrap: bool = False, border: bool = True):
    c = ws.cell(row=row, column=col, value=value)
    if isinstance(value, str) and value[:1] in FORMULA_START:
        c.data_type = "s"  # names and units are text, never formulas
    if fmt:
        c.number_format = fmt
    if font:
        c.font = font
    if fill:
        c.fill = fill
    if border:
        c.border = BOX
    c.alignment = Alignment(vertical="top", wrap_text=wrap)
    return c


def _attainment(ws, row: int, col: int, value, color: str | None, bold: bool = False):
    c = _put(ws, row, col, value, fmt=PCT, font=Font(bold=bold, color=INK))
    if value is not None and color in COLOR_FILL:
        c.fill = COLOR_FILL[color]
        c.font = Font(bold=bold, color=COLOR_FONT[color])
    return c


def _has_fact(m) -> bool:
    return m.result is not None or m.attainment_manual


def _total(board):
    """The period's weighted result, or None before any fact is in."""
    if not board.weight_sum or not any(_has_fact(m) for g in board.groups for m in g.metrics):
        return None
    return board.weighted_result


def _dashboards(db: Session, product: Product, year: int) -> dict:
    return {q: build_dashboard(db, product.id, year, q) for q, _ in PERIODS}


def _product_sheet(ws, product: Product, year: int, boards: dict) -> None:
    fy = boards[0]
    ws.sheet_view.showGridLines = False
    _put(ws, 1, 1, f"{product.name} · {year}", font=TITLE, border=False)
    owner = f"Owner: {product.cpo_name}" if product.cpo_name else ""
    _put(ws, 2, 1, "  ·  ".join(x for x in (owner, f"exported {date.today():%d.%m.%Y}") if x),
         font=NOTE, border=False)

    fixed = ["Objective / key result", "Type", "Unit"]
    head = 4
    for i, label in enumerate(fixed, start=1):
        _put(ws, head, i, label, font=BOLD, fill=HEAD_FILL)
        ws.merge_cells(start_row=head, start_column=i, end_row=head + 1, end_column=i)
    col = len(fixed) + 1
    for _, label in PERIODS:
        _put(ws, head, col, label, font=BOLD, fill=HEAD_FILL)
        ws.merge_cells(start_row=head, start_column=col, end_row=head, end_column=col + 3)
        for j, sub in enumerate(("Weight", "Plan", "Fact", "%")):
            _put(ws, head + 1, col + j, sub, font=BOLD, fill=HEAD_FILL)
            ws.cell(row=head, column=col + j).border = BOX
        col += 4
    last_col = col - 1

    row = head + 2
    # The product total first, like the app's header.
    _put(ws, row, 1, "Weighted result", font=BOLD, fill=GROUP_FILL)
    for i in (2, 3):
        _put(ws, row, i, None, fill=GROUP_FILL)
    col = len(fixed) + 1
    for q, _ in PERIODS:
        b = boards[q]
        _put(ws, row, col, b.weight_sum or None, fmt=NUM, fill=GROUP_FILL)
        for j in (1, 2):
            _put(ws, row, col + j, None, fill=GROUP_FILL)
        value = _total(b)
        _attainment(ws, row, col + 3, value, b.semaforo_color, bold=True)
        col += 4
    row += 1

    if not fy.groups:
        _put(ws, row, 1, "No goals for this year yet.", font=NOTE, border=False)
    # Objectives and key results keep the app's order; other periods are matched by id.
    by_period = {q: {g.id: (g, {m.id: m for m in g.metrics}) for g in boards[q].groups}
                 for q, _ in PERIODS}
    for g in fy.groups:
        _put(ws, row, 1, g.name, font=BOLD, fill=GROUP_FILL, wrap=True)
        for i in (2, 3):
            _put(ws, row, i, None, fill=GROUP_FILL)
        col = len(fixed) + 1
        for q, _ in PERIODS:
            pg = by_period[q].get(g.id, (None, {}))[0]
            _put(ws, row, col, pg.weight if pg else None, fmt=NUM, fill=GROUP_FILL)
            for j in (1, 2):
                _put(ws, row, col + j, None, fill=GROUP_FILL)
            started = pg and pg.weight and any(_has_fact(m) for m in pg.metrics)
            _attainment(ws, row, col + 3, pg.subtotal if started else None,
                        pg.semaforo_color if pg else None)
            col += 4
        row += 1
        for m in g.metrics:
            _put(ws, row, 1, "    " + m.name, wrap=True)
            _put(ws, row, 2, m.kr_type)
            _put(ws, row, 3, m.unit)
            col = len(fixed) + 1
            for q, _ in PERIODS:
                pm = by_period[q].get(g.id, (None, {}))[1].get(m.id)
                if pm is None:
                    for j in range(4):
                        _put(ws, row, col + j, None)
                else:
                    _put(ws, row, col, pm.weight, fmt=NUM)
                    _put(ws, row, col + 1, pm.target, fmt=NUM)
                    _put(ws, row, col + 2, pm.result, fmt=NUM)
                    scored = (pm.target is not None and pm.result is not None) or pm.attainment_manual
                    _attainment(ws, row, col + 3, pm.attainment if scored else None,
                                pm.attainment_color)
                col += 4
            row += 1

    notes = [n for n in (fy.rules_note, None if fy.weights_valid or not fy.groups
                         else "Weights do not add up: the result is not final.") if n]
    for n in notes:
        row += 1
        _put(ws, row, 1, n, font=NOTE, border=False)

    ws.column_dimensions["A"].width = 56
    ws.column_dimensions["B"].width = 12
    ws.column_dimensions["C"].width = 10
    for c in range(len(fixed) + 1, last_col + 1):
        ws.column_dimensions[get_column_letter(c)].width = 9 if (c - len(fixed)) % 4 == 1 else 11
    ws.freeze_panes = ws.cell(row=head + 2, column=len(fixed) + 1)
    ws.print_title_rows = f"{head}:{head + 1}"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True


def build_workbook(db: Session, year: int, product_id: int | None = None) -> bytes:
    """The workbook for `year`: every product, or only `product_id`."""
    query = select(Product).order_by(Product.sort_order, Product.id)
    if product_id is not None:
        query = query.where(Product.id == product_id)
    products = db.scalars(query).all()
    if product_id is not None and not products:
        raise ValueError("product not found")

    wb = Workbook()
    summary = wb.active
    summary.title = "Portfolio"
    summary.sheet_view.showGridLines = False
    _put(summary, 1, 1, f"Goals {year}", font=TITLE, border=False)
    _put(summary, 2, 1, f"exported {date.today():%d.%m.%Y} · weighted result per period",
         font=NOTE, border=False)
    for i, label in enumerate(["Product", "Owner"] + [p for _, p in PERIODS], start=1):
        _put(summary, 4, i, label, font=BOLD, fill=HEAD_FILL)

    used = {"portfolio"}
    for r, product in enumerate(products, start=5):
        boards = _dashboards(db, product, year)
        title = _sheet_title(product.name, used)
        ws = wb.create_sheet(title)
        _product_sheet(ws, product, year, boards)
        link = _put(summary, r, 1, product.name)
        link.hyperlink = Hyperlink(ref=link.coordinate, location=f"'{title}'!A1")
        link.font = Font(color="0969DA", underline="single")
        _put(summary, r, 2, product.cpo_name)
        for i, (q, _) in enumerate(PERIODS, start=3):
            b = boards[q]
            _attainment(summary, r, i, _total(b),
                        b.semaforo_color)
    summary.column_dimensions["A"].width = 28
    summary.column_dimensions["B"].width = 22
    for i in range(3, 3 + len(PERIODS)):
        summary.column_dimensions[get_column_letter(i)].width = 10
    summary.freeze_panes = "C5"

    out = BytesIO()
    wb.save(out)
    return out.getvalue()
