"""EXP-001 eligibility assessment and candidate registration (the Step 8 completion gate
applied to M-01..M-04): shared by scripts/run_training.py (CLI) and the registry API
router, so the two never drift apart.

This module never trains a candidate itself (that is ml/pipeline/{baselines,
lightgbm_model, nhits_model}.py, invoked only once real data clears
ml.pipeline.features.assess_forecast_eligibility). Its job is the honest bookkeeping
layer: for every (candidate, track) pair, decide — from REAL rows already in the
database — whether training is even permitted yet, and persist that decision as a real
model_version/forecast_run row rather than leaving the gap invisible.
"""
from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import ForecastValidityStatus, ModelEligibilityStatus, ObservationGrain
from app.models.identity import Series, SourceDataset
from app.models.observations_forecasting import AvailabilityObservation, ForecastRun, ModelVersion, SalesObservation

from ml.pipeline.features import EXP001_CONFIG, assess_forecast_eligibility
from ml.pipeline.lightgbm_model import (
    EARLY_STOPPING_ROUNDS, FEATURE_COLUMNS, LEARNING_RATE_GRID, MAX_ROUNDS,
    MIN_DATA_IN_LEAF_GRID, NUM_LEAVES_GRID, QUANTILES_RESEARCH_REPORTING, SEED as LGBM_SEED,
)
from ml.pipeline.nhits_model import (
    HORIZON as NHITS_HORIZON, INPUT_SIZE as NHITS_INPUT_SIZE, LEARNING_RATE as NHITS_LR,
    MAX_STEPS as NHITS_MAX_STEPS, MLP_UNITS_VARIANTS, N_FREQ_DOWNSAMPLE, N_POOL_KERNEL_SIZE,
    QUANTILES_RESEARCH_REPORTING as NHITS_QUANTILES, SEEDS as NHITS_SEEDS,
)

SHARED_SPLIT_CONFIG = asdict(EXP001_CONFIG)

CANDIDATE_CONFIG: dict[str, dict] = {
    "M-01": {"display_name": "M-01 seasonal naive", "config": {**SHARED_SPLIT_CONFIG, "method": "same-weekday lag-7"}},
    "M-02": {"display_name": "M-02 moving average (window chosen on dev only)",
             "config": {**SHARED_SPLIT_CONFIG, "window_candidates": [7, 14, 28]}},
    "M-03": {"display_name": "M-03 LightGBM (direct per-horizon-per-quantile)",
             "config": {**SHARED_SPLIT_CONFIG, "quantiles": list(QUANTILES_RESEARCH_REPORTING),
                        "num_leaves_grid": list(NUM_LEAVES_GRID), "min_data_in_leaf_grid": list(MIN_DATA_IN_LEAF_GRID),
                        "learning_rate_grid": list(LEARNING_RATE_GRID), "max_rounds": MAX_ROUNDS,
                        "early_stopping_rounds": EARLY_STOPPING_ROUNDS, "seed": LGBM_SEED,
                        "feature_columns": list(FEATURE_COLUMNS)}},
    "M-04": {"display_name": "M-04 NHITS (NeuralForecast)",
             "config": {**SHARED_SPLIT_CONFIG, "h": NHITS_HORIZON, "input_size": NHITS_INPUT_SIZE,
                        "quantiles": list(NHITS_QUANTILES), "mlp_units_variants": [list(v) for v in MLP_UNITS_VARIANTS],
                        "n_pool_kernel_size": N_POOL_KERNEL_SIZE, "n_freq_downsample": N_FREQ_DOWNSAMPLE,
                        "learning_rate": NHITS_LR, "max_steps": NHITS_MAX_STEPS, "seeds": list(NHITS_SEEDS),
                        "scaler_type": "identity", "start_padding_enabled": False}},
}


@dataclass
class TrackOutcome:
    track: str
    eligible: bool
    reason: str


def _series_eligibility_s_track(db: Session, series: Series) -> tuple[bool, str, int]:
    """Track S (observed_sales, censored retained): eligibility is driven purely by how
    much real contiguous daily history exists, regardless of stockouts."""
    rows = db.execute(
        select(SalesObservation.event_date)
        .where(SalesObservation.series_id == series.entity_id, SalesObservation.grain == ObservationGrain.DAILY)
    ).scalars().all()
    result = assess_forecast_eligibility(list(rows))
    return result.eligible, result.reason, result.contiguous_days_available


A_TRACK_TARGET_NOT_BUILT = (
    "target_not_built: track A's available-period demand proxy needs hourly sales; the importer maps daily "
    "sale_amount and the hourly stock flags but not the hourly sales split, so the proxy cannot be built from "
    "real rows yet (building it otherwise would mean inventing an hourly split)"
)


def _series_eligibility_a_track(db: Session, series: Series) -> tuple[bool, str, int]:
    """Track A (available_period_demand_proxy). Needs per-hour availability rows AND hourly
    sales to build the fully-in-stock proxy target. Availability rows arrive with the bulk
    import; hourly sales are not mapped yet, so the target cannot be constructed."""
    has_availability = db.execute(
        select(AvailabilityObservation.entity_id).where(AvailabilityObservation.series_id == series.entity_id).limit(1)
    ).first() is not None
    if not has_availability:
        return False, (
            "no_availability_data: zero availability_observation rows exist for this series, so the "
            "available_period_demand_proxy target (track A) cannot be constructed at all, independent of "
            "how much sales history exists"
        ), 0
    return False, A_TRACK_TARGET_NOT_BUILT, 0


def assess_track_eligibility(db: Session, organisation_id: uuid.UUID, all_series: list[Series] | None = None) -> dict[str, TrackOutcome]:
    """Dataset-wide eligibility per EXP-001 track: eligible only if at least one real
    series clears the bar for that track. model_version has no series_id (EXP-001 trains
    across series, not one-per-series), so this is a dataset-level fact, not a per-series
    one."""
    if all_series is None:
        all_series = db.execute(select(Series).where(Series.organisation_id == organisation_id)).scalars().all()

    outcomes: dict[str, TrackOutcome] = {}
    for track, checker in (("S", _series_eligibility_s_track), ("A", _series_eligibility_a_track)):
        if not all_series:
            outcomes[track] = TrackOutcome(track, False, "no_series: zero real series exist for this organisation yet")
            continue
        best = None  # (eligible, reason, contiguous_days) tracking the longest contiguous run seen
        for series in all_series:
            eligible, reason, contiguous_days = checker(db, series)
            # Track A is never eligible here; once any series has stock flags, report the
            # real blocker (target not built) rather than the first series' missing flags.
            if best is None or contiguous_days > best[2] or (reason == A_TRACK_TARGET_NOT_BUILT and best[1] != reason):
                best = (eligible, reason, contiguous_days)
            if eligible:
                break
        outcomes[track] = TrackOutcome(track, best[0], best[1])
    return outcomes


@dataclass
class RegisterOutcome:
    created: int
    skipped: int
    track_outcomes: dict[str, TrackOutcome]
    dataset_namespace: str
    real_series_on_file: int


def register_candidates(db: Session, organisation_id: uuid.UUID) -> RegisterOutcome:
    """Idempotent: for every (candidate_code, track) pair not already registered for this
    organisation's source_dataset, write a real model_version (+ forecast_run) row
    reflecting the REAL eligibility outcome computed above. Never trains anything itself:
    app.services.training does that, and is the only place a version becomes ELIGIBLE
    (after its saved artefact reloads and reproduces its predictions). Caller must db.commit()."""
    dataset = db.execute(select(SourceDataset).where(SourceDataset.organisation_id == organisation_id)).scalars().first()
    if dataset is None:
        raise RuntimeError("source_dataset not registered — run scripts/seed_dev_identity.py first")

    all_series = db.execute(select(Series).where(Series.organisation_id == organisation_id)).scalars().all()
    track_outcomes = assess_track_eligibility(db, organisation_id, all_series)

    latest_last_observed = max((s.last_observed_date for s in all_series), default=date.today())
    origin_date = latest_last_observed + timedelta(days=1)
    now = datetime.now(timezone.utc)

    created, skipped = 0, 0
    for candidate_code, meta in CANDIDATE_CONFIG.items():
        for track in ("S", "A"):
            existing = db.execute(
                select(ModelVersion).where(
                    ModelVersion.organisation_id == organisation_id,
                    ModelVersion.source_dataset_id == dataset.entity_id,
                    ModelVersion.candidate_code == candidate_code,
                    ModelVersion.track == track,
                )
            ).scalars().first()
            outcome = track_outcomes[track]
            if existing is not None:
                # A trained (ELIGIBLE) version is left alone. An untrained one is refreshed so
                # its reason reflects the data on file now (e.g. after a bulk import), not
                # whatever was true when it was first registered.
                if existing.eligibility_status != ModelEligibilityStatus.ELIGIBLE:
                    existing.eligibility_status = ModelEligibilityStatus.NOT_ASSESSED if outcome.eligible else ModelEligibilityStatus.INELIGIBLE
                    existing.ineligibility_reason = (
                        "awaiting training run (enough real history; not yet trained)" if outcome.eligible else outcome.reason
                    )
                skipped += 1
                continue

            model_version = ModelVersion(
                organisation_id=organisation_id,
                source_dataset_id=dataset.entity_id, store_id=None, evaluation_id=None, promoted_by_user_id=None,
                candidate_code=candidate_code, display_name=meta["display_name"], track=track,
                config=meta["config"],
                # Enough history is necessary, not sufficient: a version only becomes ELIGIBLE
                # once training has saved and reload-checked its artefact.
                eligibility_status=ModelEligibilityStatus.NOT_ASSESSED if outcome.eligible else ModelEligibilityStatus.INELIGIBLE,
                ineligibility_reason="awaiting training run (enough real history; not yet trained)" if outcome.eligible else outcome.reason,
                artefact_uri=None,
                registered_at=now,
            )
            db.add(model_version)
            db.flush()

            forecast_run = ForecastRun(
                organisation_id=organisation_id,
                store_id=None, model_version_id=model_version.entity_id, fallback_of_run_id=None,
                origin_date=origin_date, horizon_days=SHARED_SPLIT_CONFIG["horizon_days"],
                information_cutoff_at=now,
                validity=ForecastValidityStatus.NOT_GENERATED if outcome.eligible else ForecastValidityStatus.BLOCKED,
                block_reason="awaiting training run" if outcome.eligible else outcome.reason,
                requested_at=now, completed_at=now,
            )
            db.add(forecast_run)
            created += 1

    return RegisterOutcome(
        created=created, skipped=skipped, track_outcomes=track_outcomes,
        dataset_namespace=dataset.namespace, real_series_on_file=len(all_series),
    )
