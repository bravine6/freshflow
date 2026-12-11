"""Tests for app/services/receiving.py (pure DQ-018/waste/ReceivingStatus rules) and
app/api/routers/receiving.py (real GET-list + readiness-gated POST endpoints for
incoming_order_line/external_order_event/receipt_line/waste_event). Same conventions as
test_ordering_policy.py and test_masters_and_readiness.py: synthetic numeric fixtures for
pure-function correctness, real empty-list/RBAC/409 assertions against the live app.
"""
from __future__ import annotations

import pytest

from app.models.enums import ReceivingStatus
from app.services.receiving import (
    compute_waste_loss_value,
    derive_receiving_status,
    validate_receipt_quantities,
    validate_waste_event,
)

# ---- DQ-018: accepted + rejected == delivered ----


def test_receipt_quantities_accepts_a_balanced_split():
    validate_receipt_quantities(delivered_quantity=10, accepted_quantity=7, rejected_quantity=3)  # does not raise


def test_receipt_quantities_rejects_a_total_that_does_not_match_delivered():
    with pytest.raises(ValueError, match="DQ-018"):
        validate_receipt_quantities(delivered_quantity=10, accepted_quantity=7, rejected_quantity=1)  # 8 != 10


def test_receipt_quantities_never_lets_accepted_plus_rejected_exceed_delivered():
    with pytest.raises(ValueError, match="DQ-018"):
        validate_receipt_quantities(delivered_quantity=10, accepted_quantity=7, rejected_quantity=5)  # 12 != 10


@pytest.mark.parametrize("delivered,accepted,rejected", [(-1, 0, 0), (10, -1, 11), (10, 11, -1)])
def test_receipt_quantities_rejects_negative_values(delivered, accepted, rejected):
    with pytest.raises(ValueError, match=">= 0"):
        validate_receipt_quantities(delivered, accepted, rejected)


def test_receipt_quantities_tolerates_float_rounding_noise():
    # 0.1 + 0.2 != 0.3 bit-for-bit in IEEE-754 double precision -- must not false-positive.
    validate_receipt_quantities(delivered_quantity=0.3, accepted_quantity=0.1, rejected_quantity=0.2)


# ---- waste cost: missing is null, never fabricated to 0 ----


def test_waste_loss_value_is_quantity_times_cost_when_cost_is_known():
    assert compute_waste_loss_value(quantity=4, cost_amount=2.5) == 10.0


def test_waste_loss_value_is_null_not_zero_when_cost_is_unconfirmed():
    assert compute_waste_loss_value(quantity=4, cost_amount=None) is None


def test_waste_loss_value_rejects_negative_quantity():
    with pytest.raises(ValueError, match="quantity"):
        compute_waste_loss_value(quantity=-1, cost_amount=1.0)


@pytest.mark.parametrize("quantity", [0, -1])
def test_waste_event_requires_a_positive_quantity(quantity):
    if quantity <= 0:
        with pytest.raises(ValueError, match="positive quantity"):
            validate_waste_event(quantity)


def test_waste_event_accepts_a_positive_quantity():
    validate_waste_event(3.5)  # does not raise


# ---- ReceivingStatus derivation ----


def test_receiving_status_not_expected_when_nothing_is_confirmed():
    assert derive_receiving_status(confirmed_quantity=None, total_received_quantity=0, closed_short_at_is_set=False) == ReceivingStatus.NOT_EXPECTED


def test_receiving_status_awaiting_receipt_when_confirmed_but_nothing_arrived():
    assert derive_receiving_status(confirmed_quantity=100, total_received_quantity=0, closed_short_at_is_set=False) == ReceivingStatus.AWAITING_RECEIPT


def test_receiving_status_partially_received_when_short_and_still_open():
    assert derive_receiving_status(confirmed_quantity=100, total_received_quantity=40, closed_short_at_is_set=False) == ReceivingStatus.PARTIALLY_RECEIVED


def test_receiving_status_closed_short_requires_the_real_recorded_decision_not_just_a_shortfall():
    # Same quantities as the PARTIALLY_RECEIVED case above -- the only difference is
    # whether the explicit closed_short decision was actually recorded. A shortfall alone
    # is never silently treated as "closed short".
    assert derive_receiving_status(confirmed_quantity=100, total_received_quantity=40, closed_short_at_is_set=True) == ReceivingStatus.CLOSED_SHORT


def test_receiving_status_received_once_the_full_confirmed_quantity_arrived():
    assert derive_receiving_status(confirmed_quantity=100, total_received_quantity=100, closed_short_at_is_set=False) == ReceivingStatus.RECEIVED


def test_receiving_status_received_takes_priority_over_a_stale_closed_short_flag():
    # If the rest of the shipment later arrives after being marked closed_short, the real
    # total now meets the confirmed quantity -- RECEIVED, not a stale CLOSED_SHORT.
    assert derive_receiving_status(confirmed_quantity=100, total_received_quantity=100, closed_short_at_is_set=True) == ReceivingStatus.RECEIVED


def test_receiving_status_rejects_negative_total_received():
    with pytest.raises(ValueError, match="total_received_quantity"):
        derive_receiving_status(confirmed_quantity=10, total_received_quantity=-1, closed_short_at_is_set=False)


# ---- integration: real GET-list + readiness-gated POST endpoints ----

RECEIVING_LIST_PATHS = ["/api/incoming-order-lines", "/api/external-order-events", "/api/receipt-lines", "/api/waste-events"]


@pytest.mark.parametrize("path", RECEIVING_LIST_PATHS)
def test_receiving_list_endpoints_require_a_known_identity(client, unknown_headers, path):
    assert client.get(path, headers=unknown_headers).status_code == 401


@pytest.mark.parametrize("path", RECEIVING_LIST_PATHS)
def test_receiving_list_endpoints_are_honestly_empty_for_a_real_buyer(client, buyer_headers, path):
    resp = client.get(path, headers=buyer_headers)
    assert resp.status_code == 200
    assert resp.json() == []


@pytest.mark.parametrize("path", ["/api/receipt-lines", "/api/waste-events"])
def test_receiving_write_endpoints_are_409_blocked_with_real_named_preconditions(client, buyer_headers, path):
    resp = client.post(path, headers=buyer_headers, json={})
    assert resp.status_code == 409
    detail = resp.json()["detail"]
    assert detail["error"] == "r1_blocked"
    assert "retailer_recruited" in detail["unmet_preconditions"]
