"""M-01 (seasonal same-weekday naive) and M-02 (moving average, window chosen on dev only)
per EXP-001. Both refuse to produce a value when the specific lag/window they need is not
actually present in real history — never filled, interpolated, or zero-defaulted."""
from __future__ import annotations

from datetime import date, timedelta

import pandas as pd


def seasonal_naive_forecast(daily: pd.Series, as_of_date: date, horizon_days: int = 7) -> dict[date, float] | None:
    """M-01: target day d's point forecast = the real observed value exactly 7 days before
    d. Returns None (not a partial dict) if ANY of the horizon's required source days is
    missing from real history — a 7-day-ahead forecast is only as good as its weakest day."""
    history = daily.sort_index()
    out: dict[date, float] = {}
    for step in range(1, horizon_days + 1):
        target_day = as_of_date + timedelta(days=step)
        source_day = target_day - timedelta(days=7)
        ts = pd.Timestamp(source_day)
        if ts not in history.index:
            return None
        out[target_day] = float(history.loc[ts])
    return out


def moving_average_forecast(daily: pd.Series, as_of_date: date, horizon_days: int, window: int) -> dict[date, float] | None:
    """M-02: flat forecast across the horizon = mean of the `window` real days immediately
    before as_of_date. `window` itself must come from select_best_window_on_dev, never
    guessed per-series at serving time (EXP-001: 'window chosen on dev only')."""
    history = daily.sort_index()
    window_start = pd.Timestamp(as_of_date) - timedelta(days=window)
    expected_dates = pd.date_range(end=pd.Timestamp(as_of_date) - timedelta(days=1), periods=window, freq="D")
    if not expected_dates.isin(history.index).all():
        return None
    window_vals = history[(history.index >= window_start) & (history.index < pd.Timestamp(as_of_date))]
    mean_val = float(window_vals.mean())
    return {as_of_date + timedelta(days=step): mean_val for step in range(1, horizon_days + 1)}


def select_best_window_on_dev(
    dev_series: list[tuple[pd.Series, date, dict[date, float]]],
    horizon_days: int,
    window_candidates: tuple[int, ...] = (7, 14, 28),
) -> int | None:
    """EXP-001: 'window chosen on dev only'. dev_series is a list of (daily_history,
    origin_date, actual_future_values) triples drawn ONLY from the dev folds — never the
    calibration or final-test window, which must stay untouched until model selection is
    complete. Picks the window with the lowest mean absolute error across every dev origin
    where a forecast was actually computable; a window that produces no computable forecast
    on any dev origin is not a candidate. Returns None if no candidate ever produced a
    computable forecast (prefer the simpler baseline on ties per EXP-001 selection rule, so
    callers should try 7 before 14 before 28 when errors are equal)."""
    best_window, best_mae = None, None
    for window in window_candidates:
        abs_errors: list[float] = []
        for daily_history, origin, actuals in dev_series:
            forecast = moving_average_forecast(daily_history, origin, horizon_days, window)
            if forecast is None:
                continue
            for target_day, predicted in forecast.items():
                if target_day in actuals:
                    abs_errors.append(abs(predicted - actuals[target_day]))
        if not abs_errors:
            continue
        mae = sum(abs_errors) / len(abs_errors)
        if best_mae is None or mae < best_mae:
            best_window, best_mae = window, mae
    return best_window
