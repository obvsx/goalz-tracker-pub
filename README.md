# Goalz-tracker

Quarterly goals and results for a portfolio of products. Teams send their goals in their own
Excel files, then new versions, then quarterly results; Goalz-tracker turns them into one checked
workbook per product and year and scores the quarter. Every number is traced to a source row;
nothing is invented.

**See it:** [goalz-tracker.obvs.me](https://goalz-tracker.obvs.me) (landing page and downloads) ·
[live web app](https://goalz-tracker.obvs.me/demo/) (your own private copy, reset after an idle
hour) · [static example pages](https://goalz-tracker.obvs.me/examples/index.html).

Two tiers share one look (`DESIGN.md`) and one scoring code:

| Tier | What it is | Needs |
|---|---|---|
| **1. Goal workbook kit** (`goalz-workbook/`) | A skill for Claude (or any agent) that turns goals files and results files into one Excel workbook per product and year, checks every value against its source, and writes static HTML pages: portfolio, product results, goals & changes, readiness. | Python 3.9+, standard library only. No server, no network. |
| **2. Web app** (`backend/`, `frontend/`) | FastAPI + PostgreSQL. Imports the kit's workbooks, plain goal exports and an HR goals-system export, with no AI calls; edit results, see the portfolio and each product's quarter. | Python 3.12+, PostgreSQL 14+. |

Data flows one way: workbook → app. All data in this repo is fictional. The demo and the
skill's examples are in Russian (the kit reads Russian and English goal forms).

## Try the kit in one minute

```
cd goalz-workbook
python3 selftest.py                                   # ends with SELFTEST PASSED
python3 goalz.py demo ~/goalz-demo --today 2026-10-20
open ~/goalz-demo/goalz.html                          # three made-up products, every page a tab
```

On Windows use `py` instead of `python3`.

**Use it with your agent** (details in `goalz-workbook/README.md`, instructions in `goalz-workbook/SKILL.md`):

- **Claude Code:** copy `goalz-workbook/` to `~/.claude/skills/goalz-workbook/`, or download
  `goalz-skill.zip` from the landing page and unpack it there.
- **claude.ai:** Settings → Capabilities → Skills → upload `goalz-skill.zip` (code execution must be on).
- **Other agents:** point them at `goalz-workbook/SKILL.md`.

## Run the web app

The app has **no login**: run it on your own machine, never on an open network. (The public demo
runs in sandbox mode, below.)

```
./goalz serve
```

One command. It needs Python 3.12+ (or [uv](https://docs.astral.sh/uv/)) and the PostgreSQL
programs (`brew install postgresql@16`, `sudo apt install postgresql`), but no running database
server and no setup:

- first run: installs the app into `backend/.venv`;
- starts a private PostgreSQL that lives in `backend/.pgdata`, listens on 127.0.0.1 only and stops
  with the app (with `DATABASE_URL` set it uses that database instead and creates it if missing);
- loads 15 fictional products when the database is empty, opens http://127.0.0.1:8000.

Options: `--port N`, `--no-browser`, `--reset` (delete the private database and start over).

<details><summary>By hand, with your own PostgreSQL</summary>

```
createdb goalz
cd backend
python3.12 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/python seed.py           # optional: 15 fictional products
.venv/bin/uvicorn app.main:app --port 8000
```
</details>

The app creates its tables on the first start. Import data on
**Data ▾ → Import**: a kit workbook (`<Product>_<Year>.xlsx`), its `.snapshot.json`
(`python3 goalz-workbook/goalz.py export <workbook>`), a plain goals export, or a goals-system
export (sheet `Цели`). The page suggests a product for every group in the file and you decide:
map, create or skip.

**Export:** **Data ▾ → Export to Excel** downloads the year as a formatted workbook: a Portfolio
sheet (every product's weighted result per quarter and full year, linked to its sheet) and one sheet
per product with weight, plan, fact and attainment for every objective and key result
(`/api/export.xlsx?year=2026[&product_id=N]`).

**A database made by an older version:** `.venv/bin/python migrate.py` (adds columns; safe to re-run).

### Settings (environment or `backend/.env`, see `backend/.env.example`)

| Variable | Default | |
|---|---|---|
| `DATABASE_URL` | `postgresql+psycopg://localhost:5432/goalz` | the app's database (`…://user:password@host:5432/db` with docker) |
| `TEST_DATABASE_URL` | `…/goalz_test` | dropped and recreated by the tests |
| `GOALZ_ALLOWED_HOSTS` | `localhost,127.0.0.1,[::1]` | host names the app answers (blocks DNS rebinding); add your domain behind a proxy, `*` turns the check off |
| `GOALZ_IMPORT_KEY` | random per start | signs an import between *analyze* and *apply*; set it when running more than one worker or across restarts |
| `GOALZ_KIT_DIR` | `../goalz-workbook` | the kit, used to read kit workbooks on import |
| `GOALZ_MAX_UPLOAD_MB` | `10` | largest file accepted on import |
| `GOALZ_BASE_PATH` | empty | the path behind a proxy, e.g. `/demo` |

### Sandbox mode (the public demo)

`GOALZ_SANDBOX=1` gives every visitor a private copy of a template database: a cookie names the
copy, which is made on the visitor's first API call and dropped after an idle hour. Build the
template with `python demo_sandbox.py prepare` (the role in `DATABASE_URL` needs `CREATEDB`);
limits are in `backend/app/sandbox.py`. Behind a proxy, start uvicorn with
`--proxy-headers --forwarded-allow-ips 127.0.0.1` and have the proxy strip the base path.

## Tests

```
cd goalz-workbook && python3 -m unittest discover -s tests && python3 selftest.py
createdb goalz_test
cd backend && .venv/bin/playwright install chromium && .venv/bin/python -m pytest
```

## Repo map

| Path | |
|---|---|
| `goalz-workbook/` | the kit: scripts, skill instructions (`skills/`), workbook spec (`spec/fields.json`), page builders (`pages/`) |
| `backend/app/` | API, importers (`importing.py`, `snapshot_import.py`, `kit_workbook.py`), scoring (`scoring.py`, shared with the kit), sandbox and limits |
| `frontend/` | the app's pages (plain HTML/JS, served by the backend) |
| `tools/build_site.py` | the landing page, built from the kit's demo (`site/`) |
| `DESIGN.md`, `PRODUCT.md` | the shared design system and who it is for |

## License

MIT, see `LICENSE`. The backend's PostgreSQL driver (psycopg) is LGPL-3.0, used as a library.
