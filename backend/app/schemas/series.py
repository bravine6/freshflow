from __future__ import annotations

import uuid
from datetime import date

from pydantic import BaseModel

from app.models.enums import ObservationGrain


class SeriesOut(BaseModel):
    entity_id: uuid.UUID
    encoded_store_ref: str
    encoded_product_ref: str
    first_observed_date: date
    last_observed_date: date

    class Config:
        from_attributes = True


class SalesObservationOut(BaseModel):
    entity_id: uuid.UUID
    event_date: date
    grain: ObservationGrain
    hour_index: int | None
    sale_amount_source_scale: float
    unit_label: str
    source_row_locator: str

    class Config:
        from_attributes = True
