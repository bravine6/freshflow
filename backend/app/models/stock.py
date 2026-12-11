"""ERD-03 — Stock, freshness and reconciliation (Step 6 S5/S6/S7, ENT-018,019,020,021,022).

All R1 only; zero rows expected until a retailer exists. Column choices follow the prose
rules in Step 6 S6-S7 (single exclusion union, reconciliation formula, package-date vs
policy-estimate distinction) even though no row will be inserted here in this build.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import TenantEntity
from app.models.enums import MovementType, StockReconciliationStatus


class StockLot(TenantEntity):
    """ENT-018 stock_lot — one actual lot or documented freshness group. R1 only. FR-007, FR-015, FR-020."""

    __tablename__ = "stock_lot"

    store_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("store.entity_id", ondelete="CASCADE"), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("product_master.entity_id", ondelete="CASCADE"), nullable=False)
    # stock_lot <-> receipt_line is a genuine FK cycle (a lot may cite the receipt that
    # created it; a receipt line cites the lot it fed). use_alter breaks the cycle for DDL
    # purposes only.
    receipt_line_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(
            "receipt_line.entity_id",
            ondelete="SET NULL",
            use_alter=True,
            name="fk_stock_lot_receipt_line_id",
        ),
        nullable=True,
    )
    observed_date_boundary_setting_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("business_setting_version.entity_id", ondelete="SET NULL"), nullable=True
    )
    freshness_policy_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("business_setting_version.entity_id", ondelete="SET NULL"), nullable=True
    )
    # Step 6 S6: an observed package date is distinct from a policy-estimated expiry; a policy
    # cannot overwrite a package date or claim a date was observed.
    package_date: Mapped[date | None] = mapped_column(nullable=True)
    package_date_meaning: Mapped[str | None] = mapped_column(String(100), nullable=True)
    policy_estimated_expiry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    quantity_on_hand: Mapped[float] = mapped_column(Numeric(18, 6), nullable=False, default=0)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)


class StockAllocation(TenantEntity):
    """ENT-019 stock_allocation — one evidenced disjoint segment of a lot. R1 only. FR-007, FR-015."""

    __tablename__ = "stock_allocation"

    lot_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stock_lot.entity_id", ondelete="CASCADE"), nullable=False)
    segment_quantity: Mapped[float] = mapped_column(Numeric(18, 6), nullable=False)
    is_reserved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_quality_hold: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    usability_boundary_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    effective_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class InventoryMovement(TenantEntity):
    """ENT-020 inventory_movement — one authorised signed physical ledger posting. R1 only.
    FR-007, FR-020, FR-021."""

    __tablename__ = "inventory_movement"

    store_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("store.entity_id", ondelete="CASCADE"), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("product_master.entity_id", ondelete="CASCADE"), nullable=False)
    lot_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("stock_lot.entity_id", ondelete="SET NULL"), nullable=True)
    authorised_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.entity_id", ondelete="SET NULL"), nullable=True)
    reverses_movement_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("inventory_movement.entity_id", ondelete="SET NULL"), nullable=True)
    movement_type: Mapped[MovementType] = mapped_column(Enum(MovementType, name="movement_type"), nullable=False)
    signed_quantity: Mapped[float] = mapped_column(Numeric(18, 6), nullable=False)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class InventoryCount(TenantEntity):
    """ENT-021 inventory_count — one actual count. R1 only. FR-007, FR-021."""

    __tablename__ = "inventory_count"

    store_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("store.entity_id", ondelete="CASCADE"), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("product_master.entity_id", ondelete="CASCADE"), nullable=False)
    lot_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("stock_lot.entity_id", ondelete="SET NULL"), nullable=True)
    counted_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.entity_id", ondelete="SET NULL"), nullable=True)
    recount_of_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("inventory_count.entity_id", ondelete="SET NULL"), nullable=True)
    counted_quantity: Mapped[float] = mapped_column(Numeric(18, 6), nullable=False)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    counted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class StockReconciliation(TenantEntity):
    """ENT-022 stock_reconciliation — one comparison for two agreed inventory anchors. R1 only.
    FR-007, FR-024. Formula per Step 6 S7:
    expected_closing = prior_stock + receipts + restockable_returns + transfers_in
                        - sales - waste - supplier_returns - transfers_out + signed_adjustments;
    residual = observed - expected. Never auto-posted as a correction (DQ-011)."""

    __tablename__ = "stock_reconciliation"

    store_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("store.entity_id", ondelete="CASCADE"), nullable=False)
    opening_count_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("inventory_count.entity_id", ondelete="RESTRICT"), nullable=False)
    closing_count_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("inventory_count.entity_id", ondelete="RESTRICT"), nullable=False)
    tolerance_setting_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("business_setting_version.entity_id", ondelete="SET NULL"), nullable=True
    )  # DEC-005, unconfirmed
    expected_closing_stock: Mapped[float | None] = mapped_column(Numeric(18, 6), nullable=True)
    observed_closing_stock: Mapped[float | None] = mapped_column(Numeric(18, 6), nullable=True)
    residual_quantity: Mapped[float | None] = mapped_column(Numeric(18, 6), nullable=True)
    status: Mapped[StockReconciliationStatus] = mapped_column(
        Enum(StockReconciliationStatus, name="stock_reconciliation_status"),
        nullable=False,
        default=StockReconciliationStatus.UNRECONCILED,
    )
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
