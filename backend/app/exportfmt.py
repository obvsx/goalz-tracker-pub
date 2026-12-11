"""Reading the source system's goal/KR export.

Shared by /evaluate (reads a file and throws it away) and /import (reads the same
file and persists it). Everything here is pure parsing: no database, no scoring.

The export has one row per key result (КР), with the objective's own columns
(number, name, per-period weight) repeated across every row belonging to it.
Column headers carry trailing qualifiers ("Тип шкалы МКР", "Целевое значение МКР
или KPI"), so headers are matched on a normalized prefix rather than exactly —
but most-specific-first, so a loose prefix never steals a column from the
specific one that should own it.
"""

from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from io import BytesIO

from openpyxl import load_workbook


class ExtractionNotConfigured(RuntimeError):
    """Raised when the file does not look like a goal/KR export at all."""


# Canonical column -> the normalized header prefixes that identify it, listed
# most specific first. A column is awarded to the longest prefix that matches it,
# so a file carrying both "Тип шкалы" and "Тип шкалы МКР" binds `scale` to the
# МКР one rather than to whichever happens to sit further left.
COLUMNS: dict[str, tuple[str, ...]] = {
    # --- objective ---
    "obj_no": ("номер цели",),
    "obj_name": ("название цели",),
    "obj_progress": ("прогресс цели в периоде (расчетный)", "прогресс цели"),
    "goal_date": ("дата выполнения цели",),
    # --- key result ---
    # The goals system writes this header with Latin "KP"; older files use Cyrillic.
    "kr_id": ("id кр", "id kp"),
    "kr_type": ("тип кр",),
    "obj_description": ("описание цели",),
    "obj_progress_manual": ("прогресс цели в периоде (ручной)",),
    "goal_status": ("статус согласования цели",),
    "fact_date": ("дата факта",),
    "kpi_min": ("минимум (kpi)",),
    "kpi_min_progress": ("прогресс для минимума",),
    "kpi_max": ("максимум (kpi)",),
    "kpi_max_progress": ("прогресс для максимума",),
    "kr_name": ("название кр",),
    "kr_progress": ("прогресс кр",),
    "kr_weight": ("вес кр",),
    "kr_description": ("описание кр",),
    "kr_comment": ("комментарий к кр",),
    "unit": ("единица изменения", "единица"),
    "scale": ("тип шкалы мкр", "тип шкалы"),
    "start": ("начальное значение",),
    "target": ("целевое значение мкр или kpi", "целевое значение"),
    "fact": ("фактическое значение мкр или kpi", "фактическое значение"),
    "period": ("период выполнения кр",),
    "annual_flag": ("признак годового кр",),
    # --- book / owner, used by the import to split a file into products ---
    "owner_code": ("технический код участника",),
    # Product = "Название продукта"; when it is empty, the person (column D "ФИО").
    # "ФИО владельца КР" keeps going to kr_owner: the longer prefix wins it.
    "product_name": ("название продукта",),
    "person": ("фио",),
    "company": ("компания",),
    "division": ("подразделение",),
    "kr_owner": ("фио владельца кр",),
}

# Objective weight lives in a per-period column; quarter 0 is the full year.
OBJ_WEIGHT = {1: "вес цели q1", 2: "вес цели q2", 3: "вес цели q3",
              4: "вес цели q4", 0: "вес цели y"}

# "Тип шкалы" is a closed two-value field. Exact matches are checked first;
# the substring list below is only a fallback for unexpected wording.
_SCALE_HIGHER = ("больше - лучше", "больше-лучше", "больше лучше")
_SCALE_LOWER = ("меньше - лучше", "меньше-лучше", "меньше лучше")
# Wording that means a lower number is a better one.
_LOWER_BETTER = ("убыв", "сниж", "обратн", "меньше", "уменьш")


def norm(value) -> str:
    """Header/cell text, comparable: lowercased, single-spaced, dashes unified."""
    text = str(value or "").replace("\xa0", " ")
    text = re.sub(r"[‐-―]", "-", text)  # en/em dashes -> hyphen
    return re.sub(r"\s+", " ", text).strip().lower()


def find_header(rows: list[list]) -> tuple[int, dict[str, int]]:
    """Locate the header row and map canonical names onto column indexes.

    Export tools like to prepend title/filter rows, so the header is found by
    content rather than assumed to be row 1: the row matching the most known
    columns wins.

    Within a row, assignment is greedy by prefix length. Every (column, key,
    prefix) match is scored by how specific the prefix is, and the strongest
    pairings are taken first, so neither a key nor a column is claimed twice.
    """
    best: tuple[int, dict[str, int]] = (-1, {})
    for i, row in enumerate(rows[:20]):
        cells = [norm(c) for c in row]
        candidates: list[tuple[int, str, int]] = []  # (score, key, col index)
        for key, prefixes in COLUMNS.items():
            for prefix in prefixes:
                for j, text in enumerate(cells):
                    if text.startswith(prefix):
                        candidates.append((len(prefix), key, j))
        for quarter, prefix in OBJ_WEIGHT.items():
            for j, text in enumerate(cells):
                if text.startswith(prefix):
                    candidates.append((len(prefix), f"w{quarter}", j))

        found: dict[str, int] = {}
        taken: set[int] = set()
        for _, key, j in sorted(candidates, key=lambda c: -c[0]):
            if key in found or j in taken:
                continue
            found[key] = j
            taken.add(j)

        if len(found) > len(best[1]):
            best = (i, found)
    if len(best[1]) < 3:
        raise ExtractionNotConfigured(
            "This file has no recognizable goal/KR header row."
        )
    return best


def num(value) -> Decimal | None:
    """A cell as a number. Percent signs, spaces and commas are all survivable."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float, Decimal)):
        parsed = Decimal(str(value))
    else:
        text = str(value).strip().replace("%", "").replace("\xa0", "").replace(" ", "")
        if not text:
            return None
        try:
            parsed = Decimal(text.replace(",", "."))
        except InvalidOperation:
            return None
    # "NaN" / "inf" are valid Decimals but not numbers a goal can hold
    return parsed if parsed.is_finite() else None


def as_fraction(values: list[Decimal | None]) -> list[Decimal | None]:
    """Put a progress column on the 0–1 scale Goalz-tracker uses everywhere.

    Exports write progress either as a percentage (85) or as a fraction (0.85).
    The choice is a property of the column, not of a single cell, so it is
    decided once: anything above 2 can only be a percentage.
    """
    scale = Decimal(100) if any(v is not None and v > 2 for v in values) else Decimal(1)
    return [None if v is None else v / scale for v in values]


def fraction_scale(values: list[Decimal | None]) -> int:
    """The divisor as_fraction() would pick (100 or 1), so callers can report it."""
    return 100 if any(v is not None and v > 2 for v in values) else 1


def direction_of(scale_text) -> tuple[str, bool]:
    """(direction, recognized). Exact canonical wording first, heuristic second.

    Returning `recognized` matters for the import: an unrecognized scale silently
    defaulting to higher_better would persist a wrong direction, which inverts
    every attainment the metric ever shows. /evaluate can ignore the flag; the
    import surfaces it before writing.
    """
    text = norm(scale_text)
    if text in _SCALE_LOWER:
        return "lower_better", True
    if text in _SCALE_HIGHER:
        return "higher_better", True
    if not text:
        return "higher_better", False
    if any(k in text for k in _LOWER_BETTER):
        return "lower_better", False
    return "higher_better", False


def direction(scale_text) -> str:
    """Direction alone, for callers that do not care whether it was recognized."""
    return direction_of(scale_text)[0]


def f(value) -> float | None:
    return None if value is None else float(value)


_TRUE_WORDS = ("да", "yes", "true", "1", "истина")

# Roman numerals appear in some period columns ("II квартал").
_ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4}


def is_yes(value) -> bool:
    """Russian yes/no flag column -> bool. Anything unrecognized reads as no."""
    return norm(value) in _TRUE_WORDS


def parse_period(value) -> int | None:
    """"Период выполнения КР" -> 1..4, or None when it is not a quarter.

    Tolerates Q2 / КВ2 / "2 квартал" / "II квартал" and the Latin/Cyrillic
    homoglyph pair for Q's neighbours.
    """
    text = norm(value)
    if not text:
        return None
    m = re.search(r"\b(?:q|кв?)\.?\s*([1-4])\b", text)
    if m:
        return int(m.group(1))
    m = re.search(r"\b([1-4])\s*(?:кв|квартал|q)", text)
    if m:
        return int(m.group(1))
    m = re.search(r"\b(i{1,3}|iv)\b", text)
    if m:
        return _ROMAN.get(m.group(1))
    if text in {"1", "2", "3", "4"}:
        return int(text)
    return None


def parse_year(value) -> int | None:
    """Year out of a date cell: a real date object, or dd.mm.yyyy / yyyy-mm-dd."""
    if isinstance(value, (datetime, date)):
        return value.year
    text = str(value or "").strip()
    if not text:
        return None
    m = re.search(r"(19|20)\d{2}", text)
    return int(m.group(0)) if m else None


_KR_TYPES = {"бинарный": "binary", "метрический": "metric", "kpi": "kpi",
             "развитие": "development", "адаптации": "adaptation"}

_EXCEL_EPOCH = date(1899, 12, 30)


def kr_type_of(value) -> str | None:
    """"Тип КР" -> binary | metric | kpi | development | adaptation, else None."""
    return _KR_TYPES.get(norm(value))


def parse_date(value) -> str | None:
    """A date cell as ISO YYYY-MM-DD: dd.mm.yyyy text, a date, or an Excel serial."""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if 1 <= value < 2958466:
            return (_EXCEL_EPOCH + timedelta(days=int(value))).isoformat()
        return None
    text = str(value or "").strip()
    m = re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", text)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
        except ValueError:
            return None
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})(?:[ T].*)?", text)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
        except ValueError:
            return None
    return None


def load_rows(payload: bytes, filename: str) -> list[list]:
    """Read .xlsx or .csv into a plain list of rows.

    CSV encoding is decided by trying strict UTF-8 first and falling back to
    cp1251. The order matters and is not interchangeable: cp1251 decodes almost
    any byte sequence without raising, so trying it first would silently mojibake
    a UTF-8 file, while a genuine cp1251 file reliably fails strict UTF-8.
    """
    name = (filename or "").lower()
    if name.endswith(".csv"):
        text = _decode_csv(payload)
        sample = text[:8192]
        delimiter = ";" if sample.count(";") >= sample.count(",") else ","
        return [list(r) for r in csv.reader(io.StringIO(text), delimiter=delimiter)]

    try:
        wb = load_workbook(BytesIO(payload), data_only=True, read_only=True)
    except Exception as exc:  # openpyxl raises a grab-bag of errors on bad input
        raise ValueError("Could not read this file as an .xlsx workbook.") from exc
    sheets = {name: [list(r) for r in wb[name].iter_rows(values_only=True)]
              for name in wb.sheetnames}
    wb.close()
    return _goal_sheet(sheets)


def _goal_sheet(sheets: dict[str, list[list]]) -> list[list]:
    """The sheet holding the goal rows.

    The goals system's export has its data on "Цели" and may add an instruction
    sheet that repeats the header with sample rows. "Цели" wins when its header is
    recognised; otherwise the sheet whose header binds the most columns, the first
    such sheet on a tie (a single-sheet file behaves exactly as before).
    """
    scored = []
    for name, rows in sheets.items():
        try:
            _, col = find_header(rows)
        except ExtractionNotConfigured:
            continue
        if norm(name) == "цели":
            return rows
        scored.append((len(col), name))
    if not scored:
        return next(iter(sheets.values()), [])
    best = max(n for n, _ in scored)
    return sheets[next(name for n, name in scored if n == best)]


def _decode_csv(payload: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1251"):
        try:
            return payload.decode(encoding)
        except UnicodeDecodeError:
            continue
    # cp1251 practically never fails, but stay defensive rather than crash.
    return payload.decode("cp1251", errors="replace")
