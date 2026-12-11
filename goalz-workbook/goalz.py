"""Step driver: tells the model the single next step and runs the scripts.

    python3 goalz.py status <workbook>
    python3 goalz.py status <folder|workbook> --source <file> [--plan|--facts] [--product N] [--year YYYY]
                                                       intake report (JSON): proposals to confirm, new workbook or next version
    python3 goalz.py start  <workbook> <source> --plan
    python3 goalz.py start  <workbook> <source> --facts
                       [--new]  create the workbook although one with a similar name exists
                       [--force] add a file already imported (identical content)
    python3 goalz.py next   <workbook>                 print the current step again
    python3 goalz.py submit <workbook> <file|->        hand in the current step's CSV part
    python3 goalz.py finish <workbook>                 append, check, render, report
    python3 goalz.py reset  <workbook>                 throw away the unfinished iteration
    python3 goalz.py refresh <workbook> [--pages]      after editing in Excel: re-run checks, rebuild goalz.html
    python3 goalz.py stage  <workbook> <P#> <draft|submitted|returned|signed> [--date YYYY-MM-DD]   record a review stage (default date: today)
    python3 goalz.py upgrade <workbook>                add the columns of the current format (data unchanged)
    python3 goalz.py export <workbook> [--draft] [--out DIR]   write <Product>_<Year>.snapshot.json for the web app
    python3 goalz.py portfolio <folder> [--today YYYY-MM-DD] [--pages]   write goalz.html: every page of the folder as tabs
    python3 goalz.py demo <folder> [--pages]           a fictional demo portfolio in an empty folder (offline)
    python3 goalz.py help                              what to run for each task

The workbook is <Product>_<Year>.xlsx; `start` creates it when it does not exist (and says so).
`status <workbook> [--source <file>] [--plan|--facts]` adds an intake report (JSON) for the guided start.
Work files go to work/<Product>_<Year>/ next to the workbook.

Pages: one file, goalz.html next to the workbooks, holds every page as tabs (portfolio, each product
page, each goals version, each results file, each pair of goals versions). --pages also writes the
older separate files (index.html, <Product>_<Year>.html, <Product>_<Year>_plan_P1.html …).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import dump  # noqa: E402
from append import append_part, commit, draft_path  # noqa: E402
from cellref import LONG_TEXT_FIELDS, CellReader, is_ref, resolve_rows  # noqa: E402
from fieldtext import sheet_text  # noqa: E402
from iterfile import IterFileError, extract_marked, parse_iteration  # noqa: E402
from workbook import Workbook, iter_num  # noqa: E402

SKILL_VERSION = "goalz-workbook 1"

MATCHING = """MATCHING to the previous version (the file {prev}):
For every goal/KR in the new source, find its row in the previous version, in this order:
  1. same system_id (a ';'-list of per-quarter IDs matches when any ID is shared) → same item_id, match_basis=system_id, confidence=high
  2. same name (ignore case, spaces, punctuation) → same item_id, match_basis=same_name, confidence=high
  3. same meaning, other words (same unit, same subject) → same item_id, match_basis=similar_meaning, confidence=low
  4. no match → change_kind=new, a FRESH id: the next free number that is not in "IDs ever used"
Then set change_kind:
  same / changed  → matched, same objective (the script decides which of the two; write same)
  moved           → a KR now under another objective: new id under the new objective
                    (keep its KR number if free, else the next free), came_from=<old id>
  split           → one old item became several: each new one gets a fresh id, came_from=<old id>
  merged          → several old items became one: fresh id, came_from=<id1>;<id2>
  removed         → an old item that is not in the new source: write a row with ONLY
                    iteration_id,item_id,kind,parent_id,scope,name,change_kind=removed,source
Every item of the previous version must appear: matched, came_from of something, or removed.
"""

RULES = """RULES (always):
- Copy values exactly as the source shows them. Never calculate, convert, round or normalise.
- A number cell → the *_value column AND the same text in *_text. Text, TBD, '-', #REF! → *_value empty.
- Unsure? Leave it empty, or 'unknown' for coded fields. Empty is better than a guess.
- Copy the reference printed at the start of the dump line into `source` (file › sheet › row).
- A problem in the source (#REF!, two sheets disagree) → write it in source_problem; never fix it.
- Write CSV: comma-separated, a header row, quote any value that has a comma, quote or line break.
- Never copy person names (ФИО) or personnel numbers (Табельный номер).
"""


ROUTES = [
    ("Turn a goals file into the workbook (first version or a new one)",
     "skills/parse-plan.md", "python3 goalz.py start <Product>_<Year>.xlsx <file> --plan, then goalz.py next"),
    ("Turn a results file into the workbook", "skills/parse-facts.md",
     "python3 goalz.py start <Product>_<Year>.xlsx <file> --facts, then goalz.py next"),
    ("Record review remarks about a goals version", "skills/capture-issues.md", "(the skill writes an [Issues] section)"),
    ("Record a review stage (submitted, returned, signed)", "", "python3 goalz.py stage <workbook> <P#> <stage> [--date YYYY-MM-DD]"),
    ("After editing the workbook in Excel", "", "python3 goalz.py refresh <workbook>"),
    ("Show one product: results, goals & changes, readiness", "", "python3 goalz.py refresh <workbook> → goalz.html (the product's tab)"),
    ("Show all products (portfolio)", "", "python3 goalz.py portfolio <folder> → goalz.html"),
    ("Export the approved goals for the web app", "", "python3 goalz.py export <workbook> [--draft]"),
    ("An older workbook (format 1)", "", "python3 goalz.py upgrade <workbook>"),
    ("See a demo (fictional products, offline)", "", "python3 goalz.py demo <empty folder> → goalz.html"),
]


def help_text() -> str:
    """The routing table of SKILL.md, for harnesses that cannot load skills."""
    lines = ["goalz-workbook: goals and results files → a checked workbook → static pages and a snapshot for the web app.",
             "Numbers are never typed by you: the scripts check every value and trace it to its source row.", "",
             "Work in the user's folder (where the workbooks are), not in the kit folder: run",
             "python3 <kit>/goalz.py ... from there, so workbooks, sources/ and work/ stay with the user's files.", "",
             "What do you want to do?"]
    for what, skill, cmd in ROUTES:
        lines.append("  - %s" % what)
        if skill:
            lines.append("      read %s" % skill)
        lines.append("      run  %s" % cmd)
    lines += ["", "The only way forward inside a parsing run is: python3 goalz.py next <workbook>.",
              "Every run ends with the paths written. Open goalz.html (next to the workbooks): every page is a tab."]
    return "\n".join(lines)


# ---------------------------------------------------------------- state

def work_dir(wb_path: str) -> str:
    base = os.path.splitext(os.path.basename(wb_path))[0]
    return os.path.join(os.path.dirname(os.path.abspath(wb_path)), "work", base)


def state_path(wb_path: str) -> str:
    return os.path.join(work_dir(wb_path), "state.json")


def load_state(wb_path: str):
    p = state_path(wb_path)
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def save_state(wb_path: str, st: dict) -> None:
    os.makedirs(work_dir(wb_path), exist_ok=True)
    with open(state_path(wb_path), "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)


def next_ids(wb: Workbook) -> dict:
    ids = [r["iteration_id"] for r in wb.iterations()]
    p = max([iter_num(x) for x in ids if x.startswith("P")] or [0]) + 1
    f = max([iter_num(x) for x in ids if x.startswith("F")] or [0]) + 1
    iss = max([int(r["issue_id"][1:]) for r in wb.rows("Issues") if re.match(r"^I\d+$", r["issue_id"])] or [0]) + 1
    return {"plan": "P%d" % p, "fact": "F%d" % f, "issue": "I%02d" % iss}


def open_issues(wb: Workbook) -> list:
    verdict = {}
    for c in wb.rows("Issue checks"):
        verdict[c["issue_id"]] = c.get("your_verdict") or c.get("verdict")
    return [i for i in wb.rows("Issues") if verdict.get(i["issue_id"]) not in ("fixed", "obsolete")]


def ensure_workbook(wb_path: str, new_ok: bool = False, source: str | None = None) -> str | None:
    """Creates the workbook when it does not exist, always saying so; never silently. When the
    folder has a workbook with a similar product name, it stops and asks first (--new confirms)."""
    if os.path.exists(wb_path):
        return None
    m = re.match(r"^(.+)_(\d{4})\.xlsx$", os.path.basename(wb_path))
    if not m:
        return "workbook name must be <Product>_<Year>.xlsx, e.g. Prime_2027.xlsx"
    from intake import similar
    from pages.common import folder_workbooks
    folder = os.path.dirname(os.path.abspath(wb_path))
    books = [b for b in (folder_workbooks(folder) if os.path.isdir(folder) else [])
             if not source or os.path.abspath(b[2]) != os.path.abspath(source)]  # the source itself is not one
    alike = similar(m.group(1), books)
    if alike and not new_ok:
        return ("NOT started: there is no %s here, but a workbook with a similar name is: %s. Ask the user whether "
                "it is the same product. Same product → use that workbook's name; a new product → run the same "
                "start command with --new." % (os.path.basename(wb_path), ", ".join(a["workbook"] for a in alike)))
    from new_workbook import create
    os.makedirs(folder, exist_ok=True)
    create(wb_path, m.group(1), int(m.group(2)))
    print("There was no workbook for %s %s in this folder — created a new file %s. Tell the user."
          % (m.group(1), m.group(2), os.path.basename(wb_path)))
    return None


# ---------------------------------------------------------------- steps

def plan_steps(st: dict) -> list:
    steps = ["iteration"] + ["items_%d" % k for k in range(1, st["chunks"] + 1)]
    if st.get("issues"):
        steps.append("issue_checks")
    return steps


def fact_steps(st: dict) -> list:
    return ["iteration"] + ["facts_%d" % k for k in range(1, st["chunks"] + 1)]


def steps_of(st: dict) -> list:
    return plan_steps(st) if st["type"] == "plan" else fact_steps(st)


def current_step(st: dict):
    for s in steps_of(st):
        if s not in st["done"]:
            return s
    return None


def _draft_form(wb_path: str) -> str | None:
    dp = draft_path(wb_path)
    if not os.path.exists(dp):
        return None
    try:
        with open(dp, encoding="utf-8") as f:
            secs = parse_iteration(f.read())
        return secs["Iterations"][0].values.get("form") or None
    except (IterFileError, KeyError, IndexError):
        return None


def prompt(wb_path: str, st: dict) -> str:
    step = current_step(st)
    wd = work_dir(wb_path)
    def rel(p):
        r = os.path.relpath(p)
        return r if not r.startswith("..") else os.path.abspath(p)
    n_steps = len(steps_of(st))
    k_step = steps_of(st).index(step) + 1 if step else n_steps
    if step is None:
        return ("ALL PARTS HANDED IN for %s.\nNEXT: run\n    python3 goalz.py finish %s\n" % (st["iteration_id"], wb_path))
    out = "STEP %d/%d — %s — iteration %s of %s\n\n" % (k_step, n_steps, step, st["iteration_id"], os.path.basename(wb_path))
    part = os.path.join(wd, "%s.csv" % step)
    chunk = lambda k: os.path.join(wd, "chunk_%d.txt" % k)  # noqa: E731
    form = _draft_form(wb_path)
    if step == "iteration":
        fixed = {"iteration_id": st["iteration_id"], "type": st["type"], "source_file": os.path.basename(st["source"]),
                 "origin": "harness", "skill_version": SKILL_VERSION}
        if st["type"] == "plan":
            fixed["based_on"] = st.get("based_on") or "(empty)"
        else:
            fixed["based_on"] = "(empty: the script sets it)"
        out += "READ: %s (the first part of the source%s).\n\n" % (rel(chunk(1)), "; there are %d parts" % st["chunks"] if st["chunks"] > 1 else "")
        if st["type"] == "plan":
            out += "WRITE: the [Iterations] section (one row) and the [Settings] section (one row per scoring rule the source states; none if it states none).\n"
        else:
            out += "WRITE: the [Iterations] section (one row).\n"
        out += "These values are fixed, copy them: %s\n" % ", ".join("%s=%s" % kv for kv in fixed.items())
        out += "Also fill: scope, form, weight_basis, weight_scale, source_date, signed, signed_date, filled_by (your model name), note.\n\n"
        out += RULES + "\n" + sheet_text("Iterations") + "\n\n"
        if st["type"] == "plan":
            out += sheet_text("Settings") + "\n\n"
    elif step.startswith("items_"):
        k = int(step.split("_")[1])
        out += "READ: %s (part %d of %d of the source).\n" % (rel(chunk(k)), k, st["chunks"])
        if st.get("prev"):
            out += "ALSO READ: %s (the previous version and the open issues).\n" % rel(os.path.join(wd, "previous.txt"))
        out += ("\nWRITE: an [Items] section and a [Plan] section for every goal, KR, KPI/RUN line, correction and "
                "monitoring row that appears in THIS part. Skip rows already handed in from an earlier part. "
                "Every item gets one [Plan] row per period the source gives (FY, or Q1..Q4 and FY).\n")
        if st["iteration_id"] == "P1":
            out += "This is P1: number items in source order (G01, G01.KR1 …, K01 …, C01 …, M01 …); leave change_kind, came_from, match_basis, confidence empty.\n"
        if k > 1:
            out += "Items already handed in: %s\n" % (", ".join(st.get("items_seen", [])) or "none")
        if form:
            out += "The form is %s: only its 'Look in' hints are shown.\n" % form
        out += "\n" + RULES + "\n"
        if st.get("prev"):
            out += MATCHING.format(prev=rel(os.path.join(wd, "previous.txt"))) + "\n"
        skip = ("changed_fields",) + (("change_kind", "came_from", "match_basis", "confidence") if st["iteration_id"] == "P1" else ())
        out += sheet_text("Items", form, skip=skip) + "\n\n" + sheet_text("Plan", form) + "\n\n"
    elif step == "issue_checks":
        out += "READ: %s (open issues and the previous version) and your own [Items]/[Plan] in %s.\n" % (
            rel(os.path.join(wd, "previous.txt")), rel(draft_path(wb_path)))
        out += ("WRITE: an [Issue checks] section with one row for EACH open issue: did the new version fix it? "
                "evidence must quote the actual change (e.g. 'G03.KR2 FY target_value 4 → 6'); leave evidence empty only for not_fixed. "
                "Leave your_verdict empty.\n\n") + sheet_text("Issue checks") + "\n\n"
    elif step.startswith("facts_"):
        k = int(step.split("_")[1])
        out += "READ: %s (part %d of %d of the source) and %s (the plan items the facts belong to).\n" % (
            rel(chunk(k)), k, st["chunks"], rel(os.path.join(wd, "plan_in_force.txt")))
        out += ("\nWRITE: a [Facts] section, one row per item and period that has a reported value in THIS part. "
                "Match each fact to an item_id from the plan file: by system_id, then by name, then by position. "
                "Never invent items: if a fact matches no plan item, skip it and mention it in your final answer.\n")
        if k > 1:
            out += "Facts already handed in for: %s\n" % (", ".join(st.get("items_seen", [])) or "none")
        out += "\n" + RULES + "\n" + sheet_text("Facts", form) + "\n\n"
    out += ("SAVE your CSV to %s and run:\n    python3 goalz.py submit %s %s\n"
            "(If you cannot write files: print the CSV between a line === BEGIN === and a line === END === "
            "and pipe it to: python3 goalz.py submit %s -)\n") % (rel(part), wb_path, rel(part), wb_path)
    out += "Start every section with its name in brackets on its own line, e.g. [Items], then the header row.\n"
    return out


# ---------------------------------------------------------------- commands

def cmd_intake(target: str, source: str, kind: str | None = None, product: str | None = None,
               year: int | None = None) -> int:
    """The intake report (JSON) for a new file: proposals to confirm, the workbook it goes to, and the
    plain new-vs-existing message (intake.py). `target` is the folder or a <Product>_<Year>.xlsx."""
    from intake import intake, workbook_target
    if not os.path.exists(source):
        print(json.dumps({"error": "source not found: %s" % source}, ensure_ascii=False))
        return 1
    folder = target
    if target.lower().endswith(".xlsx"):
        folder = os.path.dirname(os.path.abspath(target))
        named = workbook_target(target)
        if named:
            product, year = product or named[0], year or named[1]
    rep = intake(folder, source, kind, product, year)
    print(json.dumps(rep, ensure_ascii=False, indent=1))
    return 0


def cmd_status(wb_path: str) -> int:
    if not os.path.exists(wb_path):
        print("no workbook yet: %s (goalz.py start creates it)" % wb_path)
        return 0
    wb = Workbook.load(wb_path)
    a = wb.about()
    print("%s %s" % (a.get("product"), a.get("year")))
    for it in wb.iterations():
        print("  %s %s %s signed=%s based_on=%s source=%s%s" % (it["iteration_id"], it["type"], it["scope"], it["signed"],
                                                              it.get("based_on") or "-", it.get("source_file") or "-",
                                                              "  [SYNTHETIC]" if "SYNTHETIC" in (it.get("note") or "") else ""))
    n = next_ids(wb)
    print("next plan: %s   next fact: %s   next issue: %s" % (n["plan"], n["fact"], n["issue"]))
    oi = open_issues(wb)
    print("open issues: %s" % (", ".join(i["issue_id"] for i in oi) or "none"))
    st = load_state(wb_path)
    if st:
        print("unfinished: %s from %s, step %s" % (st["iteration_id"], os.path.basename(st["source"]), current_step(st) or "finish"))
    return 0


def _sha256(path: str) -> str:
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 16), b""):
            h.update(block)
    return h.hexdigest()


def _keep_source(wb, src_dir: str, source: str, new_id: str, kind: str):
    """(path in sources/, earlier iteration with identical content or None).

    A file whose name is already in sources/ with other content (the owner re-sent
    `goals.xlsx`) is kept as `<name>_<new id><ext>`, so the older versions' provenance
    still checks against the file they came from."""
    digest = _sha256(source)
    for it in wb.iterations():
        if it.get("type") != kind or not it.get("source_file"):
            continue
        old = os.path.join(src_dir, it["source_file"])
        if os.path.exists(old) and _sha256(old) == digest:
            return old, it["iteration_id"]
    kept = os.path.join(src_dir, os.path.basename(source))
    if os.path.abspath(source) == os.path.abspath(kept):
        return kept, None
    if os.path.exists(kept) and _sha256(kept) != digest:
        stem, ext = os.path.splitext(os.path.basename(source))
        kept = os.path.join(src_dir, "%s_%s%s" % (stem, new_id, ext))
    shutil.copy2(source, kept)  # check.py verifies values against the sources/ copy
    return kept, None


def cmd_start(wb_path: str, source: str, kind: str, force: bool = False, new_ok: bool = False) -> int:
    if not os.path.exists(source):
        print("source not found: %s" % source)
        return 1
    st = load_state(wb_path)
    if st:
        print("an unfinished iteration %s exists (from %s). Run `python3 goalz.py next %s` to continue it, "
              "or `python3 goalz.py reset %s` to throw it away." % (st["iteration_id"], st["source"], wb_path, wb_path))
        return 1
    existed = os.path.exists(wb_path)
    if not existed and not force:  # the same file already in another workbook of this folder
        from intake import _imported, sha256
        seen = _imported(os.path.dirname(os.path.abspath(wb_path)), sha256(source))
        if seen:
            print("NOT started: %s is already in %s as %s (identical content). Nothing new to add. "
                  "To add it anyway: the same command with --force." % (
                      os.path.basename(source), seen[0]["workbook"], seen[0]["iteration_id"]))
            return 1
    if not existed and kind != "plan":
        print("NOT started: there is no %s yet, and results need the goals first. Parse the goals file first "
              "(start ... --plan)." % os.path.basename(wb_path))
        return 1
    err = ensure_workbook(wb_path, new_ok, source)
    if err:
        print(err)
        return 1
    wb = Workbook.load(wb_path)
    n = next_ids(wb)
    if existed:
        vers = [r["iteration_id"] for r in wb.iterations()]
        print("%s exists (%s); this file becomes %s." % (os.path.basename(wb_path), ", ".join(vers) or "no versions yet",
                                                        n[kind]))
    src_dir = os.path.join(os.path.dirname(os.path.abspath(wb_path)), "sources")
    os.makedirs(src_dir, exist_ok=True)
    kept, same_as = _keep_source(wb, src_dir, source, n[kind], kind)
    if same_as and not force:
        print("%s is identical to the source of %s (sources/%s): nothing new to add, no new version made.\n"
              "To add it again anyway: python3 goalz.py start %s %s --%s --force"
              % (os.path.basename(source), same_as, os.path.basename(kept), wb_path, source, "plan" if kind == "plan" else "facts"))
        return 1
    if same_as:
        kept = os.path.join(src_dir, os.path.basename(kept))
    wd = work_dir(wb_path)
    if os.path.isdir(wd):
        shutil.rmtree(wd)
    os.makedirs(wd)
    parts = dump.chunks(dump.source_blocks(kept))
    for i, c in enumerate(parts, start=1):
        with open(os.path.join(wd, "chunk_%d.txt" % i), "w", encoding="utf-8") as f:
            f.write("# part %d/%d of %s\n%s" % (i, len(parts), os.path.basename(kept), c))
    if os.path.basename(kept) != os.path.basename(source):
        print("sources/ already has another %s: this one is kept as sources/%s (older versions keep theirs)\n"
              % (os.path.basename(source), os.path.basename(kept)))
    st = {"type": kind, "source": os.path.abspath(kept), "chunks": len(parts), "done": [], "items_seen": []}
    if kind == "plan":
        st["iteration_id"] = n["plan"]
        plans = [r["iteration_id"] for r in wb.plan_iterations()]
        st["based_on"] = plans[-1] if plans else ""
        st["prev"] = bool(plans)
        st["issues"] = bool(plans) and bool(open_issues(wb))
        if plans:
            with open(os.path.join(wd, "previous.txt"), "w", encoding="utf-8") as f:
                f.write(dump.workbook_text(wb_path, plans[-1]))
    else:
        if not wb.plan_iterations():
            print("no plan in %s yet: facts need a plan. Parse the plan first (start ... --plan)." % wb_path)
            return 1
        st["iteration_id"] = n["fact"]
        with open(os.path.join(wd, "plan_in_force.txt"), "w", encoding="utf-8") as f:
            for period in ("Q1", "Q2", "Q3", "Q4", "FY"):
                f.write(dump.workbook_text(wb_path, in_force=period) + "\n")
    dp = draft_path(wb_path)
    if os.path.exists(dp):
        os.remove(dp)
    save_state(wb_path, st)
    print("source split into %d part(s) in %s\n" % (len(parts), wd))
    print(prompt(wb_path, st))
    return 0


def _sections_allowed(step: str) -> set:
    if step == "iteration":
        return {"Iterations", "Settings"}
    if step.startswith("items_"):
        return {"Items", "Plan"}
    if step == "issue_checks":
        return {"Issue checks"}
    return {"Facts"}


def cmd_submit(wb_path: str, arg: str) -> int:
    st = load_state(wb_path)
    if not st:
        print("nothing started for %s; run goalz.py start first" % wb_path)
        return 1
    step = current_step(st)
    if step is None:
        print("all parts are in; run: python3 goalz.py finish %s" % wb_path)
        return 1
    try:
        if arg == "-":
            text = extract_marked(sys.stdin.read())
        else:
            with open(arg, encoding="utf-8-sig") as fh:
                text = fh.read()
        secs = parse_iteration(text)
    except IterFileError as e:
        print("\n".join(e.errors))
        print("NOT accepted. Fix the CSV and submit again.")
        return 1
    except OSError as e:
        print("cannot read %s: %s" % (arg, e))
        return 1
    allowed = _sections_allowed(step)
    extra = [s for s in secs if s not in allowed]
    if extra:
        print("this step (%s) takes only %s; remove: %s" % (step, ", ".join("[%s]" % s for s in sorted(allowed)), ", ".join("[%s]" % s for s in extra)))
        return 1
    missing = [s for s in allowed if s not in secs and s not in ("Settings",)]
    if missing:
        print("this step needs %s" % ", ".join("[%s]" % s for s in missing))
        return 1
    if step == "iteration":
        r = secs["Iterations"][0].values
        if r.get("iteration_id", "").strip().upper() != st["iteration_id"]:
            print("iteration_id must be %s" % st["iteration_id"])
            return 1
    if any(is_ref(r.values.get(f, "")) for r in secs.get("Items", []) for f in LONG_TEXT_FIELDS):
        # long texts given as =sheet!cell: the script copies the exact cell text (cellref.py)
        from iterfile import render_iteration
        errs = resolve_rows([r.values for r in secs["Items"]], CellReader(st["source"]))
        if errs:
            print("\n".join(errs))
            print("NOT accepted. Fix the references and submit again.")
            return 1
        text = render_iteration({k: [r.values for r in v] for k, v in secs.items()})
    errs = append_part(wb_path, text)
    if errs:
        print("\n".join(errs))
        print("NOT accepted. Fix the CSV and submit again.")
        return 1
    for name in ("Items", "Facts"):
        for row in secs.get(name, []):
            key = row.values.get("item_id", "") + ((" " + row.values.get("period", "")) if name == "Facts" else "")
            if key and key not in st["items_seen"]:
                st["items_seen"].append(key)
    st["done"].append(step)
    save_state(wb_path, st)
    print("accepted %s.\n" % step)
    print(prompt(wb_path, st))
    return 0


def write_pages(wb_path: str, iterations) -> list:
    """The pages of the iterations, written next to the workbook; returns the paths.

    Every plan version gets its own page (plan_P#), and every pair of plan versions a compare page
    (compare_<older>_<newer>), so the compare page's version picker always has a page to open.
    Each fact iteration gets a facts page."""
    import render
    out_dir = os.path.dirname(os.path.abspath(wb_path))
    base = os.path.splitext(os.path.basename(wb_path))[0]
    plans = [it["iteration_id"] for it in iterations if it["type"] == "plan"]
    jobs = [("plan_%s.html" % p, render.render_plan, (p,)) for p in plans]
    jobs += [("compare_%s_%s.html" % (a, b), render.render_compare, (a, b))
             for i, b in enumerate(plans) for a in plans[:i]]
    jobs += [("facts_%s.html" % it["iteration_id"], render.render_facts, (it["iteration_id"],))
             for it in iterations if it["type"] != "plan"]
    paths = []
    for name, fn, args in jobs:
        path = os.path.join(out_dir, "%s_%s" % (base, name))
        with open(path, "w", encoding="utf-8") as f:
            f.write(fn(wb_path, *args))
        paths.append(path)
    return paths


def write_product_pages(wb_path: str, today=None) -> list:
    """The product page <Product>_<Year>.html and the folder's index.html (the portfolio the
    skill tells the user to open). Returns the paths written."""
    from pages.portfolio import write_portfolio
    from pages.product import render_product
    from pages.common import page_name
    folder = os.path.dirname(os.path.abspath(wb_path))
    path = os.path.join(folder, page_name(wb_path))
    with open(path, "w", encoding="utf-8") as f:
        f.write(render_product(wb_path, today))
    return [path, write_portfolio(folder, today)]


def write_single(folder: str, today=None) -> str:
    """goalz.html in the folder: every page of every workbook there, as tabs (pages/single.py)."""
    from pages.single import write_single as _write
    return _write(folder, today, log=print)


def _shown(path: str) -> str:
    """A path as printed for the user: relative to the working folder when it is inside it."""
    r = os.path.relpath(path)
    return r if not r.startswith("..") else path


def cmd_demo(folder: str, today=None, pages: bool = False) -> int:
    from demo import build_demo
    try:
        paths = build_demo(folder)
    except FileExistsError as e:
        print(e)
        return 1
    for p in paths:
        print("demo workbook: %s" % _shown(p))
    return cmd_portfolio(folder, today, pages)


def cmd_portfolio(folder: str, today=None, pages: bool = False) -> int:
    from pages.portfolio import write_portfolio
    from pages.common import folder_workbooks
    from pages.product import render_product
    from pages.common import page_name
    if os.path.isfile(folder):
        folder = os.path.dirname(os.path.abspath(folder))
    if not os.path.isdir(folder):
        print("no folder: %s" % folder)
        return 1
    books = folder_workbooks(folder)
    single = write_single(folder, today)
    print("all pages: %s (%d workbook%s; one tab per page)" % (_shown(single), len(books), "" if len(books) == 1 else "s"))
    if not pages:
        print("Open %s to see the portfolio; every product and version is a tab in it." % _shown(single))
        return 0
    for _p, _y, path in books:
        page_path = os.path.join(folder, page_name(path))
        try:
            text = render_product(path, today)
        except Exception as e:  # noqa: BLE001 - one broken workbook never stops the portfolio
            print("skipped %s: %s" % (os.path.basename(path), e))
            continue
        with open(page_path, "w", encoding="utf-8") as f:
            f.write(text)
        print("product page: %s" % _shown(page_path))
        try:  # the compare / plan / facts pages too, so none of them goes stale
            for p in write_pages(path, Workbook.load(path).iterations()):
                print("page: %s" % _shown(p))
        except Exception as e:  # noqa: BLE001 - one broken workbook never stops the portfolio
            print("skipped the version pages of %s: %s" % (os.path.basename(path), e))
    index = write_portfolio(folder, today)
    print("portfolio: %s (%d workbook%s)" % (_shown(index), len(books), "" if len(books) == 1 else "s"))
    print("Open %s to see the portfolio (or %s: the same pages as tabs in one file)." % (_shown(index), _shown(single)))
    return 0


def unreadable(wb_path: str) -> str | None:
    """A readable message when the workbook cannot be opened (broken or not an .xlsx), else None."""
    try:
        Workbook.load(wb_path)
    except Exception as e:  # noqa: BLE001 - any read error gets the same plain message
        return ("cannot read %s: it is not a valid .xlsx workbook (%s). Open it in Excel and save it "
                "as .xlsx again, or restore the last good copy; nothing was changed."
                % (os.path.basename(wb_path), type(e).__name__))
    return None


def cmd_refresh(wb_path: str, today=None, pages: bool = False) -> int:
    if not os.path.exists(wb_path):
        print("no workbook: %s" % wb_path)
        return 1
    bad = unreadable(wb_path)
    if bad:
        print(bad)
        return 1
    from check import write_checks
    findings = write_checks(wb_path)
    print("checks: %d findings" % len(findings))
    for f in findings[:40]:
        print("  %s %s %s: %s" % (f.iteration_id or "-", f.rule, f.item_id or "-", f.message))
    its = Workbook.load(wb_path).iterations()
    if not its:
        print("no pages: the workbook has no iterations yet")
    else:
        print("all pages: %s (tab %s)" % (write_single(os.path.dirname(os.path.abspath(wb_path)), today),
                                          os.path.splitext(os.path.basename(wb_path))[0].replace("_", " ")))
        if pages:
            for p in write_pages(wb_path, its):
                print("page: %s" % p)
            for p in write_product_pages(wb_path, today):
                print("%s: %s" % ("portfolio" if p.endswith("index.html") else "product page", p))
    st = load_state(wb_path)
    if st:
        print("note: unfinished %s from %s is not in the workbook yet (goalz.py next %s)" % (
            st["iteration_id"], os.path.basename(st["source"]), wb_path))
    return 0


def cmd_finish(wb_path: str, pages: bool = False) -> int:
    st = load_state(wb_path)
    if not st:
        print("nothing started for %s" % wb_path)
        return 1
    if current_step(st):
        print("not all parts are in yet:\n")
        print(prompt(wb_path, st))
        return 1
    errs = commit(wb_path)
    if errs:
        print("\n".join(errs))
        print("\nNOT appended. The whole iteration is in %s; the line numbers above refer to that file.\n"
              "Fix those lines in that file (keep everything else), save it, and run again:\n"
              "    python3 goalz.py finish %s" % (os.path.relpath(draft_path(wb_path)), wb_path))
        return 1
    from check import write_checks
    wb = Workbook.load(wb_path)
    it = wb.iteration(st["iteration_id"])
    print("appended %s: %d items, %d plan rows, %d facts" % (
        it["iteration_id"], len(wb.items(it["iteration_id"])), len(wb.plan(it["iteration_id"])), len(wb.facts(it["iteration_id"]))))
    findings = write_checks(wb_path)
    print("checks: %d findings" % len(findings))
    for f in findings[:40]:
        print("  %s %s: %s" % (f.rule, f.item_id or "-", f.message))
    if it["type"] == "plan" and it.get("weight_basis") in ("within_objective", "mixed"):
        print("weights: the source gives KR weights as a share of their objective; the workbook keeps them "
              "as written (Plan.weight) and adds each one's share of the whole scorecard (Plan.weight_of_total, "
              "objective weight × KR weight). The pages show the scorecard share. Tell the user this.")
    single = write_single(os.path.dirname(os.path.abspath(wb_path)))
    print("all pages: %s (tab %s; this version is in its row)" % (
        single, os.path.splitext(os.path.basename(wb_path))[0].replace("_", " ")))
    if pages:
        for path in write_pages(wb_path, wb.iterations()):  # a new version adds compare pages with every earlier one
            print("page: %s" % path)
        for path in write_product_pages(wb_path):
            print("%s: %s" % ("portfolio" if path.endswith("index.html") else "product page", path))
    shutil.rmtree(work_dir(wb_path), ignore_errors=True)
    print("\nDONE. Tell the user: the iteration id, the counts above, the check findings, and the page to open: "
          "%s (every product and version is a tab in it)." % single)
    return 0


STAGES = ("draft", "submitted", "returned", "signed")


def cmd_stage(wb_path: str, iteration_id: str, stage: str, today: str | None = None) -> int:
    """Record a plan version's review stage without opening Excel; stage_date = today."""
    import datetime as _dt
    if not os.path.exists(wb_path):
        print("no workbook: %s" % wb_path)
        return 2
    stage = (stage or "").strip().lower()
    if stage not in STAGES:
        print("unknown stage %r: use one of %s" % (stage, " | ".join(STAGES)))
        return 2
    wb = Workbook.load(wb_path)
    iid = (iteration_id or "").strip().upper()
    it = None
    for r in wb.rows("Iterations"):
        if r["iteration_id"] == iid:
            it = r
    if it is None:
        print("no iteration %s in %s (plans: %s)" % (iid, os.path.basename(wb_path),
                                                    ", ".join(r["iteration_id"] for r in wb.plan_iterations()) or "none"))
        return 2
    if it.get("type") != "plan":
        print("%s is a results iteration; a review stage belongs to a goals version (P1, P2 …). "
              "To mark results confirmed, set signed = yes on %s in Excel." % (iid, iid))
        return 2
    day = today or _dt.date.today().isoformat()
    it["stage"] = stage
    it["stage_date"] = day
    extra = ""
    if stage == "signed":
        it["signed"] = "yes"
        if today or not it.get("signed_date"):  # an explicit --date is the approval date
            it["signed_date"] = day
        extra = " · signed = yes"
    elif it.get("signed") == "yes":
        # returned / submitted / draft after signing: the version is no longer approved
        it["signed"] = "no"
        it["signed_date"] = ""
        extra = " · signed = no (was signed; results now score against the previous signed version)"
    wb.save(wb_path)
    print("%s stage: %s (%s)%s" % (iid, stage, day, extra))
    return cmd_refresh(wb_path)


def cmd_upgrade(wb_path: str) -> int:
    from upgrade import upgrade
    from schema import load_spec
    if not os.path.exists(wb_path):
        print("no workbook: %s" % wb_path)
        return 1
    done = upgrade(wb_path)
    if not done:
        print("already format %d" % load_spec().format_version)
    for line in done:
        print(line)
    return 0


def cmd_export(wb_path: str, draft: bool = False, out_dir: str | None = None) -> int:
    from export import export
    if not os.path.exists(wb_path):
        print("no workbook: %s" % wb_path)
        return 1
    code, msg = export(wb_path, draft=draft, out_dir=out_dir)
    print(msg)
    return code


def cmd_reset(wb_path: str) -> int:
    shutil.rmtree(work_dir(wb_path), ignore_errors=True)
    dp = draft_path(wb_path)
    if os.path.exists(dp):
        os.remove(dp)
    print("unfinished iteration thrown away; the workbook is unchanged")
    return 0


def _today(argv: list):
    """Pops --today YYYY-MM-DD (for tests and demos)."""
    import datetime as _dt
    if "--today" not in argv:
        return None
    i = argv.index("--today")
    try:
        value = argv[i + 1]
        del argv[i:i + 2]
        return _dt.date.fromisoformat(value)
    except (IndexError, ValueError):
        raise SystemExit("--today needs a date: YYYY-MM-DD")


def _options(args: list, names: tuple):
    """{--name: value} of `--name value` pairs among args; None when a name has no value."""
    out = {}
    for n in names:
        if n in args:
            i = args.index(n)
            if i + 1 >= len(args) or args[i + 1].startswith("--"):
                return None
            out[n] = args[i + 1]
    return out


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    today = _today(argv)
    pages = "--pages" in argv  # also the older separate page files
    argv = [a for a in argv if a != "--pages"]
    if argv[:1] == ["help"]:
        print(help_text())
        return 0
    if len(argv) < 2:
        print(__doc__)
        return 2
    cmd, wb_path = argv[0], argv[1]
    if cmd in ("status", "start", "submit", "finish", "refresh", "stage", "upgrade", "export") \
            and os.path.isfile(wb_path):
        bad = unreadable(wb_path)
        if bad:
            print(bad)
            return 1
    if cmd in ("portfolio", "status-page"):
        return cmd_portfolio(wb_path, today, pages)
    if cmd == "demo":
        return cmd_demo(wb_path, today, pages)
    if cmd == "status" and "--source" in argv:
        opts = _options(argv[2:], ("--source", "--product", "--year"))
        if opts is None or not opts.get("--source"):
            print("usage: python3 goalz.py status <folder|workbook> --source <file> [--plan|--facts] "
                  "[--product NAME] [--year YYYY]")
            return 2
        kind = "plan" if "--plan" in argv else ("facts" if "--facts" in argv else None)
        year = opts.get("--year")
        return cmd_intake(wb_path, opts["--source"], kind, opts.get("--product"),
                          int(year) if year and year.isdigit() else None)
    if cmd == "status":
        return cmd_status(wb_path)
    flags = argv[4:]
    if cmd == "start" and len(argv) >= 4 and argv[3] in ("--plan", "--facts") \
            and all(f in ("--force", "--new") for f in flags):
        return cmd_start(wb_path, argv[2], "plan" if argv[3] == "--plan" else "fact",
                         force="--force" in flags, new_ok="--new" in flags)
    if cmd == "next":
        st = load_state(wb_path)
        print(prompt(wb_path, st) if st else "nothing started; use: python3 goalz.py start <workbook> <source> --plan|--facts")
        return 0
    if cmd == "submit" and len(argv) == 3:
        return cmd_submit(wb_path, argv[2])
    if cmd == "finish":
        return cmd_finish(wb_path, pages)
    if cmd == "reset":
        return cmd_reset(wb_path)
    if cmd == "refresh":
        return cmd_refresh(wb_path, today, pages)
    if cmd == "upgrade":
        return cmd_upgrade(wb_path)
    if cmd == "stage":
        day = None
        if "--date" in argv:
            i = argv.index("--date")
            import datetime as _dt
            try:
                day = _dt.date.fromisoformat(argv[i + 1]).isoformat()
            except (IndexError, ValueError):
                print("--date needs a date: YYYY-MM-DD (the day of the signature or the decision)")
                return 2
            del argv[i:i + 2]
        if len(argv) != 4:
            print("usage: python3 goalz.py stage <workbook> <P#> <%s> [--date YYYY-MM-DD]" % "|".join(STAGES))
            return 2
        return cmd_stage(wb_path, argv[2], argv[3], day or (today.isoformat() if today else None))
    if cmd == "export":
        rest = argv[2:]
        out_dir = None
        if "--out" in rest and rest.index("--out") + 1 < len(rest):
            out_dir = rest[rest.index("--out") + 1]
        return cmd_export(wb_path, draft="--draft" in rest, out_dir=out_dir)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
