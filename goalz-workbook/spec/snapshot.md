# Snapshot format (`goalz-snapshot`, version 1)

`python3 export.py <workbook> [--draft]` writes `<Product>_<Year>.snapshot.json`: the approved
(signed) goals of one product and year, its scoring rules, and the facts scored against it. It is
the only thing the web app reads from the kit; the app never reads the `.xlsx`.

Rules of the format:

- UTF-8 JSON, keys sorted. **Numbers are strings** written from decimals (`"12.5"`), never JSON
  floats. Empty means "not stated" and is written as `null`.
- `version` goes up on any breaking change. The app refuses versions it doesn't know.
- Weights are the effective percent of the total (100 = the whole set), as the kit scores them.
- Attainments are fractions (`"1.0450"` = 104,50 %), 4 decimals. `agreed_attainment` is in
  percent, as in the workbook.
- Without `--draft` the export refuses (exit 2) when the full-year plan in force is not signed.
  With `--draft` every period uses the newest plan, and periods whose plan isn't signed carry
  `"draft": true`.

## Top level

| Key | Meaning |
|---|---|
| `format`, `version` | `"goalz-snapshot"`, `1` |
| `product`, `year`, `owner` | from the About sheet (`owner` = the product's CPO) |
| `deadlines` | `{goals_due, results_due_days}` from About |
| `approved` | the full-year plan exported is signed |
| `draft` | any period is a draft |
| `plan` | the full-year plan: `{iteration_id, signed, signed_date, draft}` |
| `rules` | only the scoring rules that differ from the app's defaults (`formula: ratio`, `cap: 150`, `floor: 0`), plus `objective_cap`, `floor_mode`, `grades`, `correction_applies` when set. `{}` = app defaults |
| `periods` | per period `Q1`…`Q4`, `FY`, see below |
| `scores` | per period `{weighted, weighted_uncorrected, sema_kr, sema_obj, sema_kr_color, sema_obj_color, grade, correction}`, or `null` when there are no facts or no plan |
| `items` | the items in force in any period, in workbook order |
| `generated` | `{by: "goalz-workbook export.py", at: <ISO datetime>}` |

`weighted` includes a `correction` multiplier when the product's rules apply one;
`weighted_uncorrected` doesn't. The app doesn't support corrections and compares with
`weighted_uncorrected`.

## `periods[P]`

`plan` (the version in force: the quarter overlay if any, else the FY plan), `fy_plan`,
`quarter_plan`, `signed`, `signed_date`, `stage`, `stage_date`, `draft`, `fact_iteration` (the
latest results file reporting this period), `results_confirmed` (that file is signed; `null`
without facts).

## `items[]`

`item_id`, `kind` (`objective` · `kr` · `kpi` · `monitoring` · `correction`), `parent_id`, `name`,
`unit`, `direction`, `methodology`, `in_semaforo` (resolved `yes`/`no`), `prev_year_item`,
`change_kind`, `came_from` (`;`-separated), `change_note`, `threshold_min`, `threshold_max`,
`kr_type` (`metric` · `binary` · `kpi`, or null; picks the item's formula, see `scoring.formula_for`), and
`periods[P]`:

`weight`, `target`, `target_text`, `min_value`, `max_value`, `min_coef`, `target_coef`,
`max_coef`, `fact`, `fact_text`, `attainment`, `agreed_attainment`, `agreed_reason`.

An item has a `periods` entry only for the periods whose plan in force contains it. For an
objective, `weight` is the sum of its counted key results and `attainment` its (capped) subtotal.

## Example (shortened, fictional)

```json
{
  "approved": true,
  "deadlines": {"goals_due": "2026-02-01", "results_due_days": "30"},
  "draft": false,
  "format": "goalz-snapshot",
  "generated": {"at": "2026-12-09T10:00:00", "by": "goalz-workbook export.py"},
  "items": [
    {"item_id": "G01", "kind": "objective", "parent_id": null, "name": "Grow the catalogue",
     "periods": {"Q1": {"weight": "70", "attainment": "0.9500", "target": null, "fact": null}}},
    {"item_id": "G01.KR1", "kind": "kr", "parent_id": "G01", "name": "Titles online", "unit": "шт.",
     "direction": "higher_better", "in_semaforo": "yes", "change_kind": "same", "came_from": null,
     "periods": {"Q1": {"weight": "70", "target": "100", "fact": "95", "attainment": "0.9500",
                        "agreed_attainment": null, "agreed_reason": null}}}
  ],
  "owner": "A. Example",
  "periods": {"Q1": {"plan": "P1", "fy_plan": "P1", "quarter_plan": null, "signed": true,
                     "signed_date": "2026-02-14", "stage": "signed", "stage_date": "2026-02-14",
                     "draft": false, "fact_iteration": "F1", "results_confirmed": true}},
  "plan": {"iteration_id": "P1", "signed": true, "signed_date": "2026-02-14", "draft": false},
  "product": "Example",
  "rules": {"formula": "scale_points", "cap": "140", "objective_cap": "120"},
  "scores": {"Q1": {"weighted": "0.9650", "weighted_uncorrected": "0.9650", "sema_kr": "0.9650",
                    "sema_obj": "0.9650", "sema_kr_color": "orange", "sema_obj_color": "orange",
                    "grade": null, "correction": null}},
  "version": 1,
  "year": 2026
}
```
