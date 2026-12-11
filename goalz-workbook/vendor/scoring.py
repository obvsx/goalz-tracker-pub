from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import ROUND_HALF_UP, Decimal

DEFAULT_ATTAINMENT_CAP = Decimal("150")  # applied when a metric sets no explicit cap
DEFAULT_ATTAINMENT_FLOOR = Decimal("0")  # applied when a metric sets no explicit floor
# Attainment is rounded to 2 decimals *as a percentage* (i.e. 4 places on the fraction)
# before it feeds any total, so row-level display and the headline scores agree.
_ATT_QUANT = Decimal("0.0001")


@dataclass
class MetricScoreInput:
    weight: Decimal | None
    target: Decimal | None
    result: Decimal | None
    direction: str
    cap: Decimal | None
    floor: Decimal | None
    include_in_semaforo: bool
    manual: Decimal | None = None  # manual attainment override (0–1); bypasses the formula
    # Optional per-product rules (goal workbook `Settings`). None keeps today's behaviour.
    formula: str | None = None      # "ratio" | "deviation" | "scale_points" | "binary"
    floor_mode: str | None = None   # "zero_below" (default) | "clamp"
    # scale_points: ((value, coef), ...) in the order min, target, max; coefs are fractions
    points: tuple | None = None


def _clamp(value: Decimal, m: MetricScoreInput) -> Decimal:
    # The floor is a cut-off, not a lift: at or above it the value passes through,
    # strictly below it the result is forfeited. The default floor of 0 is always
    # applied, so a negative attainment never reaches the weighted totals.
    floor = m.floor if m.floor is not None else DEFAULT_ATTAINMENT_FLOOR
    if value < floor / Decimal(100):
        return floor / Decimal(100) if m.floor_mode == "clamp" else Decimal("0")
    cap = m.cap if m.cap is not None else DEFAULT_ATTAINMENT_CAP
    return min(value, cap / Decimal(100))


def _raw(m: MetricScoreInput) -> Decimal | None:
    """The formula's value before the cap and floor are applied.

    Split out so the clamped and unclamped readings can never drift apart: the
    scoring path and the "what did this KR actually do" display both come from
    here. Ignores any manual override — that is resolved by the caller.
    """
    if m.formula == "binary":
        # Binary key result (goals-system export): a fact of 1 means done, anything
        # else (0 or blank) not done. It has no target.
        return Decimal("1") if m.result is not None and m.result >= 1 else Decimal("0")
    if m.target is None or m.target == 0:
        return None  # unscoreable
    if m.result is None:
        return Decimal("0")  # blank result counts as 0%
    if m.formula == "scale_points":
        pts = _scale_raw(m)
        if pts is not None:
            return pts
    if m.formula == "deviation":
        delta = (m.target - m.result) if m.direction == "lower_better" else (m.result - m.target)
        return Decimal(1) + delta / abs(m.target)
    if m.target < 0:
        # A negative plan (a planned loss). result/target is sign-blind here:
        # overshooting the loss would read as a win and beating it as a miss. So
        # measure distance from plan, scaled by plan magnitude. For a positive
        # higher_better target this expression equals result/target exactly, which
        # is why the branch is gated on target < 0 and nothing else moves.
        delta = (m.target - m.result) if m.direction == "lower_better" else (m.result - m.target)
        return Decimal(1) + delta / abs(m.target)
    if m.direction == "lower_better":
        if m.result == 0:
            # Beating a lower-is-better target all the way to zero is unbounded,
            # so the cap stands in as the raw value rather than dividing by zero.
            cap = m.cap if m.cap is not None else DEFAULT_ATTAINMENT_CAP
            return cap / Decimal(100)
        return m.target / m.result
    return m.result / m.target


def _scale_raw(m: MetricScoreInput) -> Decimal | None:
    """Linear interpolation between the product's own scale points.

    The points come in the order min, target, max (any may be missing). Beyond the
    minimum point (on the side away from the maximum) the item scores 0; past the
    maximum it holds the maximum coefficient. None when fewer than two points.
    """
    pts = [(Decimal(v), Decimal(c)) for v, c in (m.points or ())
           if v is not None and c is not None]
    if len(pts) < 2:
        return None
    r = m.result
    first, last = pts[0], pts[-1]
    rising = last[0] > first[0]
    before = (r < first[0]) if rising else (r > first[0])
    after = (r >= last[0]) if rising else (r <= last[0])
    if before:
        return Decimal("0")
    if after:
        return last[1]
    for (v0, c0), (v1, c1) in zip(pts, pts[1:]):
        lo, hi = (v0, v1) if v0 <= v1 else (v1, v0)
        if lo <= r <= hi:
            if v1 == v0:
                return c1
            return c0 + (c1 - c0) * (r - v0) / (v1 - v0)
    return last[1]


def formula_for(kr_type: str | None, formula: str | None, points: tuple | None) -> tuple:
    """(formula, points) for one key result: its own type decides, else the product's rule.

    `formula` is the product-wide rule (None = default ratio); `points` are the item's
    ((min, coef), (target, coef), (max, coef)). A binary KR scores done / not done; a KPI
    with its own minimum or maximum point scores on those points; every other type
    (metric, unknown, none) keeps the product's formula. Shared by the web app and the kit
    so both pick the same formula for the same row.
    """
    if kr_type == "binary":
        return "binary", None
    if kr_type == "kpi" and points and (points[0][0] is not None or points[2][0] is not None):
        return "scale_points", points
    return formula, (points if formula == "scale_points" else None)


def grade(value: Decimal | None, grades: str | None) -> str | None:
    """Letter for an attainment in percent, from bands like "A:125-150;B:111-124.9".

    Bands may leave gaps (124.9 → 125); a value takes the best band whose lower
    bound it reaches. None when no grades are set or the value is missing.
    """
    if value is None or not grades:
        return None
    bands = []
    for part in grades.split(";"):
        letter, _, rng = part.partition(":")
        lo, _, _hi = rng.partition("-")
        try:
            bands.append((Decimal(lo), letter.strip()))
        except Exception:
            continue
    for lo, letter in sorted(bands, reverse=True):
        if value >= lo:
            return letter
    return bands and sorted(bands)[0][1] or None


def capped(value: Decimal | None, cap_pct: Decimal | None) -> Decimal | None:
    """An objective's attainment under the product's objective cap (percent)."""
    if value is None or cap_pct is None:
        return value
    return min(value, cap_pct / Decimal(100))


def objective_weighted_total(
    objectives: list[list[MetricScoreInput]],
    run_lines: list[MetricScoreInput],
    objective_cap: Decimal | None = None,
) -> Decimal | None:
    """The goal workbook's "Weighted" figure (0–1).

    Each objective enters at the weight of its qualifying key results with its
    semáforo subtotal, capped by the product's objective cap; RUN/KPI lines that
    count enter individually. Both the goal workbook kit and the app (for
    products whose rules came from the kit) score with this one function, so the
    static pages and the app cannot disagree.
    """
    total_w = Decimal("0")
    total_p = Decimal("0")
    for metrics in objectives:
        eligible = semaforo_inputs(metrics)
        if not eligible:
            continue
        w = sum((m.weight for m in eligible), Decimal("0"))
        sub = capped(semaforo_result(metrics), objective_cap)
        if w:
            total_w += w
            total_p += w * (sub or Decimal("0"))
    for m in semaforo_inputs(run_lines):
        total_w += m.weight
        total_p += m.weight * (attainment(m) or Decimal("0"))
    return total_p / total_w if total_w else None


def attainment(m: MetricScoreInput) -> Decimal | None:
    if m.manual is not None:
        # Manual override: use as-is (feeds rollups), bypassing formula and clamps.
        return m.manual.quantize(_ATT_QUANT, rounding=ROUND_HALF_UP)
    raw = _raw(m)
    if raw is None:
        return None
    return _clamp(raw, m).quantize(_ATT_QUANT, rounding=ROUND_HALF_UP)


def raw_attainment(m: MetricScoreInput) -> Decimal | None:
    """The formula's value with no cap and no floor, ignoring a manual override.

    Informational only — never feeds a rollup. It answers "how far did this key
    result actually get", which the clamped figure deliberately hides: a KR that
    ran to 5.57x plan and a KR that ran to 1.51x both score 1.50.
    """
    raw = _raw(m)
    return None if raw is None else raw.quantize(_ATT_QUANT, rounding=ROUND_HALF_UP)


def computed_attainment(m: MetricScoreInput) -> Decimal | None:
    """What the formula produces, ignoring any manual override.

    `attainment()` returns the override when one is set, so the formula's own
    figure is otherwise unrecoverable downstream. Purely informational: this
    never feeds a rollup, it only lets the UI show the calculated value beside
    the one that actually scores.
    """
    return attainment(replace(m, manual=None))


def weighted_result(metrics: list[MetricScoreInput]) -> Decimal:
    """Weighted-average attainment (0–1) across scoreable, weighted metrics."""
    total = Decimal("0")
    wsum = Decimal("0")
    for m in metrics:
        att = attainment(m)
        if att is None or m.weight is None:
            continue
        total += m.weight * att
        wsum += m.weight
    return total / wsum if wsum else Decimal("0")


def subtotal(metrics: list[MetricScoreInput]) -> Decimal:
    return weighted_result(metrics)


# A metric takes part in either semáforo when it carries weight and has not been
# opted out. Both Semaforo-KR and Semaforo-O use this one filter: any asymmetry
# here would let their figures drift apart, and the figures are equal by design.
def semaforo_inputs(metrics: list[MetricScoreInput]) -> list[MetricScoreInput]:
    return [m for m in metrics
            if m.include_in_semaforo and m.weight is not None and m.weight != 0]


def _att_or_zero(m: MetricScoreInput) -> Decimal:
    """Attainment for semáforo purposes, where unscoreable counts as 0%.

    A weighted, non-opted-out metric is expected to have a target: if there is no
    target it should not carry weight. Where that is nonetheless broken the metric
    scores 0 rather than quietly leaving the calculation, so its weight still
    shows up — as a red band, and in `unscored_weight_share` for the UI warning.
    """
    att = attainment(m)
    return Decimal("0") if att is None else att


def semaforo_result(metrics: list[MetricScoreInput]) -> Decimal | None:
    """Semaforo-KR: weighted-average attainment (0–1) over the metrics that count."""
    included = semaforo_inputs(metrics)
    wsum = sum((m.weight for m in included), Decimal("0"))
    if not included or wsum == 0:
        return None
    points = sum((m.weight * _att_or_zero(m) for m in included), Decimal("0"))
    return points / wsum


def unscored_weight(metrics: list[MetricScoreInput]) -> tuple[int, Decimal]:
    """(count, share of semáforo weight) of metrics that count but cannot be scored.

    Purely diagnostic: these are setup gaps — weight assigned before a target was
    entered — and the dashboard surfaces them so a depressed score is legible as
    missing setup rather than mistaken for poor performance.
    """
    included = semaforo_inputs(metrics)
    total = sum((m.weight for m in included), Decimal("0"))
    dead = [m for m in included if attainment(m) is None]
    if total == 0:
        return len(dead), Decimal("0")
    return len(dead), sum((m.weight for m in dead), Decimal("0")) / total


def semaforo_color(value: Decimal | None) -> str:
    # Bands on the 0–1 attainment scale (1.0 == exactly on target).
    if value is None:
        return "none"
    if value <= Decimal("0.85"):
        return "red"
    if value < Decimal("0.98"):
        return "orange"
    if value < Decimal("1.15"):
        return "grey"
    return "green"


_OVERALL_THRESHOLD = Decimal("0.20")  # 20% weighted share triggers a color

# Objectives named RUN are not aggregated — see objective_units().
RUN_GOAL = "RUN"


def _band_by_share(units: list[tuple[Decimal, str]]) -> str:
    """The headline banding rule, over (weight, color) pairs.

    If the red share of total weight is >= 20% the light is red; else if orange
    >= 20% it is orange; else if green >= 20% it is green; otherwise grey.
    Worst-first, so material risk surfaces even when most of the book is green.

    Both semáforos band through here, so the rule cannot drift between them —
    only the units differ: key results for Semaforo-KR, objectives for Semaforo-O.
    """
    total = sum((w for w, _ in units), Decimal("0"))
    if total == 0:
        return "none"

    def share(color: str) -> Decimal:
        return sum((w for w, c in units if c == color), Decimal("0")) / total

    for color in ("red", "orange", "green"):
        if share(color) >= _OVERALL_THRESHOLD:
            return color
    return "grey"


def overall_semaforo_color(metrics: list[MetricScoreInput]) -> str:
    """Semaforo-KR color: the weighted distribution of per-key-result colors."""
    return _band_by_share([
        (m.weight, semaforo_color(_att_or_zero(m))) for m in semaforo_inputs(metrics)
    ])


def objective_units(
    groups: list[tuple[str, list[MetricScoreInput]]]
) -> list[tuple[Decimal, Decimal]]:
    """Semaforo-O units as (normalized weight, attainment), one per objective.

    An objective's weight is the sum of its qualifying key results' weights, and
    its attainment their weighted mean. The weights are then renormalized so the
    objectives sum to 100: opting a key result out shrinks its objective and
    lifts every other one's share to fill the gap.

    RUN is the exception. It is not an objective but the bucket the importer
    collapses unrelated KPI lines into, so averaging it is meaningless and is
    exactly where a failing line disappears. Its key results enter individually,
    at their own weights and attainments, so a bad one counts toward the red
    share directly. This cannot move the figure — splitting a group never changes
    a weighted mean — only the color.
    """
    raw: list[tuple[Decimal, Decimal]] = []
    for name, metrics in groups:
        eligible = semaforo_inputs(metrics)
        if not eligible:
            continue
        if (name or "").strip().upper() == RUN_GOAL:
            raw.extend((m.weight, _att_or_zero(m)) for m in eligible)
            continue
        weight = sum((m.weight for m in eligible), Decimal("0"))
        if weight == 0:
            continue
        points = sum((m.weight * _att_or_zero(m) for m in eligible), Decimal("0"))
        raw.append((weight, points / weight))

    total = sum((w for w, _ in raw), Decimal("0"))
    if total == 0:
        return []
    return [(w / total * Decimal(100), a) for w, a in raw]


def objective_semaforo_result(
    groups: list[tuple[str, list[MetricScoreInput]]]
) -> Decimal | None:
    """Semaforo-O figure. Equal to semaforo_result() by construction: both read the
    same key results with the same attainments, and grouping cannot change a mean."""
    units = objective_units(groups)
    total = sum((w for w, _ in units), Decimal("0"))
    if total == 0:
        return None
    return sum((w * a for w, a in units), Decimal("0")) / total


def objective_semaforo_color(
    groups: list[tuple[str, list[MetricScoreInput]]]
) -> str:
    """Semaforo-O color: the weighted distribution of per-objective colors.

    This is where the pair earns its keep. Banding an average is not the same as
    averaging the bands, so an objective whose over-performing key result masks a
    failing one bands healthy here while Semaforo-KR still sees the red.
    """
    return _band_by_share([(w, semaforo_color(a)) for w, a in objective_units(groups)])


def objective_color(metrics: list[MetricScoreInput]) -> str:
    """One objective's own band, for the goal spine. "none" when nothing qualifies."""
    eligible = semaforo_inputs(metrics)
    weight = sum((m.weight for m in eligible), Decimal("0"))
    if not eligible or weight == 0:
        return "none"
    points = sum((m.weight * _att_or_zero(m) for m in eligible), Decimal("0"))
    return semaforo_color(points / weight)


def weight_sum(metrics: list[MetricScoreInput]) -> Decimal:
    return sum((m.weight for m in metrics if m.weight is not None), Decimal("0"))


# Weights stored with 2 decimals sum to 99.99 for thirds (33.33 × 3); that is still a full 100 %.
WEIGHT_SUM_TOLERANCE = Decimal("0.05")


def weights_valid(metrics: list[MetricScoreInput]) -> bool:
    return abs(weight_sum(metrics) - Decimal(100)) <= WEIGHT_SUM_TOLERANCE
