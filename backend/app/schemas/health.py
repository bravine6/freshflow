from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel


class LivenessOut(BaseModel):
    live: bool


class ReadinessOut(BaseModel):
    ready: bool
    database: str


class LatestImportBatchOut(BaseModel):
    entity_id: uuid.UUID
    status: str
    quality_status: str
    finished_at: datetime | None


class LatestForecastRunOut(BaseModel):
    entity_id: uuid.UUID
    validity: str
    origin_date: date


class PipelineHealthOut(BaseModel):
    organisation_id: uuid.UUID
    latest_import_batch: LatestImportBatchOut | None
    source_file_retrieval: dict[str, str]
    model_eligibility_counts: dict[str, int]
    latest_forecast_run: LatestForecastRunOut | None
    trading_calendar_configured: bool
    time_to_cutoff_note: str
