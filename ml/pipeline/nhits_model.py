"""M-04: NHITS via NeuralForecast, exact config from EXP-001 ("one justified neural
candidate... on the same real, chronological experiment").

Justification (carried from Step 5 S narrative): NHITS was chosen over a heavier
transformer because it is a strong, comparatively cheap multi-rate hierarchical
interpolation architecture for short-horizon (h=7) retail demand with a short lookback
(input_size=28), and its native multi-quantile loss (MQLoss) matches the project's own
"prediction range, not a fabricated confidence %" requirement directly.
"""
from __future__ import annotations

import pickle
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
from neuralforecast import NeuralForecast
from neuralforecast.losses.pytorch import MQLoss
from neuralforecast.models import NHITS

QUANTILES_RESEARCH_REPORTING = (0.1, 0.5, 0.9)
HORIZON = 7
INPUT_SIZE = 28
MLP_UNITS_VARIANTS = (
    [[64, 64], [64, 64], [64, 64]],
    [[128, 128], [128, 128], [128, 128]],
)
N_POOL_KERNEL_SIZE = [2, 2, 1]
N_FREQ_DOWNSAMPLE = [4, 2, 1]
LEARNING_RATE = 0.001
MAX_STEPS = 500
SEEDS = (1, 2, 3)


def build_long_frame(daily_by_series: dict[str, pd.Series]) -> pd.DataFrame:
    """daily_by_series: series_key -> pandas Series of sale_amount indexed by real
    event_date (DatetimeIndex). Produces the ['unique_id','ds','y'] long frame
    NeuralForecast expects. Series with fewer than input_size+horizon real observed days
    are dropped here (not padded) — NHITS cannot be fit on a window that was never
    observed, and start_padding_enabled=false per EXP-001 means NeuralForecast must not
    invent leading padding either."""
    frames = []
    min_len = INPUT_SIZE + HORIZON
    for series_key, s in daily_by_series.items():
        if len(s) < min_len:
            continue
        frames.append(pd.DataFrame({"unique_id": series_key, "ds": s.index, "y": s.values}))
    if not frames:
        return pd.DataFrame(columns=["unique_id", "ds", "y"])
    return pd.concat(frames, ignore_index=True).sort_values(["unique_id", "ds"])


@dataclass
class NHitsCandidateArtifact:
    model_path: Path
    chosen_mlp_units: list[list[int]]
    chosen_seed: int
    validation_loss: float

    def save_manifest(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as f:
            pickle.dump(self, f)

    @staticmethod
    def load_manifest(path: Path) -> "NHitsCandidateArtifact":
        with path.open("rb") as f:
            return pickle.load(f)


def train_nhits_candidate(train_long: pd.DataFrame, artefact_dir: Path) -> NHitsCandidateArtifact | None:
    """Trains both EXP-001 mlp_units variants across all three seeds (6 fits total),
    selects the lowest validation loss, and saves the winning NeuralForecast object to
    disk in a reloadable form. Returns None if train_long has no usable series (never
    fits on padded/invented rows)."""
    if train_long.empty:
        return None

    best_nf, best_cfg, best_loss = None, None, None
    for mlp_units in MLP_UNITS_VARIANTS:
        for seed in SEEDS:
            model = NHITS(
                h=HORIZON, input_size=INPUT_SIZE, loss=MQLoss(quantiles=list(QUANTILES_RESEARCH_REPORTING)),
                mlp_units=mlp_units, n_pool_kernel_size=N_POOL_KERNEL_SIZE, n_freq_downsample=N_FREQ_DOWNSAMPLE,
                learning_rate=LEARNING_RATE, max_steps=MAX_STEPS, random_seed=seed,
                scaler_type="identity", start_padding_enabled=False,
            )
            nf = NeuralForecast(models=[model], freq="D")
            nf.fit(df=train_long, val_size=HORIZON)
            # Empirically verified against the installed neuralforecast==3.4.0 /
            # pytorch-lightning==2.6.6: after fit(), nf.models[0].trainer raises
            # AttributeError (the model is detached from its Trainer), so the validation
            # loss must be read from the model's own recorded trajectory instead.
            trajectory = nf.models[0].valid_trajectories
            val_loss = float(trajectory[-1][1]) if trajectory else float("inf")
            if best_loss is None or val_loss < best_loss:
                best_nf, best_cfg, best_loss = nf, {"mlp_units": mlp_units, "seed": seed}, val_loss

    model_dir = artefact_dir / "nhits_model"
    best_nf.save(path=str(model_dir), overwrite=True)
    return NHitsCandidateArtifact(
        model_path=model_dir, chosen_mlp_units=best_cfg["mlp_units"], chosen_seed=best_cfg["seed"], validation_loss=best_loss,
    )
