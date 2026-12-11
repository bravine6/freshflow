"""Append-only audit helper for ENT-037 audit_record.

DQ-001 requires a denial to be audited, not just an allowed action, so this helper is
called on both paths. It never raises — a failure to audit must not itself become the
error the caller sees, but it also must never be silently skipped, so it logs loudly.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.models.purchasing_audit import AuditRecord

logger = logging.getLogger("freshflow.audit")


def record_audit(
    db: Session,
    *,
    organisation_id: uuid.UUID | None,
    actor_user_id: uuid.UUID | None,
    action_code: str,
    target_entity_type: str,
    target_entity_id: uuid.UUID | None,
    decision: str,
    store_id: uuid.UUID | None = None,
    before_state: dict[str, Any] | None = None,
    after_state: dict[str, Any] | None = None,
) -> None:
    if organisation_id is None:
        # Pre-authentication denial: nothing to scope to a tenant yet, so this cannot be
        # written under RLS. Log it instead of silently dropping it.
        logger.warning(
            "unscoped audit event (no organisation resolved yet): action=%s target=%s/%s decision=%s after=%s",
            action_code, target_entity_type, target_entity_id, decision, after_state,
        )
        return
    try:
        db.add(
            AuditRecord(
                organisation_id=organisation_id,
                store_id=store_id,
                actor_user_id=actor_user_id,
                action_code=action_code,
                target_entity_type=target_entity_type,
                target_entity_id=target_entity_id,
                decision=decision,
                before_state=before_state,
                after_state=after_state,
                occurred_at=datetime.now(timezone.utc),
            )
        )
        db.flush()
    except Exception:
        logger.exception("failed to write audit_record for action=%s target=%s/%s", action_code, target_entity_type, target_entity_id)
