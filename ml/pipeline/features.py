"""EXP-001 temporal protocol: rolling-origin splits, lag/rolling features, and the S/A
track split — plus the eligibility check that refuses to fabricate when history is short.

Every boundary number here (horizon_days, shared_lookback_days, fold counts/sizes) is
copied from Fresh_Food_Replenishment_Step_5_Model_Experiment.yaml, not invented. See
EXP01_CONFIG below for the exact mapping.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd


@dataclass(frozen=True)
class Exp001Config:
    horizon_days: int = 7
    shared_lookback_days: int = 28
    n_dev_folds: int = 3
    dev_fold_days: int = 7
    calibration_days: int = 14
    final_test_days: int = 14
    final_test_origins: int = 2
    lag_days: tuple[int, ...] = (1, 7, 14, 28)
    rolling_windows: tuple[int, ...] = (7, 14, 28)

    @property
    def min_contiguous_days_required(self) -> int:
        """Shortest contiguous real history that could possibly support the full frozen
        protocol: the lookback needed before the first usable origin, plus every
        dev/calibration/test day after it."""
        return self.shared_lookback_days + self.n_dev_folds * self.dev_fold_days + self.calibration_days + self.final_test_days


EXP001_CONFIG = Exp001Config()


@dataclass
class EligibilityResult:
    eligible: bool
    reason: str
    contiguous_days_available: int
    contiguous_run_start: date | None
    contiguous_run_end: date | None


def _longest_contiguous_run(sorted_dates: list[date]) -> tuple[date | None, date | None, int]:
    if not sorted_dates:
        return None, None, 0
    best_start = run_start = sorted_dates[0]
    best_len = run_len = 1
    best_end = run_end = sorted_dates[0]
    for prev, cur in zip(sorted_dates, sorted_dates[1:]):
        if (cur - prev).days == 1:
            run_len += 1
            run_end = cur
        else:
            run_start, run_len, run_end = cur, 1, cur
        if run_len > best_len:
            best_len, best_start, best_end = run_len, run_start, run_end
    return best_start, best_end, best_len


def assess_forecast_eligibility(observed_dates: list[date], config: Exp001Config = EXP001_CONFIG) -> EligibilityResult:
    """DQ-015: 'Low history or missing lags never trigger fabricated values.' This never
    returns eligible=True by assuming gaps don't matter — it finds the longest run of
    CONTIGUOUS real daily observations and requires it to cover the whole frozen protocol."""
    sorted_dates = sorted(set(observed_dates))
    start, end, run_len = _longest_contiguous_run(sorted_dates)
    required = config.min_contiguous_days_required
    if run_len >= required:
        return EligibilityResult(True, "sufficient contiguous history for the frozen EXP-001 protocol", run_len, start, end)
    return EligibilityResult(
        False,
        f"insufficient_history: longest contiguous run of real observed days is {run_len} "
        f"({start}..{end}), need >= {required} contiguous days "
        f"(shared_lookback_days={config.shared_lookback_days} + "
        f"{config.n_dev_folds}x{config.dev_fold_days} dev + {config.calibration_days} calibration + "
        f"{config.final_test_days} final_test) before any dev/calibration/test split can be formed",
        run_len, start, end,
    )


def build_lag_rolling_features(daily: pd.Series, as_of_date: date, config: Exp001Config = EXP001_CONFIG) -> dict[str, float] | None:
    """daily: a pandas Series of sale_amount indexed by a DatetimeIndex of event_date (one
    value per real observed day — never reindexed/filled across a gap, so a missing date is
    genuinely absent, not silently zero). Returns None if history before as_of_date is too
    short for the deepest lag/window this config needs — never partially fabricated.
    Strictly uses only events with event_date < as_of_date (the information cut-off tau);
    this is what keeps lag/rolling features from leaking into the prediction period."""
    history = daily[daily.index < pd.Timestamp(as_of_date)].sort_index()
    deepest = max(max(config.lag_days), max(config.rolling_windows))
    # Require the deepest feature's full window to be contiguous ending the day before tau.
    expected_dates = pd.date_range(end=pd.Timestamp(as_of_date) - timedelta(days=1), periods=deepest, freq="D")
    if not expected_dates.isin(history.index).all():
        return None

    out: dict[str, float] = {}
    for lag in config.lag_days:
        target_date = pd.Timestamp(as_of_date) - timedelta(days=lag)
        out[f"lag_{lag}"] = float(history.loc[target_date])
    for window in config.rolling_windows:
        window_start = pd.Timestamp(as_of_date) - timedelta(days=window)
        window_vals = history[(history.index >= window_start) & (history.index < pd.Timestamp(as_of_date))]
        out[f"rolling_mean_{window}"] = float(window_vals.mean())
    out["weekday"] = float(pd.Timestamp(as_of_date).weekday())
    return out


@dataclass
class RollingOriginSplit:
    dev_fold_origins: list[date]
    calibration_start: date
    calibration_end: date
    final_test_start: date
    final_test_end: date
    final_test_origins: list[date]


def build_rolling_origin_split(series_start: date, series_end: date, config: Exp001Config = EXP001_CONFIG) -> RollingOriginSplit | None:
    """Lay out the frozen protocol's fold boundaries over a CONTIGUOUS real date range
    [series_start, series_end]. Returns None if the range is too short (see
    assess_forecast_eligibility, which should be called first and is authoritative)."""
    total_days = (series_end - series_start).days + 1
    if total_days < config.min_contiguous_days_required:
        return None

    final_test_end = series_end
    final_test_start = final_test_end - timedelta(days=config.final_test_days - 1)
    calibration_end = final_test_start - timedelta(days=1)
    calibration_start = calibration_end - timedelta(days=config.calibration_days - 1)

    dev_region_end = calibration_start - timedelta(days=1)
    dev_fold_origins = [dev_region_end - timedelta(days=config.dev_fold_days * i) for i in range(config.n_dev_folds)][::-1]

    # Two predeclared origins within the final test window (EXP-001: "2 predeclared 7-day
    # origins"), spaced so both origin+horizon windows fit inside final_test.
    final_test_origins = [
        final_test_start,
        final_test_start + timedelta(days=config.final_test_days - config.horizon_days),
    ]

    return RollingOriginSplit(
        dev_fold_origins=dev_fold_origins, calibration_start=calibration_start, calibration_end=calibration_end,
        final_test_start=final_test_start, final_test_end=final_test_end, final_test_origins=final_test_origins,
    )
