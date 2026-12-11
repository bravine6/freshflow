"""Smoke test for ml/pipeline/nhits_model.py (M-04): runs the REAL, unmodified
train_nhits_candidate (both EXP-001 mlp_units variants x all 3 seeds, max_steps=500
each) against a tiny SYNTHETIC multi-series panel, confirms a candidate is selected and
its saved artefact reloads and reproduces predictions deterministically -- the Step 8
completion gate applied at unit scale.

The two series below are entirely SYNTHETIC (fixed, simple weekly-cycle patterns). This
is a code-correctness smoke test of the training/save/reload machinery only. It is never
persisted to the application database and never presented as a trained/evaluated
candidate against the retailer's real demand -- the real EXP-001 protocol requires 77
contiguous real days per series (see test_features.py), far more than the single real
2-day run currently reachable in this environment.
"""
from __future__ import annotations

import pandas as pd
import pytest

from ml.pipeline.nhits_model import HORIZON, INPUT_SIZE, MLP_UNITS_VARIANTS, SEEDS, build_long_frame, train_nhits_candidate


def _synthetic_daily_series(n_days: int, weekly_amplitude: float, offset: float) -> pd.Series:
    dates = pd.date_range("2024-01-01", periods=n_days, freq="D")
    values = [offset + weekly_amplitude * (i % 7) for i in range(n_days)]
    return pd.Series(values, index=dates)


@pytest.fixture(scope="module")
def synthetic_long_frame() -> pd.DataFrame:
    daily_by_series = {
        "synthetic_series_a": _synthetic_daily_series(60, weekly_amplitude=1.0, offset=5.0),
        "synthetic_series_b": _synthetic_daily_series(50, weekly_amplitude=0.5, offset=2.0),
        "synthetic_series_too_short": _synthetic_daily_series(20, weekly_amplitude=1.0, offset=1.0),
    }
    return build_long_frame(daily_by_series)


def test_build_long_frame_drops_series_shorter_than_input_size_plus_horizon(synthetic_long_frame):
    assert INPUT_SIZE + HORIZON == 35
    ids = set(synthetic_long_frame["unique_id"].unique())
    assert ids == {"synthetic_series_a", "synthetic_series_b"}  # the 20-day series was dropped, not padded


@pytest.fixture(scope="module")
def trained_artifact(synthetic_long_frame, tmp_path_factory):
    artefact_dir = tmp_path_factory.mktemp("nhits_artefacts")
    artifact = train_nhits_candidate(synthetic_long_frame, artefact_dir)
    return artifact


def test_train_nhits_candidate_selects_one_of_the_declared_variants(trained_artifact):
    artifact = trained_artifact
    assert artifact is not None
    assert artifact.chosen_mlp_units in MLP_UNITS_VARIANTS
    assert artifact.chosen_seed in SEEDS
    assert artifact.validation_loss == pytest.approx(artifact.validation_loss)  # finite, not NaN
    import math
    assert math.isfinite(artifact.validation_loss)


def test_train_nhits_candidate_returns_none_for_empty_frame():
    assert train_nhits_candidate(pd.DataFrame(columns=["unique_id", "ds", "y"]), None) is None


def test_saved_artifact_reloads_and_reproduces_predictions_deterministically(trained_artifact):
    from neuralforecast import NeuralForecast

    artifact = trained_artifact
    assert artifact.model_path.exists()

    reloaded = NeuralForecast.load(path=str(artifact.model_path))
    first = reloaded.predict()
    second = reloaded.predict()

    assert set(first["unique_id"].unique()) == {"synthetic_series_a", "synthetic_series_b"}
    assert len(first) == len(second)
    value_cols = [c for c in first.columns if c not in ("unique_id", "ds")]
    assert value_cols  # at least one forecast column produced
    for col in value_cols:
        assert first[col].notna().all()
        assert (first[col].to_numpy() == second[col].to_numpy()).all()  # deterministic inference, no retraining
