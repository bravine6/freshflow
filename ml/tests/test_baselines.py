"""Code-correctness tests for ml/pipeline/baselines.py (M-01 seasonal naive, M-02 moving
average, and dev-only window selection). All fixtures here are SYNTHETIC: constructed
purely to exercise arithmetic and the "refuse rather than fabricate" control flow, never
persisted to the application database and never presented as a trained/evaluated
candidate.
"""
from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import pytest

from ml.pipeline.baselines import (
    moving_average_forecast,
    seasonal_naive_forecast,
    select_best_window_on_dev,
)


def _series(day_values: dict[date, float]) -> pd.Series:
    items = sorted(day_values.items())
    return pd.Series([v for _, v in items], index=pd.DatetimeIndex([pd.Timestamp(d) for d, _ in items]))


def test_seasonal_naive_synthetic_full_horizon_correct_values():
    # Jan2..Jan8 hold values 2.0..8.0. as_of_date=Jan8, horizon=7 => targets Jan9..Jan15,
    # each sourced from exactly 7 days earlier (Jan2..Jan8).
    daily = _series({date(2024, 1, d): float(d) for d in range(2, 9)})
    result = seasonal_naive_forecast(daily, date(2024, 1, 8), horizon_days=7)
    assert result == {
        date(2024, 1, 9): 2.0, date(2024, 1, 10): 3.0, date(2024, 1, 11): 4.0,
        date(2024, 1, 12): 5.0, date(2024, 1, 13): 6.0, date(2024, 1, 14): 7.0,
        date(2024, 1, 15): 8.0,
    }


def test_seasonal_naive_missing_one_source_day_returns_none_wholesale():
    daily = _series({date(2024, 1, d): float(d) for d in range(2, 9) if d != 2})  # drop Jan2
    result = seasonal_naive_forecast(daily, date(2024, 1, 8), horizon_days=7)
    assert result is None  # not a 6-entry partial dict


def test_moving_average_synthetic_correct_mean():
    # Jan1..Jan7 hold values 1.0..7.0 (mean 4.0). as_of_date=Jan8, window=7.
    daily = _series({date(2024, 1, d): float(d) for d in range(1, 8)})
    result = moving_average_forecast(daily, date(2024, 1, 8), horizon_days=7, window=7)
    assert result == {date(2024, 1, 8 + step): 4.0 for step in range(1, 8)}


def test_moving_average_missing_day_in_window_returns_none():
    daily = _series({date(2024, 1, d): float(d) for d in range(1, 8) if d != 4})  # drop Jan4
    assert moving_average_forecast(daily, date(2024, 1, 8), horizon_days=7, window=7) is None


def _flat_history_and_future(origin: date, past_days: int, value: float, horizon_days: int) -> tuple[pd.Series, date, dict[date, float]]:
    history = _series({origin - timedelta(days=i): value for i in range(1, past_days + 1)})
    actuals = {origin + timedelta(days=step): value for step in range(1, horizon_days + 1)}
    return history, origin, actuals


def test_select_best_window_on_dev_synthetic_prefers_window_with_lowest_mae():
    # Last 7 days before origin = 10.0, the 21 days before that = 0.0; future actuals = 10.0.
    # window=7 -> predicts 10.0 (MAE 0); window=14 -> predicts 5.0 (MAE 5); window=28 -> 2.5 (MAE 7.5).
    origin = date(2024, 2, 18)
    recent = {origin - timedelta(days=i): 10.0 for i in range(1, 8)}
    older = {origin - timedelta(days=i): 0.0 for i in range(8, 29)}
    history = _series({**recent, **older})
    actuals = {origin + timedelta(days=step): 10.0 for step in range(1, 8)}
    best = select_best_window_on_dev([(history, origin, actuals)], horizon_days=7, window_candidates=(7, 14, 28))
    assert best == 7


def test_select_best_window_on_dev_synthetic_prefers_simpler_window_on_exact_tie():
    # A perfectly flat series: windows of 7, 14, and 28 all produce the same mean, so MAE
    # ties at 0 for every candidate. EXP-001's selection rule says prefer the simpler
    # (smaller) window on ties.
    history, origin, actuals = _flat_history_and_future(date(2024, 2, 18), past_days=28, value=5.0, horizon_days=7)
    best = select_best_window_on_dev([(history, origin, actuals)], horizon_days=7, window_candidates=(7, 14, 28))
    assert best == 7


def test_select_best_window_on_dev_returns_none_when_no_window_is_computable():
    # Only 3 real days of history exist before origin: not enough for any of 7/14/28.
    origin = date(2024, 2, 18)
    history = _series({origin - timedelta(days=i): 1.0 for i in range(1, 4)})
    actuals = {origin + timedelta(days=step): 1.0 for step in range(1, 8)}
    assert select_best_window_on_dev([(history, origin, actuals)], horizon_days=7, window_candidates=(7, 14, 28)) is None
