from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_current_principal
from app.core.db import get_db
from app.core.release import EVIDENCE_ID, RELEASE_MODE, R1_BLOCKED_REASON, compute_r1_readiness

router = APIRouter(prefix="/platform", tags=["platform"])


class ReadinessCheckOut(BaseModel):
    key: str
    label: str
    met: bool
    real_count: int | None
    owner: str
    note: str


class ReleaseStatusOut(BaseModel):
    release_mode: str
    r1_blocked: bool
    r1_blocked_reason: str
    evidence_id: str
    stores_provisioned: int  # kept for existing callers (AppShell's ReleaseBadge); mirrors readiness[1].real_count
    readiness: list[ReadinessCheckOut]


@router.get("/release-status", response_model=ReleaseStatusOut)
def release_status(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> ReleaseStatusOut:
    checks = compute_r1_readiness(db, principal.organisation_id)
    store_check = next(c for c in checks if c.key == "store_provisioned")
    return ReleaseStatusOut(
        release_mode=RELEASE_MODE, r1_blocked=True, r1_blocked_reason=R1_BLOCKED_REASON,
        evidence_id=EVIDENCE_ID, stores_provisioned=store_check.real_count or 0,
        readiness=[ReadinessCheckOut(**vars(c)) for c in checks],
    )
