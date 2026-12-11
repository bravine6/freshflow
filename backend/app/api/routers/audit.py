"""Read-only view over audit_record (ENT-037). Admin-only: this is the append-only
ledger of every allowed/denied action, not a business report."""
from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Principal, clamp_limit
from app.core.db import get_db
from app.models.enums import AuditDecision, RoleCode
from app.models.purchasing_audit import AuditRecord
from app.core.security import get_current_principal

router = APIRouter(tags=["audit"])


class AuditRecordOut(BaseModel):
    entity_id: uuid.UUID
    actor_user_id: uuid.UUID | None
    action_code: str
    target_entity_type: str
    target_entity_id: uuid.UUID | None
    decision: AuditDecision
    occurred_at: datetime

    class Config:
        from_attributes = True


def require_admin(principal: Principal = Depends(get_current_principal)) -> Principal:
    if principal.role != RoleCode.ADMIN:
        raise HTTPException(status_code=403, detail="audit_record is restricted to the Admin role.")
    return principal


@router.get("/audit-records", response_model=list[AuditRecordOut])
def list_audit_records(
    limit: int = 50, offset: int = 0,
    principal: Principal = Depends(require_admin), db: Session = Depends(get_db),
) -> list[AuditRecordOut]:
    rows = db.execute(
        select(AuditRecord).where(AuditRecord.organisation_id == principal.organisation_id)
        .order_by(AuditRecord.occurred_at.desc()).limit(clamp_limit(limit)).offset(offset)
    ).scalars().all()
    return [AuditRecordOut.model_validate(r) for r in rows]
