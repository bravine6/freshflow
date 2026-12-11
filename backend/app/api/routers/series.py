"""Step 5 S4 "Canonical facts": read accepted history (series + their real observations).
No generic overwrite of historical transactions -- these are read-only endpoints.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Principal, clamp_limit, require_data_science
from app.core.db import get_db
from app.models.identity import Series
from app.models.observations_forecasting import SalesObservation
from app.schemas.series import SalesObservationOut, SeriesOut

router = APIRouter(tags=["series"])


@router.get("/series", response_model=list[SeriesOut])
def list_series(principal: Principal = Depends(require_data_science), db: Session = Depends(get_db)) -> list[SeriesOut]:
    rows = db.execute(select(Series).where(Series.organisation_id == principal.organisation_id)).scalars().all()
    return [SeriesOut.model_validate(r) for r in rows]


@router.get("/series/{series_id}/observations", response_model=list[SalesObservationOut])
def get_series_observations(
    series_id: uuid.UUID, limit: int = 100, offset: int = 0,
    principal: Principal = Depends(require_data_science), db: Session = Depends(get_db),
) -> list[SalesObservationOut]:
    series = db.execute(
        select(Series).where(Series.organisation_id == principal.organisation_id, Series.entity_id == series_id)
    ).scalars().first()
    if series is None:
        raise HTTPException(status_code=404, detail="series not found")
    rows = db.execute(
        select(SalesObservation)
        .where(SalesObservation.organisation_id == principal.organisation_id, SalesObservation.series_id == series_id)
        .order_by(SalesObservation.event_date.asc(), SalesObservation.hour_index.asc())
        .limit(clamp_limit(limit)).offset(offset)
    ).scalars().all()
    return [SalesObservationOut.model_validate(r) for r in rows]
