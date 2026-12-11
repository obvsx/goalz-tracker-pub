# Goal workbook kit

The kit is the core of Goalz-tracker. One Excel **goal workbook** per product and year
(`<Product>_<Year>.xlsx`) holds every version of the goals (P1, P2 …), every results file
(F1, F2 …), review notes, review stages and the product's scoring rules. A model fills it from
source files through a step driver; scripts check every value and trace it to its source row.

Everything is Python standard library (3.9+). Nothing to install, no server, no network. The pages
open from disk in any browser.

## The journey

Everything is in **one file, `goalz.html`**, next to the workbooks; every page is a tab:

```
goalz.html
├─ Portfolio                    one row per product and year: "2026 goals" and "Q3 results"
│                               lights, review stage, the worst gap; open a row for its checklist
└─ <Product> <Year>             one product and year, one sticky bar, three tabs:
     ├─ Results                 scores of the period (Weighted, Semaforo by KR / by objective)
     ├─ Goals & changes         one goals version; Changes shows what moved, split, eased …
     ├─ Readiness               the checklist per period; every cell links to the gap
     └─ Goals P1 · Results F1 · Compare P1 → P2 …   each version and results file on its own
```

The file remembers what you chose (page tab, nested tab, period, version, toggles, open rows,
scroll) in the browser, in one localStorage key. Links from the portfolio switch to the product's
tab filtered to the gap once. `--pages` (on `portfolio`, `refresh`, `finish`, `demo`) also writes
the older separate files (`index.html`, `<Product>_<Year>.html`, `<Product>_<Year>_plan_P1.html` …).

## First run on a new machine

```
python3 selftest.py        # must end with SELFTEST PASSED
python3 probe.py           # shows whether PDFs can be read here
```

## Daily use

Give the model `SKILL.md` (it routes to the three step skills in `skills/`), or run
`python3 goalz.py help` for the same table. Then say e.g. *"Follow the skill. Workbook:
workbooks/Kino_2026.xlsx. Source: inbox/goals_v3.xlsx"*.

| Task | Command |
|---|---|
| a file arrived: which product, year, kind; new workbook or next version? | `goalz.py status <folder> --source <file>` (JSON intake report; the skill confirms it with you) |
| a new version of goals arrived | `skills/parse-plan.md` → `goalz.py start <workbook> <file> --plan`, then `goalz.py next` |
| results arrived | `skills/parse-facts.md` → `goalz.py start <workbook> <file> --facts`, then `goalz.py next` |
| review notes on a version | `skills/capture-issues.md` |
| a version was submitted, returned or signed | `goalz.py stage <workbook> P3 signed` |
| after editing the workbook in Excel | `goalz.py refresh <workbook>` |
| all products at once | `goalz.py portfolio <folder>` → `goalz.html` |
| the approved goals for the web app | `goalz.py export <workbook>` → `<Product>_<Year>.snapshot.json` |
| an older (format 1) workbook | `goalz.py upgrade <workbook>` |

The workbook never loses data: every version is a new iteration, `check.py` findings go into the
`Checks` sheet and onto the pages, and each source is copied into `sources/` next to the workbook
(`value_not_at_source` / `value_not_in_source` mean a value is not in the cited row / anywhere in
the file).

You can edit any cell in Excel (fix a value, set `signed` to `yes`, write `your_verdict` on an
issue check). Then run `python3 goalz.py refresh <workbook>`: the pages are snapshots. Keep the
sheet and column names unchanged.

**Signing.** Results are scored against the latest signed goals version (and its rules). Until one
is signed, results are labelled *provisional* and pages show the version as DRAFT.

**KR type.** Each line's `Items.kr_type` picks its formula, as in the web app
(`scoring.formula_for`): `binary` scores done (a result of 1) or not done; `kpi` with its own
minimum or maximum point scores on its points; `metric`, `unknown` or blank keep the product's
formula from `Settings`. The Results tab tags binary lines *done* / *not done* and KPI lines
*KPI points*.

## Export for the web app

```
python3 goalz.py export workbooks/Kino_2026.xlsx          # approved goals only
python3 goalz.py export workbooks/Kino_2026.xlsx --draft  # newest goals, unsigned periods marked DRAFT
```

The snapshot (format in `spec/snapshot.md`) carries the approved goals, the results, the scores and
the scoring rules that differ from the app's defaults. Upload it on the app's **Data → Import**
page; the app stores the approval and the rules and scores with them, so the app and the pages
show the same numbers. A draft imports only after an explicit tick.

## By hand

```
python3 goalz.py status workbooks/Kino_2026.xlsx             # iterations, next ids, open issues
python3 goalz.py status workbooks --source inbox/goals.xlsx   # intake report: product, year, new or next version
python3 render.py workbooks/Kino_2026.xlsx --plan P1           # one version alone (older page)
python3 render.py workbooks/Kino_2026.xlsx --compare P1 P2     # any two plan versions (older page)
python3 render.py workbooks/Kino_2026.xlsx --facts F1
python3 check.py workbooks/Kino_2026.xlsx                     # re-run checks only
python3 dump.py inbox/some.xlsx                               # see what the model sees
python3 split_export.py export.xlsx products.csv --out inbox  # one file per product
```

## Installing the skill in a harness

The skill is `SKILL.md` plus `skills/`; the scripts sit next to them. The folder works on its own:
copy it or link it, from a repo checkout or from `goalz-skill.zip` on the landing page
(https://goalz-tracker.obvs.me).
Inside the repo the kit uses `backend/app/scoring.py` and `frontend/styles.css` (one scoring engine
for the kit and the app); a copied folder uses the identical copies in `vendor/`
(`python3 make_bundle.py --sync-vendor` refreshes them). After installing, run
`python3 <kit>/selftest.py`: it must end with SELFTEST PASSED (a few maintainer-only steps print
SKIP; the fictional demo covers the same path).

Keep your workbooks in your own folder, not in the skill folder. Run the commands from that folder
with the kit's path, e.g. `python3 ~/.claude/skills/goalz-workbook/goalz.py portfolio .`.

- **Claude Code:** copy or link this folder into `.claude/skills/goalz-workbook/` of the project
  (or `~/.claude/skills/`): `cp -R goalz-workbook ~/.claude/skills/` or
  `ln -s "$PWD/goalz-workbook" ~/.claude/skills/goalz-workbook`. The frontmatter
  `name: goalz-workbook` registers it.
- **claude.ai:** Settings → Capabilities → Skills → upload `goalz-skill.zip` (code execution must
  be on). Python is called `python3` there.
- **Codex:** add to the project's `AGENTS.md`:

  ```
  ## Goal workbooks
  For goals or results files, the portfolio, review stages or exports, read
  goalz-workbook/SKILL.md and follow it. Run python3 goalz-workbook/goalz.py from the folder
  that holds the workbooks.
  ```

- **Cursor:** add a rule (`.cursor/rules/goalz-workbook.mdc`) with the same two lines, or attach
  `SKILL.md` to the chat.
- **Qoder** and other harnesses: attach or paste `SKILL.md`; if skills cannot be loaded at all,
  tell the model to run `python3 goalz.py help` first.

## Offline demo

```
python3 goalz.py demo /tmp/goalz-demo --today 2026-10-20   # then open /tmp/goalz-demo/goalz.html
```

Three made-up products in Russian (Афиша, Доставка, Кошелёк) with quarterly goals and Q1–Q3
results: a signed version and a draft with a split, a move and eased targets, an agreed attainment,
an off-target key result and a half-entered quarter. `входящие/Доставка_цели_2026.xlsx` is the
goals file the Доставка workbook was built from (kept in `sources/`; every target traces back to
its row). All names and numbers are invented.

## What is where

| Path | What |
|---|---|
| `SKILL.md` | the one skill: routing table, dialogue, troubleshooting |
| `skills/` | the three step skills (parse goals, parse results, capture issues) |
| `spec/fields.json` | every sheet and column: type, allowed values, where to look, when to fill or leave empty |
| `spec/snapshot.md` | the snapshot format the web app imports |
| `pages/` | the portfolio and product pages (shell, tabs, symbols, state script) |
| `changes.py`, `readiness.py` | what changed between versions; the readiness checklist |
| `snapshot.py`, `export.py` | the approved snapshot and its export |
| `views/` | the shared stylesheet plus the page styles (inlined into each page) |
| `vendor/` | copies of the app's `scoring.py` and `styles.css` for a kit copied out of the repo |
| `tests/` | `python3 -m unittest discover -s tests` (in the repo; not in the zip) |
| `LICENSE` | MIT |

PDF sources are supported only when `probe.py` finds an extractor, and are **untested**. If a PDF
dump looks garbled, use the xlsx/pptx instead.
