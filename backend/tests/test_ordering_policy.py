"""Unit tests for app/services/ordering_policy.py -- the pure FEFO/case-pack/budget
functions Step 8 explicitly calls for. These are synthetic numeric fixtures by
construction (there is no real retailer stock to test an algorithm against -- EVD-002);
what they verify is that the ALGORITHM is correct, never a claim about real business
activity. Every example below is hand-computed in the accompanying comment, not just
asserted against whatever the code happens to produce.
"""
from __future__ import annotations

from datetime import date

import pytest

from app.services.ordering_policy import (
    CasePackResult,
    OrderLineCost,
    StockLotSnapshot,
    check_budget_and_capacity_feasibility,
    project_fefo_availability,
    round_to_case_pack,
)

# ---- FEFO projection ----


def test_fefo_single_lot_no_expiry_boundary_known():
    # 100 on hand, 10/day for 7 days (Jan1..Jan7) = 70 consumed, 30 left at the Jan8 horizon.
    lots = [StockLotSnapshot("A", 100.0, None)]
    result = project_fefo_availability(lots, daily_demand=10, as_of=date(2026, 1, 1), horizon_end=date(2026, 1, 8))
    assert result.consumed_by_demand == 70
    assert result.usable_at_horizon == 30
    assert result.expired_unconsumed == 0
    assert result.unmet_demand == 0
    assert result.lots_drawn_from == ["A"]


def test_fefo_draws_soonest_expiring_lot_first_and_tracks_the_loss_when_it_expires_unconsumed():
    # Lot A (50 units) expires 2026-01-03; lot B (50 units) expires 2026-01-10. FEFO order
    # draws A before B. 10/day for 7 days (Jan1..Jan7), horizon = Jan8.
    # Hand-computed day by day:
    #   Jan1: draw 10 from A (50->40)
    #   Jan2: draw 10 from A (40->30)
    #   Jan3: draw 10 from A (30->20)              [A's boundary is Jan3 -- still usable ON Jan3]
    #   Jan4: A's boundary (Jan3) < Jan4 -> the remaining 20 in A expires unconsumed;
    #         draw 10 from B instead (50->40)
    #   Jan5: draw 10 from B (40->30)
    #   Jan6: draw 10 from B (30->20)
    #   Jan7: draw 10 from B (20->10)
    # Horizon Jan8: B's boundary (Jan10) is not < Jan8, so the remaining 10 in B is still usable.
    lots = [
        StockLotSnapshot("B", 50.0, date(2026, 1, 10)),
        StockLotSnapshot("A", 50.0, date(2026, 1, 3)),
    ]
    result = project_fefo_availability(lots, daily_demand=10, as_of=date(2026, 1, 1), horizon_end=date(2026, 1, 8))
    assert result.consumed_by_demand == 70
    assert result.expired_unconsumed == 20
    assert result.usable_at_horizon == 10
    assert result.unmet_demand == 0
    assert result.lots_drawn_from == ["A", "B"]
    # Mass balance: nothing is invented or silently lost.
    assert result.consumed_by_demand + result.expired_unconsumed + result.usable_at_horizon == 100


def test_fefo_reports_unmet_demand_rather_than_inventing_stock_to_cover_it():
    # Only 15 on hand; demand is 10/day for 3 days (30 total demanded). The function must
    # report the shortfall, never fabricate stock to make the numbers balance.
    lots = [StockLotSnapshot("A", 15.0, None)]
    result = project_fefo_availability(lots, daily_demand=10, as_of=date(2026, 1, 1), horizon_end=date(2026, 1, 4))
    assert result.consumed_by_demand == 15
    assert result.usable_at_horizon == 0
    assert result.expired_unconsumed == 0
    assert result.unmet_demand == 15  # day2 short by 5, day3 short by 10


def test_fefo_an_already_fully_expired_lot_as_of_the_start_date_never_gets_drawn_from():
    lots = [StockLotSnapshot("stale", 40.0, date(2025, 12, 1)), StockLotSnapshot("fresh", 40.0, None)]
    result = project_fefo_availability(lots, daily_demand=10, as_of=date(2026, 1, 1), horizon_end=date(2026, 1, 3))
    assert "stale" not in result.lots_drawn_from
    assert result.expired_unconsumed == 40
    assert result.consumed_by_demand == 20  # 2 days * 10, entirely from "fresh"


@pytest.mark.parametrize(
    "daily_demand,horizon_end,exc_match",
    [(-1, date(2026, 1, 2), "daily_demand"), (10, date(2025, 12, 31), "horizon_end")],
)
def test_fefo_rejects_nonsensical_inputs_rather_than_silently_coercing_them(daily_demand, horizon_end, exc_match):
    with pytest.raises(ValueError, match=exc_match):
        project_fefo_availability([StockLotSnapshot("A", 10.0, None)], daily_demand, date(2026, 1, 1), horizon_end)


# ---- case-pack / minimum-order rounding ----


def test_case_pack_rounds_up_to_the_nearest_whole_pack():
    assert round_to_case_pack(23, pack_size=10, minimum_order_qty=None) == CasePackResult(30.0, 3, False)


def test_case_pack_a_genuine_zero_order_stays_zero_even_with_a_minimum_set():
    # BR-013: a reviewed, legitimate zero order is never forced up to a supplier minimum --
    # the minimum only applies once there is a real amount to order at all.
    assert round_to_case_pack(0, pack_size=10, minimum_order_qty=50) == CasePackResult(0.0, 0, False)


def test_case_pack_raises_to_the_supplier_minimum_when_the_rounded_amount_is_still_below_it():
    # raw=3 -> 1 pack of 10 = 10, which is below the minimum of 50 -> raised to 5 packs = 50.
    result = round_to_case_pack(3, pack_size=10, minimum_order_qty=50)
    assert result == CasePackResult(50.0, 5, True)


def test_case_pack_floating_point_division_does_not_overshoot_an_exact_multiple():
    # 2.1 / 0.3 == 7.000000000000001 in IEEE-754 double precision -- naive math.ceil on
    # that raw division would wrongly round up to 8 packs. Verified: 7 * 0.3 == 2.1 exactly.
    assert 2.1 / 0.3 != 7.0, "this test's premise (float division overshoots) no longer holds on this platform"
    result = round_to_case_pack(2.1, pack_size=0.3, minimum_order_qty=None)
    assert result.pack_count == 7
    assert result.ordered_quantity == pytest.approx(2.1)


@pytest.mark.parametrize("pack_size,raw", [(0, 10), (-1, 10)])
def test_case_pack_rejects_a_non_positive_pack_size(pack_size, raw):
    with pytest.raises(ValueError, match="pack_size"):
        round_to_case_pack(raw, pack_size=pack_size, minimum_order_qty=None)


def test_case_pack_rejects_negative_raw_quantity():
    with pytest.raises(ValueError, match="raw_quantity"):
        round_to_case_pack(-5, pack_size=10, minimum_order_qty=None)


# ---- budget / capacity feasibility ----


def test_feasibility_reports_over_budget_with_the_real_overage_amount():
    lines = [OrderLineCost("line-1", quantity=10, unit_price=5.0), OrderLineCost("line-2", quantity=4, unit_price=2.5)]
    # total_cost = 10*5 + 4*2.5 = 60.0
    report = check_budget_and_capacity_feasibility(lines, budget_limit=50.0, capacity_limit=None)
    assert report.total_cost == 60.0
    assert report.over_budget is True
    assert report.budget_overage == pytest.approx(10.0)
    assert report.unpriced_lines == []


def test_feasibility_never_treats_an_unconfirmed_price_as_zero():
    lines = [OrderLineCost("line-1", quantity=10, unit_price=5.0), OrderLineCost("line-2", quantity=4, unit_price=None)]
    report = check_budget_and_capacity_feasibility(lines, budget_limit=1000.0, capacity_limit=None)
    assert report.total_cost is None  # not 50.0 (which would silently treat line-2 as free)
    assert report.over_budget is False  # cannot be judged over/under an unknown total
    assert report.unpriced_lines == ["line-2"]


def test_feasibility_reports_over_capacity_independently_of_budget():
    lines = [OrderLineCost("line-1", quantity=10, unit_price=1.0, capacity_units=8.0)]
    report = check_budget_and_capacity_feasibility(lines, budget_limit=None, capacity_limit=5.0)
    assert report.over_capacity is True
    assert report.capacity_overage == pytest.approx(3.0)
    assert report.over_budget is False  # no budget_limit was given, so budget is not judged at all


def test_feasibility_within_limits_is_not_flagged():
    lines = [OrderLineCost("line-1", quantity=2, unit_price=10.0, capacity_units=1.0)]
    report = check_budget_and_capacity_feasibility(lines, budget_limit=100.0, capacity_limit=10.0)
    assert report.over_budget is False
    assert report.over_capacity is False
    assert report.budget_overage is None
    assert report.capacity_overage is None
