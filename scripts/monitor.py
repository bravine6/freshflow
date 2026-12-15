#!/usr/bin/env python3
"""Monitoring checks for staging and the pilot. Read-only.

    .venv/bin/python scripts/monitor.py [--thresholds config/monitoring_thresholds.json]

Each check reports OK, WARN, ALERT, INFO (measured, no limit applies in this mode) or
BLOCKED (needs retailer data that does not exist). Exit code: 2 if any ALERT, 1 if any
WARN, else 0, so a scheduler can raise an alert from the exit code alone. Writes
ml/artefacts/monitoring/monitor_<timestamp>.json.

Limits come from the thresholds file, which is marked PROPOSED until a pilot agrees them.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from datetime import date, datetime, timedelta, timezone

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.validation_common import REPO_ROOT, code_version, org_id

from sqlalchemy import text  # noqa: E402

from app.core.db import SessionLocal, set_tenant_scope  # noqa: E402

RANK = {"OK": 0, "INFO": 0, "BLOCKED": 0, "WARN": 1, "ALERT": 2}


def observed_interval_coverage(group):
    keys = ["forecast_run_id", "series_id", "target_date"]
    lo, hi = group[group["quantile"] == 0.1], group[group["quantile"] == 0.9]
    if lo.empty and hi.empty:
        return None
    paired = lo.merge(hi, on=keys, how="outer", suffixes=("_lo", "_hi"), validate="one_to_one", indicator=True)
    if not (paired["_merge"] == "both").all() or not (paired.y_lo == paired.y_hi).all():
        raise ValueError("interval predictions/actuals have different keys or outcomes")
    return float(((paired.y_lo.astype(float) >= paired.v_lo.astype(float)) &
                  (paired.y_lo.astype(float) <= paired.v_hi.astype(float))).mean())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--thresholds", default=str(REPO_ROOT / "config" / "monitoring_thresholds.json"))
    args = ap.parse_args()
    t = json.loads(open(args.thresholds).read())
    pilot = t.get("mode") == "pilot"
    today = datetime.now(timezone.utc).date()
    results = []

    def add(check: str, status: str, value, limit, note: str = "") -> None:
        results.append({"check": check, "status": status, "value": value, "limit": limit, "note": note})
        print(f"[{status:7}] {check}: {value}" + (f" (limit {limit})" if limit is not None else "") + (f" -- {note}" if note else ""))

    org = org_id()
    db = SessionLocal()
    set_tenant_scope(db, str(org))
    q = lambda sql, **p: pd.read_sql(text(sql), db.connection(), params=p)  # noqa: E731
    try:
        # Data freshness and imports
        last_day = db.execute(text("SELECT max(event_date) FROM sales_observation")).scalar()
        age = (today - last_day).days if last_day else None
        status = ("ALERT" if age is None or age > t["max_data_age_days"] else "OK") if pilot else "INFO"
        add("data freshness (days since latest sales date)", status, age, t["max_data_age_days"] if pilot else None,
            "" if pilot else "research mode: the public dataset is static")
        batches = q("SELECT status, finished_at, started_at, total_source_rows, accepted_rows, rejected_rows FROM import_batch")
        done = batches[batches.status == "COMPLETED"]
        last_import = pd.to_datetime(done.finished_at).max() if len(done) else None
        imp_age = (today - last_import.date()).days if last_import is not None and not pd.isna(last_import) else None
        status = ("ALERT" if imp_age is None or imp_age > t["max_import_age_days"] else "OK") if pilot else "INFO"
        add("import freshness (days since last completed import)", status, imp_age, t["max_import_age_days"] if pilot else None)
        week = pd.Timestamp(today - timedelta(days=7), tz="UTC")
        failed = int(((batches.status == "FAILED") & (pd.to_datetime(batches.started_at, utc=True) >= week)).sum())
        add("failed imports in the last 7 days", "ALERT" if failed > t["max_failed_imports_last_7_days"] else "OK", failed, t["max_failed_imports_last_7_days"])
        if len(done):
            latest = done.sort_values("finished_at").iloc[-1]
            processed = (latest.accepted_rows or 0) + (latest.rejected_rows or 0)
            share = float(latest.rejected_rows or 0) / processed if processed else 0.0
            add("rejected (invalid or missing-field) row share, latest import", "WARN" if share > t["max_rejected_row_share"] else "OK",
                round(share, 4), t["max_rejected_row_share"])

        # Served model
        served = q("SELECT entity_id, candidate_code, registered_at, config->>'training_run_id' AS run FROM model_version "
                   "WHERE track = 'S' AND eligibility_status = 'ELIGIBLE' AND promoted_by_user_id IS NOT NULL ORDER BY candidate_code")
        if served.empty:
            add("a promoted model is being served", "WARN", "none", None, "no manual publication registered; inspect legacy forecast versions separately")
            run_id = None
        else:
            run_id = served.run.iloc[0]
            add("a promoted model is being served", "OK", f"run {run_id}: {', '.join(served.candidate_code)}", None)
            summary = REPO_ROOT / "ml/artefacts/runs" / run_id / "run_summary.json"
            started = (datetime.fromisoformat(json.loads(summary.read_text())["run_started"]).date()
                       if summary.is_file() else pd.Timestamp(served.registered_at.iloc[0]).date())
            run_age = (today - started).days
            add("age of the served training run (days)", "WARN" if run_age > t["max_served_run_age_days"] else "OK", run_age,
                t["max_served_run_age_days"], "retraining makes a candidate; promotion stays a reviewed decision")

        # Forecast accuracy on actuals that arrived after the forecast was made
        acc = q("SELECT mv.candidate_code, fr.entity_id AS forecast_run_id, fv.series_id, fv.target_date, fv.quantile, fv.value_normalised_scale AS v, so.sale_amount_source_scale AS y "
                "FROM forecast_value fv JOIN forecast_run fr ON fr.entity_id = fv.forecast_run_id "
                "JOIN model_version mv ON mv.entity_id = fr.model_version_id "
                "JOIN sales_observation so ON so.series_id = fv.series_id AND so.event_date = fv.target_date AND so.grain = 'DAILY' "
                "WHERE fr.validity = 'VALID' AND mv.promoted_by_user_id IS NOT NULL")
        if not acc.empty and acc.duplicated(["forecast_run_id", "series_id", "target_date", "quantile"]).any():
            add("forecast actual key integrity", "ALERT", "duplicate or conflicting source keys", 0,
                "bias/coverage withheld until source records are reconciled")
            acc = acc.iloc[:0]
        if acc.empty:
            add("forecast bias and interval coverage on new actuals", "INFO", "no actuals yet for served forecasts", None,
                "the forecast covers the days after the data; nothing to score until those days are imported")
        else:
            for code, g in acc.groupby("candidate_code"):
                mid = g[g["quantile"] == 0.5]
                bias = float((mid.v.astype(float) - mid.y.astype(float)).mean())
                add(f"{code} observed-sales bias on new actuals", "WARN" if abs(bias) > t["max_abs_bias_normalised"] else "OK", round(bias, 4), t["max_abs_bias_normalised"], f"n={len(mid)}; not uncensored demand")
                lo, hi = g[g["quantile"] == 0.1], g[g["quantile"] == 0.9]
                if len(lo) or len(hi):
                    try:
                        cov = observed_interval_coverage(g)
                    except ValueError as error:
                        add(f"{code} interval key integrity", "ALERT", str(error), None)
                        continue
                    add(f"{code} 80% interval coverage on new actuals", "WARN" if cov < t["min_interval_coverage_80"] else "OK",
                        round(cov, 3), t["min_interval_coverage_80"])

        # Drift and unknown products, against the served run's training data
        if run_id:
            run_dir = REPO_ROOT / "ml" / "artefacts" / "runs" / run_id
            split = run_dir / "split_manifest.json"
            manifest = run_dir / "source_manifest.json"
            if split.exists() and manifest.exists():
                train_end = date.fromisoformat(json.loads(split.read_text())["dev_origins"][0])
                trained = set(json.loads(manifest.read_text())["series_ids"])
                sales = q("SELECT series_id::text AS s, event_date, sale_amount_source_scale AS y FROM sales_observation WHERE grain = 'DAILY'")
                sales["event_date"] = pd.to_datetime(sales.event_date).dt.date
                end = sales.event_date.max()
                recent = sales[sales.event_date > end - timedelta(days=28)].groupby("s").y.mean().astype(float)
                base = sales[sales.event_date < train_end].groupby("s").y.mean().astype(float)
                both = pd.concat([recent.rename("r"), base.rename("b")], axis=1).dropna()
                both = both[both.index.isin(trained) & (both.b > 0)]
                change = (both.r - both.b).abs() / both.b
                share = float((change > t["drift_relative_change"]).mean()) if len(both) else 0.0
                add("drift: share of trained series whose last-28-day mean moved > limit vs training period",
                    "WARN" if share > t["max_drifted_series_share"] else "OK", round(share, 3), t["max_drifted_series_share"],
                    f"{len(both)} series; drift alone never promotes a new model")
                recent_series = set(sales[sales.event_date > end - timedelta(days=7)].s)
                unknown = len(recent_series - trained)
                add("unknown products (recent sales, not in the served model's training set)",
                    "WARN" if unknown > t["max_unknown_products"] else "OK", unknown, t["max_unknown_products"],
                    "these get no forecast until a reviewed run includes them")
            else:
                add("drift and unknown products", "INFO", "split/source manifest unavailable; drift not computed", None)

        failed_runs = int(db.execute(text("SELECT count(*) FROM forecast_run WHERE validity = 'FAILED'")).scalar())
        add("failed forecast runs", "ALERT" if failed_runs else "OK", failed_runs, 0)

        stores = int(db.execute(text("SELECT count(*) FROM store")).scalar())
        for check in ("stock reconciliation differences", "override rate", "waste records by reason and cost", "observed on-shelf availability"):
            add(check, "BLOCKED" if stores == 0 else "INFO", "no retailer store" if stores == 0 else "not implemented for live stores yet", None,
                "R1 pilot measures; need a recruited retailer (EVD-002)")
    finally:
        db.rollback()
        db.close()

    worst = max((RANK[r["status"]] for r in results), default=0)
    out = REPO_ROOT / "ml" / "artefacts" / "monitoring"
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = out / f"monitor_{stamp}.json"
    path.write_text(json.dumps({"at": stamp, "code": code_version(), "thresholds": args.thresholds, "mode": t.get("mode"),
                                "results": results}, indent=2, default=str) + "\n")
    print(f"\nworst status: {['OK', 'WARN', 'ALERT'][worst]}; written to {path}")
    raise SystemExit(worst)


if __name__ == "__main__":
    main()
