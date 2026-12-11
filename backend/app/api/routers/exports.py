"""Step 5 S4 "Exports and history": R1 supervised only. export_event requires an
approval, which requires a recommendation_version, which requires a store -- none exist
in R0. Same real-readiness-gate pattern as recommendations.py: every mutating call checks
the real, currently-empty precondition tables (app/core/release.py) before doing
anything else, rather than assuming the block via a hardcoded constant.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_current_principal
from app.core.db import get_db
from app.core.release import EVIDENCE_ID, R1_BLOCKED_REASON
from app.schemas.recommendations import BlockedListOut
from app.services.recommendation_workflow import StructurallyBlockedError, export_recommendation_version, require_r1_ready

router = APIRouter(tags=["exports"])


class ExportRequest(BaseModel):
    # Optional for the same reason as recommendations.py's OverrideRequest: an empty `{}`
    # body must still parse so the real 409 gate below runs instead of a 422.
    recommendation_version_id: uuid.UUID | None = None
    approval_id: uuid.UUID | None = None


@router.get("/exports", response_model=BlockedListOut)
def list_exports(principal: Principal = Depends(get_current_principal)) -> BlockedListOut:
    return BlockedListOut(items=[], r1_blocked=True, reason=R1_BLOCKED_REASON, evidence_id=EVIDENCE_ID)


@router.post("/exports", status_code=409)
def create_export(body: ExportRequest | None = None, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)):
    try:
        require_r1_ready(db, principal.organisation_id)
    except StructurallyBlockedError as err:
        raise HTTPException(
            status_code=409,
            detail={
                "error": "r1_blocked", "detail": R1_BLOCKED_REASON, "evidence_id": EVIDENCE_ID,
                "unmet_preconditions": [c.key for c in err.unmet],
            },
        ) from err
    # Unreachable in this deployment -- see require_r1_ready and
    # recommendation_workflow.py's module docstring.
    if body is None or body.recommendation_version_id is None or body.approval_id is None:  # pragma: no cover
        raise HTTPException(status_code=422, detail="export requires recommendation_version_id, approval_id")
    export_recommendation_version(  # pragma: no cover
        db, organisation_id=principal.organisation_id, recommendation_version_id=body.recommendation_version_id,
        approval_id=body.approval_id,
    )
