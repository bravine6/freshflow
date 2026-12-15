from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel

from app.models.enums import ForecastValidityStatus


class RequestForecastRequest(BaseModel):
    model_version_id: uuid.UUID | None = None
    candidate_code: str  # "M-01".."M-04"
    track: str  # "S" or "A"
    origin_date: date | None = None  # defaults to the day after the latest real observation


class ForecastRunOut(BaseModel):
    entity_id: uuid.UUID
    model_version_id: uuid.UUID
    origin_date: date
    horizon_days: int
    information_cutoff_at: datetime
    validity: ForecastValidityStatus
    block_reason: str | None
    requested_at: datetime
    completed_at: datetime | None

    class Config:
        from_attributes = True


class ForecastValueOut(BaseModel):
    entity_id: uuid.UUID
    series_id: uuid.UUID
    target_date: date
    quantile: float
    value_normalised_scale: float | None
    unit_label: str

    class Config:
        from_attributes = True
