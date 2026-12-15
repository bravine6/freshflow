"""Code-correctness tests for ml/pipeline/features.py.

Two kinds of fixture are used, and they are never mixed:
  * SYNTHETIC fixtures (clearly labeled below) exist only to exercise arithmetic and
    control flow. They are never written to the application database and never stand in
    for a trained/evaluated candidate.
  * The real-disclosed-sample test uses the four genuine Step-6-disclosed rows
    (ml/pipeline/disclosed_sample.py) to demonstrate the actual, real eligibility
    decision this project makes for the only real time series currently reachable in
    this environment (network access to the bulk FreshRetailNet-50K files is blocked —
    see README "Known gaps").
"""
from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import pytest

from ml.pipeline.disclosed_sample import DISCLOSED_ROWS
from ml.pipeline.features import (
    EXP001_CONFIG,
    Exp001Config,
    assess_forecast_eligibility,
    build_lag_rolling_features,
    build_rolling_origin_split,
)


def test_min_contiguous_days_required_matches_exp001_arithmetic():
    # 28 (lookback) + 3*7 (dev folds) + 14 (calibration) + 14 (final test) = 77.
    assert EXP001_CONFIG.min_contiguous_days_required == 77


def test_eligibility_real_disclosed_sample_is_honestly_insufficient():
    """The only real data reachable in this environment: store0/product38's four
    disclosed rows span two 2-day runs ~90 days apart. This must be refused, not
    rounded up or silently treated as adequate."""
    real_dates = [row.event_date for row in DISCLOSED_ROWS]
    result = assess_forecast_eligibility(real_dates)
    assert result.eligible is False
    assert result.contiguous_days_available == 2
    assert "insufficient_history" in result.reason
    assert "need >= 77" in result.reason


# ---- SYNTHETIC fixtures below: arithmetic/control-flow checks only ----

def _synthetic_date_range(start: date, n_days: int) -> list[date]:
    return [start + timedelta(days=i) for i in range(n_days)]


def test_eligibility_synthetic_exactly_sufficient_contiguous_run():
    dates = _synthetic_date_range(date(2024, 1, 1), 77)
    result = assess_forecast_eligibility(dates)
    assert result.eligible is True
    assert result.contiguous_days_available == 77


def test_eligibility_synthetic_one_day_short_is_rejected():
    dates = _synthetic_date_range(date(2024, 1, 1), 76)
    result = assess_forecast_eligibility(dates)
    assert result.eligible is False
    assert result.contiguous_days_available == 76


def test_eligibility_synthetic_gap_splits_run_even_with_enough_total_days():
    # 100 total days but split by a gap into two runs of 40 and 59 — neither reaches 77,
    # so this must be rejected even though 40 + 59 > 77 in total.
    first_run = _synthetic_date_range(date(2024, 1, 1), 40)
    second_run = _synthetic_date_range(date(2024, 4, 1), 59)
    result = assess_forecast_eligibility(first_run + second_run)
    assert result.eligible is False
    assert result.contiguous_days_available == 59


def test_build_lag_rolling_features_synthetic_full_window_correct_values():
    config = Exp001Config()
    as_of = date(2024, 1, 29)  # Monday
    days = _synthetic_date_range(date(2024, 1, 1), 28)  # day1..day28, values 1.0..28.0
    daily = pd.Series(
        data=[float(i + 1) for i in range(28)],
        index=pd.DatetimeIndex([pd.Timestamp(d) for d in days]),
    )
    result = build_lag_rolling_features(daily, as_of, config)
    assert result is not None
    assert result["lag_1"] == 28.0
    assert result["lag_7"] == 22.0
    assert result["lag_14"] == 15.0
    assert result["lag_28"] == 1.0
    assert result["rolling_mean_7"] == pytest.approx(25.0)   # mean(22..28)
    assert result["rolling_mean_14"] == pytest.approx(21.5)  # mean(15..28)
    assert result["rolling_mean_28"] == pytest.approx(14.5)  # mean(1..28)
    assert result["weekday"] == float(pd.Timestamp(as_of).weekday())


def test_build_lag_rolling_features_synthetic_missing_day_in_deepest_window_returns_none():
    config = Exp001Config()
    as_of = date(2024, 1, 29)
    days = _synthetic_date_range(date(2024, 1, 1), 28)
    del days[0]  # drop day1 (2024-01-01), which lag_28 and rolling_mean_28 both need
    daily = pd.Series(
        data=[float(i + 2) for i in range(27)],
        index=pd.DatetimeIndex([pd.Timestamp(d) for d in days]),
    )
    assert build_lag_rolling_features(daily, as_of, config) is None


def test_build_rolling_origin_split_synthetic_exact_boundaries():
    config = Exp001Config()
    series_start = date(2024, 1, 1)
    series_end = series_start + timedelta(days=config.min_contiguous_days_required - 1)  # exactly 77 days
    split = build_rolling_origin_split(series_start, series_end, config)
    assert split is not None
    assert split.final_test_end == date(2024, 3, 17)
    assert split.final_test_start == date(2024, 3, 4)
    assert split.calibration_end == date(2024, 3, 3)
    assert split.calibration_start == date(2024, 2, 19)
    assert split.dev_fold_origins == [date(2024, 2, 4), date(2024, 2, 11), date(2024, 2, 18)]
    assert split.final_test_origins == [date(2024, 3, 4), date(2024, 3, 11)]


def test_build_rolling_origin_split_synthetic_too_short_returns_none():
    config = Exp001Config()
    series_start = date(2024, 1, 1)
    series_end = series_start + timedelta(days=config.min_contiguous_days_required - 2)  # 76 days: one short
    assert build_rolling_origin_split(series_start, series_end, config) is None


def test_bulk_insert_pages_stay_under_postgres_parameter_limit():
    """Regression for the first real bulk import: one 50,000-row INSERT needed ~550,000
    bind parameters and PostgreSQL rejected it (limit 65,535 per statement)."""
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))  # mapping imports app.models
    from ml.pipeline.mapping import PG_MAX_BIND_PARAMS, insert_page_size

    for columns in (9, 10, 11, 24):
        page = insert_page_size(columns)
        assert page * (columns + 1) <= PG_MAX_BIND_PARAMS
        assert (page + 1) * (columns + 1) > PG_MAX_BIND_PARAMS - (columns + 1)
