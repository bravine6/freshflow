#!/usr/bin/env python3
"""Pick one real series and show its out-of-sample forecasts next to the sales later recorded.

    .venv/bin/python scripts/demo_series.py                  # live run, rule-based series
    .venv/bin/python scripts/demo_series.py --run <run_id>   # a specific saved run
    .venv/bin/python scripts/demo_series.py --series 0/38    # a specific store/product (encoded)

Everything printed comes from one real execution: the run's saved final-test predictions
(predictions_final_test_<model>.csv, written before the run was scored) and the observed
sales and stockout flags in the database. Nothing is re-trained or re-predicted here.

Selection rule (repeatable): among the run's final-test series, the one with the most
in-stock target days; ties go to the lowest encoded store, then product. The result is
written to ml/artefacts/demo/ (gitignored) as Markdown and CSV, with the run id, dataset
revision, file hashes and code version, so a backup recording can be traced to it.

Read the per-series errors as an illustration of one series only. The model comparison
across all series is the final-test table in the run's evaluation.json and on the
Forecasts screen.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from validation_common import REPO_ROOT, code_version, org_id  # noqa: E402

from sqlalchemy import select, text  # noqa: E402

from app.core.db import SessionLocal, set_tenant_scope  # noqa: E402
from app.models.observations_forecasting import ModelVersion  # noqa: E402
from app.services.training import ARTEFACT_ROOT  # noqa: E402

MODELS = ("M-01", "M-02", "M-03", "M-04")
OUT_DIR = REPO_ROOT / "ml" / "artefacts" / "demo"
HISTORY_DAYS = 14


def live_run(db, org) -> str | None:
    ids = {mv.config.get("training_run_id") for mv in db.execute(
        select(ModelVersion).where(ModelVersion.organisation_id == org, ModelVersion.track == "S")).scalars()}
    ids.discard(None)
    return sorted(ids)[-1] if ids else None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", help="run id under ml/artefacts/runs (default: the live run, else the newest)")
    ap.add_argument("--series", help="encoded store/product, e.g. 0/38 (default: the selection rule)")
    args = ap.parse_args()

    org = org_id()
    db = SessionLocal()
    try:
        set_tenant_scope(db, str(org))
        run_id = args.run or live_run(db, org)
        if run_id is None:
            done = sorted(d.name for d in ARTEFACT_ROOT.glob("*") if (d / "evaluation.json").exists())
            if not done:
                sys.exit("No training run on this machine yet. Run scripts/run_training.py first.")
            run_id = done[-1]
            print(f"note: no promoted run recorded; using the newest saved run {run_id}")
        run_dir = ARTEFACT_ROOT / run_id
        if not run_dir.exists():
            sys.exit(f"Run folder not found: {run_dir}")

        preds = {}
        for code in MODELS:
            f = run_dir / f"predictions_final_test_{code}.csv"
            if f.exists():
                p = pd.read_csv(f, parse_dates=["origin", "target_date"])
                p["origin"], p["target_date"] = p["origin"].dt.date, p["target_date"].dt.date
                preds[code] = p
        if not preds:
            sys.exit(f"{run_id} has no saved final-test predictions.")
        keys = sorted(set().union(*(set(p["series_key"].astype(str)) for p in preds.values())))

        refs = pd.read_sql(text(
            "SELECT entity_id::text AS series_key, encoded_store_ref AS store, encoded_product_ref AS product "
            "FROM series WHERE organisation_id = :org AND entity_id::text = ANY(:keys)"),
            db.connection(), params={"org": str(org), "keys": keys})
        obs = pd.read_sql(text(
            "SELECT so.series_id::text AS series_key, so.event_date, max(so.sale_amount_source_scale) AS observed, "
            "(SELECT bool_and(a.raw_stockout_flag = 0) FROM availability_observation a "
            " WHERE a.organisation_id = so.organisation_id AND a.series_id = so.series_id AND a.event_date = so.event_date) AS in_stock "
            "FROM sales_observation so WHERE so.organisation_id = :org AND so.grain = 'DAILY' AND so.series_id::text = ANY(:keys) "
            "GROUP BY so.organisation_id, so.series_id, so.event_date"),
            db.connection(), params={"org": str(org), "keys": keys})
    finally:
        db.close()

    obs["observed"] = obs["observed"].astype(float)
    obs["in_stock"] = obs["in_stock"].fillna(False).astype(bool)  # no availability record = not known in stock
    targets = next(iter(preds.values()))[["series_key", "origin", "target_date"]].astype({"series_key": str})
    scored = targets.merge(obs, left_on=["series_key", "target_date"], right_on=["series_key", "event_date"], how="left")

    refs["store_n"] = pd.to_numeric(refs["store"], errors="coerce")
    refs["product_n"] = pd.to_numeric(refs["product"], errors="coerce")
    if args.series:
        store, _, product = args.series.partition("/")
        pick = refs[(refs["store"] == store) & (refs["product"] == product)]
        if pick.empty:
            sys.exit(f"{args.series} is not among this run's {len(keys)} final-test series.")
        rule = f"chosen by name ({args.series})"
    else:
        counts = scored.groupby("series_key")["in_stock"].sum().rename("in_stock_days").reset_index()
        ranked = refs.merge(counts, on="series_key").sort_values(["in_stock_days", "store_n", "product_n"], ascending=[False, True, True])
        pick = ranked.head(1)
        rule = "most in-stock final-test days; ties to the lowest encoded store, then product"
    key, store, product = pick.iloc[0]["series_key"], pick.iloc[0]["store"], pick.iloc[0]["product"]

    rows = scored[scored["series_key"] == key][["origin", "target_date", "observed", "in_stock"]].copy()
    for code, p in preds.items():
        sub = p[p["series_key"].astype(str) == key][["origin", "target_date", "q10", "q50", "q90"]]
        sub = sub.rename(columns={"q50": code, "q10": f"{code}_q10", "q90": f"{code}_q90"})
        rows = rows.merge(sub, on=["origin", "target_date"], how="left")
    rows = rows.sort_values(["origin", "target_date"]).reset_index(drop=True)
    rows.insert(2, "horizon_day", [(t - o).days + 1 for o, t in zip(rows["origin"], rows["target_date"])])

    origins = sorted(rows["origin"].unique())
    first_origin = origins[0]
    hist = obs[(obs["series_key"] == key) & (obs["event_date"] < first_origin)
               & (obs["event_date"] >= first_origin - timedelta(days=HISTORY_DAYS))].sort_values("event_date")

    src = json.loads((run_dir / "source_manifest.json").read_text()) if (run_dir / "source_manifest.json").exists() else {}
    summary = json.loads((run_dir / "run_summary.json").read_text()) if (run_dir / "run_summary.json").exists() else {}
    evaluation = json.loads((run_dir / "evaluation.json").read_text()) if (run_dir / "evaluation.json").exists() else {}
    selected = summary.get("selected_candidate") or evaluation.get("selected_candidate")
    ver = code_version()

    ins = rows[rows["in_stock"]]
    per_model = []
    for code in preds:
        if ins.empty or ins[code].isna().all():
            continue
        err = (ins[code] - ins["observed"]).abs()
        per_model.append((code, len(ins), err.mean()))

    def fmt(v) -> str:
        return "null" if pd.isna(v) else f"{v:.3f}"

    lines = [
        f"# Demonstration record: store {store} / product {product} (encoded)",
        "",
        f"- Run: `{run_id}`; models in run: {', '.join(preds)}; selected on calibration: {selected or 'not recorded'}",
        f"- Dataset: {src.get('dataset')} at revision `{src.get('pinned_revision')}`, licence {src.get('license')}",
        *[f"- Source file {f['filename']}: sha256 `{f['sha256']}`" for f in src.get("source_files", []) if f.get("sha256")],
        f"- Code: commit `{ver['commit']}`" + (" (with uncommitted changes)" if ver["uncommitted_changes"] else ""),
        f"- Selection rule: {rule}",
        f"- Forecast origins (cut-offs): {', '.join(str(o) for o in origins)}. At each origin only data dated before it was known; "
        f"the forecast covers the origin and the 6 days after (horizon 7).",
        "- Scale: normalised sales as published (not units, kg or money).",
        "",
        f"## Observed history, {HISTORY_DAYS} days before the first cut-off",
        "",
        "| Date | Observed sales | In stock all day |",
        "| --- | --- | --- |",
        *[f"| {r.event_date} | {r.observed:.3f} | {'yes' if r.in_stock else 'no'} |" for r in hist.itertuples()],
        "",
        "## Final-test forecasts against the sales later recorded",
        "",
        "Forecast = median (q50); M-03 and M-04 also give a 10th-90th percentile range. These predictions were saved before "
        "the run was scored and were never used to choose a model.",
        "",
        "| Origin | Target date | Day | Observed | In stock | " + " | ".join(
            f"{c}" + (" (range)" if c in ("M-03", "M-04") else "") for c in preds) + " |",
        "| --- " * (5 + len(preds)) + "|",
    ]
    for _, r in rows.iterrows():
        lines.append(f"| {r['origin']} | {r['target_date']} | {r['horizon_day']} | {fmt(r['observed'])} | "
                     f"{'yes' if r['in_stock'] else 'no'} | " + " | ".join(_cell(r, c) for c in preds) + " |")
    lines += [
        "",
        "## Error on this series only (in-stock days)",
        "",
        "Stockout days are excluded because sales on those days understate demand. One series is an illustration, not evidence "
        "of which model is better; use the run's final-test table across all series for that.",
        "",
        "| Model | In-stock days | MAE (normalised) |",
        "| --- | --- | --- |",
        *[f"| {c} | {n} | {m:.3f} |" for c, n, m in per_model],
    ]
    if not per_model:
        lines.append("| - | 0 | no in-stock days for this series |")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stem = f"{run_id}_store{store}_product{product}"
    (OUT_DIR / f"{stem}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    rows.to_csv(OUT_DIR / f"{stem}.csv", index=False)
    print("\n".join(lines))
    print(f"\nwritten: {OUT_DIR / (stem + '.md')} and .csv")


def _cell(row: pd.Series, code: str) -> str:
    mid, lo, hi = row.get(code), row.get(f"{code}_q10"), row.get(f"{code}_q90")
    if pd.isna(mid):
        return "null"
    if code in ("M-03", "M-04") and not pd.isna(lo) and not pd.isna(hi):
        return f"{mid:.3f} ({lo:.3f}-{hi:.3f})"
    return f"{mid:.3f}"


if __name__ == "__main__":
    main()
