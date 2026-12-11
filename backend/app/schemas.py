from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator



class _Input(BaseModel):
    """Request bodies: NaN and Infinity are refused (422), never stored."""
    model_config = ConfigDict(allow_inf_nan=False)

class ProductOut(BaseModel):
    id: int
    name: str
    cpo_name: str


class SparkPointOut(BaseModel):
    year: int
    quarter: int
    value: float | None


class LinkOut(BaseModel):
    metric_id: int
    product_name: str
    metric_name: str
    target: float | None
    conflict: bool


class SubMetricRow(BaseModel):
    id: int
    quarter_id: int | None
    name: str
    value: float | None
    target: float | None


class MetricRow(BaseModel):
    id: int
    quarter_id: int | None
    name: str
    unit: str | None
    weight: float | None
    target: float | None
    result: float | None
    attainment: float | None  # normalized 0–1 (1.0 == 100% of target)
    attainment_manual: bool  # True when the value is a manual override, not computed
    # What the formula produces, ignoring any manual override. Equal to
    # `attainment` unless an override is set. Informational only — never scores.
    attainment_computed: float | None
    # The same formula with no cap and no floor: how far the KR actually got,
    # which the clamped figure hides. Informational only — never scores.
    attainment_raw: float | None
    # Attainment as stated by an imported export, when one supplied it. Purely
    # informational: shown beside `attainment`, never scored, never a fallback.
    attainment_imported: float | None
    attainment_color: str
    # Per-metric attainment clamps, percent scale (150 == 150%). None means the
    # metric inherits the default. Editable on /edit.
    attainment_cap: float | None
    attainment_floor: float | None
    year_target: float | None
    year_target_mirrors_q4: bool
    benchmark: str | None
    include_in_semaforo: bool
    has_submetrics: bool
    inverted: bool  # True when attainment is plan ÷ fact (direction == lower_better)
    is_fy: bool  # True when this row is the Full-Year period (annual weight/target/result)
    submetrics: list[SubMetricRow]
    off_target: bool
    sparkline: list[SparkPointOut]
    links: list[LinkOut]
    methodology: str | None
    reference_comments: str | None
    # Goals-system export: "Тип КР", "Начальное значение МКР", this period's fact date.
    kr_type: str | None = None
    start_value: float | None = None
    result_date: str | None = None


class ArchGoalGroup(BaseModel):
    id: int
    name: str
    weight: float
    subtotal: float
    # This objective's own band, the unit Semaforo-O counts. "none" when nothing
    # qualifies, and for RUN, whose key results are counted individually instead.
    semaforo_color: str
    metrics: list[MetricRow]
    # Goals-system export: "Описание цели" and this period's manual goal progress
    # in percent as the export states it (information only, never scored).
    description: str | None = None
    source_progress: float | None = None


class QuarterPatch(_Input):
    weight: float | None = Field(default=None, ge=0)
    target_value: float | None = None
    result_value: float | None = None


class MetricSemaforoPatch(_Input):
    include_in_semaforo: bool


class MetricHasSubmetricsPatch(_Input):
    has_submetrics: bool


class MetricInvertedPatch(_Input):
    inverted: bool


class ManualAttainmentPatch(_Input):
    value: float | None = None  # 0–1 override; null clears it (revert to auto)


class MetricNamePatch(_Input):
    name: str = Field(min_length=1)


class MetricMethodologyPatch(_Input):
    methodology: str | None = None  # free text; null/empty clears it


class ArchGoalNamePatch(_Input):
    name: str = Field(min_length=1)


# Product name / CPO, edited inline on the dashboard header. Narrow on purpose:
# the generic admin PUT takes a whole ProductIn, whose sort_order defaults to 0
# and would silently reorder the product picker on every rename.
class ProductIdentityPatch(_Input):
    name: str = Field(min_length=1)
    cpo_name: str = ""


class SubMetricQuarterPatch(_Input):
    value: float | None = None
    target: float | None = None


class MetricYearPatch(_Input):
    # Annual period: weight, target, result, and benchmark. Sent independently so a
    # blank one is not mistaken for "clear the others". Only fields present in the
    # body are applied (exclude_unset on the route).
    year_weight: float | None = Field(default=None, ge=0)
    year_target: float | None = None
    year_result: float | None = None
    benchmark: str | None = None


class MetricClampsPatch(_Input):
    # Percent scale, matching the columns (150 == 150%). Only fields present in the
    # body are applied, so an explicit null clears one clamp without touching the other.
    attainment_cap: float | None = Field(default=None, ge=0)
    attainment_floor: float | None = Field(default=None, ge=0)


# ---- Setup grid: every period (Q1–Q4 + Year) for weight and target at once ----

class GridPeriod(BaseModel):
    quarter_id: int | None  # null until a quarter row exists (created on first edit)
    weight: float | None
    target: float | None


class GridMetric(BaseModel):
    id: int
    name: str
    unit: str | None
    quarters: list[GridPeriod]  # exactly 4, index 0 == Q1 … index 3 == Q4
    year_weight: float | None
    year_target: float | None
    year_result: float | None
    benchmark: str | None
    year_target_mirrors_q4: bool


class GridGoal(BaseModel):
    id: int
    name: str
    metrics: list[GridMetric]


class GridOut(BaseModel):
    product: ProductOut
    year: int
    goals: list[GridGoal]


# ---- Timeline: every period side by side, fact when known, plan otherwise ----

class TimelinePeriod(BaseModel):
    target: float | None  # the plan
    result: float | None  # the fact; when null the period still reads as plan
    is_fact: bool


class TimelineMetric(BaseModel):
    id: int
    name: str
    unit: str | None
    quarters: list[TimelinePeriod]  # exactly 4, index 0 == Q1 … index 3 == Q4
    year: TimelinePeriod
    benchmark: str | None
    inverted: bool


class TimelineOut(BaseModel):
    product: ProductOut
    year: int
    metrics: list[TimelineMetric]  # flat: no arch-goal grouping on this view


class DashboardOut(BaseModel):
    product: ProductOut
    year: int
    quarter: int
    weighted_result: float
    # Semaforo-KR: the distribution of key-result colours.
    semaforo_result: float | None
    semaforo_color: str
    # Semaforo-O: the same key results, banded per objective. The figure equals
    # semaforo_result by construction; the colour is what differs.
    semaforo_result_obj: float | None
    semaforo_color_obj: str
    # Weighted, non-opted-out key results with no target — a setup gap. They
    # score 0%, so the count is surfaced to explain a score they depress.
    unscored_count: int
    unscored_weight_share: float
    weight_sum: float
    weights_valid: bool
    groups: list[ArchGoalGroup]
    # Kit products only (None otherwise): where the goals came from, the year's
    # approval (this period and every period's plan / draft flag), the scoring
    # rules in words, and the grade when the rules define grades.
    source: str | None = None
    approval: dict | None = None
    rules_note: str | None = None
    grade: str | None = None


class ProductIn(_Input):
    name: str
    cpo_name: str
    sort_order: int = 0


class ArchGoalIn(_Input):
    product_id: int
    year: int
    name: str
    sort_order: int = 0


class MetricIn(_Input):
    product_id: int
    arch_goal_id: int
    year: int
    name: str
    unit: str | None = None
    year_target: float | None = None
    year_weight: float | None = None
    year_result: float | None = None
    benchmark: str | None = None
    year_target_mirrors_q4: bool = False
    direction: Literal["higher_better", "lower_better"] = "higher_better"
    attainment_cap: float | None = None
    attainment_floor: float | None = None
    include_in_semaforo: bool = True
    has_submetrics: bool = False
    methodology: str | None = None
    reference_comments: str | None = None
    prev_year_metric_id: int | None = None
    sort_order: int = 0


class MetricQuarterIn(_Input):
    metric_id: int
    quarter: int = Field(ge=1, le=4)
    weight: float | None = Field(default=None, ge=0)
    target_value: float | None = None
    result_value: float | None = None


class HistoryPointIn(_Input):
    metric_id: int
    year: int
    quarter: int = Field(ge=1, le=4)
    value: float | None = None


class MetricLinkIn(_Input):
    metric_a_id: int
    metric_b_id: int

    @model_validator(mode="after")
    def _no_self_link(self) -> "MetricLinkIn":
        if self.metric_a_id == self.metric_b_id:
            raise ValueError("a metric cannot be linked to itself")
        return self


class SubMetricIn(_Input):
    metric_id: int
    name: str
    sort_order: int = 0


class SubMetricQuarterIn(_Input):
    sub_metric_id: int
    quarter: int = Field(ge=1, le=4)
    value: float | None = None
    target: float | None = None
