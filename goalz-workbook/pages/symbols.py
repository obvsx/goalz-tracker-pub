"""One glyph, one meaning (DESIGN.md "Symbol registry"; spec §7.2a). Shared by every static page."""
from __future__ import annotations

# semaforo bands: ≥115 · 98–115 · 85–98 · ≤85, each band its own shape
BAND_SHAPE = {"green": "★", "grey": "●", "orange": "◆", "red": "■"}
BAND_WORD = {"green": "115 % and above", "grey": "98–115 %", "orange": "85–98 %", "red": "85 % and below"}
# checklist cells and lights
STATE_MARK = {"ok": "✓", "partial": "◐", "missing": "✗", "none": "○"}
STATE_WORD = {"ok": "complete", "partial": "partial", "missing": "missing", "none": "nothing there yet",
              "na": "not applicable", "info": "information"}
# a value went up / down between versions (ink colour)
CHANGE_ARROW = {"up": "▲", "down": "▼"}
WARNING = "⚠"
# a data problem to check (source problem, check finding, linked-target conflict)
DATA_PROBLEM = "⚑"
# a reviewer remark (Issues sheet)
REMARK = "\U0001F4AC"
# restructured between versions (compare step by step)
MOVED = "↳"
# moved / split / merged: a right arrow in a circle, drawn here (pages work offline, no icon files);
# it is the link to the other place of the item
MOVED_ICON_SVG = ('<svg class="mv-svg" width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" focusable="false">'
                  '<circle cx="8" cy="8" r="6.75" fill="none" stroke="currentColor" stroke-width="1.5"/>'
                  '<path d="M4.75 8H11M8.5 5.5 11 8 8.5 10.5" fill="none" stroke="currentColor" stroke-width="1.5" '
                  'stroke-linecap="round" stroke-linejoin="round"/></svg>')


def state_mark(state: str) -> str:
    """The glyph for a checklist or light state; words ('n/a', 'not due') carry na/info."""
    return STATE_MARK.get(state, "")


def legend_html(body: str) -> str:
    """The legend footer of a page (pages/legend.py): every mark and colour that occurs in `body`."""
    from pages.legend import legend_html as build
    return build(body)
