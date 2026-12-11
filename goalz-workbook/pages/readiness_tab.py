"""The readiness checklist as a table (product page tab and portfolio drop-down).

One flat list in readiness.ROWS order. Cells are a mark plus words, carry an aria-label, and link
to the product page at that period (count rows filtered to the items missing that field)."""
from __future__ import annotations

from pages.common import PERIODS, state_html, state_word
from pages.shell import esc
from readiness import COUNT_ROWS, LABELS, ROWS

GOALS_ROWS = ("versions", "draft", "signed", "stage", "weights_objectives", "weights_krs",
              "no_empty_objectives", "issues", "findings")


def cell_link(product_file: str, row: str, period: str) -> str:
    if row in COUNT_ROWS:
        tab = "results" if row == "results" else "goals"
        return "%s#tab=%s&period=%s&missing=%s" % (product_file, tab, period, row)
    if row in GOALS_ROWS:
        return "%s#tab=goals&period=%s" % (product_file, period)
    return "%s#tab=results&period=%s" % (product_file, period)


def aria(row: str, period: str, cell) -> str:
    s = "%s, %s: %s" % (LABELS[row], period if period else "all periods", state_word(cell.state))
    if cell.n is not None and cell.m:
        s += ", %d of %d" % (cell.n, cell.m)
    else:
        s += ", %s" % cell.text
    return s


def readiness_table(table: dict, product_file: str, id_prefix: str = "") -> str:
    head = "".join('<th class="left" data-col="%s" scope="col">%s</th>' % (p, p) for p in PERIODS)
    rows = []
    for r in ROWS:
        cells = [table[r][p] for p in PERIODS]
        same = all((c.state, c.text) == (cells[0].state, cells[0].text) for c in cells)
        if same and r not in ("results",):
            c = cells[0]
            if c.text.startswith("no goals"):
                text = "no goals in any period"
            else:
                text = c.text + (" (same in all periods)" if r not in ("issues",) else "")
            tds = '<td class="cell-%s" colspan="5" aria-label="%s"><a href="%s">%s</a></td>' % (
                c.state, esc(aria(r, "", c)), esc(cell_link(product_file, r, "FY")), state_html(c.state, text))
        else:
            tds = "".join('<td class="cell-%s" data-col="%s" aria-label="%s"><a href="%s">%s</a></td>' % (
                c.state, p, esc(aria(r, p, c)), esc(cell_link(product_file, r, p)), state_html(c.state, c.text))
                for p, c in zip(PERIODS, cells))
        rows.append('<tr data-row="%s"><th class="lbl left" scope="row">%s</th>%s</tr>' % (r, esc(LABELS[r]), tds))
    return ('<table class="pg-table pg-check"%s><thead><tr><th class="left lbl" scope="col">Check</th>%s</tr></thead>'
            '<tbody>%s</tbody></table>') % ((' id="%s"' % esc(id_prefix)) if id_prefix else "", head, "".join(rows))
