"""Out/In schemas for ENT-023..026 (incoming_order_line, external_order_event,
receipt_line, waste_event). R1-only, same as app/schemas/masters.py."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel

from app.models.enums import ExternalSubmissionStatus


class IncomingOrderLineOut(BaseModel):
    entity_id: uuid.UUID
    store_id: uuid.UUID
    supplier_id: uuid.UUID
    product_id: uuid.UUID
    confirmed_quantity: float | None
    unit: str
    expected_arrival_at: datetime | None
    version_no: int
    superseded: bool
    closed_short_at: datetime | None
    closed_short_reason: str | None

    class Config:
        from_attributes = True


class ExternalOrderEventOut(BaseModel):
    entity_id: uuid.UUID
    store_id: uuid.UUID
    supplier_id: uuid.UUID
    incoming_order_line_id: uuid.UUID
    event_type: ExternalSubmissionStatus
    occurred_at: datetime
    notes: str | None

    class Config:
        from_attributes = True


class ReceiptLineOut(BaseModel):
    entity_id: uuid.UUID
    store_id: uuid.UUID
    incoming_order_line_id: uuid.UUID | None
    product_id: uuid.UUID
    lot_id: uuid.UUID | None
    delivered_quantity: float
    accepted_quantity: float
    rejected_quantity: float
    unit: str
    received_at: datetime
    package_date: date | None
    condition_notes: str | None

    class Config:
        from_attributes = True


class ReceiptLineCreateRequest(BaseModel):
    # All optional -- see recommendations.py's OverrideRequest for why: an empty `{}`
    # body must still parse so the real 409 readiness gate runs before any 422.
    incoming_order_line_id: uuid.UUID | None = None
    product_id: uuid.UUID | None = None
    delivered_quantity: float | None = None
    accepted_quantity: float | None = None
    rejected_quantity: float | None = None
    unit: str | None = None


class WasteEventOut(BaseModel):
    entity_id: uuid.UUID
    store_id: uuid.UUID
    product_id: uuid.UUID
    lot_id: uuid.UUID | None
    quantity: float
    unit: str
    reason_code: str
    cost_amount: float | None
    currency: str | None
    occurred_at: datetime

    class Config:
        from_attributes = True


class WasteEventCreateRequest(BaseModel):
    product_id: uuid.UUID | None = None
    quantity: float | None = None
    unit: str | None = None
    reason_code: str | None = None
    cost_amount: float | None = None
    currency: str | None = None
