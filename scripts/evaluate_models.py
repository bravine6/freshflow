#!/usr/bin/env python3
"""Step 9 model evaluation of a saved training run, from its saved artefacts.

    .venv/bin/python scripts/evaluate_models.py [--run <run_id>]   (default: latest run)

Reloads M-01..M-04 from ml/artefacts/runs/<run_id>/, rebuilds the same series and split
from the database, checks both against the run's manifests, re-predicts every rolling
origin (3 dev, 2 calibration) and the final 14-day holdout, checks the holdout
predictions equal the ones the run saved, then reports:
  - every model on the SAME observations, per split, labelled by what is measured:
      known-availability days = observed-sales errors conditional on source stock flags;
      all days = errors against observed sales (stockout days understate demand);
  - error by horizon day, by rolling origin, by store, by product category (when the
    source file is on disk), by sales-volume and stockout-frequency tercile;
  - how many days the known-availability subset keeps and how it differs (selection);
  - a paired bootstrap, resampling series, of each model's MAE difference vs M-02.
Read-only. Writes ml/artefacts/validation/models_<timestamp>/report.{json,md}.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from validation_common import REPO_ROOT, Report, org_id, sha256_file

from sqlalchemy import text  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.db import SessionLocal, set_tenant_scope  # noqa: E402
from app.services.training import load_observations  # noqa: E402
from ml.pipeline import experiment as ex  # noqa: E402
from ml.pipeline.features import EXP001_CONFIG  # noqa: E402
from ml.pipeline.lightgbm_model import LightGBMCandidateArtifact  # noqa: E402

MODELS = ("M-01", "M-02", "M-03", "M-04")
NAMES = {"M-01": "Seasonal naive", "M-02": "Moving average", "M-03": "LightGBM", "M-04": "NHITS"}


def metrics(df: pd.DataFrame) -> dict:
    if df.empty:
        return {"n": 0, "mae": None, "wape": None, "bias": None, "pinball": None, "coverage80": None}
    y, p = df["actual"].to_numpy(float), df["q50"].to_numpy(float)
    err = p - y
    total = np.abs(y).sum()
    out = {"n": int(len(df)), "mae": float(np.abs(err).mean()), "wape": float(np.abs(err).sum() / total) if total > 0 else None,
           "bias": float(err.mean()), "pinball": None, "coverage80": None}
    if df["q10"].notna().all() and df["q90"].notna().all():
        q10, q90 = df["q10"].to_numpy(float), df["q90"].to_numpy(float)
        pin = lambda q, a: np.maximum(a * (y - q), (a - 1) * (y - q)).mean()  # noqa: E731
        out["pinball"] = float(np.mean([pin(q10, 0.1), pin(p, 0.5), pin(q90, 0.9)]))
        out["coverage80"] = float(np.mean((y >= q10) & (y <= q90)))
    return out


def dir_digest(path: Path) -> str:
    h = hashlib.sha256()
    for f in sorted(p for p in path.rglob("*") if p.is_file()):
        h.update(f.relative_to(path).as_posix().encode())
        h.update(sha256_file(f).encode())
    return h.hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", help="run id under ml/artefacts/runs (default: latest)")
    ap.add_argument("--bootstrap", type=int, default=2000)
    args = ap.parse_args()
    runs_root = REPO_ROOT / "ml" / "artefacts" / "runs"
    runs = sorted(p.name for p in runs_root.glob("*") if (p / "evaluation.json").exists())
    if not runs:
        raise SystemExit("No completed training run found under ml/artefacts/runs. Run scripts/run_training.py first.")
    run_id = args.run or runs[-1]
    run = runs_root / run_id
    rep = Report("models")
    h = EXP001_CONFIG.horizon_days

    source_manifest = json.loads((run / "source_manifest.json").read_text())
    split_manifest = json.loads((run / "split_manifest.json").read_text())
    config = json.loads((run / "training_config.json").read_text())
    window = json.loads((run / "models" / "M-02.json").read_text())["window"]
    nhits_dir = run / "models" / "M-04" / "nhits_model"
    artefacts = {
        "M-01": sha256_file(run / "models" / "M-01.json"), "M-02": sha256_file(run / "models" / "M-02.json"),
        "M-03": sha256_file(run / "models" / "M-03.pkl"), "M-04": dir_digest(nhits_dir),
    }
    rep.context = {"training_run": run_id, "artefact_sha256": artefacts, "selected_on_calibration": config.get("selected_candidate"),
                   "m02_window": window, "source_files": source_manifest.get("source_files"),
                   "import_batches": [b["id"] for b in source_manifest.get("import_batches", [])]}

    org = org_id()
    db = SessionLocal()
    set_tenant_scope(db, str(org))
    try:
        daily, in_stock, _, conflicts = load_observations(db, org)
        store_of = dict(db.execute(text("SELECT entity_id::text, encoded_store_ref FROM series")).all())
        product_of = dict(db.execute(text("SELECT entity_id::text, encoded_product_ref FROM series")).all())
    finally:
        db.rollback()
        db.close()

    selection = ex.select_series(daily, EXP001_CONFIG)
    series = selection.series
    same_series = sorted(series) == sorted(source_manifest["series_ids"])
    rep.add("E01", "Lineage", "series rebuilt from the database are the series the run trained on", "Passed" if same_series else "Failed",
            f"{len(source_manifest['series_ids'])} series", f"{len(series)} series; identical={same_series}",
            exclusions=dict(selection.exclusions), conflicting_duplicate_days=conflicts)
    plan = ex.plan_split(selection.common_end, EXP001_CONFIG)
    same_split = all(plan.as_dict()[k] == split_manifest[k] for k in plan.as_dict())
    rep.add("E02", "Lineage", "split dates rebuilt equal the run's split manifest", "Passed" if same_split else "Failed",
            "identical", "identical" if same_split else f"rebuilt {plan.as_dict()} vs saved {split_manifest}")

    lgbm = LightGBMCandidateArtifact.load(run / "models" / "M-03.pkl")
    predict = {
        "M-01": lambda o: ex.predict_m01(series, o, h),
        "M-02": lambda o: ex.predict_m02(series, o, h, window),
        "M-03": lambda o: ex.predict_m03(lgbm, series, o, h),
        "M-04": lambda o: ex.predict_m04(nhits_dir, series, o),
    }
    # Final NHITS weights already used development-period targets. Replaying these
    # weights at earlier origins does not create out-of-sample development evidence.
    splits = {"dev retrospective rescore (not out-of-sample)": plan.dev_origins, "calibration (rolling origins)": plan.calibration_origins, "final test (holdout)": plan.test_origins}
    rep.add("E08", "Chronology", "independent development rolling-origin validation and governing protocol review",
            "Blocked", "models refitted using only pre-origin data; approved selection/early-stopping protocol",
            "saved final weights cannot establish out-of-sample development scores; the implemented calibration selection differs from the Step 5 draft. Historical holdout replay is reproducibility evidence, not a new untouched trial.")
    preds = {(s, m): predict[m](o) for s, o in splits.items() for m in MODELS}

    # E03: the reloaded models reproduce what the run saved for the holdout
    mismatched = []
    for m in MODELS:
        saved = pd.read_csv(run / f"predictions_final_test_{m}.csv", parse_dates=["origin", "target_date"])
        saved["origin"], saved["target_date"] = saved["origin"].dt.date, saved["target_date"].dt.date
        now = preds[("final test (holdout)", m)]
        key = ["series_key", "origin", "target_date"]
        a = saved.sort_values(key).reset_index(drop=True)
        b = now.sort_values(key).reset_index(drop=True)
        ok = (len(a) == len(b) and a[key].astype(str).equals(b[key].astype(str)))
        for column in ("q10", "q50", "q90"):
            ok = ok and np.array_equal(a[column].isna(), b[column].isna()) and np.allclose(
                a[column].astype(float), b[column].astype(float), atol=1e-6, rtol=0, equal_nan=True)
        if not ok:
            mismatched.append(m)
    rep.add("E03", "Reproducibility", "reloaded artefacts reproduce the holdout predictions the run saved", "Passed" if not mismatched else "Failed",
            "all keys and supported quantiles match (absolute tolerance 1e-6, rtol=0)", "identical" if not mismatched else f"differs: {mismatched}")

    # Join actuals and availability; keep only observations every model predicted (same rows for all).
    frames = {}
    for s, origins in splits.items():
        actual = ex.actuals_frame(series, origins, h)
        joined = {}
        for m in MODELS:
            try:
                ex.evaluate(preds[(s, m)], actual, in_stock)
            except ValueError as error:
                rep.add(f"E04-{s.split()[0]}-{m}", "Comparability", "complete identical evaluation observations",
                        "Failed", "one prediction for every actual key", str(error))
                rep.write()
                return
            joined[m] = preds[(s, m)].merge(actual, on=["series_key", "origin", "target_date"], validate="one_to_one")
        keys = set.intersection(*[set(zip(j.series_key, j.origin, j.target_date)) for j in joined.values()])
        for m, j in joined.items():
            j = j[[k in keys for k in zip(j.series_key, j.origin, j.target_date)]].copy()
            j["in_stock"] = [in_stock.get((k, d), False) for k, d in zip(j.series_key, j.target_date)]
            j["step"] = [(t - o).days + 1 for o, t in zip(j.origin, j.target_date)]
            j["store"] = j.series_key.map(store_of)
            frames[(s, m)] = j
        dropped = {m: len(preds[(s, m)]) - len(keys) for m in MODELS}
        rep.add(f"E04-{s.split()[0]}", "Comparability", f"{s}: every model scored on the same observations",
                "Passed", "identical row sets", f"{len(keys)} shared rows; rows dropped per model {dropped}")

    # Headline table: split x model x measure
    rows = []
    for s in splits:
        for m in MODELS:
            j = frames[(s, m)]
            for label, sub in (("known-availability observed sales (source flags; subset limitations apply)", j[j.in_stock]), ("all days, observed sales", j),
                               ("stockout days, observed sales (censored)", j[~j.in_stock])):
                rows.append({"split": s, "model": f"{m} {NAMES[m]}", "measure": label, **metrics(sub)})
    rep.tables["Accuracy by split (same observations for every model)"] = rows

    test = "final test (holdout)"
    first = frames[(test, "M-01")]
    rep.tables["Holdout sample"] = [{
        "first_target_date": str(min(first.target_date)), "last_target_date": str(max(first.target_date)),
        "series": int(first.series_key.nunique()), "target_days": int(len(first)),
        "known_availability_days": int(first.in_stock.sum()), "share_kept": round(float(first.in_stock.mean()), 4),
        "mean_sales_in_stock_days": round(float(first[first.in_stock].actual.mean()), 4) if first.in_stock.any() else None,
        "mean_sales_stockout_days": round(float(first[~first.in_stock].actual.mean()), 4) if (~first.in_stock).any() else None,
        "series_with_no_in_stock_day": int((first.groupby("series_key").in_stock.sum() == 0).sum()),
    }]

    rows = []
    for step in range(1, h + 1):
        r = {"horizon_day": step}
        for m in MODELS:
            j = frames[(test, m)]
            mm = metrics(j[j.in_stock & (j.step == step)])
            r[f"{m} MAE"], r["n"] = mm["mae"], mm["n"]
        rows.append(r)
    rep.tables["Holdout MAE by horizon day (known-availability days)"] = rows

    rows = []
    for s, origins in splits.items():
        for o in origins:
            r = {"split": s.split()[0], "origin": str(o)}
            for m in MODELS:
                j = frames[(s, m)]
                mm = metrics(j[j.in_stock & (j.origin == o)])
                r[f"{m} MAE"], r["n"] = mm["mae"], mm["n"]
            rows.append(r)
    rep.tables["MAE by rolling origin (known-availability days)"] = rows

    # Groups defined from training-period data only (before the first dev origin).
    train_end = pd.Timestamp(plan.dev_origins[0])
    vol = {k: float(s[s.index < train_end].mean()) for k, s in series.items()}
    so_rate = {k: float(np.mean([not in_stock.get((k, d.date()), False) for d in s.index[s.index < train_end]])) for k, s in series.items()}
    terc = lambda d: {k: ["low", "mid", "high"][min(2, int(3 * r))] for k, r in pd.Series(d).rank(pct=True, method="first").sub(1e-9).items()}  # noqa: E731
    groupings = {"store": lambda k: store_of.get(k), "sales-volume tercile": terc(vol).get, "stockout-frequency tercile": terc(so_rate).get}
    category = _categories(product_of, store_of)
    if category:
        groupings["product first category"] = lambda k: category.get(k)
    for gname, fn in groupings.items():
        rows = []
        for g in sorted({fn(k) for k in series}, key=str):
            r = {gname: g, "series": sum(fn(k) == g for k in series)}
            for m in MODELS:
                j = frames[(test, m)]
                mm = metrics(j[j.in_stock & (j.series_key.map(fn) == g)])
                r[f"{m} MAE"], r["n"] = mm["mae"], mm["n"]
            rows.append(r)
        rep.tables[f"Holdout MAE by {gname} (known-availability days)"] = rows
    if not category:
        rep.add("E05", "Groups", "product category breakdown", "Not executed", "first_category_id from the source file",
                "source file not on disk at data/raw/<revision>/train.parquet")

    # Paired bootstrap over series: MAE(model) - MAE(M-02) on holdout known-availability days.
    rng = np.random.default_rng(9)
    base = frames[(test, "M-02")]
    base = base[base.in_stock]
    keys = sorted(base.series_key.unique())
    rows = []
    for m in MODELS:
        if m == "M-02":
            continue
        j = frames[(test, m)]
        j = j[j.in_stock]
        per = pd.DataFrame({"m": j.groupby("series_key").apply(lambda g: np.abs(g.q50 - g.actual).sum()),
                            "b": base.groupby("series_key").apply(lambda g: np.abs(g.q50 - g.actual).sum()),
                            "n": base.groupby("series_key").size()}).reindex(keys).fillna(0)
        diffs = []
        for _ in range(args.bootstrap):
            pick = per.iloc[rng.integers(0, len(per), len(per))]
            diffs.append((pick.m.sum() - pick.b.sum()) / max(pick.n.sum(), 1))
        point = (per.m.sum() - per.b.sum()) / per.n.sum()
        lo, hi = np.percentile(diffs, [2.5, 97.5])
        rows.append({"model": f"{m} {NAMES[m]}", "MAE minus M-02": float(point), "95% low": float(lo), "95% high": float(hi),
                     "reading": "better than M-02" if hi < 0 else ("worse than M-02" if lo > 0 else "not distinguishable from M-02")})
    rep.tables["Holdout MAE difference vs moving average (paired bootstrap over series)"] = rows
    rep.add("E06", "Generalisation", "learned models vs the moving-average baseline on the holdout",
            "Passed", "a measured difference with an interval", "; ".join(f"{r['model']}: {r['reading']}" for r in rows),
            note=f"{args.bootstrap} resamples of {len(keys)} series; 'Passed' means the comparison executed, not that a model won")
    rep.add("E07", "Demand", "validation of uncensored (lost) demand estimates", "Not executed",
            "a stockout-adjusted model (track A)", "track A is not built; stockout-day sales are reported only as censored observed sales")
    rep.write()


def _categories(product_of: dict, store_of: dict) -> dict:
    """series id -> first_category_id from the source file, if it is on disk."""
    path = REPO_ROOT / "data" / "raw" / get_settings().hf_dataset_revision / "train.parquet"
    if not path.exists():
        return {}
    import pyarrow.parquet as pq

    pf = pq.ParquetFile(path)
    if "first_category_id" not in pf.schema_arrow.names:
        return {}
    wanted = {(s, product_of[k]) for k, s in store_of.items()}
    found: dict[tuple[str, str], str] = {}
    for batch in pf.iter_batches(batch_size=200_000, columns=["store_id", "product_id", "first_category_id"]):
        df = batch.to_pandas().drop_duplicates(["store_id", "product_id"])
        for r in df.itertuples():
            key = (str(r.store_id), str(r.product_id))
            if key in wanted:
                found[key] = str(r.first_category_id)
        if len(found) >= len(wanted):
            break
    return {k: found.get((s, product_of[k])) for k, s in store_of.items()}


if __name__ == "__main__":
    main()
