"""Step 8 execution prompt: "Implement ... actual receiving/waste recording. ... Build
the defined failure/recovery states." Pure validation/derivation functions for ENT-023..
026 (incoming_order_line, external_order_event, receipt_line, waste_event), mirroring
ordering_policy.py's split: the actual rules are DB-free and unit-tested directly
(tests/test_receiving.py); the DB-aware orchestration that would apply them to real rows
lives in app/api/routers/receiving.py, gated the same way recommendations/exports are
(R1 is structurally blocked -- EVD-002).
"""
from __future__ import annotations

from app.models.enums import ReceivingStatus


def validate_receipt_quantities(delivered_quantity: float, accepted_quantity: float, rejected_quantity: float) -> None:
    """DQ-018: accepted + rejected MUST equal delivered -- never filled in from the
    originally ordered amount, and never allowed to silently drift from what was actually
    delivered."""
    for name, value in (("delivered_quantity", delivered_quantity), ("accepted_quantity", accepted_quantity), ("rejected_quantity", rejected_quantity)):
        if value < 0:
            raise ValueError(f"{name} must be >= 0")
    total = round(accepted_quantity + rejected_quantity, 9)
    if round(total, 9) != round(delivered_quantity, 9):
        raise ValueError(
            f"accepted_quantity ({accepted_quantity}) + rejected_quantity ({rejected_quantity}) = {total}, "
            f"which must equal delivered_quantity ({delivered_quantity}) -- DQ-018"
        )


def compute_waste_loss_value(quantity: float, cost_amount: float | None) -> float | None:
    """A waste event's cost is frequently unconfirmed. An unconfirmed cost leaves the
    loss value null -- it is never fabricated to 0, which would understate real loss, nor
    to some assumed average, which would overstate a specific one."""
    if quantity < 0:
        raise ValueError("quantity must be >= 0")
    if cost_amount is None:
        return None
    return quantity * cost_amount


def validate_waste_event(quantity: float) -> None:
    if quantity <= 0:
        raise ValueError("a waste event must record a positive quantity")


def derive_receiving_status(
    confirmed_quantity: float | None, total_received_quantity: float, closed_short_at_is_set: bool
) -> ReceivingStatus:
    """Derives the canonical Receiving status from real quantities, with one exception:
    CLOSED_SHORT is never inferred from numbers alone (a shipment that is merely late and
    one that the buyer has decided to stop waiting for look identical in the quantities
    so far) -- it only applies once that real human decision has actually been recorded
    (see IncomingOrderLine.closed_short_at)."""
    if total_received_quantity < 0:
        raise ValueError("total_received_quantity must be >= 0")
    if confirmed_quantity is None:
        return ReceivingStatus.NOT_EXPECTED
    if total_received_quantity <= 0:
        return ReceivingStatus.AWAITING_RECEIPT
    if total_received_quantity < confirmed_quantity:
        return ReceivingStatus.CLOSED_SHORT if closed_short_at_is_set else ReceivingStatus.PARTIALLY_RECEIVED
    return ReceivingStatus.RECEIVED
