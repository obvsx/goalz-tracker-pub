from __future__ import annotations

from decimal import Decimal

from sqlalchemy import (
    Boolean, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class Product(Base):
    __tablename__ = "product"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    cpo_name: Mapped[str] = mapped_column(Text)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class ProductSourceKey(Base):
    """Maps "Технический код участника" from the source export onto a product.

    Unique on source_key, plain FK to product: one code resolves to exactly one
    product, one product may hold several codes. That many-to-one shape is why
    this is a table rather than a column on Product — several source books can
    legitimately roll up into a single Goalz-tracker product.
    """
    __tablename__ = "product_source_key"
    __table_args__ = (UniqueConstraint("source_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("product.id", ondelete="CASCADE"))
    source_key: Mapped[str] = mapped_column(Text)
    # Last-seen human text for the code (Подразделение / Компания), so the import
    # books step can label a mapping without re-reading a file.
    label: Mapped[str | None] = mapped_column(Text, nullable=True)


class ArchGoal(Base):
    __tablename__ = "arch_goal"
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("product.id", ondelete="CASCADE"))
    year: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(Text)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    # From a goals-system export: "Описание цели", and the goal's manual progress
    # per period as JSON {"1": 120.0, "0": …} (information only, never scored).
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_progress_json: Mapped[str | None] = mapped_column(Text, nullable=True)


class Metric(Base):
    __tablename__ = "metric"
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("product.id", ondelete="CASCADE"))
    arch_goal_id: Mapped[int] = mapped_column(ForeignKey("arch_goal.id", ondelete="CASCADE"))
    year: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(Text)
    unit: Mapped[str | None] = mapped_column(Text, nullable=True)
    year_target: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    # Annual weight/result, the year-period siblings of MetricQuarter.weight and
    # .result_value. The quarterly values live on the quarter rows; the annual
    # ones have no quarter row to hold them — they drive the Full-Year (FY) view.
    year_weight: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    year_result: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    # Annual attainment as reported by an imported export, kept beside the value
    # Goalz-tracker computes from year_target/year_result. Never enters scoring.
    year_imported_attainment: Mapped[Decimal | None] = mapped_column(
        Numeric(8, 4), nullable=True
    )
    # External reference note for this metric (e.g. "top-3 in market", "~15%", an
    # industry figure). Free-form text — purely informational, never enters scoring;
    # shown alongside target in the setup grid.
    benchmark: Mapped[str | None] = mapped_column(Text, nullable=True)
    year_target_mirrors_q4: Mapped[bool] = mapped_column(Boolean, default=False)
    direction: Mapped[str] = mapped_column(String(20), default="higher_better")
    attainment_cap: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)
    attainment_floor: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)
    include_in_semaforo: Mapped[bool] = mapped_column(Boolean, default=True)
    has_submetrics: Mapped[bool] = mapped_column(Boolean, default=False)
    methodology: Mapped[str | None] = mapped_column(Text, nullable=True)
    reference_comments: Mapped[str | None] = mapped_column(Text, nullable=True)
    prev_year_metric_id: Mapped[int | None] = mapped_column(
        ForeignKey("metric.id", ondelete="SET NULL"), nullable=True
    )
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    # The goal workbook's item id (G01.KR2) for metrics imported from a kit
    # snapshot; re-imports match on it, and a moved item is re-pointed through it.
    source_item_id: Mapped[str | None] = mapped_column(Text, nullable=True)  # IDs: never cut
    # Full-year siblings of the quarter scale points and agreed attainment (kit
    # products scoring with scale_points; agreed attainment is a fraction 0–1).
    year_min_value: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    year_max_value: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    year_min_coef: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    year_target_coef: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    year_max_coef: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    year_manual_attainment: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    year_agreed_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Goals-system export: "Тип КР" (binary | metric | kpi | development |
    # adaptation), "Начальное значение МКР", and the full-year row's "ID KP" and fact date.
    kr_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    start_value: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    year_source_kr_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    year_result_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    quarters: Mapped[list[MetricQuarter]] = relationship(
        back_populates="metric", cascade="all, delete-orphan", passive_deletes=True
    )
    submetrics: Mapped[list[SubMetric]] = relationship(
        back_populates="metric", cascade="all, delete-orphan", passive_deletes=True
    )


class MetricQuarter(Base):
    __tablename__ = "metric_quarter"
    __table_args__ = (UniqueConstraint("metric_id", "quarter"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    metric_id: Mapped[int] = mapped_column(ForeignKey("metric.id", ondelete="CASCADE"))
    quarter: Mapped[int] = mapped_column(Integer)
    weight: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    target_value: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    result_value: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    # Manual attainment override (0–1). When set, it replaces the computed value.
    manual_attainment: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    # Attainment as reported by an imported export. Shown next to the computed
    # value; unlike manual_attainment it never replaces it and never scores.
    imported_attainment: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    # Scale points (kit products with formula scale_points): value and coefficient
    # (fraction) at the minimum, the target and the maximum.
    min_value: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    max_value: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    min_coef: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    target_coef: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    max_coef: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    # Why manual_attainment was agreed (kit "agreed attainment"), shown beside it.
    agreed_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Goals-system export: this period's "ID KP" (one per quarter row) and fact date (ISO).
    source_kr_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    result_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    metric: Mapped[Metric] = relationship(back_populates="quarters")


class ProductYear(Base):
    """One product's year as approved in the goal workbook kit.

    Written by a snapshot import only. `rules_json` holds the scoring rules that
    differ from the app's defaults ({} = defaults); `periods_json` the per-period
    plan, draft flag, review stage and results confirmation. Products never
    imported from a kit have no row and score exactly as before.
    """
    __tablename__ = "product_year"
    __table_args__ = (UniqueConstraint("product_id", "year"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("product.id", ondelete="CASCADE"))
    year: Mapped[int] = mapped_column(Integer)
    source: Mapped[str | None] = mapped_column(String(20), nullable=True)
    approved: Mapped[bool] = mapped_column(Boolean, default=False)
    plan_iteration: Mapped[str | None] = mapped_column(Text, nullable=True)
    signed_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    periods_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    rules_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    owner: Mapped[str | None] = mapped_column(Text, nullable=True)
    # About.results_due_days: results are due this many days after the quarter end.
    results_due_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    imported_at: Mapped[str | None] = mapped_column(String(32), nullable=True)


class SubMetric(Base):
    __tablename__ = "sub_metric"
    id: Mapped[int] = mapped_column(primary_key=True)
    metric_id: Mapped[int] = mapped_column(ForeignKey("metric.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(Text)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    metric: Mapped[Metric] = relationship(back_populates="submetrics")
    quarters: Mapped[list[SubMetricQuarter]] = relationship(
        back_populates="sub_metric", cascade="all, delete-orphan", passive_deletes=True
    )


class SubMetricQuarter(Base):
    __tablename__ = "sub_metric_quarter"
    __table_args__ = (UniqueConstraint("sub_metric_id", "quarter"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    sub_metric_id: Mapped[int] = mapped_column(
        ForeignKey("sub_metric.id", ondelete="CASCADE")
    )
    quarter: Mapped[int] = mapped_column(Integer)
    value: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    target: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    sub_metric: Mapped[SubMetric] = relationship(back_populates="quarters")


class MetricHistoryPoint(Base):
    __tablename__ = "metric_history_point"
    __table_args__ = (UniqueConstraint("metric_id", "year", "quarter"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    metric_id: Mapped[int] = mapped_column(ForeignKey("metric.id", ondelete="CASCADE"))
    year: Mapped[int] = mapped_column(Integer)
    quarter: Mapped[int] = mapped_column(Integer)
    value: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)


class MetricLink(Base):
    __tablename__ = "metric_link"
    id: Mapped[int] = mapped_column(primary_key=True)
    metric_a_id: Mapped[int] = mapped_column(ForeignKey("metric.id", ondelete="CASCADE"))
    metric_b_id: Mapped[int] = mapped_column(ForeignKey("metric.id", ondelete="CASCADE"))
