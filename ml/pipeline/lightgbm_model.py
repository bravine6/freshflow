"""M-03: direct per-horizon-per-quantile LightGBM, exact grid from EXP-001.

"Direct per-horizon-per-quantile" means one independent LightGBM booster per
(forecast_step, quantile) pair — horizon_days x len(quantiles) boosters in total. Each is
trained with objective='quantile' at that alpha, selected by the EXP-001 grid using an
early-stopping validation split, never evaluated or selected against the final test window.
"""
from __future__ import annotations

import pickle
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import lightgbm as lgb
import pandas as pd

QUANTILES_RESEARCH_REPORTING = (0.1, 0.5, 0.9)
NUM_LEAVES_GRID = (15, 31)
MIN_DATA_IN_LEAF_GRID = (20, 50)
LEARNING_RATE_GRID = (0.03, 0.1)
MAX_ROUNDS = 1000
EARLY_STOPPING_ROUNDS = 50
SEED = 1

FEATURE_COLUMNS = ["lag_1", "lag_7", "lag_14", "lag_28", "rolling_mean_7", "rolling_mean_14", "rolling_mean_28", "weekday"]


@dataclass
class LightGBMCandidateArtifact:
    boosters: dict[tuple[int, float], Any] = field(default_factory=dict)  # (step, quantile) -> lgb.Booster
    chosen_params: dict[tuple[int, float], dict] = field(default_factory=dict)
    feature_columns: list[str] = field(default_factory=lambda: list(FEATURE_COLUMNS))
    horizon_days: int = 7
    quantiles: tuple[float, ...] = QUANTILES_RESEARCH_REPORTING

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as f:
            pickle.dump(self, f)

    @staticmethod
    def load(path: Path) -> "LightGBMCandidateArtifact":
        with path.open("rb") as f:
            return pickle.load(f)

    def predict(self, step: int, quantile: float, X: pd.DataFrame) -> list[float]:
        booster = self.boosters[(step, quantile)]
        return list(booster.predict(X[self.feature_columns]))


def train_lightgbm_candidate(
    X_train: pd.DataFrame,
    y_train_by_step: dict[int, pd.Series],
    X_val: pd.DataFrame,
    y_val_by_step: dict[int, pd.Series],
    horizon_days: int = 7,
    quantiles: tuple[float, ...] = QUANTILES_RESEARCH_REPORTING,
) -> LightGBMCandidateArtifact:
    """Fits one booster per (step, quantile), grid-searching num_leaves x
    min_data_in_leaf x learning_rate on the validation split via early stopping — never on
    the final test window, which this function never receives."""
    artifact = LightGBMCandidateArtifact(horizon_days=horizon_days, quantiles=quantiles)

    for step in range(1, horizon_days + 1):
        y_tr = y_train_by_step[step]
        y_va = y_val_by_step[step]
        rows_tr = X_train.loc[y_tr.index]
        rows_va = X_val.loc[y_va.index]

        for q in quantiles:
            best_booster, best_params, best_score = None, None, None
            for num_leaves in NUM_LEAVES_GRID:
                for min_data_in_leaf in MIN_DATA_IN_LEAF_GRID:
                    for learning_rate in LEARNING_RATE_GRID:
                        params = dict(
                            objective="quantile", alpha=q, num_leaves=num_leaves,
                            min_data_in_leaf=min_data_in_leaf, learning_rate=learning_rate,
                            seed=SEED, verbosity=-1,
                        )
                        train_set = lgb.Dataset(rows_tr[FEATURE_COLUMNS], label=y_tr)
                        val_set = lgb.Dataset(rows_va[FEATURE_COLUMNS], label=y_va, reference=train_set)
                        booster = lgb.train(
                            params, train_set, num_boost_round=MAX_ROUNDS, valid_sets=[val_set],
                            callbacks=[lgb.early_stopping(EARLY_STOPPING_ROUNDS, verbose=False)],
                        )
                        score = booster.best_score["valid_0"][f"quantile"]
                        if best_score is None or score < best_score:
                            best_booster, best_params, best_score = booster, params, score
            artifact.boosters[(step, q)] = best_booster
            artifact.chosen_params[(step, q)] = {**best_params, "validation_pinball": best_score}

    return artifact
