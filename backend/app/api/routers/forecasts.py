"""Step 5 S4 "Forecasts": request a versioned forecast with source snapshot, origin,
target/scale and horizon; return valid output or explicit blocked/failed/stale reason.

Every M-01..M-04/track model_version in this deployment is currently INELIGIBLE (see
registry.py, ml/tests/test_features.py's real-disclosed-sample eligibility test): the
only real series on file has 2 contiguous real days against a 77-day requirement. So
every live request through this router honestly resolves to validity=blocked with a
real reason and value=null -- never a placeholder, guessed zero, or cached prediction
(Step 5 S9 "Computation/artefact failure" row).
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Principal, require_data_science
from app.core.db import get_db
from app.models.enums import ForecastValidityStatus, ModelEligibilityStatus
from app.models.identity import Series
from app.models.observations_forecasting import ForecastRun, ForecastValue, ModelVersion
from app.schemas.forecasts import ForecastRunOut, ForecastValueOut, RequestForecastRequest

router = APIRouter(tags=["forecasts"])


@router.get("/forecast-runs", response_model=list[ForecastRunOut])
def list_forecast_runs(principal: Principal = Depends(require_data_science), db: Session = Depends(get_db)) -> list[ForecastRunOut]:
    rows = db.execute(
        select(ForecastRun).where(ForecastRun.organisation_id == principal.organisation_id).order_by(ForecastRun.requested_at.desc())
    ).scalars().all()
    return [ForecastRunOut.model_validate(r) for r in rows]


@router.get("/forecast-runs/{run_id}", response_model=ForecastRunOut)
def get_forecast_run(run_id: uuid.UUID, principal: Principal = Depends(require_data_science), db: Session = Depends(get_db)) -> ForecastRunOut:
    row = db.execute(
        select(ForecastRun).where(ForecastRun.organisation_id == principal.organisation_id, ForecastRun.entity_id == run_id)
    ).scalars().first()
    if row is None:
        raise HTTPException(status_code=404, detail="forecast_run not found")
    return ForecastRunOut.model_validate(row)


@router.get("/forecast-runs/{run_id}/values", response_model=list[ForecastValueOut])
def get_forecast_values(run_id: uuid.UUID, principal: Principal = Depends(require_data_science), db: Session = Depends(get_db)) -> list[ForecastValueOut]:
    rows = db.execute(
        select(ForecastValue).where(ForecastValue.organisation_id == principal.organisation_id, ForecastValue.forecast_run_id == run_id)
        .order_by(ForecastValue.target_date.asc(), ForecastValue.quantile.asc())
    ).scalars().all()
    return [ForecastValueOut.model_validate(r) for r in rows]


@router.post("/forecast-runs", response_model=ForecastRunOut)
def request_forecast(
    body: RequestForecastRequest, principal: Principal = Depends(require_data_science), db: Session = Depends(get_db),
) -> ForecastRunOut:
    model_version = db.execute(
        select(ModelVersion).where(
            ModelVersion.organisation_id == principal.organisation_id,
            ModelVersion.candidate_code == body.candidate_code, ModelVersion.track == body.track,
        )
    ).scalars().first()
    if model_version is None:
        raise HTTPException(
            status_code=404,
            detail=f"no model_version registered for candidate_code={body.candidate_code!r} track={body.track!r}; "
                   "POST /model-versions/assess first",
        )

    if body.origin_date is not None:
        origin_date = body.origin_date
    else:
        latest = db.execute(select(Series.last_observed_date).where(Series.organisation_id == principal.organisation_id)).scalars().all()
        origin_date = (max(latest) + timedelta(days=1)) if latest else date.today()

    # Exact replay returns the accepted effect rather than a second row (Step 5 S4).
    existing = db.execute(
        select(ForecastRun).where(
            ForecastRun.organisation_id == principal.organisation_id,
            ForecastRun.model_version_id == model_version.entity_id, ForecastRun.origin_date == origin_date,
        )
    ).scalars().first()
    if existing is not None:
        return ForecastRunOut.model_validate(existing)

    now = datetime.now(timezone.utc)
    if model_version.eligibility_status != ModelEligibilityStatus.ELIGIBLE:
        validity, block_reason = ForecastValidityStatus.BLOCKED, model_version.ineligibility_reason
    elif not model_version.artefact_uri:
        # Should not happen by construction (eligibility is only ever flipped alongside a
        # saved, reloadable artefact -- see ml/tests/test_lightgbm_smoke.py and
        # test_nhits_smoke.py's save/reload gate) but checked explicitly rather than
        # assumed, per Step 5 S9's "no placeholder ... silently substituted" rule.
        validity, block_reason = ForecastValidityStatus.FAILED, "eligible model_version has no artefact_uri recorded; refusing to serve an unverified prediction"
    else:
        # Not reachable in this environment: no model_version is ever ELIGIBLE while the
        # only real series has 2 contiguous real days against a 77-day requirement (see
        # registry.py). Left honestly unimplemented rather than writing untestable live-
        # inference code against an artefact format this deployment has never produced.
        raise HTTPException(status_code=501, detail="live inference for an eligible candidate is not implemented in this build")

    forecast_run = ForecastRun(
        organisation_id=principal.organisation_id, store_id=None, model_version_id=model_version.entity_id, fallback_of_run_id=None,
        origin_date=origin_date, horizon_days=model_version.config.get("horizon_days", 7), information_cutoff_at=now,
        validity=validity, block_reason=block_reason, requested_at=now, completed_at=now,
    )
    db.add(forecast_run)
    db.flush()
    return ForecastRunOut.model_validate(forecast_run)
