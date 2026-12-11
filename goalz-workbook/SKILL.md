---
name: goalz-workbook
description: Use when the user hands over a goals file or a results file to process into a product's goal workbook, asks "what changed in the goals", "show the dashboard", "show the portfolio", "status of all products", wants to mark a goals version as submitted, returned or signed, or wants to export the approved goals for the tracker (web app).
---

# Goal workbook

One Excel goal workbook per product and year (`<Product>_<Year>.xlsx`) keeps every goals version
(P1, P2 …), every results file (F1, F2 …), review notes and scoring rules. Scripts check every value
and trace it to its source row; you never invent or calculate a number.

`<kit>` below is the folder of this file. **Work in the user's folder**: the folder that holds their
workbooks, or one they name for a new product. Run `python3 <kit>/goalz.py …` from there, so
workbooks, `sources/`, `work/` and pages stay with the user's files and never land in the kit
folder. If your harness cannot load skills, run `python3 <kit>/goalz.py help` for the same table.

## What do you want to do?

| The user wants to … | Do this |
|---|---|
| hand over **a file** (goals or results) | the **guided intake** below, then `skills/parse-plan.md` or `skills/parse-facts.md` |
| turn a **goals file** into the workbook (first or new version) | intake, read `skills/parse-plan.md`, then `python3 <kit>/goalz.py start <Product>_<Year>.xlsx <file> --plan` |
| turn a **results file** into the workbook | intake, read `skills/parse-facts.md`, then `python3 <kit>/goalz.py start <Product>_<Year>.xlsx <file> --facts` |
| record **review remarks** about a goals version | read `skills/capture-issues.md` |
| record a **review stage** (submitted, returned, signed) | `python3 <kit>/goalz.py stage <workbook> <P#> <draft\|submitted\|returned\|signed>` |
| see **one product**: results, goals & changes, readiness | `python3 <kit>/goalz.py refresh <workbook>` → `goalz.html`, the product's tab |
| see **all products** (portfolio, status of all products) | `python3 <kit>/goalz.py portfolio <folder>` → `goalz.html` |
| know **what changed in the goals** | `python3 <kit>/goalz.py refresh <workbook>`, then in `goalz.html` the product's "Goals & changes" tab |
| **export** the approved goals for the tracker | `python3 <kit>/goalz.py export <workbook>` (or `--draft`, see below) |
| see a **demo** (no files of their own yet) | `python3 <kit>/goalz.py demo <empty folder>` → fictional products and `goalz.html` |

## Guided intake: lead the person like a wizard

When the user hands over a file, do not ask open questions and do not guess. Read the file with the
script, **propose** what it found, and let the person confirm or correct — one short step at a time.
The mechanical decisions (which workbook, new file or next version) are yours, from the script.

1. Run `python3 <kit>/goalz.py status <folder> --source <file>` (add `--plan` / `--facts`,
   `--product`, `--year` once the person has said them). It prints a JSON intake report:
   `read_from_file` (title, organisation, reporting period, year — each with the cell it came
   from), `proposed` (product, year, kind, signed), `workbooks_here`, `already_imported`,
   `similar_names`, `same_product_other_years`, `workbook`, `next_version`, `action`, `message`
   and sometimes `confirm_first`.
2. **Confirm, step by step**, quoting what the file says, e.g.:
   - product: "The file is `Audio_goals_2026.xlsx`; I read the product as **Audio**. Right?"
     (proposed from the file name or the organisation; if `product` is null, ask for it).
   - year / period: "Reporting period in the file: **2026 год** (sheet Карта 2026, row 6), so the
     year is **2026**. Right?"
   - goals or results: "It looks like a **goals** file (sheet names, no results column). Right?"
   - signed or draft: "I see no signature or approval mark, so I treat it as a **draft**. Is it
     signed?" Record `signed` only with evidence (see Review stage).
   After each correction run `status … --source` again with the corrected value.
3. **Say the decision plainly**, using the report's `message`, before anything is written:
   - `new_workbook`: "There is no workbook for Audio 2026 in this folder yet — I will create a new
     file Audio_2026.xlsx."
   - `new_version`: "Audio_2026.xlsx exists (P1); this file becomes P2."
   - `already_imported`: "This file is already in Audio_2026.xlsx as P1 (identical content); there
     is nothing new to add." Stop unless the person wants a duplicate (`--force`).
   - `needs_goals_first`: results need the goals: ask for the goals file first.
   - `ask`: ask only for what the report could not read.
   - `confirm_first` present (a similar product name such as `Audiо_2026.xlsx`, or the product
     in another year): ask that question first. Same product → use the existing name. A new
     product → `start … --new`.
4. Then follow the skill for the kind (`skills/parse-plan.md` or `skills/parse-facts.md`) with
   the confirmed workbook name. `start` itself repeats the decision ("… exists (P1); this file
   becomes P2" or "created a new file …"); a new workbook is never created silently, and `start`
   refuses (`NOT started: …`) when a similar name or the same file is already there.

## Dialogue, route by route

Say plainly what will happen, which files are written where, and what to check next.

**Goals or results file.**
1. After the intake, tell the user: "I will add this file as <next_version> to `<workbook>` (or: create
   `<workbook>`). The scripts check every value against the source and keep a copy of the source
   in `sources/`."
2. Run `start`, then follow the driver. **The only way forward is `python3 <kit>/goalz.py next
   <workbook>`**: it prints the one step to do now. Do not skip steps, do not write values the
   source does not show, do not compute numbers.
3. At the end `finish` prints the iteration id, counts, check findings and the pages written.
   Tell the user those paths and the findings to look at first: `value_not_at_source`,
   `value_not_in_source`, and every match marked low confidence ("matched by similar wording,
   please confirm it's the same goal").

**Review remarks.** Follow `skills/capture-issues.md`; the remarks become rows of the Issues
sheet, then run `python3 <kit>/goalz.py refresh <workbook>`.

**Review stage.** Only record `signed` when the source shows approval (a signature, an approval
mail, a protocol). Run `python3 <kit>/goalz.py stage <workbook> P3 signed --date YYYY-MM-DD` with the date the
source shows (without `--date` it records today) and it rebuilds the pages.

**Pages.** One file, `goalz.html` next to the workbooks, holds every page as tabs: the portfolio,
each product (with its Results / Goals & changes / Readiness tabs), each goals version (`Goals P1`),
each results file (`Results F1`) and every pair of goals versions (`Compare`). `refresh`, `finish`,
`stage` and `portfolio` rebuild it. The chosen tab, nested tab, period, filters and scroll survive a
refresh. It opens from disk, no server needed. `--pages` also writes the older separate files
(`index.html`, `<Product>_<Year>.html`, `<Product>_<Year>_plan_P1.html` …).

**Export.** `python3 <kit>/goalz.py export <workbook>` writes `<Product>_<Year>.snapshot.json` for the
web app's Import page. It refuses when the full-year goals are not signed. Then explain the choice:
- sign the version (`<kit>/goalz.py stage <workbook> <P#> signed`), only if the source shows approval; or
- export a draft: `python3 <kit>/goalz.py export <workbook> --draft` (the app marks those periods DRAFT
  and asks for an explicit tick before importing).

## Troubleshooting

- **"format 1" / missing columns:** the workbook is older. Run `python3 <kit>/goalz.py upgrade
  <workbook>` first and tell the user you did (data is unchanged; columns are added).
- **No signed version:** see Export above. Never set `signed` yourself without evidence.
- **Findings after `finish`:** they are in the workbook's Checks sheet and on the product page.
  Fix the cell in Excel or re-run the step, then `python3 <kit>/goalz.py refresh <workbook>`.
- **Source file missing** (`source_unavailable`): put the original file into `sources/` next to the
  workbook and run `refresh`.
- **"ambiguous number" on submit:** the source shows e.g. `1,234`, which can be 1234 or 1.234.
  Copy the text into the `*_text` column and write the number the source means (look at the other
  numbers of the file); ask the user if you cannot tell.
- **"identical to the source of P2" / "already in … as P1":** the same file was already processed;
  nothing is added. Use `--force` only if the user wants the duplicate version.
- **"NOT started: … a workbook with a similar name":** ask whether it is the same product; same →
  use that workbook, new → the same `start` with `--new`.
- **Lost in a run:** `python3 <kit>/goalz.py next <workbook>` prints the current step again;
  `python3 <kit>/goalz.py reset <workbook>` throws the unfinished version away.

## Always end like this

Print every path written, in full and relative to the working folder, then:

Open `goalz.html` to see the portfolio; every product and version is a tab in it.
