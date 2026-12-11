"""Validate one iteration file and append it to the workbook.

    python3 append.py <workbook> <file|->            append a whole iteration
    python3 append.py --part <workbook> <file|->     add one part to the draft
    python3 append.py --commit <workbook>            append the draft
    python3 append.py --discard <workbook>           delete the draft

With `-` the text is read from stdin, between `=== BEGIN ===` and `=== END ===`.
Nothing is written unless the whole iteration is valid.
"""
from __future__ import annotations

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from iterfile import IterFileError, extract_marked, parse_iteration  # noqa: E402
from schema import load_spec, normalise, normalise_setting, to_float  # noqa: E402
from workbook import Workbook, iter_num  # noqa: E402

ID_COLUMN = {"Settings": "set_in", "Issues": "raised_in", "Issue checks": "checked_in"}
IDENTITY = ["iteration_id", "item_id", "kind", "parent_id", "scope", "name", "change_kind", "source"]
NOT_COMPARED = {"iteration_id", "item_id", "change_kind", "came_from", "changed_fields", "match_basis",
                "confidence", "source", "source_problem", "change_note", "prev_year_item"}
PLAN_COMPARED = ["weight", "target_value", "target_text", "min_value", "max_value",
                 "min_coef", "target_coef", "max_coef"]
KIND_OF_PREFIX = {"G": "objective", "K": "kpi", "C": "correction", "M": "monitoring"}


def kind_for_id(item_id: str) -> str:
    if re.match(r"^G\d{2}\.KR\d+$", item_id):
        return "kr"
    return KIND_OF_PREFIX.get(item_id[:1], "")


def _same(a: str, b: str) -> bool:
    from changes import same_value
    return same_value(a, b)


def changed_fields(prev_item: dict, prev_plan: list, item: dict, plan: list) -> list:
    spec = load_spec()
    out = []
    for c in spec.sheet("Items").names:
        if c in NOT_COMPARED:
            continue
        if not _same(prev_item.get(c, ""), item.get(c, "")):
            out.append(c)
    pp = {r["period"]: r for r in prev_plan}
    np_ = {r["period"]: r for r in plan}
    for c in PLAN_COMPARED:
        for period in set(pp) | set(np_):
            a = pp.get(period, {}).get(c, "")
            b = np_.get(period, {}).get(c, "")
            if not _same(a, b):
                if c not in out:
                    out.append(c)
                break
    order = spec.sheet("Items").names + spec.sheet("Plan").names
    return sorted(out, key=order.index)


def _err(row, col, msg):
    if row is None:
        return msg
    return "line %d [%s] %s: %s" % (row.line, row.sheet, col, msg) if col else "line %d [%s]: %s" % (row.line, row.sheet, msg)


def validate(wb: Workbook, sections: dict):
    """Returns (errors, rows_by_sheet) with normalised values and script-set fields."""
    spec = load_spec()
    errors = []
    its = sections.get("Iterations", [])
    if len(its) != 1:
        errors.append("[Iterations] needs exactly one row (found %d)" % len(its))
        return errors, {}
    # 1. normalise every value, required columns
    for name, rows in sections.items():
        sh = spec.sheet(name)
        for row in rows:
            for c in sh.columns:
                if name == "Settings" and c.name == "value":
                    continue
                v, e = normalise(c, row.values.get(c.name, ""))
                row.values[c.name] = v
                if e:
                    errors.append(_err(row, c.name, e))
                elif c.required and v == "":
                    errors.append(_err(row, c.name, "required, but empty"))
            if name == "Settings":
                key = row.values.get("key", "")
                if key:
                    v, e = normalise_setting(spec, key, row.values.get("value", ""))
                    row.values["value"] = v
                    if e:
                        errors.append(_err(row, "value", e))
    it = its[0].values
    it_row = its[0]
    iid = it["iteration_id"]
    typ = it["type"]
    existing = [r["iteration_id"] for r in wb.iterations()]
    if iid in existing:
        errors.append(_err(it_row, "iteration_id", "%s already in the workbook; use the next number (see `goalz.py status`)" % iid))
    if iid and typ:
        if (iid[0] == "P") != (typ == "plan"):
            errors.append(_err(it_row, "iteration_id", "%s does not match type %s (P = plan, F = fact)" % (iid, typ)))
        nums = [iter_num(x) for x in existing if x[:1] == iid[:1]]
        want = (max(nums) if nums else 0) + 1
        if iid not in existing and iter_num(iid) != want:
            errors.append(_err(it_row, "iteration_id", "next %s iteration is %s%d, not %s" % (iid[0], iid[0], want, iid)))
    # 2. iteration id on every row
    for name, rows in sections.items():
        if name == "Iterations":
            continue
        col = ID_COLUMN.get(name, "iteration_id")
        for row in rows:
            if row.values.get(col) and row.values[col] != iid:
                errors.append(_err(row, col, "is %s, but this file is iteration %s" % (row.values[col], iid)))
    # 4. sections allowed per type
    if typ == "plan" and sections.get("Facts"):
        errors.append("[Facts] not allowed in a plan iteration (facts go into an F iteration)")
    if typ == "fact":
        for name in sections:
            if name not in ("Iterations", "Facts", "Issues") and sections[name]:
                errors.append("[%s] not allowed in a fact iteration (only Iterations, Facts, Issues)" % name)

    items = sections.get("Items", [])
    plan = sections.get("Plan", [])
    if typ == "plan":
        errors += _validate_items(wb, it, it_row, items, plan)
    if typ == "fact":
        errors += _validate_facts(wb, it, sections.get("Facts", []))
    # 7. issue checks
    issue_ids = {r["issue_id"] for r in wb.rows("Issues")} | {r.values["issue_id"] for r in sections.get("Issues", [])}
    existing_issues = {r["issue_id"] for r in wb.rows("Issues")}
    for r in sections.get("Issues", []):
        if r.values["issue_id"] in existing_issues:
            errors.append(_err(r, "issue_id", "%s already exists; use the next free number" % r.values["issue_id"]))
        if r.values["raised_in"] and r.values["raised_in"] != iid and r.values["raised_in"] not in existing:
            errors.append(_err(r, "raised_in", "unknown iteration %s" % r.values["raised_in"]))
    for r in sections.get("Issue checks", []):
        v = r.values
        if v["issue_id"] and v["issue_id"] not in issue_ids:
            errors.append(_err(r, "issue_id", "no such issue %s" % v["issue_id"]))
        if v["verdict"] and v["verdict"] != "not_fixed" and not v["evidence"].strip():
            errors.append(_err(r, "evidence", "required for verdict %s: quote the actual change, e.g. 'target_value 4 → 6'" % v["verdict"]))
        if v.get("your_verdict"):
            errors.append(_err(r, "your_verdict", "is the user's column; leave it empty"))
    out = {name: [r.values for r in rows] for name, rows in sections.items()}
    return errors, out


def _validate_items(wb, it, it_row, items, plan):
    errors = []
    iid = it["iteration_id"]
    p1 = iter_num(iid) == 1
    ids = {}
    for r in items:
        v = r.values
        i = v["item_id"]
        if not i:
            continue
        if i in ids:
            errors.append(_err(r, "item_id", "%s appears twice in this iteration" % i))
        ids[i] = r
        k = kind_for_id(i)
        if v["kind"] and k and v["kind"] != k:
            errors.append(_err(r, "kind", "%s must be kind %s (the ID letter decides: G01 objective, G01.KR1 kr, K kpi, C correction, M monitoring)" % (i, k)))
        if k == "kr":
            parent = i.split(".")[0]
            if v["parent_id"] != parent:
                errors.append(_err(r, "parent_id", "a kr's parent_id must be its objective %s" % parent))
        elif v["parent_id"]:
            errors.append(_err(r, "parent_id", "only kr rows have a parent_id"))
        if v["scope"] in ("Q1", "Q2", "Q3", "Q4"):
            if not v["link_kind"]:
                errors.append(_err(r, "link_kind", "required for a quarterly item (same | adjusted | quarter_only)"))
            elif v["link_kind"] != "quarter_only" and not v["annual_link"]:
                errors.append(_err(r, "annual_link", "required unless link_kind = quarter_only"))
        if not v["scope"]:
            v["scope"] = it["scope"] if it["scope"] else "FY"
    for r in items:
        v = r.values
        if kind_for_id(v["item_id"]) == "kr":
            parent = v["item_id"].split(".")[0]
            if parent not in ids:
                errors.append(_err(r, "parent_id", "objective %s has no row in this iteration" % parent))
    live = {i for i, r in ids.items() if r.values["change_kind"] != "removed"}
    seen = set()
    for r in plan:
        v = r.values
        key = (v["item_id"], v["period"])
        if key in seen:
            errors.append(_err(r, "period", "%s %s appears twice" % key))
        seen.add(key)
        if v["item_id"] and v["item_id"] not in live:
            errors.append(_err(r, "item_id", "%s has no (non-removed) row in [Items]" % v["item_id"]))
    if p1:
        if it["based_on"]:
            errors.append(_err(it_row, "based_on", "P1 has no based_on"))
        for r in items:
            for c in ("change_kind", "came_from"):
                if r.values[c]:
                    errors.append(_err(r, c, "must be empty in P1"))
        return errors
    # versioning (P2+)
    plans = [x["iteration_id"] for x in wb.plan_iterations()]
    base = it["based_on"]
    if not base:
        if plans:
            errors.append(_err(it_row, "based_on", "required for %s: the previous plan iteration (%s)" % (iid, plans[-1])))
        return errors
    if base not in plans:
        errors.append(_err(it_row, "based_on", "%s is not a plan iteration in the workbook" % base))
        return errors
    prev = {r["item_id"]: r for r in wb.items(base)}
    prev_plan = wb.plan(base)
    ever = {r["item_id"] for r in wb.rows("Items")}
    for r in items:
        v = r.values
        ck = v["change_kind"]
        for c in ("change_kind", "match_basis", "confidence"):
            if not v[c] and not (c != "change_kind" and ck == "new"):
                errors.append(_err(r, c, "required from P2 on"))
        cf = [x for x in v["came_from"].split(";") if x]
        for x in cf:
            if x not in prev:
                errors.append(_err(r, "came_from", "%s is not in %s" % (x, base)))
        i = v["item_id"]
        if ck in ("same", "changed", "removed") and i not in prev:
            errors.append(_err(r, "item_id", "%s is not in %s; use change_kind new (with a fresh ID) or moved/split/merged" % (i, base)))
        if ck == "moved":
            if len(cf) != 1:
                errors.append(_err(r, "came_from", "moved needs exactly one came_from"))
            elif cf[0] in prev and prev[cf[0]].get("parent_id") == v["parent_id"]:
                errors.append(_err(r, "parent_id", "moved, but the parent did not change"))
        if ck in ("split", "merged", "new") and i in ever:
            errors.append(_err(r, "item_id", "%s was used before; %s items need a fresh ID (never reuse retired IDs)" % (i, ck)))
        if ck == "split" and len(cf) != 1:
            errors.append(_err(r, "came_from", "split needs exactly one came_from"))
        if ck == "merged" and len(cf) < 2:
            errors.append(_err(r, "came_from", "merged needs at least two came_from"))
        if ck == "removed":
            for c, val in v.items():
                if c not in IDENTITY and c not in ("match_basis", "confidence") and val:
                    errors.append(_err(r, c, "a removed row keeps only its identity columns; leave %s empty" % c))
    # changed_fields (script decides what differs)
    plan_by_item = {}
    for r in plan:
        plan_by_item.setdefault(r.values["item_id"], []).append(r.values)
    for r in items:
        v = r.values
        ck = v["change_kind"]
        if ck in ("same", "changed", "moved"):
            pred = v["came_from"] if ck == "moved" else v["item_id"]
            if pred in prev:
                pp = [x for x in prev_plan if x["item_id"] == pred]
                cfs = changed_fields(prev[pred], pp, v, plan_by_item.get(v["item_id"], []))
                if ck == "moved":
                    cfs = [c for c in cfs if c != "parent_id"]
                v["changed_fields"] = ";".join(cfs)
                if ck == "same" and cfs:
                    v["change_kind"] = "changed"
                elif ck == "changed" and not cfs:
                    v["change_kind"] = "same"
        else:
            v["changed_fields"] = ""
    # missing predecessors (same scope only)
    covered = set(ids) | {x for r in items for x in r.values["came_from"].split(";") if x}
    for pid, prow in prev.items():
        if prow.get("change_kind") == "removed":
            continue
        if prow.get("scope", "FY") != (it["scope"] or "FY"):
            continue
        if pid not in covered:
            errors.append("[Items] %s missing: add it, or add a removed row" % pid)
    return errors


def _validate_facts(wb, it, facts):
    errors = []
    signed = wb.latest_signed_plan()
    it["based_on"] = signed or wb.latest_plan() or ""
    if not it["based_on"]:
        errors.append("[Iterations] no plan iteration in the workbook yet; append the plan first")
        return errors
    seen = set()
    for r in facts:
        v = r.values
        key = (v["item_id"], v["period"])
        if key in seen:
            errors.append(_err(r, "period", "%s %s appears twice" % key))
        seen.add(key)
        if not v["item_id"] or not v["period"]:
            continue
        _ref, rows = wb.plan_rows_in_force(v["period"])
        if v["item_id"] not in rows:
            errors.append(_err(r, "item_id", "%s has no %s plan row in the plan in force; never create items in a fact file" % (v["item_id"], v["period"])))
    return errors


def validate_issues(wb, rows) -> list:
    """Issue capture: a file with only [Issues], raised about existing plan iterations."""
    spec = load_spec()
    errors = []
    plans = {r["iteration_id"] for r in wb.plan_iterations()}
    existing = {r["issue_id"] for r in wb.rows("Issues")}
    seen = set()
    for row in rows:
        for c in spec.sheet("Issues").columns:
            v, e = normalise(c, row.values.get(c.name, ""))
            row.values[c.name] = v
            if e:
                errors.append(_err(row, c.name, e))
            elif c.required and v == "":
                errors.append(_err(row, c.name, "required, but empty"))
        v = row.values
        if v["issue_id"] in existing or v["issue_id"] in seen:
            errors.append(_err(row, "issue_id", "%s already used; take the next free number (see `goalz.py status`)" % v["issue_id"]))
        seen.add(v["issue_id"])
        if v["raised_in"] and v["raised_in"] not in plans:
            errors.append(_err(row, "raised_in", "%s is not a plan iteration in the workbook" % v["raised_in"]))
        if not v["raised_by"]:
            v["raised_by"] = "me"
    if not rows:
        errors.append("[Issues] has no rows")
    return errors


def append(wb_path: str, text: str) -> list:
    try:
        sections = parse_iteration(text)
    except IterFileError as e:
        return e.errors
    if not os.path.exists(wb_path):
        return ["workbook not found: %s (create it with new_workbook.py)" % wb_path]
    wb = Workbook.load(wb_path)
    if "Iterations" not in sections and set(sections) == {"Issues"}:
        errors = validate_issues(wb, sections["Issues"])
        if errors:
            return errors
        wb.add_rows("Issues", [r.values for r in sections["Issues"]])
        wb.save(wb_path)
        return []
    errors, rows = validate(wb, sections)
    if errors:
        return errors
    for name, rs in rows.items():
        wb.add_rows(name, rs)
    wb.save(wb_path)
    return []


# ---------------------------------------------------------------- parts

def draft_path(wb_path: str) -> str:
    return wb_path + ".draft.csv"


def append_part(wb_path: str, text: str) -> list:
    """Add one part to the draft. Parts may repeat sections (e.g. [Items] from chunk 2);
    their rows are merged. Only [Iterations] may appear once."""
    from iterfile import render_iteration
    try:
        new = parse_iteration(text)
    except IterFileError as e:
        return e.errors
    dp = draft_path(wb_path)
    merged = {}
    if os.path.exists(dp):
        with open(dp, encoding="utf-8") as f:
            try:
                old = parse_iteration(f.read())
            except IterFileError as e:
                return ["the draft %s is broken (%s); run --discard and start again" % (dp, e.errors[0])]
        merged = {k: [r.values for r in v] for k, v in old.items()}
        if "Iterations" in old and "Iterations" in new:
            return ["[Iterations] is already in the draft; send only the other sections (or --discard and start again)"]
    for k, rows in new.items():
        merged.setdefault(k, []).extend(r.values for r in rows)
    with open(dp, "w", encoding="utf-8") as f:
        f.write(render_iteration(merged))
    return []


def commit(wb_path: str) -> list:
    dp = draft_path(wb_path)
    if not os.path.exists(dp):
        return ["no draft for %s; send parts with --part first" % wb_path]
    with open(dp, encoding="utf-8") as f:
        text = f.read()
    errs = append(wb_path, text)
    if not errs:
        os.remove(dp)
    return errs


def _summary(wb_path: str) -> str:
    wb = Workbook.load(wb_path)
    it = wb.iterations()[-1]
    iid = it["iteration_id"]
    return "appended %s: %d items, %d plan rows, %d facts" % (
        iid, len(wb.items(iid)), len(wb.plan(iid)), len(wb.facts(iid)))


def _read_input(arg: str) -> str:
    if arg == "-":
        return extract_marked(sys.stdin.read())
    with open(arg, encoding="utf-8-sig") as f:
        return f.read()


def _after_success(wb_path: str, text: str = "") -> None:
    if text and "[iterations]" not in text.lower():
        print("added issues: %d in the workbook now" % len(Workbook.load(wb_path).rows("Issues")))
    else:
        print(_summary(wb_path))
    try:
        from check import write_checks
        findings = write_checks(wb_path)
        print("checks: %d findings (run `python3 check.py %s` to list them)" % (len(findings), wb_path))
    except Exception as e:  # checks never block an append
        print("checks not run: %s" % e)


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    mode = "append"
    if argv and argv[0] in ("--part", "--commit", "--discard"):
        mode = argv.pop(0)[2:]
    if not argv:
        print(__doc__)
        return 2
    wb_path = argv[0]
    try:
        if mode == "discard":
            dp = draft_path(wb_path)
            if os.path.exists(dp):
                os.remove(dp)
            print("draft discarded")
            return 0
        text = ""
        if mode == "commit":
            errs = commit(wb_path)
        else:
            if len(argv) < 2:
                print(__doc__)
                return 2
            text = _read_input(argv[1])
            errs = append_part(wb_path, text) if mode == "part" else append(wb_path, text)
            if mode == "part" and not errs:
                print("part added to draft %s; send the next part or run --commit" % draft_path(wb_path))
                return 0
    except IterFileError as e:
        errs = e.errors
    if errs:
        for e in errs:
            print(e)
        print("NOT appended: %d error(s). Fix them and run again." % len(errs))
        return 1
    _after_success(wb_path, text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
