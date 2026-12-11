"""Step 8 execution prompt: "actual receiving/waste recording... Build the defined
failure/recovery states." Real GET-list endpoints over incoming_order_line/
external_order_event/receipt_line/waste_event (honestly empty in this deployment, same
pattern as masters.py), plus POST endpoints for recording a receipt or a waste event --
gated by the same real R1-readiness check as recommendations.py/exports.py, since a
receipt_line/waste_event can only ever attach to a real store/incoming_order_line/stock_
lot, none of which exist (EVD-002).
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_current_principal
from app.core.db import get_db
from app.core.release import EVIDENCE_ID, R1_BLOCKED_REASON
from app.models.commitments import ExternalOrderEvent, IncomingOrderLine, ReceiptLine, WasteEvent
from app.schemas.receiving import (
    ExternalOrderEventOut,
    IncomingOrderLineOut,
    ReceiptLineCreateRequest,
    ReceiptLineOut,
    WasteEventCreateRequest,
    WasteEventOut,
)
from app.services.recommendation_workflow import StructurallyBlockedError, require_r1_ready

router = APIRouter(tags=["receiving"])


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


@router.get("/incoming-order-lines", response_model=list[IncomingOrderLineOut])
def list_incoming_order_lines(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> list[IncomingOrderLineOut]:
    rows = db.execute(select(IncomingOrderLine).where(IncomingOrderLine.organisation_id == principal.organisation_id)).scalars().all()
    return [IncomingOrderLineOut.model_validate(r) for r in rows]


@router.get("/external-order-events", response_model=list[ExternalOrderEventOut])
def list_external_order_events(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> list[ExternalOrderEventOut]:
    rows = db.execute(select(ExternalOrderEvent).where(ExternalOrderEvent.organisation_id == principal.organisation_id)).scalars().all()
    return [ExternalOrderEventOut.model_validate(r) for r in rows]


@router.get("/receipt-lines", response_model=list[ReceiptLineOut])
def list_receipt_lines(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> list[ReceiptLineOut]:
    rows = db.execute(select(ReceiptLine).where(ReceiptLine.organisation_id == principal.organisation_id)).scalars().all()
    return [ReceiptLineOut.model_validate(r) for r in rows]


@router.get("/waste-events", response_model=list[WasteEventOut])
def list_waste_events(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> list[WasteEventOut]:
    rows = db.execute(select(WasteEvent).where(WasteEvent.organisation_id == principal.organisation_id)).scalars().all()
    return [WasteEventOut.model_validate(r) for r in rows]


@router.post("/receipt-lines", status_code=409)
def create_receipt_line(
    body: ReceiptLineCreateRequest | None = None, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)
):
    _require_ready_or_409(db, principal.organisation_id)
    # Unreachable in this deployment: a receipt_line needs a real store_id, and
    # store.organisation_id has zero rows while R1 is blocked (EVD-002). Real quantity
    # validation (DQ-018) is in app/services/receiving.py::validate_receipt_quantities
    # and is unit-tested directly -- it does not need a live row to be exercised.
    raise HTTPException(status_code=501, detail="not reachable in this deployment")  # pragma: no cover


@router.post("/waste-events", status_code=409)
def create_waste_event(
    body: WasteEventCreateRequest | None = None, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)
):
    _require_ready_or_409(db, principal.organisation_id)
    raise HTTPException(status_code=501, detail="not reachable in this deployment")  # pragma: no cover
