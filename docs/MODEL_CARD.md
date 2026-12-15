# Model card — FreshFlow track S forecasting candidates (EXP-001)

Status: **research models on public data only, not approved for ordering.** Card written 15 Dec 2026 for release v0.10.0.

## What the models do

The models forecast daily sales for one encoded store/product series for the next **7 days**. Scale is the **published normalised sales scale** of FreshRetailNet-50K, not units, kilograms or money.

They are trained on observed sales ("track S"), and stockout days are kept in training. **Track A**, an availability-adjusted demand target, is **not trained**: it needs hourly sales (`hours_sale`), which are not mapped yet (DF-18).

| Code | Model | Settings (all fixed before the final test) |
|---|---|---|
| M-01 | Seasonal naive | Same weekday one week earlier |
| M-02 | Moving average | Window 7, 14 or 28 days, chosen on dev windows only |
| M-03 | LightGBM | Direct per horizon day and quantile (10th, 50th, 90th). Features: lags 1, 7, 14 and 28; rolling means over 7, 14 and 28 days; weekday of the origin. Small grid; early stopping on dev |
| M-04 | NHITS (NeuralForecast) | 7-day output, quantiles 10/50/90, fixed seeds, no scaling or padding |

Package versions are pinned in `requirements.lock.txt`: lightgbm 4.7.0, neuralforecast 3.4.0, torch 2.15.0, pandas 3.1.2.

## Data

- **Source:** FreshRetailNet-50K, publisher Dingdong-Inc, pinned revision `c374e85975c82816c495acfa904cc55ab14a47d3`, licence CC BY 4.0. File SHA-256 values are checked on import.
- **Stored unchanged:** `sale_amount` is kept as published, on the normalised scale. The 24 hourly stock flags are stored as availability observations. Store and product IDs stay as the encoded values.
- **Not used:** weather, discount, holiday and activity fields. Each would need proof that its value was known before the cut-off.
- **No generated data:** no generated rows, labels or censoring masks enter training.

**Split (EXP-001), laid out backwards from the last day common to all series:**

| Part | Length | Use |
|---|---|---|
| Final test | Last 14 days (2 origins) | Untouched until a model is chosen |
| Calibration | 14 days (2 origins) | Used to choose the model |
| Dev | 3 windows of 7 days | Early stopping and M-02 window choice |
| Train | All earlier days | Fitting |

A series needs **at least 77 contiguous real days** to take part.

At origin τ, only data dated before τ is known, and the forecast covers τ to τ+6.

## How a model becomes servable

1. Training saves a candidate run under `ml/artefacts/runs/<run_id>/`. The run holds:
   - the models;
   - final-test predictions;
   - source, split and feature manifests;
   - the configuration;
   - an evaluation;
   - SHA-256 hashes of the model files.
2. The run is marked eligible only after each saved model is reloaded and reproduces its own final-test predictions.
3. A Data Scientist reviews the run and promotes it with `scripts/promote_run.py`. A name and a reason are required, the file hashes are re-checked, and the promotion is audited. Retraining never promotes automatically.

## Measured performance

These results are the only real ones so far. They come from run `20261215T035304Z`, executed on Bravine's machine on 15 Dec 2026:
- The import was limited to `--max-rows 10000` per file.
- 111 series were used. 1,319 were excluded: they appear only in the eval file, so their history is far shorter than the 77 days required.
- The table covers the final test on in-stock days, n = 598. These are days with no recorded stockout hour, where observed sales stand for demand.

| Model | MAE | WAPE | Signed bias | Pinball loss | 80% interval coverage |
|---|---|---|---|---|---|
| M-04 NHITS | 0.4738 | 0.3813 | −0.0900 | 0.1519 | 75.1% |
| M-02 moving average | 0.4757 | 0.3828 | −0.1040 | – | – |
| M-03 LightGBM (chosen on calibration) | 0.4761 | 0.3831 | −0.1579 | 0.1528 | 71.6% |
| M-01 seasonal naive | 0.5128 | 0.4127 | −0.0567 | – | – |

Definitions:
- **WAPE** is total absolute error divided by total observed sales.
- **Signed bias** is (forecast − observed) / observed. A negative value means the forecast is too low.
- **Pinball loss** is averaged over the 10th, 50th and 90th quantiles.

How to read these results:
- M-04, M-02 and M-03 are within 0.0023 MAE of each other. Neither learned model is shown to beat the moving average.
- All models forecast too low on in-stock days. One likely reason is that training targets include stockout days, where sales understate demand.
- The 80% intervals cover only 72–75% of outcomes, so they are too narrow (DF-17).
- The 111 series are the first in file order, from one run. Results by horizon, store and category, and a paired bootstrap against M-02, come from `scripts/evaluate_models.py`. That report has not yet been produced on the real run.

## Limits on use

- **Not for ordering.** Forecasts are on a normalised scale with encoded products. They cannot be converted into units or orders without a retailer's verified unit contract.
- **No transfer to a store.** These results say nothing about a retailer's own products. A pilot store needs its own import, training and evaluation before any model is eligible there.
- **Censored demand.** Sales on stockout days are not demand. This release scores only in-stock days and estimates no lost demand.
- **No personal data** is used.

## Owners

- **Model review and promotion:** Bravine Cheruiyot (Data Scientist role, research release).
- **Operational model owner for a pilot:** unassigned.
