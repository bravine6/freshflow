"""ERD-06 — Reviewed purchasing and audit (Step 6 S5/S8, ENT-032,033,034,035,036,037).

recommendation_version/line, approval, override, export_event are R1 (supervised) only —
zero rows expected until a retailer exists and G-05 is met. audit_record is R0/R1 and is
real from day one: every access/denial this build makes is appended here (see
app/core/audit.py), because DQ-001 requires rejected access to be audited, not just
allowed access.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import DateTime, Enum, ForeignKey, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import TenantEntity
from app.models.enums import ApprovalDecision, AuditDecision, OrderExportStatus, RecommendationReviewStatus


class RecommendationVersion(TenantEntity):
    """ENT-032 recommendation_version — one immutable proposed basket and its reviewed input
    revision. R1 only; disabled in R0 and purchasing disabled in shadow. FR-015, FR-016, FR-024."""

    __tablename__ = "recommendation_version"

    store_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("store.entity_id", ondelete="CASCADE"), nullable=False)
    forecast_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("forecast_run.entity_id", ondelete="SET NULL"), nullable=True)
    policy_setting_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("business_setting_version.entity_id", ondelete="SET NULL"), nullable=True
    )
    planning_revision: Mapped[int] = mapped_column(nullable=False, default=1)
    a0_delivery_date: Mapped[date | None] = mapped_column(nullable=True)
    a1_next_arrival_date: Mapped[date | None] = mapped_column(nullable=True)
    review_status: Mapped[RecommendationReviewStatus] = mapped_column(
        Enum(RecommendationReviewStatus, name="recommendation_review_status"),
        nullable=False,
        default=RecommendationReviewStatus.BLOCKED,
    )
    block_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class RecommendationLine(TenantEntity):
    """ENT-033 recommendation_line — one product/supplier line in one basket version. R1 only.
    FR-015, FR-016, FR-017. suggested_quantity NULL means blocked; 0 means a legitimate,
    reviewed zero order — the two are never conflated (BR-013)."""

    __tablename__ = "recommendation_line"

    recommendation_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("recommendation_version.entity_id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("product_master.entity_id", ondelete="CASCADE"), nullable=False)
    supplier_term_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("supplier_product_term.entity_id", ondelete="SET NULL"), nullable=True
    )
    base_conversion_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("unit_conversion.entity_id", ondelete="SET NULL"), nullable=True)
    order_unit: Mapped[str | None] = mapped_column(String(32), nullable=True)
    current_sellable_stock: Mapped[float | None] = mapped_column(Numeric(18, 6), nullable=True)
    incoming_receipts_qty: Mapped[float | None] = mapped_column(Numeric(18, 6), nullable=True)
    freshness_exclusions_qty: Mapped[float | None] = mapped_column(Numeric(18, 6), nullable=True)
    demand_p10: Mapped[float | None] = mapped_column(Numeric(18, 6), nullable=True)
    demand_p50: Mapped[float | None] = mapped_column(Numeric(18, 6), nullable=True)
    demand_p90: Mapped[float | None] = mapped_column(Numeric(18, 6), nullable=True)
    suggested_quantity: Mapped[float | None] = mapped_column(Numeric(18, 6), nullable=True)
    constraint_conflicts: Mapped[dict | None] = mapped_column(JSONB, nullable=True)


class Approval(TenantEntity):
    """ENT-034 approval — one authorised decision on one exact recommendation version. R1
    supervised only. FR-016, FR-018."""

    __tablename__ = "approval"

    recommendation_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("recommendation_version.entity_id", ondelete="CASCADE"), nullable=False
    )
    reviewer_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_account.entity_id", ondelete="RESTRICT"), nullable=False)
    grant_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("role_grant.entity_id", ondelete="SET NULL"), nullable=True)
    decision: Mapped[ApprovalDecision] = mapped_column(Enum(ApprovalDecision, name="approval_decision"), nullable=False)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    invalidated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    invalidation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class Override(TenantEntity):
    """ENT-035 override — one reasoned line change producing a new basket version. R1
    supervised only. FR-017, FR-016."""

    __tablename__ = "override"

    prior_line_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("recommendation_line.entity_id", ondelete="RESTRICT"), nullable=False)
    new_recommendation_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("recommendation_version.entity_id", ondelete="CASCADE"), nullable=False
    )
    actor_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_account.entity_id", ondelete="RESTRICT"), nullable=False)
    overridden_quantity: Mapped[float] = mapped_column(Numeric(18, 6), nullable=False)
    reason_text: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ExportEvent(TenantEntity):
    """ENT-036 export_event — one idempotent file-generation attempt for an exact approved
    version. R1 supervised only. FR-018, FR-024. Export remains distinct from supplier
    submission (that is external_order_event)."""

    __tablename__ = "export_event"

    recommendation_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("recommendation_version.entity_id", ondelete="CASCADE"), nullable=False
    )
    approval_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("approval.entity_id", ondelete="RESTRICT"), nullable=False)
    superseded_by_export_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("export_event.entity_id", ondelete="SET NULL"), nullable=True)
    retry_of_export_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("export_event.entity_id", ondelete="SET NULL"), nullable=True)
    status: Mapped[OrderExportStatus] = mapped_column(
        Enum(OrderExportStatus, name="order_export_status"), nullable=False, default=OrderExportStatus.NOT_EXPORTED
    )
    idempotency_key: Mapped[str] = mapped_column(String(300), nullable=False, unique=True)
    file_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    exported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AuditRecord(TenantEntity):
    """ENT-037 audit_record — one append-only action, denial or committed state transition.
    R0/R1. FR-022, FR-023, FR-024."""

    __tablename__ = "audit_record"

    store_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("store.entity_id", ondelete="SET NULL"), nullable=True)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.entity_id", ondelete="SET NULL"), nullable=True)
    action_code: Mapped[str] = mapped_column(String(100), nullable=False)
    target_entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target_entity_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    decision: Mapped[AuditDecision] = mapped_column(Enum(AuditDecision, name="audit_decision"), nullable=False)
    before_state: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    after_state: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
