"""ERD-02 — Retailer masters and settings (Step 6 S5, ENT-002,010,011,012,013,014,027).

Every table here is R1-only per the entity catalogue. They are created so the schema is
real and complete, but no retailer has been recruited (EVD-002), so these tables are
expected to hold zero rows for the lifetime of this build. That is the correct expression
of "structurally blocked", not a gap in the migration.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import DateTime, ForeignKey, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import TenantEntity


class Store(TenantEntity):
    """ENT-002 store — one actual retailer store. R1 only. FR-008, FR-014, FR-023."""

    __tablename__ = "store"

    # store <-> business_setting_version is a genuine FK cycle (settings belong to a store;
    # a store points at its current calendar setting). use_alter breaks the cycle for DDL
    # purposes only — it does not change the logical relationship.
    calendar_setting_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(
            "business_setting_version.entity_id",
            ondelete="SET NULL",
            use_alter=True,
            name="fk_store_calendar_setting_id",
        ),
        nullable=True,
    )
    external_store_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    timezone: Mapped[str | None] = mapped_column(String(64), nullable=True)


class ProductMaster(TenantEntity):
    """ENT-010 product_master — one effective retailer product definition. R1 only. FR-004, FR-008."""

    __tablename__ = "product_master"

    confirmed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.entity_id", ondelete="SET NULL"), nullable=True)
    external_product_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    base_unit: Mapped[str | None] = mapped_column(String(32), nullable=True)
    dimension: Mapped[str | None] = mapped_column(String(32), nullable=True)  # e.g. "mass", "count", "volume"


class Supplier(TenantEntity):
    """ENT-012 supplier — one actual retailer supplier. R1 only. FR-008, FR-019."""

    __tablename__ = "supplier"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    contact_ref: Mapped[str | None] = mapped_column(Text, nullable=True)


class UnitConversion(TenantEntity):
    """ENT-011 unit_conversion — one approved effective product/unit conversion. R1 only. FR-004, FR-008."""

    __tablename__ = "unit_conversion"

    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("product_master.entity_id", ondelete="CASCADE"), nullable=False)
    # unit_conversion <-> receipt_line is a genuine FK cycle (a conversion may cite the
    # receipt that confirmed it; a receipt line cites its conversion). use_alter breaks the
    # cycle for DDL purposes only.
    receipt_line_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(
            "receipt_line.entity_id",
            ondelete="SET NULL",
            use_alter=True,
            name="fk_unit_conversion_receipt_line_id",
        ),
        nullable=True,
    )
    confirmed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.entity_id", ondelete="SET NULL"), nullable=True)
    source_unit: Mapped[str] = mapped_column(String(32), nullable=False)
    base_unit: Mapped[str] = mapped_column(String(32), nullable=False)
    order_unit: Mapped[str] = mapped_column(String(32), nullable=False)
    coefficient: Mapped[float] = mapped_column(Numeric(30, 15), nullable=False)
    effective_from: Mapped[date] = mapped_column(nullable=False)
    effective_until: Mapped[date | None] = mapped_column(nullable=True)


class SupplierProductTerm(TenantEntity):
    """ENT-013 supplier_product_term — one effective supplier-product-store agreement. R1 only.
    FR-008, FR-015."""

    __tablename__ = "supplier_product_term"

    store_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("store.entity_id", ondelete="CASCADE"), nullable=False)
    supplier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("supplier.entity_id", ondelete="CASCADE"), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("product_master.entity_id", ondelete="CASCADE"), nullable=False)
    conversion_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("unit_conversion.entity_id", ondelete="SET NULL"), nullable=True)
    pack_size: Mapped[float | None] = mapped_column(Numeric(18, 6), nullable=True)
    minimum_order_qty: Mapped[float | None] = mapped_column(Numeric(18, 6), nullable=True)
    lead_time_days: Mapped[int | None] = mapped_column(nullable=True)
    cutoff_time: Mapped[str | None] = mapped_column(String(8), nullable=True)  # "HH:MM" local to the store
    currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    price: Mapped[float | None] = mapped_column(Numeric(18, 6), nullable=True)
    effective_from: Mapped[date] = mapped_column(nullable=False)
    effective_until: Mapped[date | None] = mapped_column(nullable=True)


class BusinessSettingVersion(TenantEntity):
    """ENT-014 business_setting_version — one version of an evidenced store/source policy.
    R0 limited research settings; R1 settings pending. FR-007, FR-008, FR-015, FR-024."""

    __tablename__ = "business_setting_version"

    store_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("store.entity_id", ondelete="CASCADE"), nullable=True)
    approved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.entity_id", ondelete="SET NULL"), nullable=True)
    setting_kind: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    effective_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_draft: Mapped[bool] = mapped_column(nullable=False, default=True)


class PlannedPromotion(TenantEntity):
    """ENT-027 planned_promotion — one version of a real plan for a product/store period. R1
    only; public discount retained as observed context. FR-009, FR-010, FR-024."""

    __tablename__ = "planned_promotion"

    store_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("store.entity_id", ondelete="CASCADE"), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("product_master.entity_id", ondelete="CASCADE"), nullable=False)
    planned_issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    period_start: Mapped[date] = mapped_column(nullable=False)
    period_end: Mapped[date] = mapped_column(nullable=False)
    mechanic: Mapped[str | None] = mapped_column(String(200), nullable=True)
