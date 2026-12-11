# Design

Visual system for Goalz-tracker. Register: **product**. Aesthetic: **precise instrument** on
a **light** surface, tuned for daytime desktop deep-work. Numbers are the interface;
everything else is scaffolding. Restrained color strategy: tinted cool neutrals, one
non-traffic accent used sparingly, plus functional semaforo colors that always pair
with a shape and a number.

## Visual Theme

A measuring device rendered as a document. Near-white cool paper, ink-dark tabular
figures, hairline rules, almost no fills or shadows. The only saturated color at rest
is functional: semaforo status and the occasional off-target flag. It should feel
closer to a calibrated instrument panel or a well-set financial table than to an app.
Flat by default; the single allowed elevation is a low popover shadow.

## Color

OKLCH throughout. Neutrals are tinted cool (hue 258) at very low chroma. Never `#000`
or `#fff`.

### Neutrals (surfaces + ink)
```
--paper        oklch(0.992 0.002 258)   /* page background */
--surface      oklch(0.974 0.003 258)   /* masthead, popover, input fields */
--line-hair    oklch(0.900 0.004 258)   /* row dividers */
--line-strong  oklch(0.820 0.006 258)   /* section + masthead rules */
--ink          oklch(0.240 0.012 258)   /* primary text + all figures */
--ink-muted    oklch(0.480 0.010 258)   /* labels, arch-goal names */
--ink-faint    oklch(0.620 0.008 258)   /* units, secondary, column heads */
```

### Accent (single, non-traffic) — cobalt
Used ≤10% of surface: focus rings, active quarter tab, selected row marker, links,
editable-cell affordance. Deliberately outside the red/orange/grey/green band so it
never competes with semaforo meaning.
```
--accent       oklch(0.550 0.170 252)
--accent-weak  oklch(0.930 0.040 252)   /* selection / editable hover fill */
```

### Semaforo (functional data colors)
Traffic status for the semaforo score and per-metric attainment. **Never used alone:**
always accompanied by a distinct shape and the numeric percentage.
```
--sema-red     oklch(0.570 0.190 27)    /* ≤ 85          → mark ■ */
--sema-orange  oklch(0.72  0.155 64)    /* 85 < x < 98    → mark ◆ */
--sema-grey    oklch(0.60  0.010 258)   /* 98 ≤ x < 115   → mark ● */
--sema-green   oklch(0.620 0.140 150)   /* ≥ 115          → mark ★ */
```
Thresholds are fixed (spec): `≤85` red, `85–98` orange, `98–115` grey, `≥115` green.
Off target (at or below 85) is the red ■ band with its percentage; it carries no extra flag,
because `⚑` means "a data problem to check" (see the symbol registry).

## Typography

Instrument identity is carried by a **monospace** doing the numeric and structural
work, with a neutral grotesk for prose and large labels. Self-host as `woff2` (no CDN,
consistent with the single-file/no-external-deps constraint); ship the system fallback
so it renders before fonts load.

```
--font-mono:  "Commit Mono", "IBM Plex Mono", ui-monospace, "SF Mono", Menlo, monospace;
--font-sans:  "IBM Plex Sans", system-ui, -apple-system, "Segoe UI", sans-serif;
```
All figures use `font-variant-numeric: tabular-nums` and decimal alignment. Mono is the
default voice for anything quantitative or columnar; sans is for the metric names,
methodology prose, and the small uppercase labels.

### Scale (base 14px; ratio ~1.25, tabular)
| Token | Size / line | Font | Use |
|---|---|---|---|
| display | 40 / 1.0 | mono 500, tracking -0.01em | the two headline scores |
| section | 12 / 1.2 | sans 600, uppercase, tracking 0.08em, `--ink-muted` | arch-goal header |
| name | 15 / 1.3 | sans 500 | metric name |
| figure | 15 / 1.3 | mono 450, tabular | target / result / attainment / year |
| unit | 12 / 1.2 | mono, `--ink-faint` | units, `/target` denominators |
| colhead | 11 / 1.1 | sans 600, uppercase, tracking 0.06em, `--ink-faint` | column headers |
| prose | 15 / 1.6 | sans 400, max 68ch | methodology + comments |

Hierarchy comes from scale + weight contrast and from mono-vs-sans, never from color.

## Layout

12-based rhythm on a 4px unit. Content max-width ~1180px, left-aligned, generous outer
margin. No cards anywhere; the page is one continuous instrument face divided by rules.

### Masthead
Top bar: **product selector** (left) and **year stepper + quarter segmented tabs**
(right), separated from the body by a `--line-strong` rule. Active quarter tab carries
the accent underline.

### Score band (not a hero, not cards)
Two large mono figures set as a typographic line, `--paper` background, no borders or
gradients: `WEIGHTED 84.2` and `SEMAFORO ◆ 72` (status mark + color on the semaforo
figure only). A quiet inline validator sits at the end: `Σ weight 100 ✓`, turning
`--sema-red` with the exact sum when weights ≠ 100. This deliberately rejects the
banned big-number-tile template; it is a masthead sentence, not a widget.

### Metric table
One designed table, hairline row dividers, tabular right-aligned numbers with decimal
alignment. Column order:

`Arch-goal · Trend · Metric name · Weight · Target · Result(edit) · Attainment · Year · (i) ⚑link`

- **Arch-goal** is its **own leftmost column**, not a spanning header row. The name is
  printed once per group in `SECTION`-style caps and vertically spans (`rowspan`) the
  group's metric rows plus its subtotal line. A `--line-strong` top rule opens each
  group; rows within a group use `--line-hair`. This keeps vertical rhythm tight (no
  full-width header band eating a row).
- **Subtotal** is a distinct greyed line beneath each group: `--ink-faint`, italic, on
  a faint `--surface` wash, carrying the derived weight and subtotal. It reads clearly
  as structure, not as another metric.
- **Trend** (sparkline) sits immediately after the arch-goal column, left of the metric
  name: inline SVG, 8 quarters, `--ink` stroke on a faint baseline, gaps left open; the
  current quarter's point is emphasized with an accent dot.
- **Result** cell is the one editable figure at rest on the dashboard: subtle `--accent`
  underline on hover, becomes an input on click/Enter (see Motion).
- **Attainment** is a **status badge** plus the percentage: a small rounded pill
  (22px, radius 7px) filled with a low-chroma tint of the band hue and carrying the band
  shape (■ ◆ ● ★), followed by the `%` in mono. `—` (in `--ink-faint`) when target is
  null/0 (unscoreable); blank result renders `0%`. The badge is the modern-status-dot
  read; shape + number keep it non-color-dependent.
- **Weight** is shown as a percentage (`35,00 %`). **Year** shows the year target with a
  small `=Q4` chip when mirrored, in a deliberately narrow column.

Row height ~30px for dense deep-work scanning. Vary spacing between groups; never
uniform padding everywhere.

### Number formatting
All figures are **Russian-locale** (`ru-RU`): comma decimal separator, thin-space
thousands grouping (`1 200 000`, `89,44`). Value columns (target / result / year) show
**at least four significant display digits** (1 integer digit → 3 decimals, 2 → 2, 3 → 1,
≥4 → 0). Percent columns (weight / attainment) and the headline scores are fixed to 2
decimals. Attainment is rounded to 2 decimals per metric *before* it feeds any total, so
the row figures and the recomputed weighted / semaforo / subtotal scores always agree;
the final totals are rounded to 2 decimals again.

### Editing page (`/edit`)
Same instrument face as the dashboard, in an explicit editing mode. Every value
(weight / target / result) is hover-to-edit: dashed `--accent` underline and a faint
`--accent-weak` wash on hover, click to open the in-place input. Each metric row carries
a faint `--sema-red` `×` delete affordance (opacity lifts on row hover); each group's
subtotal line carries a `+ metric` button, and a `+ Add goal` tool sits below the table.
Structural fields (name, direction) stay in Setup; the editing page is for values,
attainment caps/floors, and row/goal composition.

## Components

1. **Product selector** — text-forward dropdown, product name in sans + CPO in
   `--ink-faint` mono beneath; no heavy chrome.
2. **Quarter tabs** — segmented, mono labels `Q1 Q2 Q3 Q4`, active = accent underline.
3. **Score masthead** — the two figures + weight validator described above.
4. **Arch-goal section row** — name, derived weight, subtotal; the table's structural spine.
5. **Metric row** — the core repeating unit; figures dominate, name secondary.
6. **Inline result editor** — in-place input, hairline border, accent focus ring, saves
   on blur/Enter, reverts on Esc.
7. **Attainment status badge** — filled rounded pill with the band shape (■ / ◆ / ● / ★)
   in the band hue, followed by the percentage; shape + number keep it non-color-only.
8. **Sparkline** — 8-point inline SVG, static by default.
9. **(i) reference popover** — anchored popover (NOT a modal) with methodology and
   reference comments as `prose`; the one place shadow elevation appears.
10. **Link-conflict badge** — `⚑` (a data problem to check) in `--sema-red` on the linked-metric cell; its popover
    shows the other product's metric name and its differing target for the period.
11. **Weight-sum validator** — inline chip, green check or red sum.

### Radius, borders, elevation
Crisp instrument feel: radius `2px` on inputs/popovers, `0` on the table. Borders are
hairlines. **Flat everywhere** except the (i) / link popovers, which use a single low
tinted shadow: `0 2px 8px oklch(0.24 0.012 258 / 0.12)`. No glass, no gradients.

## Motion

Sparse and functional. Ease-out only, exponential curves; never animate layout props.
```
--ease: cubic-bezier(0.22, 1, 0.36, 1);   /* ease-out-quint */
```
- **Inline edit** — 120ms opacity/`--accent` focus-ring fade in; on save, a 120ms fade
  of the recomputed attainment/score. No movement.
- **Popover** — 120ms fade + 2px rise via `transform`, `--ease`.
- **Sparkline** — static; optional 300ms stroke-dash reveal on first paint only.
- All of the above collapse to instant under `prefers-reduced-motion: reduce`.

## Accessibility

WCAG 2.1 AA. Ink/paper and all figures meet AA. Semaforo is shape + number + color,
never color alone. Full keyboard path for selection and inline editing with visible
`--accent` focus rings. Reduced motion honored. Prose capped at 68ch.

## Symbol registry

One glyph, one meaning, in the app and in the kit pages alike (`goalz-workbook/pages/symbols.py`
is the source for the kit; `frontend/shell.js` mirrors it). Every kit page ends with a legend footer that shows each mark and colour used on that page.

| Glyph | Meaning | Where |
|---|---|---|
| ★ | semaforo band green (115 % and above) | scores, badges, goal dots |
| ● | semaforo band grey (98–115 %) | same |
| ◆ | semaforo band orange (85–98 %) | same |
| ■ | semaforo band red (85 % and below) | same |
| ▲ ▼ | a value went up / down between versions (the new value is light green / light red) | track changes |
| ↓ | lower is better (app, next to the unit) | dashboard, evaluate, timeline |
| ▾ ▸ | open / close a row | app sub-metrics |
| ⚠ | a change that needs attention (target eased, methodology, unit) | goals & changes |
| ✓ ◐ ✗ ○ | done / partly done / missing / nothing yet | readiness, portfolio lights, status |
| ⚑ | a data problem to check: source problem, check finding, linked-target conflict | Issues column, app link badge |
| 💬 | a reviewer remark, with its verdict (open / fixed / partly / not fixed / obsolete) | Issues column |
| ↳ | restructured between versions (compare step by step) | goals & changes |
| arrow-in-circle icon (inline SVG, `MOVED_ICON_SVG`) | moved / split / merged: first thing in the metric cell, a link to the other place (aria-label "moved to M04") | compare page, goals & changes |

"n/a", "not due" and "no results yet" are written as words, never as a dash or a glyph. Struck
values carry a hidden "was", new values a hidden "now" ("added", "removed") for screen readers.

## Track changes (goal versions)

Colours are the `--chg-*` tokens in `frontend/styles.css`, never semaforo colours (a change is not a
result). Never colour alone: strike lines, ▲ ▼, badge words and hidden words carry the meaning.

| Change | Look |
|---|---|
| deleted, nothing in its place | dark red text, light red highlight, dark red strike |
| replaced | old: dark red text + strike, no highlight; new text: light blue highlight |
| number went up / down | old struck; new value light green + ▲ / light red + ▼ |
| value appeared | light blue highlight |
| row removed | REMOVED badge, whole row light pink |
| row new | NEW badge (light blue), whole row pale blue |
| moved / split / merged | old place: grey → light blue gradient across the row, grey strike; new place: light blue row; both start the metric cell with the moved icon linking to the other place |

Words and codes change as whole units (`UNIT-DEMO0001:acc` is never split); reformatting alone
(spaces, `- 12 611` vs `-12611`) is no change.

## Note for implementation (design decisions that touch the spec)

- The spec's methodology **modal** is realized here as an **anchored popover** — modals
  are avoided per this system's principles. Same content (methodology + reference
  comments), lighter interaction. Worth reflecting back into the spec.
- The two headline scores are a **typographic masthead**, explicitly not KPI tiles.
