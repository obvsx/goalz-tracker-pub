"""Score a model's iteration against known answers, field by field.

    python3 score.py <workbook> <iteration_id> <answers.csv> [--details]

Prints counts only (e.g. `Items.direction: 2/23 wrong`). --details also prints the
differing values; never use it on confidential data you intend to share.
"""
from __future__ import annotations

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from iterfile import parse_iteration  # noqa: E402
from schema import load_spec, normalise, to_float  # noqa: E402
from workbook import Workbook  # noqa: E402

KEYS = {"Iterations": ("iteration_id",), "Settings": ("key",), "Items": ("item_id",),
        "Plan": ("item_id", "period"), "Facts": ("item_id", "period"), "Issues": ("issue_id",),
        "Issue checks": ("issue_id",)}
IGNORED = {"iteration_id", "set_in", "raised_in", "checked_in", "changed_fields", "weight_of_total", "filled_by", "skill_version",
           "note", "source_problem", "evidence", "text", "based_on"}
SRC = re.compile(r"\s*›\s*")


def _norm_text(v: str) -> str:
    return re.sub(r"\s+", " ", (v or "").replace("⏎", " ")).strip().casefold()


def _norm_source(v: str) -> str:
    first = (v or "").split(";")[0]
    parts = SRC.split(first.strip())
    return " › ".join(p.casefold() for p in parts[1:3]) if len(parts) >= 3 else _norm_text(first)


def same(col: str, a: str, b: str) -> bool:
    if col == "source":
        return _norm_source(a) == _norm_source(b)
    fa, fb = to_float(a), to_float(b)
    if fa is not None and fb is not None:
        return abs(fa - fb) <= 1e-9 * max(1.0, abs(fa), abs(fb))
    return _norm_text(a) == _norm_text(b)


def model_rows(wb: Workbook, iteration: str) -> dict:
    out = {"Iterations": [r for r in wb.iterations() if r["iteration_id"] == iteration],
           "Settings": [r for r in wb.rows("Settings") if r["set_in"] == iteration],
           "Items": wb.items(iteration), "Plan": wb.plan(iteration), "Facts": wb.facts(iteration),
           "Issues": [r for r in wb.rows("Issues") if r["raised_in"] == iteration],
           "Issue checks": [r for r in wb.rows("Issue checks") if r["checked_in"] == iteration]}
    return out


def answer_rows(path: str) -> dict:
    spec = load_spec()
    with open(path, encoding="utf-8-sig") as f:
        secs = parse_iteration(f.read())
    out = {}
    for name, rows in secs.items():
        sh = spec.sheet(name)
        lst = []
        for r in rows:
            d = {}
            for c in sh.columns:
                v, _e = normalise(c, r.values.get(c.name, ""))
                d[c.name] = v
            lst.append(d)
        out[name] = lst
    return out


def score(model: dict, answers: dict) -> dict:
    """{sheet: {"expected": n, "missing": n, "extra": n, "fields": {col: [wrong, compared]}, "diffs": [...]}}"""
    spec = load_spec()
    res = {}
    for sheet, rows in answers.items():
        key = KEYS[sheet]
        exp = {tuple(r[k] for k in key): r for r in rows}
        got = {tuple(r.get(k, "") for k in key): r for r in model.get(sheet, [])}
        if sheet == "Iterations":
            exp = {("*",): r for r in rows}
            got = {("*",): r for r in model.get(sheet, [])[:1]}
        cols = [c.name for c in spec.sheet(sheet).columns if c.name not in IGNORED and c.name not in key]
        fields = {c: [0, 0] for c in cols}
        diffs = []
        for k, a in exp.items():
            m = got.get(k)
            if m is None:
                continue
            for c in cols:
                fields[c][1] += 1
                if not same(c, m.get(c, ""), a.get(c, "")):
                    fields[c][0] += 1
                    diffs.append((" ".join(k), c, m.get(c, ""), a.get(c, "")))
        res[sheet] = {"expected": len(exp), "missing": len([k for k in exp if k not in got]),
                      "extra": len([k for k in got if k not in exp]), "fields": fields, "diffs": diffs}
    return res


def report(res: dict, details: bool = False) -> str:
    lines = []
    total_wrong = total = 0
    for sheet, r in res.items():
        lines.append("[%s] rows expected %d, missing %d, extra %d" % (sheet, r["expected"], r["missing"], r["extra"]))
        for c, (w, n) in r["fields"].items():
            total_wrong += w
            total += n
            if w:
                lines.append("  %s.%s: %d/%d wrong" % (sheet, c, w, n))
        if details:
            for k, c, got, want in r["diffs"]:
                lines.append("    %s %s: got %r, want %r" % (k, c, got, want))
    lines.append("TOTAL: %d wrong of %d compared values (%.1f%% correct); missing rows %d, extra rows %d" % (
        total_wrong, total, 100.0 * (total - total_wrong) / total if total else 100.0,
        sum(r["missing"] for r in res.values()), sum(r["extra"] for r in res.values())))
    return "\n".join(lines)


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    details = "--details" in argv
    argv = [a for a in argv if a != "--details"]
    if len(argv) != 3:
        print(__doc__)
        return 2
    wb = Workbook.load(argv[0])
    print(report(score(model_rows(wb, argv[1].upper()), answer_rows(argv[2])), details))
    return 0


if __name__ == "__main__":
    sys.exit(main())
