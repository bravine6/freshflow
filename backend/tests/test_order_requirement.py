"""compute_order_requirement: lead-time consumption, coverage, incoming stock counted
once, and the blocked states. All quantities are SYNTHETIC numeric fixtures that test
the arithmetic; none describes a real retailer's stock or demand."""
from datetime import date, timedelta

import pytest

from app.services.ordering_policy import (
    DemandForecast, IncomingReceipt, StockLotSnapshot, compute_order_requirement,
)

D0 = date(2026, 3, 2)


def day(n: int) -> date:
    return D0 + timedelta(days=n)


def flat(per_day: float, days: int = 20, unit: str = "each", issued: date = D0) -> DemandForecast:
    return DemandForecast({day(i): per_day for i in range(days)}, unit, issued)


def run(**kw):
    args = dict(lots=[], stock_unit="each", incoming=[], forecast=flat(10), as_of=D0, delivery_date=day(2),
                coverage_end=day(5), new_lot_usable_days=30, pack_size=1, minimum_order_qty=None)
    args.update(kw)
    return compute_order_requirement(**args)


def test_lead_time_demand_is_consumed_before_the_coverage_period():
    # 25 on hand, 10/day. Days 0-1 (lead time) use 20; 5 left for coverage days 2-4 (need 30).
    r = run(lots=[StockLotSnapshot("A", 25, day(30))])
    assert r.status == "ok"
    assert r.raw_quantity == 25 and r.lead_time_shortfall == 0


def test_lead_time_shortfall_is_reported_not_added_to_the_order():
    # 5 on hand: day 0 short 5, day 1 short 10 -> 15 that this order cannot arrive for.
    r = run(lots=[StockLotSnapshot("A", 5, day(30))])
    assert r.lead_time_shortfall == 15
    assert r.raw_quantity == 30  # coverage need only
    assert any(f.startswith("lead_time_shortfall") for f in r.reasons)


def test_incoming_stock_is_counted_once():
    receipt = IncomingReceipt("PO-1", 20, day(2), day(30))
    r = run(incoming=[receipt])
    assert r.raw_quantity == 10 and r.incoming_counted == ("PO-1",)
    # Duplicate receipt identities must block instead of silently overwriting stock.
    r2 = run(incoming=[receipt, receipt])
    assert r2.status == "blocked" and r2.ordered_quantity is None
    assert any(x.startswith("duplicate_identity") for x in r2.reasons)


def test_receipt_arriving_after_coverage_is_not_counted():
    r = run(incoming=[IncomingReceipt("PO-late", 50, day(5), day(30))])
    assert r.raw_quantity == 30 and r.incoming_counted == ()


def test_delayed_receipt_raises_the_requirement():
    on_time = run(incoming=[IncomingReceipt("PO-1", 20, day(2), day(30))])
    delayed = run(incoming=[IncomingReceipt("PO-1", 20, day(4), day(30))])
    assert delayed.raw_quantity == on_time.raw_quantity + 20 - 10  # only day 4's demand is met by it
    overdue = run(incoming=[IncomingReceipt("PO-1", 20, day(-1), day(30))])
    assert overdue.raw_quantity == 30 and any(f.startswith("overdue_receipt") for f in overdue.reasons)


def test_stock_correction_changes_the_requirement_by_the_corrected_amount():
    before = run(lots=[StockLotSnapshot("A", 40, day(30))])
    after = run(lots=[StockLotSnapshot("A", 32, day(30))])  # recount found 8 fewer
    assert after.raw_quantity - before.raw_quantity == 8


def test_expiring_stock_is_used_first_and_expired_stock_is_not_counted():
    lots = [StockLotSnapshot("old", 15, day(1)), StockLotSnapshot("new", 15, day(30))]
    r = run(lots=lots)
    # old covers day 0 and half of day 1 (FEFO), new covers the rest of day 1 and 10 of coverage.
    assert r.lead_time_shortfall == 0 and r.raw_quantity == 30 - 10
    expired = run(lots=[StockLotSnapshot("gone", 100, day(-1))])
    assert expired.raw_quantity == 30 and expired.lead_time_shortfall == 20


def test_zero_order_when_stock_covers_the_period():
    r = run(lots=[StockLotSnapshot("A", 100, day(30))], minimum_order_qty=24, pack_size=6)
    assert r.ordered_quantity == 0 and r.pack_count == 0
    assert any(f.startswith("zero_order") for f in r.reasons)


def test_pack_conflict_flags_rounding_that_would_expire_unsold():
    # Need 30; packs of 48; new lot lasts 4 days from delivery (days 2-5), so only day 5's 10 sells after coverage.
    r = run(pack_size=48, new_lot_usable_days=4)
    assert r.ordered_quantity == 48
    assert r.projected_waste_from_pack == pytest.approx(48 - 30 - 10)
    assert any(f.startswith("pack_conflict") for f in r.reasons)


@pytest.mark.parametrize("kw, reason", [
    (dict(forecast=None), "no_model"),
    (dict(forecast=flat(10, unit="kg")), "unit_mismatch"),
    (dict(forecast=flat(10, issued=day(-5))), "stale_input"),
    (dict(lots=[StockLotSnapshot("A", 10, None)]), "unknown_freshness"),
    (dict(incoming=[IncomingReceipt("PO-1", 10, day(2), None)]), "unknown_freshness"),
    (dict(forecast=DemandForecast({day(0): 10}, "each", D0)), "incomplete_forecast"),
    (dict(delivery_date=day(6)), "invalid_window"),
])
def test_blocked_states_return_no_quantity(kw, reason):
    r = run(**kw)
    assert r.status == "blocked" and r.raw_quantity is None and r.ordered_quantity is None
    assert any(x.startswith(reason) for x in r.reasons)


def test_calculation_is_deterministic():
    kw = dict(lots=[StockLotSnapshot("A", 13, day(3))], incoming=[IncomingReceipt("PO-1", 7, day(3), day(9))], pack_size=6)
    assert run(**kw) == run(**kw)
