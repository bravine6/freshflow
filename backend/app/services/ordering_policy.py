"""Step 8 execution prompt: "Implement the age-aware ordering policy only for records
with valid physical units, stock/freshness info, supplier constraints. Use FEFO
projection through lead time and coverage period. Respect case-pack/minimum/budget/
capacity constraints; surface infeasible combinations for review."

Every function here is pure and DB-free: it takes plain values in and returns plain
values out. That is deliberate, not a simplification -- it is what makes the ordering
policy's actual decision logic independently unit-testable with synthetic numeric
fixtures (tests/test_ordering_policy.py) that verify the ALGORITHM is correct, never a
claim about a real retailer's stock or orders (none exist in this deployment -- EVD-002).
The DB-aware code that would feed real StockLot/SupplierProductTerm/ForecastValue rows
into these functions lives in recommendation_workflow.py, gated by a real readiness
check that is always unmet here.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class StockLotSnapshot:
    """One lot's quantity and usable-life boundary as of the projection's start date.
    `usable_until=None` means no freshness boundary is known for this lot -- Step 6 S6-S7:
    an unknown boundary is never silently treated as already-expired or as infinite shelf
    life, so it is tracked explicitly and only ever cleared by a real package date or
    policy-estimated expiry, never assumed."""

    lot_id: str
    quantity: float
    usable_until: date | None


@dataclass(frozen=True)
class FefoProjection:
    usable_at_horizon: float
    expired_unconsumed: float
    consumed_by_demand: float
    unmet_demand: float
    lots_drawn_from: list[str]  # lot_ids touched, in FEFO (soonest-expiring-first) order


def project_fefo_availability(
    lots: list[StockLotSnapshot],
    daily_demand: float,
    as_of: date,
    horizon_end: date,
) -> FefoProjection:
    """Projects on-hand lots forward from `as_of` to `horizon_end` (the next order
    opportunity / end of the coverage period), drawing `daily_demand` per day from the
    soonest-expiring usable lot first (First-Expired-First-Out). Reports, separately: how
    much stays usable at the horizon, how much expires unconsumed, how much demand the
    on-hand lots could not cover (this function only projects existing lots -- it never
    invents stock to meet demand)."""
    if daily_demand < 0:
        raise ValueError("daily_demand must be >= 0")
    if horizon_end < as_of:
        raise ValueError("horizon_end must not be before as_of")
    for lot in lots:
        if lot.quantity < 0:
            raise ValueError(f"lot {lot.lot_id} has a negative quantity")

    fefo_order = sorted(lots, key=lambda l: (l.usable_until is None, l.usable_until))
    lot_ids = [lot.lot_id for lot in fefo_order]
    remaining = {lot.lot_id: lot.quantity for lot in fefo_order}
    usable_until_by_id = {lot.lot_id: lot.usable_until for lot in fefo_order}

    expired_unconsumed = 0.0
    consumed = 0.0
    unmet_demand = 0.0
    drawn_from: list[str] = []
    horizon_days = (horizon_end - as_of).days

    def expire_as_of(boundary_cutoff: date) -> None:
        nonlocal expired_unconsumed
        for lot_id in lot_ids:
            boundary = usable_until_by_id[lot_id]
            if boundary is not None and boundary < boundary_cutoff and remaining[lot_id] > 0:
                expired_unconsumed += remaining[lot_id]
                remaining[lot_id] = 0.0

    for day_offset in range(horizon_days):
        current_day = as_of + timedelta(days=day_offset)
        expire_as_of(current_day)

        demand_left = daily_demand
        for lot_id in lot_ids:
            if demand_left <= 0:
                break
            available = remaining[lot_id]
            if available <= 0:
                continue
            draw = min(available, demand_left)
            remaining[lot_id] -= draw
            demand_left -= draw
            consumed += draw
            if draw > 0 and lot_id not in drawn_from:
                drawn_from.append(lot_id)
        unmet_demand += demand_left  # whatever today's draw could not satisfy from on-hand lots

    # Final boundary check at the horizon itself (a lot usable through horizon_end - 1 day
    # but not through horizon_end is not "usable at the horizon").
    expire_as_of(horizon_end)

    return FefoProjection(
        usable_at_horizon=sum(remaining.values()),
        expired_unconsumed=expired_unconsumed,
        consumed_by_demand=consumed,
        unmet_demand=unmet_demand,
        lots_drawn_from=drawn_from,
    )


@dataclass(frozen=True)
class CasePackResult:
    ordered_quantity: float
    pack_count: int
    raised_to_minimum: bool


def round_to_case_pack(raw_quantity: float, pack_size: float, minimum_order_qty: float | None) -> CasePackResult:
    """Rounds a raw suggested quantity UP to a whole number of supplier packs, then up
    again to the supplier's minimum order quantity if that is still higher (FR-015/
    FR-019). Never rounds down below what was actually needed -- under-ordering to fit a
    pack size would silently create its own stockout risk."""
    if pack_size <= 0:
        raise ValueError("pack_size must be > 0")
    if raw_quantity < 0:
        raise ValueError("raw_quantity must be >= 0")
    if raw_quantity == 0:
        return CasePackResult(ordered_quantity=0.0, pack_count=0, raised_to_minimum=False)

    pack_count = math.ceil(round(raw_quantity / pack_size, 9))
    ordered_quantity = pack_count * pack_size
    raised_to_minimum = False
    if minimum_order_qty is not None and ordered_quantity < minimum_order_qty:
        pack_count = math.ceil(round(minimum_order_qty / pack_size, 9))
        ordered_quantity = pack_count * pack_size
        raised_to_minimum = True
    return CasePackResult(ordered_quantity=ordered_quantity, pack_count=pack_count, raised_to_minimum=raised_to_minimum)


@dataclass(frozen=True)
class OrderLineCost:
    line_ref: str
    quantity: float
    unit_price: float | None  # None = price genuinely unconfirmed; never treated as 0
    capacity_units: float | None = None


@dataclass(frozen=True)
class FeasibilityReport:
    total_cost: float | None
    total_capacity: float | None
    over_budget: bool
    over_capacity: bool
    budget_overage: float | None
    capacity_overage: float | None
    unpriced_lines: list[str]
    uncapacitated_lines: list[str]


def check_budget_and_capacity_feasibility(
    lines: list[OrderLineCost], budget_limit: float | None, capacity_limit: float | None
) -> FeasibilityReport:
    """Reports whether a set of order lines fits a budget/capacity ceiling. Per Step 8:
    "surface infeasible combinations for review" -- this function only detects and
    reports infeasibility; it never silently drops or shrinks a line to force the total
    to fit, and it never treats an unconfirmed price or capacity figure as zero."""
    unpriced = [l.line_ref for l in lines if l.unit_price is None]
    total_cost = None if unpriced else sum(l.quantity * l.unit_price for l in lines)  # type: ignore[operator]

    uncapacitated = [l.line_ref for l in lines if l.capacity_units is None]
    total_capacity = None if (uncapacitated or not lines) else sum(l.capacity_units for l in lines)  # type: ignore[misc]

    over_budget = budget_limit is not None and total_cost is not None and total_cost > budget_limit
    over_capacity = capacity_limit is not None and total_capacity is not None and total_capacity > capacity_limit

    return FeasibilityReport(
        total_cost=total_cost,
        total_capacity=total_capacity,
        over_budget=over_budget,
        over_capacity=over_capacity,
        budget_overage=(total_cost - budget_limit) if over_budget else None,  # type: ignore[operator]
        capacity_overage=(total_capacity - capacity_limit) if over_capacity else None,  # type: ignore[operator]
        unpriced_lines=unpriced,
        uncapacitated_lines=uncapacitated,
    )
