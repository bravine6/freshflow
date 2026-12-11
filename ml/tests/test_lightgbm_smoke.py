"""Smoke test for ml/pipeline/lightgbm_model.py (M-03): confirms the real EXP-001 grid
(num_leaves x min_data_in_leaf x learning_rate, per (step, quantile) pair) actually runs
end-to-end against the installed lightgbm==4.7.0, and that a saved artefact reloads and
reproduces identical predictions -- the Step 8 completion gate ("register a candidate
only after its artefact can be reloaded and reproduce predictions") applied at unit scale.

The feature/target values below are entirely SYNTHETIC (a fixed-seed linear relationship
plus noise). This is a code-correctness smoke test of the training/save/reload machinery,
never a trained candidate, never persisted to the application database, and never
presented as having learned the retailer's real demand.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from ml.pipeline.lightgbm_model import FEATURE_COLUMNS, LightGBMCandidateArtifact, QUANTILES_RESEARCH_REPORTING, train_lightgbm_candidate

HORIZON_DAYS = 7


def _synthetic_frame(n_rows: int, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    data = {col: rng.normal(loc=10.0, scale=2.0, size=n_rows) for col in FEATURE_COLUMNS if col != "weekday"}
    data["weekday"] = rng.integers(0, 7, size=n_rows).astype(float)
    return pd.DataFrame(data, index=np.arange(n_rows))


def _synthetic_targets(X: pd.DataFrame, seed: int) -> dict[int, pd.Series]:
    rng = np.random.default_rng(seed)
    targets: dict[int, pd.Series] = {}
    for step in range(1, HORIZON_DAYS + 1):
        noise = rng.normal(scale=0.5, size=len(X))
        y = 2.0 * X["lag_1"] + 0.5 * X["rolling_mean_7"] - 0.3 * X["rolling_mean_14"] + step * 0.1 + noise
        targets[step] = pd.Series(y.values, index=X.index)
    return targets


@pytest.fixture(scope="module")
def trained_artifact(tmp_path_factory) -> tuple[LightGBMCandidateArtifact, pd.DataFrame]:
    X_train = _synthetic_frame(400, seed=1)
    X_val = _synthetic_frame(100, seed=2)
    y_train_by_step = _synthetic_targets(X_train, seed=11)
    y_val_by_step = _synthetic_targets(X_val, seed=12)

    artifact = train_lightgbm_candidate(
        X_train, y_train_by_step, X_val, y_val_by_step,
        horizon_days=HORIZON_DAYS, quantiles=QUANTILES_RESEARCH_REPORTING,
    )
    return artifact, X_val


def test_trains_one_booster_per_step_quantile_pair(trained_artifact):
    artifact, _ = trained_artifact
    assert len(artifact.boosters) == HORIZON_DAYS * len(QUANTILES_RESEARCH_REPORTING)
    for step in range(1, HORIZON_DAYS + 1):
        for q in QUANTILES_RESEARCH_REPORTING:
            assert (step, q) in artifact.boosters
            assert (step, q) in artifact.chosen_params
            assert "validation_pinball" in artifact.chosen_params[(step, q)]


def test_predict_returns_correct_length(trained_artifact):
    artifact, X_val = trained_artifact
    preds = artifact.predict(step=1, quantile=0.5, X=X_val)
    assert len(preds) == len(X_val)
    assert all(np.isfinite(p) for p in preds)


def test_quantiles_are_not_wildly_out_of_order_on_average(trained_artifact):
    # Not a strict monotonicity guarantee (LightGBM quantile regression can still cross
    # locally), but on average the 0.1 booster should predict below the 0.9 booster for
    # the same step -- a sanity check that alpha was actually wired to the right booster.
    artifact, X_val = trained_artifact
    low = np.mean(artifact.predict(step=3, quantile=0.1, X=X_val))
    high = np.mean(artifact.predict(step=3, quantile=0.9, X=X_val))
    assert low < high


def test_save_reload_reproduces_identical_predictions(trained_artifact, tmp_path):
    artifact, X_val = trained_artifact
    save_path = tmp_path / "lightgbm_candidate.pkl"
    artifact.save(save_path)
    assert save_path.exists()

    reloaded = LightGBMCandidateArtifact.load(save_path)
    for step in (1, 4, 7):
        for q in QUANTILES_RESEARCH_REPORTING:
            original = artifact.predict(step=step, quantile=q, X=X_val)
            after_reload = reloaded.predict(step=step, quantile=q, X=X_val)
            assert original == after_reload
