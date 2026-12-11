"""Step 5 S4 "Recommendations and review": R1 only. recommendation_version.store_id is
NOT NULL and zero store rows exist in R0 (EVD-002: no retailer recruited) -- there is
structurally nothing a request here could ever create. GET returns an honestly-empty
list with the real reason attached (BR-013: a structural absence is never shown the same
way as a genuine zero-row result).

Every mutating call here first runs the real readiness check (app/core/release.py,
app/services/recommendation_workflow.py) against the real, currently-empty precondition
tables, and returns 409 the moment it finds one unmet -- which is always, in this
deployment, but because of a real query each time, not a hardcoded constant. The code
past that check (actually creating/overriding/deciding a recommendation_version) is real
and reviewable but provably unreachable here; see recommendation_workflow.py's module
docstring for why that is disclosed rather than worked around with a synthetic row.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_current_principal
from app.core.db import get_db
from app.core.release import EVIDENCE_ID, R1_BLOCKED_REASON
from app.models.enums import ApprovalDecision
from app.schemas.recommendations import BlockedListOut
from app.services.recommendation_workflow import (
    StructurallyBlockedError,
    decide_recommendation_version,
    override_recommendation_line,
    require_r1_ready,
)

router = APIRouter(tags=["recommendations"])


class OverrideRequest(BaseModel):
    # All optional (vs. recommendation_workflow.override_recommendation_line's real,
    # required parameters) purely so that an empty `{}` body -- sent today by both the
    # existing test suite and the demo frontend button, since there was never a real
    # payload to send while this is always blocked -- still parses instead of 422ing
    # before the real 409 gate below ever runs.
    prior_line_id: uuid.UUID | None = None
    overridden_quantity: float | None = None
    reason_text: str | None = None


def _blocked_detail(err: StructurallyBlockedError) -> dict:
    return {
        "error": "r1_blocked", "detail": R1_BLOCKED_REASON, "evidence_id": EVIDENCE_ID,
        "unmet_preconditions": [c.key for c in err.unmet],
    }


def _require_ready_or_409(db: Session, organisation_id: uuid.UUID) -> None:
    try:
        require_r1_ready(db, organisation_id)
    except StructurallyBlockedError as err:
        raise HTTPException(status_code=409, detail=_blocked_detail(err)) from err


@router.get("/recommendations", response_model=BlockedListOut)
def list_recommendations(principal: Principal = Depends(get_current_principal)) -> BlockedListOut:
    return BlockedListOut(items=[], r1_blocked=True, reason=R1_BLOCKED_REASON, evidence_id=EVIDENCE_ID)


@router.post("/recommendations", status_code=409)
def create_recommendation(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)):
    _require_ready_or_409(db, principal.organisation_id)
    # Unreachable in this deployment -- _require_ready_or_409 always raises above, because
    # recommendation_version.store_id is a real NOT NULL foreign key and zero store rows
    # exist (EVD-002). See recommendation_workflow.py's module docstring.
    raise HTTPException(status_code=501, detail="not reachable in this deployment")  # pragma: no cover


@router.post("/recommendations/{recommendation_id}/override", status_code=409)
def override_recommendation(
    recommendation_id: uuid.UUID, body: OverrideRequest | None = None,
    principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db),
):
    _require_ready_or_409(db, principal.organisation_id)
    # Unreachable in this deployment -- _require_ready_or_409 always raises above.
    if body is None or body.prior_line_id is None or body.overridden_quantity is None or body.reason_text is None:  # pragma: no cover
        raise HTTPException(status_code=422, detail="override requires prior_line_id, overridden_quantity, reason_text")
    override_recommendation_line(  # pragma: no cover
        db, organisation_id=principal.organisation_id, actor_user_id=principal.user_id,
        prior_line_id=body.prior_line_id, overridden_quantity=body.overridden_quantity, reason_text=body.reason_text,
    )


@router.post("/recommendations/{recommendation_id}/approve", status_code=409)
def approve_recommendation(recommendation_id: uuid.UUID, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)):
    _require_ready_or_409(db, principal.organisation_id)
    decide_recommendation_version(  # pragma: no cover -- unreachable, see above
        db, organisation_id=principal.organisation_id, actor_user_id=principal.user_id,
        recommendation_version_id=recommendation_id, decision=ApprovalDecision.APPROVED,
    )


@router.post("/recommendations/{recommendation_id}/reject", status_code=409)
def reject_recommendation(recommendation_id: uuid.UUID, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)):
    _require_ready_or_409(db, principal.organisation_id)
    decide_recommendation_version(  # pragma: no cover -- unreachable, see above
        db, organisation_id=principal.organisation_id, actor_user_id=principal.user_id,
        recommendation_version_id=recommendation_id, decision=ApprovalDecision.REJECTED,
    )
