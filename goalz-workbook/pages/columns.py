"""Column widths of the compare page and the Goals tab: the single place for the defaults.

Each table gets a <colgroup> of named columns; the widths (in %) come from columns_css(), with
table-layout fixed, so the table never scrolls inside. On narrower windows the compare page drops
columns in the user's order (Issues, then Benchmark, then Methodology) and gives the room to Metric
up to 50 %, the rest to the other columns in proportion."""
from __future__ import annotations

# (name, header word, default %). Compare widths set by the user with the width tuner on 2026-12-10.
COMPARE_COLS = [("goal", "Goal", 15.6), ("weight", "Weight", 5.3), ("metric", "Metric", 33.9), ("target", "Target", 6.0),
                ("year", "Year", 5.5), ("benchmark", "Benchmark", 4.4), ("meth", "Methodology", 18.5), ("issues", "Issues", 10.8)]
GOALS_COLS = [("metric", "Goal / metric", 42), ("weight", "Weight", 8), ("target", "Target", 9),
              ("scale", "Scale points", 10), ("direction", "Direction", 9), ("type", "Type", 7),
              ("issues", "Issues", 10), ("details", "Details", 5)]

# Narrower than this window width → the column disappears (cumulative, in this order).
COMPARE_COLLAPSE = [(1360, "issues"), (1200, "benchmark"), (1024, "meth")]
METRIC_MAX = 50.0
# The cells of each collapsible compare column (header and body), besides its <col>.
COMPARE_CELLS = {"issues": (".wb-issue-col", ".wb-issue-cell"), "benchmark": (".benchmark-col",),
                 "meth": (".wb-meth-col", ".wb-meth")}


def colgroup(cols) -> str:
    """<colgroup> with one named <col> per column; the widths are in columns_css()."""
    return "<colgroup>%s</colgroup>" % "".join('<col data-col="%s">' % n for n, _label, _w in cols)


def widths_without(cols, hidden) -> dict:
    """Widths (%) of the visible columns once `hidden` are dropped: Metric takes the freed room up to
    METRIC_MAX, whatever is left goes to the other visible columns in proportion. Sums to 100."""
    w = {n: float(x) for n, _l, x in cols if n not in hidden}
    free = 100.0 - sum(w.values())
    if "metric" in w:
        take = min(free, max(0.0, METRIC_MAX - w["metric"]))
        w["metric"] += take
        free -= take
    others = [n for n in w if n != "metric"]
    base = sum(w[n] for n in others)
    for n in others:
        w[n] += free * w[n] / base if base else 0
    return {n: round(v, 2) for n, v in w.items()}


def _rules(kind, widths) -> str:
    return "".join('table[data-cols="%s"] col[data-col="%s"] { width: %s%%; }\n' % (kind, n, v) for n, v in widths.items())


def columns_css() -> str:
    """Width rules for both tables, plus the compare page's collapse steps as media queries."""
    css = _rules("compare", widths_without(COMPARE_COLS, ())) + _rules("goals", widths_without(GOALS_COLS, ()))
    hidden = []
    for px, name in COMPARE_COLLAPSE:
        hidden.append(name)
        sel = ", ".join(['table[data-cols="compare"] col[data-col="%s"]' % h for h in hidden] +
                        ['table[data-cols="compare"] %s' % c for h in hidden for c in COMPARE_CELLS[h]])
        css += "@media screen and (max-width: %dpx) {\n%s { display: none; }\n%s}\n" % (
            px - 1, sel, _rules("compare", widths_without(COMPARE_COLS, hidden)))
    return css
