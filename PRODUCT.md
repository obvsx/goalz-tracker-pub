# Product

## Register

product

## Users

A single reviewer (the tool's owner) who oversees **15 products**, each embodied by
its CPO. They use this at a desk, on a large desktop screen, in daylight, in focused
sessions. Two jobs: (1) **enter and edit quarterly results** against targets and
weights, and (2) **read** a product's quarter at a glance to judge performance,
referencing yearly targets, recent dynamics, and each metric's methodology. It is an
evaluation instrument, not a reporting deck. Precision and legibility of numbers
matter more than persuasion or delight.

## Product Purpose

Goalz-tracker tracks per-product, per-quarter goals grouped into arch-goals, computes two
headline scores (a weighted result and a semaforo result that excludes flagged
metrics and re-normalizes), and shows an 8-quarter trend per metric. Success is when
the reviewer can open any product/quarter and, within seconds, trust the numbers,
spot what is off-target, understand why (methodology, comments, linked-metric
conflicts), and correct a result inline without friction. The tool must never make the
reviewer second-guess whether a figure is right.

## Brand Personality

Three words: **precise, quiet, quantitative.** The voice is that of a measuring
instrument: no decoration that doesn't carry information, no cheerleading, no
persuasion. Confidence comes from typographic rigor and correct numbers, not from
color or motion. Calm under focused use; nothing blinks or celebrates.

## Anti-references

- **Generic SaaS dashboard** — no gradient-accent card grids, no big hero KPI tiles,
  no rounded-purple-everything. The headline scores are a typographic masthead, not
  gradient cards.
- **Spreadsheet / Excel** — it must read as a *designed* table (hairline rules,
  tabular figures, deliberate rhythm), not a raw grid of cells.
- **Corporate BI (Tableau / Power BI)** — no heavy chrome, dense toolbars, or
  enterprise-gray weight.
- **Playful / gamified** — no badges, confetti, mascots, or cheerful illustration.
  This is a serious evaluation tool.

## Design Principles

1. **Numbers are the interface.** Figures are the largest, sharpest, most aligned
   elements on screen; everything else is scaffolding around them.
2. **Signal over decoration.** Color, weight, and marks appear only to encode meaning
   (off-target, excluded, conflict). If it doesn't carry information, it's removed.
3. **Trust through alignment.** Tabular figures, consistent decimal alignment, and
   explicit validation (weights = 100) so the reviewer never doubts the math.
4. **Edit without ceremony.** Correcting a result is a direct, inline act, not a
   dialog-driven workflow.
5. **Reference on demand, not by default.** Methodology, comments, history, and
   conflicts are one gesture away, never cluttering the resting view.

## Accessibility & Inclusion

Target **WCAG 2.1 AA**. The semaforo status is **never encoded by color alone**: it
always pairs a shape/icon and the numeric percentage with the traffic color, so it
reads under color-vision deficiency. Body and figure contrast meet AA on the light
surface. Full keyboard operation for selection and inline editing, visible focus
rings, and `prefers-reduced-motion` honored (sparklines and transitions degrade to
static). Line length for any prose (methodology text) capped at 65-75ch.
