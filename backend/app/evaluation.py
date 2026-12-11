"""Attainment extraction from an exported goal/KR workbook.

The export has one row per key result (КР), with the objective's own columns
(number, name, per-period weight) repeated across every row belonging to it. So
one pass groups rows by "Номер цели" and the page's objective spine falls out.

Attainment is the export's own "Прогресс КР" column, taken as given — the file
is the authority, and Целевое/Фактическое ride along as context for reading a
row rather than as inputs to a formula.

Rollups are deliberately not computed here. Key results can be opted out of
their objective on the page, which changes every level above them, so the front
end owns all averaging and this module returns the leaves plus their weights.

Nothing here touches the database: a workbook is read and thrown away.
"""

from __future__ import annotations

from app.exportfmt import (
    ExtractionNotConfigured,
    as_fraction as _as_fraction,
    direction as _direction,
    f as _f,
    find_header as _find_header,
    load_rows,
    num as _num,
)

__all__ = ["ExtractionNotConfigured", "extract"]


def extract(payload: bytes, *, product_id: int, year: int, quarter: int) -> dict:
    rows = load_rows(payload, "workbook.xlsx")
    header_at, col = _find_header(rows)

    def cell(row: list, key: str):
        idx = col.get(key)
        return row[idx] if idx is not None and idx < len(row) else None

    # Pass one: every KR row, ungrouped, so the progress columns can be put on a
    # common scale before anything is averaged.
    raw: list[dict] = []
    for row in rows[header_at + 1:]:
        if not any(c is not None and str(c).strip() for c in row):
            continue
        name = str(cell(row, "kr_name") or "").strip()
        obj_name = str(cell(row, "obj_name") or "").strip()
        if not name and not obj_name:
            continue
        raw.append({
            "obj_no": str(cell(row, "obj_no") or obj_name).strip(),
            "obj_name": obj_name or "—",
            "obj_progress": _num(cell(row, "obj_progress")),
            "id": str(cell(row, "kr_id") or f"{obj_name}·{name}").strip(),
            "name": name or "—",
            "unit": str(cell(row, "unit") or "").strip() or None,
            "target": _num(cell(row, "target")),
            "result": _num(cell(row, "fact")),
            "start": _num(cell(row, "start")),
            "weight": _num(cell(row, "kr_weight")),
            "obj_weight": _num(cell(row, f"w{quarter}")),
            "direction": _direction(cell(row, "scale")),
            "kr_progress": _num(cell(row, "kr_progress")),
        })
    if not raw:
        raise ValueError("No key-result rows found in this workbook.")

    for kr, frac in zip(raw, _as_fraction([r["kr_progress"] for r in raw])):
        kr["attainment"] = _f(frac)
    for kr, frac in zip(raw, _as_fraction([r["obj_progress"] for r in raw])):
        kr["obj_progress"] = _f(frac)

    # Pass two: group into objectives, preserving the file's row order.
    objectives: list[dict] = []
    index: dict[str, dict] = {}
    for kr in raw:
        obj = index.get(kr["obj_no"])
        if obj is None:
            obj = index[kr["obj_no"]] = {
                "number": kr["obj_no"], "name": kr["obj_name"],
                "weight": _f(kr["obj_weight"]),
                "file_progress": kr["obj_progress"],
                "key_results": [],
            }
            objectives.append(obj)
        obj["key_results"].append({
            "id": kr["id"], "name": kr["name"], "unit": kr["unit"],
            "target": _f(kr["target"]), "result": _f(kr["result"]),
            "weight": _f(kr["weight"]),
            "inverted": kr["direction"] == "lower_better",
            "attainment": kr["attainment"],
        })

    return {
        "product_id": product_id, "year": year, "quarter": quarter,
        "objectives": objectives,
    }
