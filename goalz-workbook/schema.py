"""The field spec (spec/fields.json) and per-value normalisation/validation."""
from __future__ import annotations

import datetime as _dt
import json
import os
import re
from dataclasses import dataclass, field

HERE = os.path.dirname(os.path.abspath(__file__))
SPEC_PATH = os.path.join(HERE, "spec", "fields.json")
FORMS = ["company_export", "kpi_card", "admin_form", "deck", "other"]
MODEL_SHEETS = ["Iterations", "Settings", "Items", "Plan", "Facts", "Issues", "Issue checks"]


@dataclass
class Column:
    name: str
    type: str = "text"
    required: bool = False
    values: list = field(default_factory=list)
    pattern: str = ""
    meaning: str = ""
    look_in: dict = field(default_factory=dict)
    fill_only_if: str = ""
    leave_as: str = ""
    examples: list = field(default_factory=list)
    dont_confuse: str = ""

    def __getitem__(self, k):  # convenient in tests: col["meaning"]
        return getattr(self, k)


@dataclass
class SheetSpec:
    name: str
    written_by: str
    columns: list

    def column(self, name: str) -> Column:
        for c in self.columns:
            if c.name == name:
                return c
        raise KeyError("%s has no column %s" % (self.name, name))

    @property
    def names(self) -> list:
        return [c.name for c in self.columns]


@dataclass
class Spec:
    format_version: int
    sheets: list
    patterns: dict
    settings_keys: dict

    def sheet(self, name: str) -> SheetSpec:
        for s in self.sheets:
            if s.name == name:
                return s
        raise KeyError(name)


_CACHE = {}


def load_spec(path: str | None = None) -> Spec:
    path = path or SPEC_PATH
    if path in _CACHE:
        return _CACHE[path]
    with open(path, encoding="utf-8") as f:
        raw = json.load(f)
    patterns = raw.get("patterns", {})
    sheets = []
    for s in raw["sheets"]:
        cols = []
        for c in s["columns"]:
            c = dict(c)
            if c.get("pattern") in patterns:
                c["pattern"] = patterns[c["pattern"]]
            cols.append(Column(**c))
        sheets.append(SheetSpec(s["name"], s["written_by"], cols))
    spec = Spec(raw["format_version"], sheets, patterns, raw.get("settings_keys", {}))
    _CACHE[path] = spec
    return spec


# ---------------------------------------------------------------- values

_PLAIN_NUM = re.compile(r"^-?\d+(\.\d+)?$")
# "1,234" / "12,345" / "-123,456": a thousands comma or a decimal comma, the text cannot tell.
_AMBIGUOUS_COMMA = re.compile(r"^-?[1-9]\d{0,2},\d{3}$")
_SPACES = re.compile(r"[\s   ]")
_MINUS = str.maketrans({"−": "-", "–": "-", "—": "-"})


def normalise_number(raw: str):
    """'4,19' → '4.19'; '1 278' → '1278'; '1.5E-3' → '0.0015'. Returns (value, error)."""
    s = _SPACES.sub("", raw.translate(_MINUS))
    if s.startswith("+"):
        s = s[1:]
    if "," in s and "." not in s and s.count(",") == 1:
        if _AMBIGUOUS_COMMA.match(s):
            return raw, ("ambiguous number: %r can be %s (thousands) or %s (decimal); copy it into the *_text "
                         "column and write the number you mean with a dot decimal, e.g. %s or %s") % (
                raw, s.replace(",", ""), s.replace(",", "."), s.replace(",", ""), s.replace(",", "."))
        s = s.replace(",", ".")
    if _PLAIN_NUM.match(s):
        return _trim(s), None
    if re.match(r"^-?\d+(\.\d+)?[eE][-+]?\d+$", s):
        f = float(s)
        return _trim(_fmt_float(f)), None
    return raw, "not a plain number: %r (write digits with a dot decimal, e.g. 4.19; put text into the *_text column)" % raw


def _fmt_float(f: float) -> str:
    if f.is_integer() and abs(f) < 1e16:
        return str(int(f))
    s = repr(f)
    if "e" in s or "E" in s:
        s = ("%.15f" % f).rstrip("0").rstrip(".")
    return s


def _trim(s: str) -> str:
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    if s in ("-0", ""):
        s = "0"
    return s


def to_float(v: str):
    try:
        return float(v) if v not in ("", None) else None
    except ValueError:
        return None


def _date(raw: str):
    s = raw.strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", s)
    try:
        if m:
            d = _dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            return d.isoformat(), None
        m = re.match(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})$", s)
        if m:
            d = _dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
            return d.isoformat(), None
        m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})$", s)
        if m:  # treat as DD/MM/YYYY (Russian sources)
            d = _dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
            return d.isoformat(), None
        if re.match(r"^\d{4,5}(\.0+)?$", s):  # Excel serial date
            d = _dt.date(1899, 12, 30) + _dt.timedelta(days=int(float(s)))
            return d.isoformat(), None
        m = re.match(r"^(\d{4}-\d{2}-\d{2})[T ]\d{2}:\d{2}", s)
        if m:
            return _date(m.group(1))
    except ValueError:
        pass
    return raw, "not a date: %r (write YYYY-MM-DD)" % raw


def normalise(col: Column, raw: str):
    """(normalised value, error or None). Empty is always valid here."""
    if raw is None:
        raw = ""
    raw = str(raw)
    s = raw.strip()
    if s == "":
        return "", None
    t = col.type
    if t == "text":
        return s, None
    if t in ("number", "percent"):
        if t == "percent" and s.endswith("%"):
            s = s[:-1].strip()
        return normalise_number(s)
    if t == "integer":
        v, err = normalise_number(s)
        if err:
            return v, err
        if "." in v:
            return raw, "not a whole number: %r" % raw
        return v, None
    if t == "date":
        return _date(s)
    if t == "enum":
        key = s.lower().replace(" ", "_")
        if key in col.values:
            return key, None
        low = {v.lower(): v for v in col.values}
        if s.lower() in low:
            return low[s.lower()], None
        return raw, "%r is not allowed; use one of: %s" % (raw, " | ".join(col.values))
    if t == "id":
        v = s.upper() if col.pattern else s
        if col.pattern and not re.match(col.pattern, v):
            return raw, "%r is not a valid ID (pattern %s)" % (raw, col.pattern)
        return v, None
    if t == "id_list":
        parts = [p.strip().upper() for p in re.split(r"[;,]", s) if p.strip()]
        bad = [p for p in parts if col.pattern and not re.match(col.pattern, p)]
        if bad:
            return raw, "invalid ID(s) %s (pattern %s)" % (", ".join(bad), col.pattern)
        return ";".join(parts), None
    return s, None


def normalise_setting(spec: Spec, key: str, raw: str):
    rule = spec.settings_keys.get(key)
    if rule is None:
        return raw, "unknown settings key %r" % key
    s = (raw or "").strip()
    if s == "":
        return "", "empty value for %s (leave the row out instead)" % key
    if rule["type"] == "grades":
        g = _SPACES.sub("", s).replace(",", ".")
        g = g.replace("–", "-")
        if not re.match(spec.patterns["grades"], g):
            return raw, "grades must look like A:125-150;B:111-124.9 (percents)"
        return g, None
    col = Column(key, rule["type"], values=rule.get("values", []))
    if rule["type"] == "number":
        col.type = "percent"
    return normalise(col, s)
