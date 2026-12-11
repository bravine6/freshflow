"""ERD-05 — Observations and reproducible forecasting (Step 6 S5, ENT-016,017,028,029,030,031).

sales_observation / availability_observation are R0/R1 and ARE where real rows land once
an import actually runs (even the tiny real 4-row disclosed-sample fixture, see
backend/app/services/importer.py). model_version/forecast_run are also real once a
candidate is registered or a forecast is attempted — including an attempt that honestly
resolves to ineligible/blocked. model_evaluation and forecast_value stay empty in this
build: "no executed evaluations in this step" (Step 6 S5, ENT-029) is the textually
correct state, not a gap this build introduces.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import DateTime, Enum, ForeignKey, Numeric, SmallInteger, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import TenantEntity
from app.models.enums import ForecastValidityStatus, ModelEligibilityStatus, ObservationGrain


class SalesObservation(TenantEntity):
    """ENT-016 sales_observation — one actual source sales record at its declared grain.
    R0/R1. FR-002, FR-009, FR-010."""

    __tablename__ = "sales_observation"

    series_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("series.entity_id", ondelete="CASCADE"), nullable=False)
    source_file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("source_file.entity_id", ondelete="RESTRICT"), nullable=False)
    import_batch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("import_batch.entity_id", ondelete="RESTRICT"), nullable=False)
    conversion_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("transformation_version.entity_id", ondelete="SET NULL"), nullable=True)
    event_date: Mapped[date] = mapped_column(nullable=False)
    grain: Mapped[ObservationGrain] = mapped_column(Enum(ObservationGrain, name="observation_grain"), nullable=False)
    hour_index: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)  # 0-23, null for daily grain
    sale_amount_source_scale: Mapped[float] = mapped_column(Numeric(20, 6), nullable=False)
    unit_label: Mapped[str] = mapped_column(String(64), nullable=False, default="normalised_sales")
    source_row_locator: Mapped[str] = mapped_column(String(200), nullable=False)

    __table_args__ = (
        # Natural key: one row per file/series/date/grain/hour. Doubles as the idempotency
        # target for bulk ON CONFLICT DO NOTHING upserts (see ml/pipeline/mapping.py).
        UniqueConstraint("organisation_id", "source_file_id", "series_id", "event_date", "grain", "hour_index",
                         name="uq_sales_observation_natural_key"),
        {"comment": "Daily and hourly rows are two views of the same recorded sales; neither posts to inventory (Step 6 S3)."},
    )


class AvailabilityObservation(TenantEntity):
    """ENT-017 availability_observation — one source interval stockout/availability annotation.
    R0/R1. FR-003, FR-009, FR-010."""

    __tablename__ = "availability_observation"

    series_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("series.entity_id", ondelete="CASCADE"), nullable=False)
    source_file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("source_file.entity_id", ondelete="RESTRICT"), nullable=False)
    import_batch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("import_batch.entity_id", ondelete="RESTRICT"), nullable=False)
    event_date: Mapped[date] = mapped_column(nullable=False)
    hour_index: Mapped[int] = mapped_column(SmallInteger, nullable=False)  # 0-23
    # DQ-007 / Step 6 S2: preserve both meanings explicitly. For this pinned release, the
    # published raw flag is 1=stockout (per the pinned baseline loader); the paper's eq.1
    # mask is 1=available. raw_stockout_flag is never silently renamed.
    raw_stockout_flag: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    derived_available_mask: Mapped[int] = mapped_column(SmallInteger, nullable=False)  # = 1 - raw_stockout_flag
    window_note: Mapped[str] = mapped_column(Text, nullable=False, default="06:22 half-open diagnostic window only, not a full-day mask")

    __table_args__ = (
        UniqueConstraint("organisation_id", "source_file_id", "series_id", "event_date", "hour_index",
                         name="uq_availability_observation_natural_key"),
    )


class ModelVersion(TenantEntity):
    """ENT-028 model_version — one reproducible model or explicitly named baseline version.
    R0/R1; retailer promotion separately validated. FR-010, FR-011, FR-013."""

    __tablename__ = "model_version"

    source_dataset_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("source_dataset.entity_id", ondelete="SET NULL"), nullable=True)
    store_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("store.entity_id", ondelete="SET NULL"), nullable=True)
    # model_version <-> model_evaluation is a genuine FK cycle (a version may point at its
    # headline evaluation; an evaluation points back at the version it scored). use_alter
    # breaks the cycle for DDL purposes only.
    evaluation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(
            "model_evaluation.entity_id",
            ondelete="SET NULL",
            use_alter=True,
            name="fk_model_version_evaluation_id",
        ),
        nullable=True,
    )
    promoted_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.entity_id", ondelete="SET NULL"), nullable=True)
    candidate_code: Mapped[str] = mapped_column(String(16), nullable=False)  # "M-01".."M-04"
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    track: Mapped[str] = mapped_column(String(1), nullable=False)  # "S" or "A", per EXP-001
    config: Mapped[dict] = mapped_column(JSONB, nullable=False)
    eligibility_status: Mapped[ModelEligibilityStatus] = mapped_column(
        Enum(ModelEligibilityStatus, name="model_eligibility_status"), nullable=False, default=ModelEligibilityStatus.NOT_ASSESSED
    )
    ineligibility_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    artefact_uri: Mapped[str | None] = mapped_column(Text, nullable=True)
    registered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ModelEvaluation(TenantEntity):
    """ENT-029 model_evaluation — one executed model/track/cohort/split evaluation. R0/R1;
    no executed evaluations in this step (Step 6 S5). FR-010, FR-012, FR-013."""

    __tablename__ = "model_evaluation"

    model_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("model_version.entity_id", ondelete="CASCADE"), nullable=False)
    reviewed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.entity_id", ondelete="SET NULL"), nullable=True)
    split_name: Mapped[str] = mapped_column(String(64), nullable=False)
    cohort: Mapped[str] = mapped_column(String(64), nullable=False)
    mae: Mapped[float | None] = mapped_column(Numeric(18, 6), nullable=True)
    wape: Mapped[float | None] = mapped_column(Numeric(18, 6), nullable=True)
    signed_bias: Mapped[float | None] = mapped_column(Numeric(18, 6), nullable=True)
    pinball_loss: Mapped[float | None] = mapped_column(Numeric(18, 6), nullable=True)
    coverage: Mapped[float | None] = mapped_column(Numeric(6, 4), nullable=True)
    executed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ForecastRun(TenantEntity):
    """ENT-030 forecast_run — one immutable inference attempt at an origin. R0/R1. FR-011,
    FR-012, FR-024."""

    __tablename__ = "forecast_run"

    store_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("store.entity_id", ondelete="SET NULL"), nullable=True)
    model_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("model_version.entity_id", ondelete="RESTRICT"), nullable=False)
    fallback_of_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("forecast_run.entity_id", ondelete="SET NULL"), nullable=True)
    origin_date: Mapped[date] = mapped_column(nullable=False)
    horizon_days: Mapped[int] = mapped_column(nullable=False)
    information_cutoff_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    validity: Mapped[ForecastValidityStatus] = mapped_column(
        Enum(ForecastValidityStatus, name="forecast_validity_status"), nullable=False, default=ForecastValidityStatus.NOT_GENERATED
    )
    block_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ForecastValue(TenantEntity):
    """ENT-031 forecast_value — one run/series/target period prediction. R0/R1. FR-011,
    FR-012, FR-013."""

    __tablename__ = "forecast_value"

    forecast_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("forecast_run.entity_id", ondelete="CASCADE"), nullable=False)
    series_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("series.entity_id", ondelete="CASCADE"), nullable=False)
    target_date: Mapped[date] = mapped_column(nullable=False)
    quantile: Mapped[float] = mapped_column(Numeric(4, 3), nullable=False)
    value_normalised_scale: Mapped[float | None] = mapped_column(Numeric(20, 6), nullable=True)
    unit_label: Mapped[str] = mapped_column(String(64), nullable=False, default="normalised_sales")
