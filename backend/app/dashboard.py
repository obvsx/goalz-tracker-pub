from __future__ import annotations

import json
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import scoring, snapshot_import, sparkline
from app.models import (
    ArchGoal, Metric, MetricHistoryPoint, MetricLink, MetricQuarter, Product,
    SubMetric, SubMetricQuarter,
)
from app.schemas import (
    ArchGoalGroup, DashboardOut, LinkOut, MetricRow, ProductOut, SparkPointOut,
    SubMetricRow, TimelineMetric, TimelineOut, TimelinePeriod,
)


_Q4 = Decimal("0.0001")


def round4(value) -> float | None:
    """4 decimals, half up, like the kit (round(float) can land 0.0001 lower)."""
    if value is None:
        return None
    return float(Decimal(str(value)).quantize(_Q4, rounding=ROUND_HALF_UP))


def _f(v: Decimal | None) -> float | None:
    return None if v is None else float(v)


def group_rank(name: str) -> int:
    """Arch-goal display order, shared by every page: named goals first in their
    source order (sort_order, then id; Python's sort is stable), then RUN, then
    MONITORING pinned last."""
    u = name.strip().upper()
    return 2 if u == "MONITORING" else 1 if u == "RUN" else 0


def _rule_dec(rules: dict, key: str) -> Decimal | None:
    v = (rules or {}).get(key)
    return None if v in (None, "") else Decimal(str(v))


def _rule_kwargs(rules: dict | None, m: Metric, points: tuple | None) -> dict:
    """The product's stored scoring rules (kit products) as MetricScoreInput fields.

    Without rules (every product not imported from a kit) this is exactly the old
    input: the metric's own cap and floor, the default formula."""
    if not rules:
        out = {"cap": m.attainment_cap, "floor": m.attainment_floor}
        formula = None
    else:
        formula = rules.get("formula") or None
        out = {
            "cap": m.attainment_cap if m.attainment_cap is not None else _rule_dec(rules, "cap"),
            "floor": m.attainment_floor if m.attainment_floor is not None else _rule_dec(rules, "floor"),
            "floor_mode": rules.get("floor_mode") or None,
        }
    # The key result's own type (goals-system export) decides its formula; the rule is
    # shared with the goal-workbook kit (scoring.formula_for).
    out["formula"], out["points"] = scoring.formula_for(m.kr_type, formula, points)
    return out


def _source_progress(g: ArchGoal, quarter: int) -> float | None:
    """The goals system's manual goal progress for this period (percent), if any."""
    if not g.source_progress_json:
        return None
    value = json.loads(g.source_progress_json).get(str(quarter))
    return None if value is None else float(value)


def _points(min_v, min_c, target, target_c, max_v, max_c) -> tuple:
    return ((min_v, min_c), (target, target_c), (max_v, max_c))


def _score_input(m: Metric, mq: MetricQuarter | None, rules: dict | None = None) -> scoring.MetricScoreInput:
    pts = _points(mq.min_value, mq.min_coef, mq.target_value, mq.target_coef, mq.max_value, mq.max_coef) if mq else None
    return scoring.MetricScoreInput(
        weight=mq.weight if mq else None,
        target=mq.target_value if mq else None,
        result=mq.result_value if mq else None,
        direction=m.direction,
        include_in_semaforo=m.include_in_semaforo,
        manual=mq.manual_attainment if mq else None,
        **_rule_kwargs(rules, m, pts),
    )


def _quarter_map(db: Session, metric_id: int) -> dict[int, MetricQuarter]:
    rows = db.scalars(select(MetricQuarter).where(MetricQuarter.metric_id == metric_id)).all()
    return {r.quarter: r for r in rows}


def _submetrics_for(db: Session, metric_id: int, quarter: int) -> list[SubMetricRow]:
    subs = db.scalars(
        select(SubMetric).where(SubMetric.metric_id == metric_id)
        .order_by(SubMetric.sort_order, SubMetric.id)
    ).all()
    out: list[SubMetricRow] = []
    for s in subs:
        sq = db.scalars(
            select(SubMetricQuarter).where(
                SubMetricQuarter.sub_metric_id == s.id,
                SubMetricQuarter.quarter == quarter,
            )
        ).first()
        out.append(SubMetricRow(
            id=s.id, quarter_id=sq.id if sq else None, name=s.name,
            value=_f(sq.value) if sq else None, target=_f(sq.target) if sq else None,
        ))
    return out


def _sparkline_for(
    db: Session, m: Metric, year: int, quarter: int, own_qmap: dict[int, MetricQuarter]
) -> list[SparkPointOut]:
    own = {q: mq.result_value for q, mq in own_qmap.items()}
    hist_rows = db.scalars(
        select(MetricHistoryPoint).where(MetricHistoryPoint.metric_id == m.id)
    ).all()
    history = {(h.year, h.quarter): h.value for h in hist_rows}
    prev = {}
    if m.prev_year_metric_id is not None:
        prev = {q: mq.result_value for q, mq in _quarter_map(db, m.prev_year_metric_id).items()}
    pts = sparkline.resolve(year, quarter, own, history, prev)
    return [SparkPointOut(year=p.year, quarter=p.quarter, value=_f(p.value)) for p in pts]


def _links_for(db: Session, m: Metric, quarter: int, own_target: Decimal | None) -> list[LinkOut]:
    link_rows = db.scalars(
        select(MetricLink).where(
            (MetricLink.metric_a_id == m.id) | (MetricLink.metric_b_id == m.id)
        )
    ).all()
    out: list[LinkOut] = []
    for link in link_rows:
        other_id = link.metric_b_id if link.metric_a_id == m.id else link.metric_a_id
        other = db.get(Metric, other_id)
        if other is None:
            continue
        other_product = db.get(Product, other.product_id)
        other_q = _quarter_map(db, other.id).get(quarter)
        other_target = other_q.target_value if other_q else None
        conflict = (
            own_target is not None and other_target is not None and own_target != other_target
        )
        out.append(LinkOut(
            metric_id=other.id,
            product_name=other_product.name if other_product else "",
            metric_name=other.name,
            target=_f(other_target),
            conflict=conflict,
        ))
    return out


def build_timeline(db: Session, product_id: int, year: int) -> TimelineOut:
    """Every metric across every period at once (Q1–Q4 + Year), read-only.

    Each period reports both numbers plus which one leads: the fact (result) once
    it is filled in, the plan (target) until then. No weights and no arch-goal
    spine here — this view is about how the year is actually tracking.

    The rows keep the ordering the other pages use (goals ranked, then by weight
    inside a goal) even though the goals themselves are not shown.
    """
    product = db.get(Product, product_id)
    if product is None:
        raise ValueError("product not found")

    goals = db.scalars(
        select(ArchGoal).where(ArchGoal.product_id == product_id, ArchGoal.year == year)
        .order_by(ArchGoal.sort_order, ArchGoal.id)
    ).all()

    def _period(target: Decimal | None, result: Decimal | None) -> TimelinePeriod:
        return TimelinePeriod(
            target=_f(target), result=_f(result), is_fact=result is not None
        )

    out: list[TimelineMetric] = []
    for g in sorted(goals, key=lambda gg: group_rank(gg.name)):
        metrics = db.scalars(
            select(Metric).where(Metric.arch_goal_id == g.id, Metric.year == year)
            .order_by(Metric.sort_order, Metric.id)
        ).all()
        rows: list[tuple[float | None, TimelineMetric]] = []
        for m in metrics:
            qmap = _quarter_map(db, m.id)
            year_target = m.year_target
            if m.year_target_mirrors_q4:
                q4 = qmap.get(4)
                year_target = q4.target_value if q4 else None
            quarters = [
                _period(qmap[q].target_value if q in qmap else None,
                        qmap[q].result_value if q in qmap else None)
                for q in (1, 2, 3, 4)
            ]
            # Rank by the metric's largest period weight, mirroring the setup grid:
            # weight varies by period, and unweighted metrics sort last.
            ws = [float(w) for w in
                  [*(mq.weight for mq in qmap.values()), m.year_weight] if w is not None]
            rows.append((max(ws) if ws else None, TimelineMetric(
                id=m.id, name=m.name, unit=m.unit, quarters=quarters,
                year=_period(year_target, m.year_result),
                benchmark=m.benchmark, inverted=(m.direction == "lower_better"),
            )))
        rows.sort(key=lambda r: (r[0] is None, -(r[0] or 0.0)))
        out.extend(tm for _, tm in rows)

    return TimelineOut(
        product=ProductOut(id=product.id, name=product.name, cpo_name=product.cpo_name),
        year=year, metrics=out,
    )


def build_dashboard(db: Session, product_id: int, year: int, quarter: int) -> DashboardOut:
    product = db.get(Product, product_id)
    if product is None:
        raise ValueError("product not found")

    goals = db.scalars(
        select(ArchGoal).where(ArchGoal.product_id == product_id, ArchGoal.year == year)
        .order_by(ArchGoal.sort_order, ArchGoal.id)
    ).all()
    # Kit products carry the year's approval and their own scoring rules.
    kit = snapshot_import.year_info(db, product_id, year)
    rules = (kit or {}).get("rules") or {}
    # A goals-system export stores only its approval (shown as DRAFT / approved);
    # it scores exactly like any product that was not imported from a kit.
    scored_as_kit = kit is not None and kit.get("source") == "kit"

    all_inputs: list[scoring.MetricScoreInput] = []

    goal_rows: dict[int, list[MetricRow]] = {g.id: [] for g in goals}
    goal_inputs: dict[int, list[scoring.MetricScoreInput]] = {g.id: [] for g in goals}

    for g in goals:
        metrics = db.scalars(
            select(Metric).where(Metric.arch_goal_id == g.id, Metric.year == year)
            .order_by(Metric.sort_order)
        ).all()
        for m in metrics:
            qmap = _quarter_map(db, m.id)
            is_fy = quarter == 0
            # The annual target may mirror Q4's; resolve it once (used as the "Year"
            # column everywhere, and as the FY period's own target).
            year_target = m.year_target
            if m.year_target_mirrors_q4:
                q4 = qmap.get(4)
                year_target = q4.target_value if q4 else None

            if is_fy:
                # Full-Year period: weight/target/result come from the metric's
                # annual fields, not a quarter row. No manual override, sparkline,
                # or link comparison at the annual grain (kept quarter-scoped).
                mq = None
                si = scoring.MetricScoreInput(
                    weight=m.year_weight, target=year_target, result=m.year_result,
                    direction=m.direction,
                    include_in_semaforo=m.include_in_semaforo,
                    # An annual agreed attainment (kit import, or typed on the editing page).
                    manual=m.year_manual_attainment,
                    **_rule_kwargs(rules, m, _points(
                        m.year_min_value, m.year_min_coef, year_target, m.year_target_coef,
                        m.year_max_value, m.year_max_coef)),
                )
                weight_val, target_val, result_val = m.year_weight, year_target, m.year_result
                imported_att = m.year_imported_attainment
                quarter_id, manual_flag = None, m.year_manual_attainment is not None
                submetrics, sparkline_pts, links = [], [], []
            else:
                mq = qmap.get(quarter)
                si = _score_input(m, mq, rules)
                weight_val = mq.weight if mq else None
                target_val = mq.target_value if mq else None
                result_val = mq.result_value if mq else None
                imported_att = mq.imported_attainment if mq else None
                quarter_id = mq.id if mq else None
                manual_flag = mq.manual_attainment is not None if mq else False
                submetrics = _submetrics_for(db, m.id, quarter)
                sparkline_pts = _sparkline_for(db, m, year, quarter, qmap)
                links = _links_for(db, m, quarter, mq.target_value if mq else None)

            all_inputs.append(si)
            att = scoring.attainment(si)
            # Everything is on the 0–1 attainment scale with 4 decimals (the kit's
            # snapshot precision): the page shows it as a percent with 2 decimals
            # ("95,67 %"), and the color band and off-target flag read the same number.
            att_norm = round4(att)
            computed = scoring.computed_attainment(si)
            computed_norm = round4(computed)
            raw = scoring.raw_attainment(si)
            raw_norm = round4(raw)
            row = MetricRow(
                id=m.id,
                quarter_id=quarter_id,
                name=m.name,
                unit=m.unit,
                weight=_f(weight_val),
                target=_f(target_val),
                result=_f(result_val),
                attainment=att_norm,
                attainment_manual=manual_flag,
                attainment_computed=computed_norm,
                attainment_raw=raw_norm,
                attainment_imported=_f(imported_att),
                attainment_color=scoring.semaforo_color(
                    None if att_norm is None else Decimal(str(att_norm))
                ),
                attainment_cap=_f(m.attainment_cap),
                attainment_floor=_f(m.attainment_floor),
                year_target=_f(year_target),
                year_target_mirrors_q4=m.year_target_mirrors_q4,
                benchmark=m.benchmark,
                include_in_semaforo=m.include_in_semaforo,
                has_submetrics=m.has_submetrics,
                inverted=(m.direction == "lower_better"),
                is_fy=is_fy,
                submetrics=submetrics,
                off_target=att_norm is not None and att_norm <= 0.85,
                sparkline=sparkline_pts,
                links=links,
                methodology=m.methodology,
                reference_comments=m.reference_comments,
                kr_type=m.kr_type,
                start_value=_f(m.start_value),
                result_date=(m.year_result_date if is_fy else (mq.result_date if mq else None)),
            )
            goal_rows[g.id].append(row)
            goal_inputs[g.id].append(si)

    groups: list[ArchGoalGroup] = []
    for g in goals:
        rows = goal_rows[g.id]
        # Within a goal, order metrics by weight (biggest first); unweighted last.
        rows.sort(key=lambda r: (r.weight is None, -(r.weight or 0.0)))
        groups.append(ArchGoalGroup(
            id=g.id, name=g.name,
            weight=float(scoring.weight_sum(goal_inputs[g.id])),
            subtotal=round4(scoring.subtotal(goal_inputs[g.id])),
            # The objective's own band, for the goal spine. RUN reports "none":
            # Semaforo-O counts its key results individually rather than banding
            # RUN as a whole, so showing a band here would assert a colour the
            # headline distribution never uses.
            semaforo_color=(
                "none" if g.name.strip().upper() == scoring.RUN_GOAL
                else scoring.objective_color(goal_inputs[g.id])
            ),
            metrics=rows,
            description=g.description,
            source_progress=_source_progress(g, quarter),
        ))

    # Display order: the source's order (the query's), but "RUN" is pinned near the
    # bottom and "MONITORING" below RUN (always last). The sort is stable.
    groups.sort(key=lambda grp: group_rank(grp.name))

    # Semaforo-O reads the same key results grouped by objective. Its figure is
    # equal to Semaforo-KR's by construction — grouping cannot change a weighted
    # mean — so the two differ only in colour, which is the point of the pair.
    named_groups = [(g.name, goal_inputs[g.id]) for g in goals]
    semaforo = scoring.semaforo_result(all_inputs)
    semaforo_obj = scoring.objective_semaforo_result(named_groups)
    unscored_count, unscored_share = scoring.unscored_weight(all_inputs)
    if scored_as_kit:
        # The kit's "Weighted": objectives (under the objective cap) plus RUN lines,
        # the same shared function the static pages score with.
        objectives = [goal_inputs[g.id] for g in goals if g.name.strip().upper() != scoring.RUN_GOAL]
        run_lines = [si for g in goals if g.name.strip().upper() == scoring.RUN_GOAL
                     for si in goal_inputs[g.id]]
        weighted = scoring.objective_weighted_total(
            objectives, run_lines, _rule_dec(rules, "objective_cap")) or Decimal("0")
    else:
        weighted = scoring.weighted_result(all_inputs)
    period_key = "FY" if quarter == 0 else f"Q{quarter}"
    approval = None
    if kit is not None:
        p = (kit.get("periods") or {}).get(period_key) or {}
        approval = {
            "source": kit["source"],
            "approved": kit["approved"], "plan": kit["plan"], "signed_date": kit["signed_date"],
            "period": {"plan": p.get("plan"), "draft": bool(p.get("draft")),
                       "signed_date": p.get("signed_date"), "stage": p.get("stage"),
                       "results_confirmed": p.get("results_confirmed")},
            "periods": {k: {"plan": v.get("plan"), "draft": bool(v.get("draft"))}
                        for k, v in (kit.get("periods") or {}).items()},
        }
    return DashboardOut(
        product=ProductOut(id=product.id, name=product.name, cpo_name=product.cpo_name),
        year=year, quarter=quarter,
        weighted_result=round4(weighted),
        semaforo_result=round4(semaforo),
        # Headline color follows the weighted distribution of per-metric colors
        # (20% share rule), not the aggregate semáforo value.
        semaforo_color=scoring.overall_semaforo_color(all_inputs),
        semaforo_result_obj=round4(semaforo_obj),
        semaforo_color_obj=scoring.objective_semaforo_color(named_groups),
        # Weighted key results that carry no target: a setup gap, not a result.
        # Surfaced so a score they depress is legible as missing setup.
        unscored_count=unscored_count,
        unscored_weight_share=float(unscored_share),
        weight_sum=float(scoring.weight_sum(all_inputs)),
        weights_valid=scoring.weights_valid(all_inputs),
        groups=groups,
        source=(kit or {}).get("source"),
        approval=approval,
        rules_note=kit["rules_note"] if scored_as_kit else None,
        grade=scoring.grade(weighted * 100, rules.get("grades")) if scored_as_kit else None,
    )
