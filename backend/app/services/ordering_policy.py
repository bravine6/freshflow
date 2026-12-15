"""Step 8 execution prompt: "Implement the age-aware ordering policy only for records
with valid physical units, stock/freshness info, supplier constraints. Use FEFO
projection through lead time and coverage period. Respect case-pack/minimum/budget/
capacity constraints; surface infeasible combinations for review."

Every function here is pure and DB-free: it takes plain values in and returns plain
values out. That is deliberate, not a simplification -- it is what makes the ordering
policy's actual decision logic independently unit-testable with synthetic numeric
fixtures (tests/test_ordering_policy.py) that verify the ALGORITHM is correct, never a
claim about a real retailer's stock or orders (none exist in this deployment -- EVD-002).
The physical-unit DB assembler is pending. recommendation_workflow.py refuses to create
an empty reviewable basket, and R1 remains blocked until real retailer contracts and
workflow acceptance exist.
"""
from __future__ import annotations

import math
from decimal import Decimal, ROUND_CEILING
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
    if not math.isfinite(daily_demand) or daily_demand < 0:
        raise ValueError("daily_demand must be >= 0")
    if horizon_end < as_of:
        raise ValueError("horizon_end must not be before as_of")
    if len({lot.lot_id for lot in lots}) != len(lots):
        raise ValueError("duplicate lot_id: quantities must not be overwritten")
    for lot in lots:
        if not math.isfinite(lot.quantity) or lot.quantity < 0:
            raise ValueError(f"lot {lot.lot_id} has a negative quantity")
        if lot.quantity > 0 and lot.usable_until is None:
            raise ValueError(f"unknown freshness for lot {lot.lot_id}")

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
    if not math.isfinite(pack_size) or pack_size <= 0:
        raise ValueError("pack_size must be > 0")
    if not math.isfinite(raw_quantity) or raw_quantity < 0:
        raise ValueError("raw_quantity must be >= 0")
    if minimum_order_qty is not None and (not math.isfinite(minimum_order_qty) or minimum_order_qty < 0):
        raise ValueError("minimum_order_qty must be finite and >= 0")
    if raw_quantity == 0:
        return CasePackResult(ordered_quantity=0.0, pack_count=0, raised_to_minimum=False)

    # Decimal preserves a positive need however small relative to the pack. Rounding
    # the ratio to nine places previously turned positive requirements into zero.
    pack_count = int((Decimal(str(raw_quantity)) / Decimal(str(pack_size))).to_integral_value(rounding=ROUND_CEILING))
    ordered_quantity = pack_count * pack_size
    raised_to_minimum = False
    if minimum_order_qty is not None and ordered_quantity < minimum_order_qty:
        pack_count = int((Decimal(str(minimum_order_qty)) / Decimal(str(pack_size))).to_integral_value(rounding=ROUND_CEILING))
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
    values = [budget_limit, capacity_limit]
    for line in lines:
        values.extend([line.quantity, line.unit_price, line.capacity_units])
    if any(v is not None and (not math.isfinite(v) or v < 0) for v in values):
        raise ValueError("quantities, prices and limits must be finite and non-negative")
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


# --- Net order requirement through lead time and coverage (found missing in Step 9) ----
#
# Step 8 asked for "first-expiring-first-out projection through lead time and the coverage
# period"; project_fefo_availability above projects on-hand lots only, and nothing
# combined it with the forecast, confirmed incoming receipts and the delivery date. Step 9
# validation (lead-time consumption, no double counting of incoming stock, unknown
# freshness, unit mismatch, stale input, no model, delayed receipt, stock correction,
# pack conflict, zero order) found that gap; compute_order_requirement closes it.


@dataclass(frozen=True)
class IncomingReceipt:
    """A supplier-confirmed delivery not yet received. Counted once, on its arrival date."""

    receipt_id: str
    quantity: float
    arrival_date: date
    usable_until: date | None


@dataclass(frozen=True)
class DemandForecast:
    """Forecast demand per day, in `unit`, made at `issued_for` (the forecast origin)."""

    daily: dict[date, float]
    unit: str
    issued_for: date


@dataclass(frozen=True)
class OrderRequirement:
    status: str                      # "ok" | "blocked"
    reasons: tuple[str, ...]         # why blocked, or review flags when ok
    raw_quantity: float | None       # before case-pack rounding; None when blocked
    ordered_quantity: float | None
    pack_count: int | None
    lead_time_shortfall: float | None  # demand before delivery that stock cannot meet (not fixable by this order)
    projected_waste_from_pack: float | None  # rounded-up stock expected to expire unsold
    incoming_counted: tuple[str, ...]  # receipts that arrive before the coverage period ends


def compute_order_requirement(
    *,
    lots: list[StockLotSnapshot],
    stock_unit: str,
    incoming: list[IncomingReceipt],
    forecast: DemandForecast | None,
    as_of: date,
    delivery_date: date,
    coverage_end: date,
    new_lot_usable_days: int | None,
    pack_size: float,
    minimum_order_qty: float | None,
    max_forecast_age_days: int = 1,
) -> OrderRequirement:
    """Quantity to order now, for delivery on `delivery_date`, to cover demand from the
    delivery date up to (not including) `coverage_end`.

    Day by day from `as_of`: lots past their usable date expire; confirmed receipts are
    added on their arrival date (each exactly once); forecast demand is drawn
    first-expiring-first-out. Demand before `delivery_date` that stock cannot meet is
    reported as lead_time_shortfall -- this order cannot arrive in time for it, so it is
    never added to the order. Demand from `delivery_date` that stock and receipts cannot
    meet is the raw requirement, then rounded up to whole packs / the supplier minimum.

    Refuses (status "blocked", no quantity) rather than guessing when: there is no
    forecast, the forecast is stale or in a different unit from stock, a forecast day is
    missing, or any lot or receipt has an unknown usable date (Step 6: an unknown
    freshness boundary is never assumed)."""
    reasons: list[str] = []
    if len({l.lot_id for l in lots}) != len(lots) or len({r.receipt_id for r in incoming}) != len(incoming):
        reasons.append("duplicate_identity: a lot or incoming receipt is listed more than once")
    quantities = [*(l.quantity for l in lots), *(r.quantity for r in incoming), pack_size]
    if minimum_order_qty is not None:
        quantities.append(minimum_order_qty)
    if any(not math.isfinite(q) or q < 0 for q in quantities) or pack_size <= 0:
        reasons.append("invalid_quantity: quantities must be finite and non-negative; pack size positive")
    if max_forecast_age_days < 0:
        reasons.append("invalid_forecast_age: age limit must not be negative")
    if forecast is None:
        reasons.append("no_model: no valid forecast for this item")
    else:
        if forecast.unit != stock_unit:
            reasons.append(f"unit_mismatch: forecast in '{forecast.unit}', stock in '{stock_unit}'")
        if (as_of - forecast.issued_for).days > max_forecast_age_days:
            reasons.append(f"stale_input: forecast issued for {forecast.issued_for}, older than {max_forecast_age_days} day(s) at {as_of}")
        if forecast.issued_for > as_of:
            reasons.append("future_input: the forecast was issued after the decision date")
        if any(not math.isfinite(v) or v < 0 for v in forecast.daily.values()):
            reasons.append("invalid_forecast: demand must be finite and non-negative")
        missing = [as_of + timedelta(days=i) for i in range((coverage_end - as_of).days)
                   if as_of + timedelta(days=i) not in forecast.daily]
        if missing:
            reasons.append(f"incomplete_forecast: no forecast for {len(missing)} day(s) from {missing[0]}")
    unknown = [l.lot_id for l in lots if l.usable_until is None] + [r.receipt_id for r in incoming if r.usable_until is None]
    if unknown:
        reasons.append(f"unknown_freshness: no usable-until date for {', '.join(unknown)}")
    if not (as_of <= delivery_date < coverage_end):
        reasons.append("invalid_window: need as_of <= delivery_date < coverage_end")
    if any(q < 0 for q in [*(l.quantity for l in lots), *(r.quantity for r in incoming)]):
        reasons.append("negative_quantity: a lot or receipt quantity is below zero")
    if reasons:
        return OrderRequirement("blocked", tuple(reasons), None, None, None, None, None, ())

    stock: dict[tuple[str, str], list] = {("lot", l.lot_id): [l.quantity, l.usable_until] for l in lots}
    pending = sorted(incoming, key=lambda r: r.arrival_date)
    counted: list[str] = []
    lead_shortfall = 0.0
    coverage_shortfall = 0.0
    day = as_of
    while day < coverage_end:
        for r in pending:
            if r.arrival_date == day:
                stock[("incoming", r.receipt_id)] = [r.quantity, r.usable_until]
                counted.append(r.receipt_id)
        for entry in stock.values():
            if entry[1] < day:  # past its last usable day
                entry[0] = 0.0
        need = forecast.daily[day]
        for key in sorted(stock, key=lambda k: stock[k][1]):
            if need <= 0:
                break
            take = min(stock[key][0], need)
            stock[key][0] -= take
            need -= take
        if day < delivery_date:
            lead_shortfall += need
        else:
            coverage_shortfall += need
        day += timedelta(days=1)

    flags: list[str] = []
    overdue = [r.receipt_id for r in incoming if r.arrival_date < as_of]
    if overdue:
        # Expected before today but not received: not counted, so it cannot be double
        # counted if it turns up as on-hand stock. Re-date it to count it again.
        flags.append(f"overdue_receipt: {', '.join(overdue)} not counted until received or re-dated")
    if lead_shortfall > 0:
        flags.append(f"lead_time_shortfall: {lead_shortfall:g} of demand before delivery cannot be met by stock on hand or due")
    pack = round_to_case_pack(coverage_shortfall, pack_size, minimum_order_qty)
    if pack.ordered_quantity > 0 and (new_lot_usable_days is None or new_lot_usable_days <= 0):
        return OrderRequirement("blocked", ("unknown_freshness: usable life of the new delivery is unconfirmed",), None, None, None, lead_shortfall, None, tuple(counted))
    if pack.ordered_quantity > 0 and delivery_date + timedelta(days=new_lot_usable_days) < coverage_end:
        return OrderRequirement("blocked", ("freshness_window: a single delivery cannot cover this period within its usable life",), None, None, None, lead_shortfall, None, tuple(counted))
    waste = None
    if pack.ordered_quantity > 0 and new_lot_usable_days is not None:
        expires = delivery_date + timedelta(days=new_lot_usable_days)
        sellable_after = sum(v for d, v in forecast.daily.items() if coverage_end <= d < expires)
        excess = pack.ordered_quantity - coverage_shortfall
        waste = max(0.0, excess - sellable_after)
        if waste > 0:
            flags.append(f"pack_conflict: rounding to packs/minimum adds {excess:g}, of which about {waste:g} would expire unsold")
    if pack.ordered_quantity == 0:
        flags.append("zero_order: stock on hand and confirmed receipts cover the period")
    return OrderRequirement(
        "ok", tuple(flags), coverage_shortfall, pack.ordered_quantity, pack.pack_count,
        lead_shortfall, waste, tuple(counted),
    )
