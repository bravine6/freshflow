"""EXP-001 track S experiment on real imported series: split planning, series selection,
the four candidates' fit/predict steps, and evaluation. Pure functions over pandas
objects -- no database access -- so every step is unit-testable and the DB layer
(backend/app/services/training.py) stays a thin loader/writer.

Information convention used throughout (one rule, applied to every candidate):
    an origin tau means "everything dated < tau is known; forecast tau .. tau+h-1".
So step k (1..h) targets the day tau + (k-1). build_lag_rolling_features(daily, tau)
already uses only rows dated < tau, so feature step 1 is lag_1 = tau-1.

Split (all from EXP001_CONFIG, laid out backwards from the common last observed day):
    final_test   = last 14 days  -> 2 origins (7-day windows)  -- touched last
    calibration  = 14 days before -> 2 origins                 -- used to pick the
                                                                  selected candidate
    dev          = 3 x 7-day windows before calibration         -- early stopping,
                                                                  M-02 window choice
    train        = every earlier day (targets end before the first dev window)
"""
from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from ml.pipeline.baselines import moving_average_forecast, seasonal_naive_forecast
from ml.pipeline.features import EXP001_CONFIG, Exp001Config, _longest_contiguous_run, build_lag_rolling_features
from ml.pipeline.lightgbm_model import FEATURE_COLUMNS, LightGBMCandidateArtifact, train_lightgbm_candidate

QUANTILES = (0.1, 0.5, 0.9)
MA_WINDOW_CANDIDATES = (7, 14, 28)
PRED_COLUMNS = ["series_key", "origin", "target_date", "q10", "q50", "q90"]


@dataclass(frozen=True)
class SplitPlan:
    common_end: date
    train_target_end: date
    dev_origins: tuple[date, ...]
    calibration_origins: tuple[date, ...]
    test_origins: tuple[date, ...]
    next_origin: date  # first day after the data: the "live" forecast the interface shows

    def as_dict(self) -> dict:
        return {k: (v.isoformat() if isinstance(v, date) else [d.isoformat() for d in v]) for k, v in asdict(self).items()}


def plan_split(common_end: date, cfg: Exp001Config = EXP001_CONFIG) -> SplitPlan:
    h = cfg.horizon_days
    if cfg.final_test_days % h or cfg.calibration_days % h:
        raise ValueError("final_test_days and calibration_days must be whole multiples of horizon_days")
    test_start = common_end - timedelta(days=cfg.final_test_days - 1)
    test_origins = tuple(test_start + timedelta(days=h * i) for i in range(cfg.final_test_days // h))
    cal_start = test_start - timedelta(days=cfg.calibration_days)
    cal_origins = tuple(cal_start + timedelta(days=h * i) for i in range(cfg.calibration_days // h))
    dev_origins = tuple(cal_start - timedelta(days=cfg.dev_fold_days * (cfg.n_dev_folds - i)) for i in range(cfg.n_dev_folds))
    return SplitPlan(
        common_end=common_end, train_target_end=dev_origins[0] - timedelta(days=1), dev_origins=dev_origins,
        calibration_origins=cal_origins, test_origins=test_origins, next_origin=common_end + timedelta(days=1),
    )


@dataclass
class SeriesSelection:
    series: dict[str, pd.Series]        # key -> contiguous real daily run (DatetimeIndex)
    common_end: date | None
    exclusions: Counter = field(default_factory=Counter)


def select_series(daily_by_key: dict[str, pd.Series], cfg: Exp001Config = EXP001_CONFIG) -> SeriesSelection:
    """Keep each series' longest contiguous run of real days if it covers the whole frozen
    protocol, and only series whose run ends on the common last day, so one set of split
    dates applies to every series (no series' test days can sit inside another's training
    window). Nothing is filled or padded."""
    required = cfg.min_contiguous_days_required
    runs: dict[str, tuple[date, date]] = {}
    exclusions: Counter = Counter()
    for key, s in daily_by_key.items():
        start, end, length = _longest_contiguous_run(sorted(d.date() if hasattr(d, "date") else d for d in s.index))
        if length < required:
            exclusions[f"insufficient_history (< {required} contiguous days)"] += 1
            continue
        runs[key] = (start, end)
    if not runs:
        return SeriesSelection({}, None, exclusions)
    common_end = Counter(end for _, end in runs.values()).most_common(1)[0][0]
    selected: dict[str, pd.Series] = {}
    for key, (start, end) in runs.items():
        if end != common_end:
            exclusions["run ends on a different day than the common evaluation window"] += 1
            continue
        s = daily_by_key[key].sort_index()
        selected[key] = s.loc[pd.Timestamp(start):pd.Timestamp(end)].astype(float)
    return SeriesSelection(selected, common_end, exclusions)


def _history_before(s: pd.Series, origin: date) -> pd.Series:
    return s[s.index < pd.Timestamp(origin)]


def actuals_frame(series: dict[str, pd.Series], origins: tuple[date, ...], h: int) -> pd.DataFrame:
    rows = []
    for key, s in series.items():
        for origin in origins:
            for k in range(h):
                d = origin + timedelta(days=k)
                ts = pd.Timestamp(d)
                if ts in s.index:
                    rows.append((key, origin, d, float(s.loc[ts])))
    return pd.DataFrame(rows, columns=["series_key", "origin", "target_date", "actual"])


# --- M-01 / M-02 ---------------------------------------------------------------------

def predict_m01(series: dict[str, pd.Series], origins: tuple[date, ...], h: int) -> pd.DataFrame:
    rows = []
    for key, s in series.items():
        for origin in origins:
            # seasonal_naive_forecast targets as_of+1..as_of+h; as_of = origin-1 gives
            # origin..origin+h-1, each from the real value 7 days earlier (all < origin).
            fc = seasonal_naive_forecast(_history_before(s, origin), origin - timedelta(days=1), h)
            if fc is None:
                continue
            rows.extend((key, origin, d, None, v, None) for d, v in fc.items())
    return pd.DataFrame(rows, columns=PRED_COLUMNS)


def _ma_values(s: pd.Series, origin: date, h: int, window: int) -> dict[date, float] | None:
    fc = moving_average_forecast(_history_before(s, origin), origin, h, window)
    if fc is None:
        return None
    value = next(iter(fc.values()))  # flat forecast: one mean of the window before origin
    return {origin + timedelta(days=k): value for k in range(h)}


def select_ma_window(series: dict[str, pd.Series], dev_origins: tuple[date, ...], h: int) -> tuple[int, dict[int, float]]:
    """EXP-001: window chosen on dev only. Lowest dev MAE; ties keep the shorter window."""
    maes: dict[int, float] = {}
    for window in MA_WINDOW_CANDIDATES:
        errors = []
        for s in series.values():
            for origin in dev_origins:
                fc = _ma_values(s, origin, h, window)
                if fc is None:
                    continue
                errors.extend(abs(v - float(s.loc[pd.Timestamp(d)])) for d, v in fc.items() if pd.Timestamp(d) in s.index)
        if errors:
            maes[window] = float(np.mean(errors))
    if not maes:
        raise ValueError("no moving-average window produced a computable dev forecast")
    best = min(maes, key=lambda w: (maes[w], w))
    return best, maes


def predict_m02(series: dict[str, pd.Series], origins: tuple[date, ...], h: int, window: int) -> pd.DataFrame:
    rows = []
    for key, s in series.items():
        for origin in origins:
            fc = _ma_values(s, origin, h, window)
            if fc is not None:
                rows.extend((key, origin, d, None, v, None) for d, v in fc.items())
    return pd.DataFrame(rows, columns=PRED_COLUMNS)


# --- M-03 LightGBM ---------------------------------------------------------------------

def feature_rows(series: dict[str, pd.Series], origins_by_key: dict[str, list[date]], h: int, with_targets: bool):
    """X (FEATURE_COLUMNS) plus row metadata and, if requested, y per step. A row exists
    only where every lag/window is real; with targets, only where all h targets are real."""
    meta, feats = [], []
    targets: dict[int, list[float]] = {k: [] for k in range(1, h + 1)}
    for key, origins in origins_by_key.items():
        s = series[key]
        for origin in origins:
            f = build_lag_rolling_features(s, origin)
            if f is None:
                continue
            if with_targets:
                days = [pd.Timestamp(origin + timedelta(days=k)) for k in range(h)]
                if not all(d in s.index for d in days):
                    continue
                for k, d in enumerate(days, start=1):
                    targets[k].append(float(s.loc[d]))
            meta.append((key, origin))
            feats.append(f)
    X = pd.DataFrame(feats, columns=FEATURE_COLUMNS)
    meta_df = pd.DataFrame(meta, columns=["series_key", "origin"])
    y = {k: pd.Series(v, index=X.index) for k, v in targets.items()} if with_targets else None
    return X, meta_df, y


def training_origins(series: dict[str, pd.Series], plan: SplitPlan, cfg: Exp001Config = EXP001_CONFIG) -> dict[str, list[date]]:
    """Every daily origin whose features are computable and whose last target day is on
    or before plan.train_target_end -- so no training target falls in dev/cal/test."""
    deepest = max(max(cfg.lag_days), max(cfg.rolling_windows))
    last = plan.train_target_end - timedelta(days=cfg.horizon_days - 1)
    out = {}
    for key, s in series.items():
        first = s.index.min().date() + timedelta(days=deepest)
        out[key] = [first + timedelta(days=i) for i in range((last - first).days + 1)] if last >= first else []
    return out


def fit_m03(series: dict[str, pd.Series], plan: SplitPlan, h: int) -> tuple[LightGBMCandidateArtifact, dict]:
    X_tr, _, y_tr = feature_rows(series, training_origins(series, plan), h, with_targets=True)
    X_va, _, y_va = feature_rows(series, {k: list(plan.dev_origins) for k in series}, h, with_targets=True)
    if X_tr.empty or X_va.empty:
        raise ValueError(f"LightGBM has no rows to fit (train={len(X_tr)}, dev={len(X_va)})")
    artifact = train_lightgbm_candidate(X_tr, y_tr, X_va, y_va, horizon_days=h, quantiles=QUANTILES)
    return artifact, {"train_rows": len(X_tr), "dev_rows": len(X_va)}


def predict_m03(artifact: LightGBMCandidateArtifact, series: dict[str, pd.Series], origins: tuple[date, ...], h: int) -> pd.DataFrame:
    X, meta, _ = feature_rows(series, {k: list(origins) for k in series}, h, with_targets=False)
    if X.empty:
        return pd.DataFrame(columns=PRED_COLUMNS)
    parts = []
    for k in range(1, h + 1):
        q = np.column_stack([artifact.predict(k, quantile, X) for quantile in QUANTILES])
        part = meta.copy()
        part["target_date"] = [o + timedelta(days=k - 1) for o in meta["origin"]]
        part[["q10", "q50", "q90"]] = _tidy_quantiles(q)
        parts.append(part)
    return pd.concat(parts, ignore_index=True)[PRED_COLUMNS]


def _tidy_quantiles(q: np.ndarray) -> np.ndarray:
    """Independent per-quantile models can cross, and none is bounded below. Sales cannot
    be negative, so values are clipped at 0 and each row's quantiles sorted ascending.
    Both are disclosed post-processing steps, recorded in the training config."""
    return np.sort(np.clip(q, 0.0, None), axis=1)


# --- M-04 NHITS ------------------------------------------------------------------------

def nhits_training_frame(series: dict[str, pd.Series], plan: SplitPlan) -> pd.DataFrame:
    """History before the first calibration origin. train_nhits_candidate holds out the
    last 7 days of it (the final dev window) as its validation set."""
    from ml.pipeline.nhits_model import build_long_frame

    return build_long_frame({k: _history_before(s, plan.calibration_origins[0]) for k, s in series.items()})


def predict_m04(model_dir: Path, series: dict[str, pd.Series], origins: tuple[date, ...]) -> pd.DataFrame:
    from neuralforecast import NeuralForecast

    from ml.pipeline.nhits_model import build_long_frame

    nf = NeuralForecast.load(path=str(model_dir))
    parts = []
    for origin in origins:
        hist = build_long_frame({k: _history_before(s, origin) for k, s in series.items()})
        if hist.empty:
            continue
        p = nf.predict(df=hist).reset_index(drop=False)
        q = _tidy_quantiles(p[["NHITS-lo-80.0", "NHITS-median", "NHITS-hi-80.0"]].to_numpy(dtype=float))
        part = pd.DataFrame({
            "series_key": p["unique_id"].astype(str), "origin": origin,
            "target_date": pd.to_datetime(p["ds"]).dt.date, "q10": q[:, 0], "q50": q[:, 1], "q90": q[:, 2],
        })
        parts.append(part)
    return pd.concat(parts, ignore_index=True)[PRED_COLUMNS] if parts else pd.DataFrame(columns=PRED_COLUMNS)


# --- evaluation ------------------------------------------------------------------------

def _pinball(y: np.ndarray, q_pred: np.ndarray, alpha: float) -> np.ndarray:
    diff = y - q_pred
    return np.maximum(alpha * diff, (alpha - 1) * diff)


def evaluate(preds: pd.DataFrame, actuals: pd.DataFrame, in_stock: dict[tuple[str, date], bool] | None) -> dict[str, dict]:
    """Metrics per cohort. 'all_days' scores every real observed target day; 'in_stock_days'
    only days with no recorded stockout hour -- the eligible observed outcomes, because on a
    stockout day observed sales understate demand. Point metrics use q50; pinball and
    80% interval coverage only exist for candidates that produce quantiles."""
    keys = ["series_key", "origin", "target_date"]
    if preds.duplicated(keys).any() or actuals.duplicated(keys).any():
        raise ValueError("duplicate evaluation keys")
    merged = preds.merge(actuals, on=keys, how="outer", validate="one_to_one", indicator=True)
    if not (merged["_merge"] == "both").all():
        raise ValueError("prediction/actual key mismatch: evaluation must use exactly the same observations")
    if not np.isfinite(merged[["q50", "actual"]].to_numpy(float)).all():
        raise ValueError("evaluation contains non-finite point predictions or targets")
    for column in ("q10", "q90"):
        if merged[column].notna().any() and (not merged[column].notna().all() or not np.isfinite(merged[column].to_numpy(float)).all()):
            raise ValueError("partial or non-finite quantile predictions")
    out: dict[str, dict] = {}
    cohorts = {"all_days": merged}
    if in_stock is not None:
        mask = [in_stock.get((k, d), False) for k, d in zip(merged["series_key"], merged["target_date"])]
        cohorts["in_stock_days"] = merged[np.array(mask, dtype=bool)]
    for name, df in cohorts.items():
        if df.empty:
            out[name] = {"n": 0, "mae": None, "wape": None, "signed_bias": None, "pinball_loss": None, "coverage": None}
            continue
        y = df["actual"].to_numpy(float)
        p50 = df["q50"].to_numpy(float)
        err = p50 - y
        total = np.abs(y).sum()
        has_q = df["q10"].notna().all() and df["q90"].notna().all()
        pinball = coverage = None
        if has_q:
            q10, q90 = df["q10"].to_numpy(float), df["q90"].to_numpy(float)
            pinball = float(np.mean([_pinball(y, q10, 0.1).mean(), _pinball(y, p50, 0.5).mean(), _pinball(y, q90, 0.9).mean()]))
            coverage = float(np.mean((y >= q10) & (y <= q90)))
        out[name] = {
            "n": int(len(df)), "mae": float(np.abs(err).mean()), "wape": float(np.abs(err).sum() / total) if total > 0 else None,
            "signed_bias": float(err.mean()), "pinball_loss": pinball, "coverage": coverage,
        }
    return out
