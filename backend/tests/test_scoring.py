from decimal import Decimal

import pytest

from app.scoring import (
    MetricScoreInput, attainment, computed_attainment, raw_attainment, weighted_result, semaforo_result,
    semaforo_color, overall_semaforo_color, subtotal, weight_sum, weights_valid,
    objective_color, objective_semaforo_color, objective_semaforo_result,
    objective_units, unscored_weight,
)


def mk(weight=None, target=None, result=None, direction="higher_better",
       cap=None, floor=None, include_in_semaforo=True, manual=None):
    return MetricScoreInput(
        weight=None if weight is None else Decimal(str(weight)),
        target=None if target is None else Decimal(str(target)),
        result=None if result is None else Decimal(str(result)),
        direction=direction,
        cap=None if cap is None else Decimal(str(cap)),
        floor=None if floor is None else Decimal(str(floor)),
        include_in_semaforo=include_in_semaforo,
        manual=None if manual is None else Decimal(str(manual)),
    )


def test_attainment_higher_better():
    assert attainment(mk(target=100, result=90)) == Decimal("0.9")


def test_attainment_manual_override_bypasses_formula():
    # manual value wins over the computed target/result ratio
    assert attainment(mk(target=100, result=50, manual=0.95)) == Decimal("0.95")


def test_attainment_manual_override_beyond_cap_is_kept():
    # manual bypasses the cap/floor clamps entirely
    assert attainment(mk(target=100, result=200, cap=140, manual=1.75)) == Decimal("1.75")


def test_attainment_lower_better():
    # beating a cost/churn target scores >100%
    assert attainment(mk(target=100, result=80, direction="lower_better")) == Decimal("1.25")


def test_attainment_blank_result_is_zero():
    assert attainment(mk(target=100, result=None)) == Decimal("0")


def test_attainment_null_target_unscoreable():
    assert attainment(mk(target=None, result=90)) is None


def test_attainment_zero_target_unscoreable():
    assert attainment(mk(target=0, result=90)) is None


def test_attainment_cap_clamps():
    # 200% vs plan capped to 140% -> fraction 1.4
    assert attainment(mk(target=100, result=200, cap=140)) == Decimal("1.4")


def test_floor_zeroes_values_below_it():
    # 0.4 attainment under a 60% floor -> the whole result is forfeited
    assert attainment(mk(target=100, result=40, floor=60)) == Decimal("0")


def test_floor_boundary_is_inclusive():
    # exactly at the floor survives — only strictly-below is zeroed
    assert attainment(mk(target=100, result=60, floor=60)) == Decimal("0.6")


def test_floor_leaves_values_above_it_untouched():
    assert attainment(mk(target=100, result=90, floor=60)) == Decimal("0.9")


def test_unset_floor_defaults_to_zero_cutoff():
    # negative attainment (positive target, negative result) is forfeited, not
    # carried into the weighted totals as a negative number
    assert attainment(mk(target=100, result=-50)) == Decimal("0")


def test_explicit_zero_floor_matches_the_default():
    assert attainment(mk(target=100, result=-50, floor=0)) == Decimal("0")


def test_cap_and_floor_never_both_bind_the_same_value():
    # same cap/floor pair on two different results: each result trips at most one
    # clamp, never both at once
    metric_over_cap = mk(target=100, result=300, cap=150, floor=60)
    assert attainment(metric_over_cap) == Decimal("1.5")

    metric_under_floor = mk(target=100, result=40, cap=150, floor=60)
    assert attainment(metric_under_floor) == Decimal("0")


def test_lower_better_zero_result_uses_cap():
    assert attainment(mk(target=100, result=0, direction="lower_better", cap=140)) == Decimal("1.4")


def test_weighted_result_is_weighted_average():
    metrics = [mk(weight=60, target=100, result=100), mk(weight=40, target=100, result=50)]
    # (60*1.0 + 40*0.5) / (60+40) = 80/100 = 0.8
    assert weighted_result(metrics) == Decimal("0.8")


def test_weighted_result_excludes_unscoreable():
    metrics = [mk(weight=60, target=100, result=100), mk(weight=40, target=None, result=50)]
    # only the scoreable metric counts: (60*1.0) / 60 = 1.0
    assert weighted_result(metrics) == Decimal("1")


def test_semaforo_renormalizes_over_included():
    metrics = [
        mk(weight=50, target=100, result=100, include_in_semaforo=True),
        mk(weight=50, target=100, result=60, include_in_semaforo=False),
    ]
    # only first counts: (50*1.0) / 50 = 1.0
    assert semaforo_result(metrics) == Decimal("1")


# per-metric color helpers: result/target ratios that land in each band
_red = lambda w=10: mk(weight=w, target=100, result=80)     # 0.80 -> red
_orange = lambda w=10: mk(weight=w, target=100, result=90)  # 0.90 -> orange
_grey = lambda w=10: mk(weight=w, target=100, result=100)   # 1.00 -> grey
_green = lambda w=10: mk(weight=w, target=100, result=120)  # 1.20 -> green


def test_overall_red_when_red_share_20pct():
    assert overall_semaforo_color([_red(20), _green(80)]) == "red"


def test_overall_orange_when_orange_share_20pct_and_red_below():
    assert overall_semaforo_color([_orange(20), _grey(80)]) == "orange"


def test_overall_green_when_green_share_20pct_and_worse_below():
    assert overall_semaforo_color([_green(20), _grey(80)]) == "green"


def test_overall_worst_first_red_beats_green():
    assert overall_semaforo_color([_red(25), _green(75)]) == "red"


def test_overall_grey_when_nothing_reaches_20pct():
    assert overall_semaforo_color([_red(10), _grey(90)]) == "grey"


def test_overall_ignores_excluded_metrics():
    excluded_red = mk(weight=50, target=100, result=80, include_in_semaforo=False)
    assert overall_semaforo_color([excluded_red, _grey(50)]) == "grey"


def test_overall_none_when_nothing_qualifies():
    # "none" means there is nothing to judge: no weight, or everything opted out.
    assert overall_semaforo_color([]) == "none"
    assert overall_semaforo_color([mk(weight=None, target=100, result=90)]) == "none"
    assert overall_semaforo_color([mk(weight=0, target=100, result=90)]) == "none"
    assert overall_semaforo_color(
        [mk(weight=50, target=100, result=80, include_in_semaforo=False)]) == "none"


def test_overall_counts_targetless_weight_as_red():
    # A weighted, non-opted-out metric with no target is a setup gap, not an
    # absence: it scores 0% and bands red rather than leaving the distribution.
    assert overall_semaforo_color([mk(weight=50, target=None, result=10)]) == "red"
    # ...and it drags a book that would otherwise be grey.
    assert overall_semaforo_color([mk(weight=30, target=None, result=None), _grey(70)]) == "red"


def test_semaforo_color_bands():
    assert semaforo_color(Decimal("0.85")) == "red"
    assert semaforo_color(Decimal("0.70")) == "red"
    assert semaforo_color(Decimal("0.851")) == "orange"
    assert semaforo_color(Decimal("0.979")) == "orange"
    assert semaforo_color(Decimal("0.98")) == "grey"
    assert semaforo_color(Decimal("1.149")) == "grey"
    assert semaforo_color(Decimal("1.15")) == "green"
    assert semaforo_color(None) == "none"


def test_weight_sum_and_validity():
    metrics = [mk(weight=60), mk(weight=40)]
    assert weight_sum(metrics) == Decimal("100")
    assert weights_valid(metrics) is True
    assert weights_valid([mk(weight=60), mk(weight=30)]) is False


def test_attainment_default_cap_150_higher_better():
    # 200% vs plan with NO explicit cap -> clamped to default 150% -> fraction 1.5
    assert attainment(mk(target=100, result=200)) == Decimal("1.5")


def test_lower_better_zero_result_no_cap_uses_default():
    # lower_better, result 0, no cap -> default cap fraction 1.5 (not a runaway value)
    assert attainment(mk(target=100, result=0, direction="lower_better")) == Decimal("1.5")


def test_explicit_cap_below_default_still_wins():
    assert attainment(mk(target=100, result=200, cap=120)) == Decimal("1.2")


# --------------------------------------------------------------------------
# Semaforo-O: the same key results, banded per objective
# --------------------------------------------------------------------------

def _flat(groups):
    return [m for _, ms in groups for m in ms]


# Books covering every way the two semáforos could have drifted apart.
_BOOKS = {
    "clean": [
        ("O1", [mk(weight=30, target=100, result=100), mk(weight=20, target=100, result=80)]),
        ("O2", [mk(weight=50, target=100, result=60)]),
    ],
    "targetless weight": [
        ("O1", [mk(weight=30, target=100, result=100), mk(weight=20, target=None, result=None)]),
        ("O2", [mk(weight=50, target=100, result=60)]),
    ],
    "an opted-out KR": [
        ("O1", [mk(weight=30, target=100, result=100),
                mk(weight=20, target=100, result=50, include_in_semaforo=False)]),
        ("O2", [mk(weight=50, target=100, result=60)]),
    ],
    "a RUN objective": [
        ("RUN", [mk(weight=25, target=100, result=80), mk(weight=25, target=100, result=120)]),
        ("O1", [mk(weight=50, target=100, result=100)]),
    ],
    "a zero-weight KR": [
        ("O1", [mk(weight=0, target=100, result=10), mk(weight=50, target=100, result=100)]),
        ("O2", [mk(weight=50, target=100, result=60)]),
    ],
}


@pytest.mark.parametrize("name", list(_BOOKS))
def test_figures_are_equal_by_construction(name):
    # The load-bearing invariant. Both semáforos read the same key results with
    # the same attainments, and grouping cannot change a weighted mean — so any
    # asymmetry introduced into the shared filter would surface here.
    groups = _BOOKS[name]
    assert objective_semaforo_result(groups) == semaforo_result(_flat(groups))


def test_objective_weights_are_normalized_to_100():
    for groups in _BOOKS.values():
        units = objective_units(groups)
        assert sum(w for w, _ in units) == Decimal("100")


def test_opting_out_shrinks_its_objective_and_lifts_the_others():
    groups = _BOOKS["an opted-out KR"]
    units = objective_units(groups)
    # O1 keeps only its 30, O2 its 50 -> 37.5 / 62.5 once normalized to 100.
    assert [w for w, _ in units] == [Decimal("37.5"), Decimal("62.5")]


def test_colors_diverge_when_an_objective_averages_over_its_parts():
    # The reason the pair exists. One objective holds a failing KR (0.50, red)
    # and a large over-performing one (1.15, green); together they average to
    # 1.02, which bands grey. At key-result level the red carries 20% of the
    # weight and trips the threshold, so the two readings disagree.
    groups = [
        ("O1", [mk(weight=20, target=100, result=50), mk(weight=80, target=100, result=115)]),
    ]
    assert overall_semaforo_color(_flat(groups)) == "red"
    assert objective_semaforo_color(groups) == "grey"
    # ...and the figures still agree, because only the banding differs.
    assert objective_semaforo_result(groups) == semaforo_result(_flat(groups))


def test_run_is_split_into_its_key_results():
    # RUN averages to 1.00 (grey), hiding a 25-weight red line. Splitting it
    # exposes that line's own weight to the distribution.
    groups = _BOOKS["a RUN objective"]
    assert objective_semaforo_color(groups) == "red"
    aggregated = [("Ordinary", groups[0][1]), groups[1]]
    assert objective_semaforo_color(aggregated) == "grey"


def test_splitting_run_does_not_move_the_figure():
    groups = _BOOKS["a RUN objective"]
    aggregated = [("Ordinary", groups[0][1]), groups[1]]
    assert objective_semaforo_result(groups) == objective_semaforo_result(aggregated)


@pytest.mark.parametrize("name", ["RUN", "run", "  Run  "])
def test_run_matching_is_case_and_whitespace_insensitive(name):
    groups = [(name, [mk(weight=25, target=100, result=80), mk(weight=25, target=100, result=120)]),
              ("O1", [mk(weight=50, target=100, result=100)])]
    assert objective_semaforo_color(groups) == "red"


def test_a_goal_merely_containing_run_is_not_exempt():
    groups = [("Run-rate revenue",
               [mk(weight=25, target=100, result=80), mk(weight=25, target=100, result=120)]),
              ("O1", [mk(weight=50, target=100, result=100)])]
    assert objective_semaforo_color(groups) == "grey"


def test_objective_with_nothing_qualifying_is_dropped():
    groups = [
        ("Empty", [mk(weight=50, target=100, result=80, include_in_semaforo=False)]),
        ("O1", [mk(weight=50, target=100, result=100)]),
    ]
    units = objective_units(groups)
    assert len(units) == 1 and units[0][0] == Decimal("100")


def test_no_qualifying_units_at_all():
    assert objective_units([]) == []
    assert objective_semaforo_result([]) is None
    assert objective_semaforo_color([]) == "none"


def test_objective_color_for_the_goal_spine():
    assert objective_color([mk(weight=50, target=100, result=100)]) == "grey"
    assert objective_color([mk(weight=50, target=100, result=80)]) == "red"
    assert objective_color([]) == "none"
    assert objective_color([mk(weight=0, target=100, result=80)]) == "none"


def test_unscored_weight_reports_count_and_share():
    metrics = [mk(weight=30, target=None, result=None), mk(weight=70, target=100, result=100)]
    count, share = unscored_weight(metrics)
    assert count == 1
    assert share == Decimal("0.3")


def test_unscored_weight_is_zero_for_a_complete_book():
    count, share = unscored_weight([mk(weight=100, target=100, result=90)])
    assert (count, share) == (0, Decimal("0"))


def test_weighted_result_and_subtotal_are_not_affected_by_the_semaforo_change():
    # The behaviour change is confined to the semáforo functions: the Weighted
    # tile and the goal subtotals still drop what they cannot score.
    metrics = [mk(weight=60, target=100, result=100), mk(weight=40, target=None, result=50)]
    assert weighted_result(metrics) == Decimal("1")
    assert subtotal(metrics) == Decimal("1")
    # ...while the semáforo now counts that 40 as 0%.
    assert semaforo_result(metrics) == Decimal("0.6")


# --------------------------------------------------------------------------
# Negative targets (P&L metrics: a planned loss)
# --------------------------------------------------------------------------

@pytest.mark.parametrize("result,expected", [
    (-1500, "0"),      # 3x the planned loss -> forfeited by the floor
    (-1000, "0"),      # 2x the planned loss -> exactly 0
    (-750, "0.5"),     # 50% worse than plan
    (-500, "1"),       # exactly on plan
    (-250, "1.5"),     # loss halved
    (0, "1.5"),        # broke even -> 2.00 raw, capped
    (50, "1.5"),       # swung to profit -> 2.10 raw, capped
])
def test_negative_target_higher_better(result, expected):
    assert attainment(mk(target=-500, result=result)) == Decimal(expected)


def test_negative_target_on_plan_is_exactly_one():
    assert attainment(mk(target=-598, result=-598)) == Decimal("1")


def test_negative_target_beating_plan_scores_above_one():
    # loss cut from 598 to 229 -> 1 + 369/598 = 1.617...
    assert attainment(mk(target=-598, result=-229, cap=300)) == Decimal("1.6171")


def test_negative_target_lower_better_is_mirrored():
    # lower_better: a MORE negative result beats the plan
    assert attainment(mk(target=-500, result=-750, direction="lower_better")) == Decimal("1.5")
    assert attainment(mk(target=-500, result=-250, direction="lower_better")) == Decimal("0.5")


def test_positive_target_unchanged_by_the_negative_branch():
    # regression guard: positive higher_better targets still equal result/target
    assert attainment(mk(target=100, result=90)) == Decimal("0.9")
    assert attainment(mk(target=100, result=120)) == Decimal("1.2")


def test_positive_lower_better_still_uses_the_ratio():
    # regression guard: the lower_better positive path is target/result, NOT the delta form
    assert attainment(mk(target=100, result=80, direction="lower_better")) == Decimal("1.25")


# --------------------------------------------------------------------------
# computed_attainment: the formula's own figure, ignoring a manual override
# --------------------------------------------------------------------------

def test_computed_attainment_matches_attainment_without_override():
    m = mk(target=100, result=90)
    assert computed_attainment(m) == attainment(m) == Decimal("0.9")


def test_computed_attainment_ignores_the_manual_override():
    # the override scores, but the formula's own reading stays recoverable
    m = mk(target=100, result=50, manual=0.95)
    assert attainment(m) == Decimal("0.95")
    assert computed_attainment(m) == Decimal("0.5")


def test_computed_attainment_still_respects_cap_and_floor():
    assert computed_attainment(mk(target=100, result=400, manual=0.1)) == Decimal("1.5")
    assert computed_attainment(mk(target=100, result=40, floor=60, manual=0.9)) == Decimal("0")


def test_computed_attainment_is_none_when_unscoreable():
    assert computed_attainment(mk(target=None, result=90, manual=0.8)) is None


# --------------------------------------------------------------------------
# raw_attainment: the formula with no cap and no floor
# --------------------------------------------------------------------------

def test_raw_attainment_is_uncapped():
    # 400% of plan: scores 1.50, but the KR actually got to 4.00
    m = mk(target=100, result=400)
    assert attainment(m) == Decimal("1.5")
    assert raw_attainment(m) == Decimal("4")


def test_raw_attainment_is_unfloored():
    m = mk(target=100, result=-50)
    assert attainment(m) == Decimal("0")
    assert raw_attainment(m) == Decimal("-0.5")


def test_raw_attainment_ignores_the_manual_override():
    m = mk(target=100, result=400, manual=0.9)
    assert attainment(m) == Decimal("0.9")
    assert raw_attainment(m) == Decimal("4")


def test_raw_attainment_negative_target():
    # planned a 56 loss, delivered a 200 profit -> 1 + 256/56
    assert raw_attainment(mk(target=-56, result=200)) == Decimal("5.5714")


def test_raw_attainment_equals_attainment_when_nothing_clamps():
    m = mk(target=100, result=90)
    assert raw_attainment(m) == attainment(m) == Decimal("0.9")


def test_raw_attainment_is_none_when_unscoreable():
    assert raw_attainment(mk(target=None, result=90)) is None
