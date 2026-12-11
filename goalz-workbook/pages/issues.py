"""The Issues column of the compare page and the Goals tab (spec 2026-12-10 piece 2, as changed on request).

Each issue is a small badge; its full text shows in a popover on hover or focus, and a click pins it
(pages/kit.js). Data problems to check come first (DATA_PROBLEM): each "field: text" part of a
source_problem becomes a badge named after its field ("<flag> name", "<flag> unit"; "<flag> source"
without a prefix), each check finding a badge named after its rule. Reviewer remarks (REMARK) follow as
"<remark mark> <category> · <verdict>". On paper the popovers are hidden and the full texts print under the badges."""
from __future__ import annotations

import re

from pages.shell import esc
from pages.symbols import DATA_PROBLEM, REMARK

_PREFIX = re.compile(r"\s*([^:;]{1,40}?)\s*:\s*(.+)", re.S)


def problems_of(*rows) -> list:
    """The non-empty source_problem texts of the given rows, without repeats."""
    out = []
    for r in rows:
        t = ((r or {}).get("source_problem") or "").strip()
        if t and t not in out:
            out.append(t)
    return out


def problem_parts(text: str) -> list:
    """'name: A says x; unit: B says %' → [('name', 'name: A says x'), ('unit', 'unit: B says %')]."""
    out = []
    for part in [p.strip() for p in (text or "").split("; ") if p.strip()]:
        m = _PREFIX.match(part)
        out.append((m.group(1) if m else "source", part))
    return out


def rule_label(rule: str) -> str:
    """A check rule as a short badge word: 'target_text_mismatch' → 'target text'."""
    words = (rule or "check").replace("_", " ").split()
    if len(words) > 1 and words[-1] in ("mismatch", "missing", "differs", "conflict", "problem"):
        words = words[:-1]
    return " ".join(words)


def issues_cell(problems: list, findings: list, remarks: list, verdict_word, uid: str = "iss", prefix: str = "") -> str:
    """problems: texts; findings: Checks rows (rule, message); remarks: Issues rows (issue_id, category,
    text, optional evidence); verdict_word(remark) → open / fixed / partly / not fixed / obsolete.
    uid makes the popover ids unique on the page; prefix (an objective id) starts every badge label."""
    entries = []  # (classes, badge label, full text)
    for t in problems:
        for label, full in problem_parts(t):
            entries.append(("iss-problem", label, full))
    for f in findings:
        if f.get("rule") == "source_problem":  # the same text as the problems above
            continue
        entries.append(("iss-problem", rule_label(f.get("rule", "")),
                        "%s: %s" % (f.get("rule", ""), f.get("message", ""))))
    for r in remarks:
        v = verdict_word(r) or "open"
        label = "%s · %s" % (r.get("category") or "remark", v)
        full = "%s · %s — %s" % (r.get("issue_id", ""), v, r.get("text", ""))
        if r.get("evidence"):
            full += " (evidence: %s)" % r["evidence"]
        entries.append(("iss-remark iss-v-%s" % v.replace(" ", "_"), label, full))
    if not entries:
        return ""
    merged = []  # one badge per label; repeated labels keep every text in one popover
    for cls, label, full in entries:
        for i, (c2, l2, f2) in enumerate(merged):
            if l2 == label and c2 == cls:
                merged[i] = (c2, l2, f2 + "\n" + full)
                break
        else:
            merged.append((cls, label, full))
    entries = merged
    badges, printed = [], []
    for n, (cls, label, full) in enumerate(entries, 1):
        icon = REMARK if cls.startswith("iss-remark") else DATA_PROBLEM
        shown = "%s %s%d" % (icon, (prefix + "·") if prefix else "", n)
        pid = "%s-%d" % (uid, n)
        badges.append('<span class="iss-wrap"><button type="button" class="iss %s" aria-expanded="false" '
                      'aria-describedby="%s" aria-label="%s">%s</button><span class="iss-pop" id="%s" role="tooltip">'
                      '%s</span></span>' % (
                          esc(cls), esc(pid), esc("%s %d: %s" % ("remark" if icon == REMARK else "data problem", n, label)),
                          esc(shown), esc(pid), esc(full)))
        printed.append("".join("<p>%s %d. %s</p>" % (icon, n, esc(x)) for x in full.split("\n")))
    return '<div class="iss-cell">%s<div class="iss-print">%s</div></div>' % (
        '<span class="iss-sep">,</span>'.join(badges), "".join(printed))
