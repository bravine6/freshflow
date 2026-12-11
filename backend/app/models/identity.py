"""ERD-01 — Identity and source lineage (Step 6 S5, ENT-001,003,004,005,006,007,008,009,015).

Scope note on foreign keys: the spec's composite (organisation_id, entity_id) primary-key
convention is implemented literally as the primary key on every table. Child-to-parent
foreign keys below reference the parent's `entity_id` alone (globally unique UUID4) rather
than re-declaring the composite pair on every relationship, to keep the first migration
tractable. Row-level security (migration 0001) still enforces the tenant boundary via each
row's own `organisation_id` column, independent of how the FK is declared. A composite FK
(organisation_id, parent_id) -> (organisation_id, entity_id) is a disclosed hardening gap,
not a silently dropped requirement — see docs/OPERATING_INSTRUCTIONS.md "Known gaps".
"""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Enum, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TenantEntity
from app.models.enums import ImportProcessingStatus, ImportQualityStatus, RetrievalStatus, RoleCode


class Organisation(Base):
    """ENT-001 organisation — one authorised workspace/tenant. R0/R1. FR-001, FR-023."""

    __tablename__ = "organisation"

    entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class UserAccount(TenantEntity):
    """ENT-003 user_account — one authenticated principal in one tenant. R0/R1. FR-022, FR-023."""

    __tablename__ = "user_account"

    # No OIDC provider has been selected (ADR open in Step 5). external_subject is left
    # nullable so a real provider's subject claim can be attached later without a schema
    # change; this build's dev login (see app/core/security.py) does not populate it.
    external_subject: Mapped[str | None] = mapped_column(String(300), nullable=True, unique=True)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class RoleGrant(TenantEntity):
    """ENT-004 role_grant — one effective role/resource grant. R0/R1. FR-023, FR-016."""

    __tablename__ = "role_grant"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_account.entity_id", ondelete="CASCADE"), nullable=False)
    role: Mapped[RoleCode] = mapped_column(Enum(RoleCode, name="role_code"), nullable=False)
    source_dataset_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("source_dataset.entity_id", ondelete="SET NULL"), nullable=True
    )
    store_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("store.entity_id", ondelete="SET NULL"), nullable=True)
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SourceDataset(TenantEntity):
    """ENT-005 source_dataset — one pinned source release or authorised retailer export contract.
    R0/R1. FR-001, FR-003."""

    __tablename__ = "source_dataset"

    namespace: Mapped[str] = mapped_column(String(300), nullable=False)  # e.g. "Dingdong-Inc/FreshRetailNet-50K"
    license: Mapped[str] = mapped_column(String(100), nullable=False)
    pinned_revision: Mapped[str] = mapped_column(String(64), nullable=False)
    publisher_url: Mapped[str] = mapped_column(Text, nullable=False)
    registered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class SourceFile(TenantEntity):
    """ENT-006 source_file — one immutable file under a pinned source. R0/R1. FR-001, FR-002, FR-022."""

    __tablename__ = "source_file"

    source_dataset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("source_dataset.entity_id", ondelete="RESTRICT"), nullable=False)
    filename: Mapped[str] = mapped_column(String(300), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    byte_count: Mapped[int] = mapped_column(Numeric(20, 0), nullable=False)
    row_count_published: Mapped[int] = mapped_column(Numeric(20, 0), nullable=False)
    retrieval_status: Mapped[RetrievalStatus] = mapped_column(
        Enum(RetrievalStatus, name="retrieval_status"), nullable=False, default=RetrievalStatus.NOT_RETRIEVED
    )
    retrieved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    retrieval_failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = ({"comment": "Real published metadata may be registered before bytes are retrieved."},)


class ImportBatch(TenantEntity):
    """ENT-007 import_batch — one file-processing attempt. R0/R1. FR-002, FR-005, FR-006."""

    __tablename__ = "import_batch"

    source_file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("source_file.entity_id", ondelete="RESTRICT"), nullable=False)
    retry_of_batch_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("import_batch.entity_id", ondelete="SET NULL"), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(300), nullable=False, unique=True)
    status: Mapped[ImportProcessingStatus] = mapped_column(
        Enum(ImportProcessingStatus, name="import_processing_status"), nullable=False, default=ImportProcessingStatus.QUEUED
    )
    quality_status: Mapped[ImportQualityStatus] = mapped_column(
        Enum(ImportQualityStatus, name="import_quality_status"), nullable=False, default=ImportQualityStatus.NOT_ASSESSED
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    total_source_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    accepted_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rejected_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duplicate_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class ImportRejection(TenantEntity):
    """ENT-008 import_rejection — one excluded/conflicted source record per batch. R0/R1. FR-006, FR-005."""

    __tablename__ = "import_rejection"

    import_batch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("import_batch.entity_id", ondelete="CASCADE"), nullable=False)
    source_row_locator: Mapped[str] = mapped_column(String(300), nullable=False)
    reason_code: Mapped[str] = mapped_column(String(100), nullable=False)
    reason_detail: Mapped[str] = mapped_column(Text, nullable=False)
    raw_payload: Mapped[dict] = mapped_column(JSONB, nullable=False)


class Series(TenantEntity):
    """ENT-009 series — one namespaced observed store-product series. R0/R1. FR-003, FR-009, FR-011."""

    __tablename__ = "series"

    source_dataset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("source_dataset.entity_id", ondelete="RESTRICT"), nullable=False)
    store_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("store.entity_id", ondelete="SET NULL"), nullable=True)
    product_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("product_master.entity_id", ondelete="SET NULL"), nullable=True)
    encoded_store_ref: Mapped[str] = mapped_column(String(100), nullable=False)  # research key, e.g. "store0"
    encoded_product_ref: Mapped[str] = mapped_column(String(100), nullable=False)  # e.g. "product38"
    first_observed_date: Mapped[date] = mapped_column(Date, nullable=False)
    last_observed_date: Mapped[date] = mapped_column(Date, nullable=False)

    __table_args__ = (
        {"comment": "An encoded store/product pair is a research-series key, not an operational store/product FK (Step 6 S3)."},
    )


class TransformationVersion(TenantEntity):
    """ENT-015 transformation_version — one declared reversible numeric transformation. R0/R1.
    FR-003, FR-004, FR-010."""

    __tablename__ = "transformation_version"

    source_dataset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("source_dataset.entity_id", ondelete="RESTRICT"), nullable=False)
    reviewed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.entity_id", ondelete="SET NULL"), nullable=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    coefficient_a: Mapped[float | None] = mapped_column(Numeric(30, 15), nullable=True)
    coefficient_b: Mapped[float | None] = mapped_column(Numeric(30, 15), nullable=True)
    inverse_available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    fit_cutoff: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str] = mapped_column(Text, nullable=False)
