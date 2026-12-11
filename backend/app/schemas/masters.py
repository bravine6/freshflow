"""Out schemas for the R1-only retailer masters and stock entities (ERD-02/ERD-03). Every
list this backs is a real query against a real table that is honestly empty in this
deployment (EVD-002) -- these are not stub/placeholder shapes."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel

from app.models.enums import StockReconciliationStatus


class StoreOut(BaseModel):
    entity_id: uuid.UUID
    external_store_code: str | None
    timezone: str | None
    calendar_setting_id: uuid.UUID | None

    class Config:
        from_attributes = True


class SupplierOut(BaseModel):
    entity_id: uuid.UUID
    name: str
    contact_ref: str | None

    class Config:
        from_attributes = True


class SupplierProductTermOut(BaseModel):
    entity_id: uuid.UUID
    store_id: uuid.UUID
    supplier_id: uuid.UUID
    product_id: uuid.UUID
    pack_size: float | None
    minimum_order_qty: float | None
    lead_time_days: int | None
    cutoff_time: str | None
    currency: str | None
    price: float | None
    effective_from: date
    effective_until: date | None

    class Config:
        from_attributes = True


class BusinessSettingVersionOut(BaseModel):
    entity_id: uuid.UUID
    store_id: uuid.UUID | None
    setting_kind: str
    payload: dict
    effective_from: datetime
    effective_until: datetime | None
    is_draft: bool

    class Config:
        from_attributes = True


class StockLotOut(BaseModel):
    entity_id: uuid.UUID
    store_id: uuid.UUID
    product_id: uuid.UUID
    package_date: date | None
    package_date_meaning: str | None
    policy_estimated_expiry_at: datetime | None
    quantity_on_hand: float
    unit: str

    class Config:
        from_attributes = True


class StockReconciliationOut(BaseModel):
    entity_id: uuid.UUID
    store_id: uuid.UUID
    expected_closing_stock: float | None
    observed_closing_stock: float | None
    residual_quantity: float | None
    status: StockReconciliationStatus
    computed_at: datetime

    class Config:
        from_attributes = True
