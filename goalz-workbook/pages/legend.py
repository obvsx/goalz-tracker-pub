"""The legend footer of every kit page (spec 2026-12-10 piece 2): each mark and colour that occurs on
the page, shown as a live sample with the same classes as the page itself, plus its meaning.
The file travels without the app, so the page explains itself."""
from __future__ import annotations

from pages import diff as D
from pages.shell import esc
from pages.symbols import (BAND_SHAPE, BAND_WORD, DATA_PROBLEM, MOVED, MOVED_ICON_SVG, REMARK, STATE_MARK,
                           STATE_WORD, WARNING)


def _item(sample: str, meaning: str) -> str:
    return '<div class="lg-item"><span class="lg-sample">%s</span><span>%s</span></div>' % (sample, esc(meaning))


def _group(title: str, items: list) -> str:
    return '<section class="lg-group"><h3>%s</h3><div class="lg-grid">%s</div></section>' % (esc(title), "".join(items))


def _row(kind: str, inner: str) -> str:
    return '<span class="lg-row lg-row-%s">%s</span>' % (kind, inner)


def _bands() -> list:
    return [_item('<span class="pg-band band-%s">%s</span>' % (c, BAND_SHAPE[c]), "semaforo band: " + BAND_WORD[c])
            for c in ("green", "grey", "orange", "red")]


def _changes() -> list:
    return [
        _item(D.deleted("text"), "deleted, nothing in its place"),
        _item(D.old("old") + " " + D.new_text("new"), "replaced: old text struck, new text highlighted"),
        _item(D.num_change("9", "12", str), "number went up"),
        _item(D.num_change("12", "9", str), "number went down"),
        _item(D.added("10"), "value appeared (there was none before)"),
    ]


def _rows() -> list:
    return [
        _item(_row("new", '<span class="badge badge-new">NEW</span>KR'), "new goal or key result"),
        _item(_row("removed", '<span class="badge badge-removed">REMOVED</span>' + D.deleted("KR")), "removed goal or key result"),
        _item(_row("moved-from", MOVED_ICON_SVG + ' <del class="tc tc-moved">KR</del>'),
              "old place of a moved, split or merged item"),
        _item(_row("moved-to", MOVED_ICON_SVG + " KR"), "new place of a moved, split or merged item"),
        _item('<span class="mv-icon">%s</span>' % MOVED_ICON_SVG, "moved (click the arrow to jump to the other place)"),
    ]


def _issues() -> list:
    return [
        _item('<span class="iss iss-problem">%s</span>' % DATA_PROBLEM,
              "a data problem to check: the source contradicts itself, or a check found something"),
        _item('<span class="iss iss-remark">%s</span>' % REMARK,
              "a reviewer remark with its verdict: open, fixed, partly, not fixed, obsolete"),
    ]


def _checklist() -> list:
    return [_item(STATE_MARK[k], STATE_WORD[k]) for k in ("ok", "partial", "missing", "none")]


def _attention(body: str) -> list:
    out = []
    if WARNING in body:
        out.append(_item(WARNING, "a change that needs attention: target eased, methodology or unit changed"))
    if 'class="wb-q"' in body or "pg-low" in body:
        out.append(_item('<span class="wb-q">?</span>', "matched by similar wording: please confirm it is the same goal"))
    if MOVED in body:
        out.append(_item(MOVED, "restructured between versions: compare step by step"))
    return out


def legend_html(body: str) -> str:
    """The legend footer for a page whose rendered body is `body`; empty when nothing needs explaining."""
    groups = []
    if any(g in body for g in BAND_SHAPE.values()):
        groups.append(_group("Semaforo bands", _bands()))
    if 'class="tc ' in body:
        groups.append(_group("Changes between versions", _changes()))
    if any(c in body for c in ("row-new", "row-removed", "row-moved", "badge-new", "badge-removed")):
        groups.append(_group("Whole rows", _rows()))
    if any(c in body for c in ("iss-problem", "iss-remark", DATA_PROBLEM, REMARK)):
        groups.append(_group("Issues", _issues()))
    if any(g in body for g in STATE_MARK.values()):
        groups.append(_group("Checklist", _checklist()))
    att = _attention(body)
    if att:
        groups.append(_group("Needs attention", att))
    if not groups:
        return ""
    return '<footer class="pg-legend" id="legend" aria-label="Legend"><h2>Legend</h2>%s</footer>' % "".join(groups)
