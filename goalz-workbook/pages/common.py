"""Small shared pieces of the static pages: numbers (ru-RU, as the web app), labels in plain words,
version and period states, and workbook discovery in a folder."""
from __future__ import annotations

import datetime as _dt
import os
import re
from decimal import Decimal

from pages.shell import esc
from pages.symbols import BAND_SHAPE, BAND_WORD, STATE_MARK, STATE_WORD

PERIODS = ("Q1", "Q2", "Q3", "Q4", "FY")
WB_NAME = re.compile(r"^(.+)_(\d{4})\.xlsx$")


# ---------------------------------------------------------------- numbers (as frontend/format.js)

def _group(int_part: str) -> str:
    out = []
    while len(int_part) > 3:
        out.insert(0, int_part[-3:])
        int_part = int_part[:-3]
    out.insert(0, int_part)
    return " ".join(out)


def fixed(v, decimals=2) -> str:
    if v is None or v == "":
        return "—"
    d = Decimal(str(v))
    q = abs(d).quantize(Decimal(1).scaleb(-decimals)) if decimals else abs(d).quantize(Decimal(1))
    s = format(q, "f")
    ip, _, fp = s.partition(".")
    out = _group(ip) + ("," + fp if fp else "")
    return ("-" if d < 0 and q != 0 else "") + out


def value(v) -> str:
    """A target or fact: up to 3 decimals for small numbers, none for large ones (as the app)."""
    if v is None or str(v).strip() == "":
        return ""
    try:
        d = Decimal(str(v))
    except Exception:  # noqa: BLE001
        return esc(str(v))  # a word in a number cell: shown, never as markup
    if not d.is_finite():
        return esc(str(v))
    digits = max(1, len(str(int(abs(d)))))
    return fixed(d, min(3, max(0, 4 - digits)))


def pct(fraction, decimals=2) -> str:
    """0.9600 → '96,00 %'."""
    if fraction is None:
        return "—"
    return fixed(Decimal(str(fraction)) * 100, decimals) + " %"


def weight(w) -> str:
    """An effective weight already in percent of the total."""
    if w is None or w == "":
        return ""
    return fixed(Decimal(str(w)), 2 if Decimal(str(w)) % 1 else 0) + " %"


def ddmm(iso: str) -> str:
    try:
        return _dt.date.fromisoformat((iso or "")[:10]).strftime("%d.%m.%Y")
    except ValueError:
        return iso or ""


# ---------------------------------------------------------------- marks

def band(att, scoring) -> str:
    """Semaforo band: its own shape plus a hidden word (never colour alone)."""
    if att is None:
        return ""
    color = scoring.semaforo_color(att)
    if color not in BAND_SHAPE:
        return ""
    return '<span class="pg-band band-%s" title="%s" aria-hidden="true">%s</span><span class="sr-only">band %s</span>' % (
        color, esc(BAND_WORD[color]), BAND_SHAPE[color], esc(BAND_WORD[color]))


def band_color(color: str) -> str:
    if color not in BAND_SHAPE:
        return ""
    return '<span class="pg-band band-%s" title="%s" aria-hidden="true">%s</span>' % (color, esc(BAND_WORD[color]), BAND_SHAPE[color])


def state_html(state: str, text: str) -> str:
    mark = STATE_MARK.get(state, "")
    return '<span class="st-mark" aria-hidden="true">%s</span>%s' % (mark, esc(text))


def state_word(state: str) -> str:
    return STATE_WORD.get(state, state)


# ---------------------------------------------------------------- words

def plan_words(iid: str) -> str:
    """'goals version 3 (P3)' / 'results file 1 (F1)'."""
    m = re.match(r"^([PF])(\d+)$", iid or "")
    if not m:
        return iid or ""
    return "%s %s (%s)" % ("goals version" if m.group(1) == "P" else "results file", m.group(2), iid)


STAGE_PHRASE = {
    "submitted": "submitted{date}, waiting for you",
    "returned": "returned with comments{date}, waiting for the product team",
    "draft": "draft{date}, being written",
    "signed": "signed{date}",
}


def stage_phrase(wb) -> str:
    """Where the latest goals version is in review, in words."""
    plans = wb.plan_iterations()
    if not plans:
        return "no goals yet"
    last = plans[-1]
    iid = last["iteration_id"]
    st = last.get("stage") or ""
    if st in STAGE_PHRASE:
        date = last.get("stage_date") or (last.get("signed_date") if st == "signed" else "")
        return "%s %s" % (iid, STAGE_PHRASE[st].format(date=(" " + ddmm(date)) if date else ""))
    if last.get("signed") == "yes":
        return "%s signed%s" % (iid, (" " + ddmm(last["signed_date"])) if last.get("signed_date") else "")
    if last.get("received_date"):
        return "%s arrived %s, not signed" % (iid, ddmm(last["received_date"]))
    return "%s not signed" % iid


def version_label(wb, it: dict) -> str:
    """For the version picker: id, date, signed state and source file, not the bare id."""
    parts = [plan_words(it["iteration_id"])]
    if it.get("scope") and it["scope"] != "FY":
        parts.append("%s only" % it["scope"])
    if it.get("received_date"):
        parts.append("received %s" % ddmm(it["received_date"]))
    elif it.get("source_date"):
        parts.append("dated %s" % ddmm(it["source_date"]))
    if it.get("signed") == "yes":
        parts.append("✓ signed%s" % ((" " + ddmm(it["signed_date"])) if it.get("signed_date") else ""))
    else:
        parts.append("DRAFT" + ((" · " + it["stage"]) if it.get("stage") and it["stage"] != "draft" else ""))
    if it.get("source_file"):
        parts.append(it["source_file"])
    return " · ".join(parts)


def period_state(wb, period: str):
    """(plan id, signed?, signed_date) of the plan in force for a period, or (None, False, '')."""
    ref, rows = wb.plan_rows_in_force(period)
    if not rows:
        return None, False, ""
    iid = ref.quarter or ref.fy
    it = wb.iteration(iid) or {}
    return iid, not ref.provisional, it.get("signed_date", "") if not ref.provisional else ""


def period_tab_label(wb, period: str) -> str:
    iid, signed, sdate = period_state(wb, period)
    if not iid:
        return '%s <span class="sr-only">no goals</span>' % esc(period)
    if signed:
        return '%s · %s ✓<span class="sr-only"> signed %s</span>' % (esc(period), esc(iid), esc(ddmm(sdate)))
    return '%s · %s <span class="pg-draft">DRAFT</span>' % (esc(period), esc(iid))


def newer_draft(wb):
    """(draft iteration, signed iteration it should be compared with) when a plan newer than the
    latest signed one exists and is not signed; else None."""
    plans = wb.plan_iterations()
    signed = [p["iteration_id"] for p in plans if p.get("signed") == "yes"]
    if not signed:
        return None
    last_signed = signed[-1]
    ids = [p["iteration_id"] for p in plans]
    newer = [p for p in plans[ids.index(last_signed) + 1:] if p.get("signed") != "yes"]
    if not newer:
        return None
    return newer[-1]["iteration_id"], last_signed


def ancestors(wb, iid: str) -> list:
    out = []
    cur = (wb.iteration(iid) or {}).get("based_on") or ""
    while cur and cur not in out and cur != iid:
        out.append(cur)
        cur = (wb.iteration(cur) or {}).get("based_on") or ""
    return out


def default_version(wb) -> str | None:
    return wb.latest_signed_plan() or wb.latest_plan()


def default_period(wb, today: _dt.date) -> str:
    from readiness import last_closed_period
    try:
        year = int(wb.about().get("year", ""))
    except ValueError:
        year = today.year
    with_rows = [p for p in PERIODS if wb.plan_rows_in_force(p)[1]]
    cand = last_closed_period(today, year)
    if cand in with_rows:
        return cand
    if "FY" in with_rows:
        return "FY"
    return with_rows[0] if with_rows else "FY"


# ---------------------------------------------------------------- folders

def page_name(wb_path: str) -> str:
    return os.path.splitext(os.path.basename(wb_path))[0] + ".html"


def folder_workbooks(folder: str) -> list:
    """[(product, year, path)] of <Product>_<Year>.xlsx in a folder, sorted by product then year."""
    out = []
    for name in os.listdir(folder):
        m = WB_NAME.match(name)
        if m and not name.startswith("~$"):
            out.append((m.group(1), int(m.group(2)), os.path.join(folder, name)))
    return sorted(out, key=lambda x: (x[0].casefold(), x[1]))
