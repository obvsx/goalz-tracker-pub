"""The field spec as plain text for a model: one block per field, filtered by sheet and form."""
from __future__ import annotations

from schema import load_spec


def field_block(sheet: str, col, form: str | None = None) -> str:
    lines = ["FIELD: %s   (sheet %s%s)" % (col.name, sheet, ", required" if col.required else "")]
    lines.append("  Meaning:   %s" % col.meaning)
    if col.values:
        lines.append("  Allowed:   %s" % " | ".join(col.values))
    elif col.type in ("number", "percent", "integer"):
        lines.append("  Allowed:   a plain number with a dot decimal%s" % (" (percent: 75 = 75%)" if col.type == "percent" else ""))
    elif col.type == "date":
        lines.append("  Allowed:   date YYYY-MM-DD")
    if col.look_in:
        lines.append("  Look in:")
        keys = list(col.look_in)
        if form and form in col.look_in:
            keys = [form] + (["any"] if "any" in col.look_in else [])
        elif form:
            keys = [k for k in keys if k == "any"] or keys
        for k in keys:
            lines.append("    %-15s %s" % (k + ":", col.look_in[k]))
    if col.fill_only_if:
        lines.append("  Fill only if: %s" % col.fill_only_if)
    if col.leave_as:
        lines.append("  Leave as:  %s" % col.leave_as)
    ex = [(a, b) for a, b in col.examples if a or b]
    if ex:
        lines.append("  Examples:  " + "\n             ".join("%s → %s" % (a or "…", b or "(empty)") for a, b in ex))
    if col.dont_confuse:
        lines.append("  Don't confuse with: %s" % col.dont_confuse)
    return "\n".join(lines)


def sheet_text(sheet: str, form: str | None = None, skip=()) -> str:
    spec = load_spec()
    sh = spec.sheet(sheet)
    head = "### [%s] columns, in this order:\n%s\n" % (sheet, ",".join(c.name for c in sh.columns if c.name not in skip))
    return head + "\n".join(field_block(sheet, c, form) for c in sh.columns if c.name not in skip)
