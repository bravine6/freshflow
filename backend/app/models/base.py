"""Declarative base and shared mixins.

Per Step 6 S4: "Every tenant-owned primary key is (organisation_id, entity_id)", with
same-tenant composite foreign references, and the service derives tenant scope from
authenticated grants rather than trusting a caller-supplied organisation id. RLS
policies (see migration 0001) enforce the same boundary at the database layer using
current_setting('freshflow.organisation_id', true) — set per-request by the API, never
sent by the caller as a trusted parameter.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.sql import func


class Base(DeclarativeBase):
    pass


def uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


def org_fk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organisation.entity_id", ondelete="RESTRICT"),
        primary_key=True,
        nullable=False,
    )


class TenantEntity(Base):
    """Abstract base for every tenant-owned entity: composite (organisation_id, entity_id) PK."""

    __abstract__ = True

    # entity_id carries its own UNIQUE constraint (in addition to being half of the composite
    # PK below) purely so that single-column foreign keys elsewhere in the schema have a
    # unique target to reference — see the FK scope note at the top of app/models/identity.py.
    # It is safe because entity_id is a Python-side uuid4, not a database sequence.
    entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), default=uuid.uuid4, primary_key=True, unique=True)
    organisation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organisation.entity_id", ondelete="RESTRICT"), primary_key=True
    )
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
