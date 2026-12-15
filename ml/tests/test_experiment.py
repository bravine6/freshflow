"""Tests for ml/pipeline/experiment.py: split layout, series selection, the information
cut-off (no candidate may use data dated on/after an origin), and metric arithmetic.

All series here are SYNTHETIC numeric fixtures built in memory to test code behaviour.
They are never written to any database and say nothing about real demand.
"""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from ml.pipeline import experiment as ex
from ml.pipeline.features import EXP001_CONFIG

H = EXP001_CONFIG.horizon_days


def _series(start: str, n: int, seed: int = 0) -> pd.Series:
    rng = np.random.default_rng(seed)
    idx = pd.date_range(start, periods=n, freq="D")
    weekly = np.array([1.0, 1.2, 0.8, 1.0, 1.5, 2.0, 1.7])
    return pd.Series([weekly[i % 7] * 3 + rng.normal(0, 0.2) for i in range(n)], index=idx)


def test_plan_split_layout_is_chronological_and_disjoint():
    end = date(2024, 7, 2)
    p = ex.plan_split(end)
    assert p.test_origins == (date(2024, 6, 19), date(2024, 6, 26))
    assert p.test_origins[-1] + timedelta(days=H - 1) == end
    assert p.calibration_origins[-1] + timedelta(days=H) == p.test_origins[0]
    assert p.dev_origins[-1] + timedelta(days=H) == p.calibration_origins[0]
    assert p.train_target_end == p.dev_origins[0] - timedelta(days=1)
    assert p.next_origin == end + timedelta(days=1)


def test_select_series_keeps_only_full_runs_ending_on_the_common_day():
    good = _series("2024-03-28", 97)
    short = _series("2024-05-01", 40)
    other_end = _series("2024-03-01", 97)  # long enough but ends earlier
    gappy = pd.concat([_series("2024-03-28", 50), _series("2024-05-20", 44)])  # two runs, each < 77
    sel = ex.select_series({"good": good, "short": short, "other_end": other_end, "gappy": gappy})
    assert set(sel.series) == {"good"}
    assert sel.common_end == date(2024, 7, 2)
    assert sum(sel.exclusions.values()) == 3


def _perturb_from(s: pd.Series, origin: date) -> pd.Series:
    out = s.copy()
    out[out.index >= pd.Timestamp(origin)] = 999.0
    return out


@pytest.mark.parametrize("candidate", ["M-01", "M-02", "M-03"])
def test_no_candidate_uses_data_on_or_after_the_origin(candidate):
    series = {f"s{i}": _series("2024-03-28", 97, seed=i) for i in range(6)}
    plan = ex.plan_split(date(2024, 7, 2))
    origin = plan.test_origins[0]
    altered = {k: _perturb_from(s, origin) for k, s in series.items()}

    if candidate == "M-01":
        a, b = ex.predict_m01(series, (origin,), H), ex.predict_m01(altered, (origin,), H)
    elif candidate == "M-02":
        a, b = ex.predict_m02(series, (origin,), H, 7), ex.predict_m02(altered, (origin,), H, 7)
    else:
        artifact, _ = ex.fit_m03(series, plan, H)
        a, b = ex.predict_m03(artifact, series, (origin,), H), ex.predict_m03(artifact, altered, (origin,), H)
    assert len(a) == 6 * H
    pd.testing.assert_frame_equal(a.reset_index(drop=True), b.reset_index(drop=True))


def test_m03_training_rows_never_target_dev_calibration_or_test_days():
    series = {"s0": _series("2024-03-28", 97)}
    plan = ex.plan_split(date(2024, 7, 2))
    origins = ex.training_origins(series, plan)["s0"]
    assert origins, "expected some training origins"
    assert max(origins) + timedelta(days=H - 1) == plan.train_target_end


def test_m03_quantiles_are_non_negative_and_ordered():
    series = {f"s{i}": _series("2024-03-28", 97, seed=i) for i in range(6)}
    plan = ex.plan_split(date(2024, 7, 2))
    artifact, rows = ex.fit_m03(series, plan, H)
    preds = ex.predict_m03(artifact, series, plan.test_origins, H)
    assert rows["train_rows"] > 0 and rows["dev_rows"] == 6 * len(plan.dev_origins)
    assert (preds[["q10", "q50", "q90"]] >= 0).all().all()
    assert ((preds["q10"] <= preds["q50"]) & (preds["q50"] <= preds["q90"])).all()


def test_ma_window_tie_prefers_the_shorter_window():
    flat = pd.Series(5.0, index=pd.date_range("2024-03-28", periods=97, freq="D"))
    plan = ex.plan_split(date(2024, 7, 2))
    window, maes = ex.select_ma_window({"flat": flat}, plan.dev_origins, H)
    assert maes == {7: 0.0, 14: 0.0, 28: 0.0}
    assert window == 7


def test_evaluate_metrics_match_hand_computation():
    d0 = date(2024, 6, 19)
    preds = pd.DataFrame({
        "series_key": ["a", "a"], "origin": [d0, d0], "target_date": [d0, d0 + timedelta(days=1)],
        "q10": [1.0, 3.0], "q50": [2.0, 4.0], "q90": [3.0, 5.0],
    })
    actuals = pd.DataFrame({"series_key": ["a", "a"], "origin": [d0, d0], "target_date": [d0, d0 + timedelta(days=1)], "actual": [3.0, 2.0]})
    in_stock = {("a", d0): True, ("a", d0 + timedelta(days=1)): False}
    m = ex.evaluate(preds, actuals, in_stock)
    assert m["all_days"]["n"] == 2
    assert m["all_days"]["mae"] == pytest.approx(1.5)          # |2-3|, |4-2|
    assert m["all_days"]["wape"] == pytest.approx(3.0 / 5.0)
    assert m["all_days"]["signed_bias"] == pytest.approx(0.5)  # (-1 + 2) / 2
    assert m["all_days"]["coverage"] == pytest.approx(0.5)     # 3 in [1,3] yes; 2 in [3,5] no
    # pinball, per quantile alpha: under-forecast costs alpha*gap, over-forecast (1-alpha)*gap
    # q10: (0.1*2, 0.9*1) -> 0.55; q50: (0.5*1, 0.5*2) -> 0.75; q90: (0, 0.1*3) -> 0.15
    assert m["all_days"]["pinball_loss"] == pytest.approx((0.55 + 0.75 + 0.15) / 3)
    assert m["in_stock_days"]["n"] == 1
    assert m["in_stock_days"]["mae"] == pytest.approx(1.0)
