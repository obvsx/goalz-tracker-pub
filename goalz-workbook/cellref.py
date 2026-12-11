"""Long texts copied by the script, not retyped by the model (spec 2026-12-10, piece 3).

In [Items] the model may write a long-text field (methodology, formula, data_source) as a reference to
the source cell that holds it: `=<sheet>!<cell>`, e.g. `=паспорт метрик!F7`. On submit the script puts
the exact text of that cell in its place, so a long methodology is never shortened, paraphrased or
mistyped. Several cells join with " + ": `=паспорт метрик!F7 + паспорт метрик!F8` (one paragraph each).
A reference to a missing sheet or an empty cell refuses the part, with the reason."""
from __future__ import annotations

import re

from xlsx import read_sheets_raw

LONG_TEXT_FIELDS = ("methodology", "formula", "data_source")
_ONE = re.compile(r"^\s*(?P<sheet>.+?)\s*!\s*\$?(?P<col>[A-Za-z]{1,3})\$?(?P<row>\d+)\s*$")


def is_ref(value: str) -> bool:
    """`=sheet!A1` (or several joined by " + "). A spreadsheet formula such as `=SUM(Лист!B2:B5)` or
    a range is the KR's own text, not a reference to copy (review 2026-12-11, K7)."""
    v = (value or "").lstrip()
    return v.startswith("=") and "!" in v and "(" not in v and not re.search(r"![^+]*:", v)


def _col0(letters: str) -> int:
    n = 0
    for ch in letters.upper():
        n = n * 26 + (ord(ch) - 64)
    return n - 1


class CellReader:
    """The cells of one source file, read once; sheet names match case- and space-insensitively."""

    def __init__(self, path: str):
        self.sheets = {}
        for name, _state, cells in read_sheets_raw(path):
            self.sheets[name] = cells
        self._fold = {self._key(n): n for n in self.sheets}

    @staticmethod
    def _key(name: str) -> str:
        return re.sub(r"\s+", " ", name or "").strip().casefold()

    def text(self, ref: str) -> tuple[str | None, str | None]:
        """(text, None) or (None, reason) for one `sheet!A1` reference."""
        m = _ONE.match(ref)
        if not m:
            return None, "%r is not a cell reference like 'паспорт метрик!F7'" % ref.strip()
        sheet = m.group("sheet").strip()
        if len(sheet) >= 2 and sheet[0] == sheet[-1] == "'":  # Excel quotes names with spaces: 'my sheet'!A1
            sheet = sheet[1:-1].replace("''", "'")
        name = self._fold.get(self._key(sheet))
        if name is None:
            return None, "no sheet %r in the source (sheets: %s)" % (sheet, ", ".join(self.sheets))
        v = self.sheets[name].get((int(m.group("row")) - 1, _col0(m.group("col"))), "")
        if not str(v).strip():
            return None, "cell %s!%s%s is empty" % (name, m.group("col").upper(), m.group("row"))
        return str(v).strip(), None


def resolve_rows(rows: list, reader: CellReader) -> list:
    """Replace `=sheet!cell` values of LONG_TEXT_FIELDS in [Items] rows (dicts, changed in place).
    Returns errors as 'line <item>: <field>: <reason>'; nothing is changed when there are errors."""
    errors, todo = [], []
    for r in rows:
        for f in LONG_TEXT_FIELDS:
            v = r.get(f, "")
            if not is_ref(v):
                continue
            texts = []
            for part in v.lstrip()[1:].split(" + "):
                t, why = reader.text(part)
                if why:
                    errors.append("[Items] %s: %s: %s" % (r.get("item_id", "?"), f, why))
                else:
                    texts.append(t)
            todo.append((r, f, "\n\n".join(texts)))
    if errors:
        return errors
    for r, f, t in todo:
        r[f] = t
    return []
