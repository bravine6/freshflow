"""ERD-04 — External commitments and actual outcomes (Step 6 S5/S8, ENT-023,024,025,026).

All R1 only; zero rows expected until a retailer exists.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import TenantEntity
from app.models.enums import ExternalSubmissionStatus


class IncomingOrderLine(TenantEntity):
    """ENT-023 incoming_order_line — one version of an actual external supplier order line.
    R1 only. FR-019, FR-020, FR-015."""

    __tablename__ = "incoming_order_line"

    store_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("store.entity_id", ondelete="CASCADE"), nullable=False)
    supplier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("supplier.entity_id", ondelete="CASCADE"), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("product_master.entity_id", ondelete="CASCADE"), nullable=False)
    recommendation_line_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("recommendation_line.entity_id", ondelete="SET NULL"), nullable=True
    )
    conversion_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("unit_conversion.entity_id", ondelete="SET NULL"), nullable=True)
    confirmed_quantity: Mapped[float | None] = mapped_column(Numeric(18, 6), nullable=True)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    expected_arrival_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    version_no: Mapped[int] = mapped_column(nullable=False, default=1)
    superseded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Canonical "Receiving" status domain (not_expected/awaiting_receipt/partially_received/
    # received/closed_short) is computed from confirmed_quantity vs. the real sum of linked
    # receipt_line rows for every state except closed_short -- that one is a deliberate
    # human decision ("stop waiting for the rest of this shipment"), not something arithmetic
    # alone can derive, so it needs its own real, persisted fact rather than being guessed
    # from quantities. Both columns are nullable/unset until that decision is actually made.
    closed_short_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_short_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class ExternalOrderEvent(TenantEntity):
    """ENT-024 external_order_event — one evidenced external submission/acknowledgement/change.
    R1 only. FR-019, FR-024. A download does not create a supplier commitment."""

    __tablename__ = "external_order_event"

    store_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("store.entity_id", ondelete="CASCADE"), nullable=False)
    supplier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("supplier.entity_id", ondelete="CASCADE"), nullable=False)
    incoming_order_line_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("incoming_order_line.entity_id", ondelete="CASCADE"), nullable=False
    )
    export_event_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("export_event.entity_id", ondelete="SET NULL"), nullable=True)
    event_type: Mapped[ExternalSubmissionStatus] = mapped_column(
        Enum(ExternalSubmissionStatus, name="external_submission_status"),
        nullable=False,
        default=ExternalSubmissionStatus.NOT_RECORDED,
    )
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class ReceiptLine(TenantEntity):
    """ENT-025 receipt_line — one actual receipt product/lot line. R1 only. FR-020, FR-007.
    accepted + rejected = delivered (never filled from the ordered amount, DQ-018)."""

    __tablename__ = "receipt_line"

    store_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("store.entity_id", ondelete="CASCADE"), nullable=False)
    incoming_order_line_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("incoming_order_line.entity_id", ondelete="SET NULL"), nullable=True
    )
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("product_master.entity_id", ondelete="CASCADE"), nullable=False)
    lot_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("stock_lot.entity_id", ondelete="SET NULL"), nullable=True)
    conversion_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("unit_conversion.entity_id", ondelete="SET NULL"), nullable=True)
    delivered_quantity: Mapped[float] = mapped_column(Numeric(18, 6), nullable=False)
    accepted_quantity: Mapped[float] = mapped_column(Numeric(18, 6), nullable=False)
    rejected_quantity: Mapped[float] = mapped_column(Numeric(18, 6), nullable=False)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    package_date: Mapped[date | None] = mapped_column(nullable=True)
    condition_notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class WasteEvent(TenantEntity):
    """ENT-026 waste_event — one real product/lot loss event. R1 only. FR-021, FR-007.
    Missing cost leaves loss value null; never fabricated."""

    __tablename__ = "waste_event"

    store_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("store.entity_id", ondelete="CASCADE"), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("product_master.entity_id", ondelete="CASCADE"), nullable=False)
    lot_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("stock_lot.entity_id", ondelete="SET NULL"), nullable=True)
    quantity: Mapped[float] = mapped_column(Numeric(18, 6), nullable=False)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    reason_code: Mapped[str] = mapped_column(String(100), nullable=False)
    cost_amount: Mapped[float | None] = mapped_column(Numeric(18, 6), nullable=True)
    currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
