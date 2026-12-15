#!/usr/bin/env python3
"""Step 9 data validation: checks the imported database rows against the real source
parquet files they came from. Read-only -- the one re-import check runs inside a
transaction that is rolled back.

    .venv/bin/python scripts/validate_data.py          (Windows: .venv\\Scripts\\python.exe ...)

Needs the two files at data/raw/<revision>/ (they are there after `run_import.py bulk`).
Writes ml/artefacts/validation/data_<timestamp>/report.{json,md}.
"""
from __future__ import annotations

import json
import random
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from validation_common import REPO_ROOT, Report, org_id, sha256_file

from sqlalchemy import select, text  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.db import SessionLocal, set_tenant_scope  # noqa: E402
from app.models.identity import ImportBatch, SourceDataset, SourceFile  # noqa: E402
from ml.pipeline.disclosed_sample import DISCLOSED_ROWS  # noqa: E402
from ml.pipeline.features import build_lag_rolling_features  # noqa: E402
from ml.pipeline.mapping import map_and_persist_bulk_chunk  # noqa: E402

SAMPLE_KEY = "disclosed-sample-fixture-v1"


def read_prefix(path: Path, rows: int) -> pd.DataFrame:
    """The first `rows` rows, in file order, without loading the whole file."""
    pf = pq.ParquetFile(path)
    parts, got = [], 0
    for batch in pf.iter_batches(batch_size=50_000):
        parts.append(batch.to_pandas())
        got += batch.num_rows
        if got >= rows:
            break
    df = pd.concat(parts, ignore_index=True).iloc[:rows] if parts else pd.DataFrame()
    df["row_number"] = range(len(df))
    return df


def main() -> None:
    org = org_id()
    settings = get_settings()
    rep = Report("data")
    db = SessionLocal()
    set_tenant_scope(db, str(org))
    conn = db.connection()
    try:
        dataset = db.execute(select(SourceDataset)).scalars().first()
        files = {f.filename: f for f in db.execute(select(SourceFile)).scalars()}
        batches = db.execute(select(ImportBatch)).scalars().all()
        raw_dir = REPO_ROOT / "data" / "raw" / settings.hf_dataset_revision
        rep.context = {"organisation_id": str(org), "dataset": dataset.namespace if dataset else None,
                       "pinned_revision": settings.hf_dataset_revision, "raw_dir": str(raw_dir),
                       "import_batches": [{"id": str(b.entity_id), "key": b.idempotency_key, "status": b.status.value,
                                           "total": b.total_source_rows, "accepted": b.accepted_rows, "rejected": b.rejected_rows,
                                           "duplicate": b.duplicate_rows} for b in batches]}

        sales = pd.read_sql(text(
            "SELECT so.series_id::text AS series_id, s.encoded_store_ref AS store, s.encoded_product_ref AS product, "
            "sf.filename, ib.idempotency_key AS batch_key, so.event_date, so.sale_amount_source_scale AS y, "
            "so.unit_label, so.source_row_locator AS locator, so.grain "
            "FROM sales_observation so JOIN series s ON s.entity_id = so.series_id "
            "JOIN source_file sf ON sf.entity_id = so.source_file_id JOIN import_batch ib ON ib.entity_id = so.import_batch_id"
        ), conn)
        sales["event_date"] = pd.to_datetime(sales["event_date"]).dt.date
        rep.context["sales_rows_in_db"] = int(len(sales))

        # --- V01 file hashes ------------------------------------------------------------
        prefixes: dict[str, pd.DataFrame] = {}
        for name, sf in sorted(files.items()):
            path = raw_dir / name
            if not path.exists():
                rep.add(f"V01-{name}", "Source", f"{name} hash", "Blocked", f"file at {path}", "file not on disk; run run_import.py bulk first")
                continue
            digest = sha256_file(path)
            ok = digest == sf.sha256
            rep.add(f"V01-{name}", "Source", f"{name} SHA-256 matches the pinned value", "Passed" if ok else "Failed",
                    sf.sha256, digest, bytes=path.stat().st_size)

            # --- V02 schema / V03 totals -------------------------------------------------
            meta = pq.ParquetFile(path)
            columns = meta.schema_arrow.names
            rows_total = meta.metadata.num_rows
            rep.add(f"V02-{name}", "Source", f"{name} has the 19 published columns", "Passed" if len(columns) == 19 else "Failed",
                    "19 columns", f"{len(columns)} columns: {', '.join(columns)}", types={f.name: str(f.type) for f in meta.schema_arrow})
            ok = rows_total == int(sf.row_count_published)
            rep.add(f"V03a-{name}", "Source", f"{name} row count equals the published count", "Passed" if ok else "Failed",
                    str(int(sf.row_count_published)), str(rows_total))
            bulk = [b for b in batches if b.source_file_id == sf.entity_id and b.idempotency_key == f"bulk-{sf.sha256}"]
            in_db = sales[(sales.filename == name) & (sales.batch_key != SAMPLE_KEY)]
            if not bulk:
                rep.add(f"V03b-{name}", "Source", f"{name} import totals reconcile", "Blocked", "a bulk import batch", "no bulk import of this file")
                continue
            b = bulk[0]
            processed = b.accepted_rows + b.rejected_rows + b.duplicate_rows
            rep.add(f"V03b-{name}", "Source", f"{name}: rows processed = accepted + rejected + duplicate, and DB rows = accepted",
                    "Passed" if (b.total_source_rows == rows_total and len(in_db) == b.accepted_rows + b.duplicate_rows) else "Failed",
                    f"total {rows_total}; DB rows {b.accepted_rows + b.duplicate_rows}",
                    f"batch total {b.total_source_rows}; processed {processed} (accepted {b.accepted_rows}, rejected {b.rejected_rows}, duplicate {b.duplicate_rows}); DB rows {len(in_db)}")
            prefixes[name] = read_prefix(path, max(processed, len(in_db)))

        if not prefixes:
            rep.write()
            return
        sources = pd.concat([df.assign(filename=n) for n, df in prefixes.items()], ignore_index=True)
        sources["event_date"] = pd.to_datetime(sources["dt"]).dt.date
        sources["store"] = sources["store_id"].astype(str)
        sources["product"] = sources["product_id"].astype(str)
        sources["locator"] = [f"store={s},product={p},dt={d.isoformat()}" for s, p, d in zip(sources.store_id, sources.product_id, sources.event_date)]

        bulk_rows = sales[sales.batch_key != SAMPLE_KEY]
        # --- V04 values unchanged / V05 no generated rows ------------------------------------
        merged = bulk_rows.merge(sources[["filename", "locator", "sale_amount", "event_date", "store", "product"]],
                                 on=["filename", "locator"], how="left", suffixes=("", "_src"), indicator=True)
        orphans = int((merged["_merge"] == "left_only").sum())
        rep.add("V05a", "Lineage", "every imported sales row traces to a row of its source file", "Passed" if orphans == 0 else "Failed",
                "0 rows without a source row", f"{orphans} of {len(bulk_rows)} rows without a source row")
        matched = merged[merged["_merge"] == "both"]
        # DB stores NUMERIC(20,6); the source is float32, so compare at the stored precision.
        value_diff = int((np.abs(matched["y"].astype(float) - matched["sale_amount"].astype(float)) > 5e-6).sum())
        date_diff = int((matched["event_date"] != matched["event_date_src"]).sum())
        key_diff = int(((matched["store"] != matched["store_src"]) | (matched["product"] != matched["product_src"])).sum())
        rep.add("V04", "Transformation", "sale_amount, date and store/product unchanged from source", "Passed" if value_diff + date_diff + key_diff == 0 else "Failed",
                "0 differences", f"{value_diff} value, {date_diff} date, {key_diff} key differences over {len(matched)} rows")
        other = sorted({b.idempotency_key for b in batches if b.idempotency_key != SAMPLE_KEY and not b.idempotency_key.startswith("bulk-")})
        rep.add("V05b", "Lineage", "no import batch other than the real source files and the disclosed sample", "Passed" if not other else "Failed",
                "only bulk-<sha256> and the disclosed sample", "none" if not other else f"unexpected batches: {other}")
        sample = sales[sales.batch_key == SAMPLE_KEY]
        sample_ok = 0
        for r in DISCLOSED_ROWS:
            src = prefixes.get(r.source_file)
            if src is not None and len(src) > r.row_index:
                row = src.iloc[r.row_index]
                sample_ok += int(abs(float(row.sale_amount) - r.sale_amount) < 5e-6 and pd.Timestamp(row.dt).date() == r.event_date)
        rep.add("V05c", "Lineage", "the 4 disclosed sample rows equal the source rows they cite", "Passed" if sample_ok == len(DISCLOSED_ROWS) else "Failed",
                f"{len(DISCLOSED_ROWS)} of {len(DISCLOSED_ROWS)}", f"{sample_ok} match; {len(sample)} sample rows in DB")

        # --- V06 keys ---------------------------------------------------------------------
        dup_src = int(sources.duplicated(["filename", "store_id", "product_id", "dt"]).sum())
        dup_db = int(bulk_rows.duplicated(["series_id", "filename", "event_date"]).sum())
        rep.add("V06a", "Keys", "store + product + date is unique in source and in DB", "Passed" if dup_src + dup_db == 0 else "Failed",
                "0 duplicates", f"{dup_src} in source prefix, {dup_db} in DB")
        refs = pd.read_sql(text("SELECT entity_id::text AS id, encoded_store_ref AS store, encoded_product_ref AS product FROM series"), conn)
        norm = refs.assign(store=refs["store"].str.removeprefix("store"), product=refs["product"].str.removeprefix("product"))
        split = int(norm.duplicated(["store", "product"]).sum())
        rep.add("V06b", "Keys", "one series per store/product pair", "Passed" if split == 0 else "Failed",
                "0 pairs split across series", f"{split} pair(s) appear under two series labels",
                pairs=norm[norm.duplicated(["store", "product"], keep=False)].to_dict("records"))

        # --- V07 stockout flags ----------------------------------------------------------
        lengths = sources["hours_stock_status"].map(len)
        binary = sources["hours_stock_status"].map(lambda v: bool(np.isin(np.asarray(v), [0, 1]).all()))
        rep.add("V07a", "Stockout flags", "hours_stock_status has 24 binary values on every source row", "Passed" if (lengths == 24).all() and binary.all() else "Failed",
                "24 x {0,1}", f"{int((lengths != 24).sum())} wrong length, {int((~binary).sum())} non-binary of {len(sources)}")
        avail = pd.read_sql(text(
            "SELECT a.series_id::text AS series_id, sf.filename, a.event_date, a.hour_index, a.raw_stockout_flag AS f "
            "FROM availability_observation a JOIN source_file sf ON sf.entity_id = a.source_file_id"
        ), conn)
        avail["event_date"] = pd.to_datetime(avail["event_date"]).dt.date
        db_vec = {k: g.sort_values("hour_index")["f"].to_numpy() for k, g in avail.groupby(["series_id", "filename", "event_date"])}
        id_of = {(r.store, r.product): r.id for r in norm.itertuples()}
        mism = missing = 0
        for r in sources.itertuples():
            v = db_vec.get((id_of.get((r.store, r.product)), r.filename, r.event_date))
            if v is None:
                missing += 1
            elif len(v) != 24 or not np.array_equal(v, np.asarray(r.hours_stock_status)):
                mism += 1
        rep.add("V07b", "Stockout flags", "DB hourly flags equal the source vector for every imported day", "Passed" if mism + missing == 0 else "Failed",
                "0 differences", f"{mism} differing, {missing} missing of {len(sources)} days")
        window = sources["hours_stock_status"].map(lambda v: int(np.asarray(v)[6:22].sum()))
        agree = float((window == sources["stock_hour6_22_cnt"]).mean())
        rep.add("V07c", "Stockout flags", "stock_hour6_22_cnt equals stockout hours 06:00-21:59 in the vector", "Passed" if agree == 1.0 else "Failed",
                "100% agreement", f"{agree:.2%} of rows agree", note="diagnostic: the importer keeps the raw vector and does not derive this count")
        share = float(sources["hours_stock_status"].map(lambda v: np.asarray(v).sum() > 0).mean())
        rep.context["share_of_days_with_any_stockout_hour"] = round(share, 4)

        # --- V08 timezones / dates ---------------------------------------------------------
        dt = pd.to_datetime(sources["dt"])
        has_time = int((dt != dt.dt.normalize()).sum())
        tz = getattr(dt.dt, "tz", None)
        rep.add("V08", "Dates", "dates carry no time-of-day or timezone shift", "Passed" if has_time == 0 and tz is None else "Failed",
                "date-only values, no timezone", f"{has_time} values with a time part; timezone {tz}; source type {sources['dt'].dtype}",
                note="the dataset states no timezone; dates are used as given (store-local calendar days assumed, not verified)")

        # --- V09 missingness / gaps -----------------------------------------------------------
        nulls = {c: int(sources[c].isna().sum()) for c in prefixes[next(iter(prefixes))].columns if c != "row_number"}
        rep.add("V09a", "Missingness", "no missing values in imported source rows", "Passed" if sum(nulls.values()) == 0 else "Failed",
                "0 nulls", f"{sum(nulls.values())} nulls", per_column=nulls)
        gaps = 0
        lengths_by_series = Counter()
        for _, g in bulk_rows.groupby("series_id"):
            days = sorted(set(g.event_date))
            lengths_by_series[len(days)] += 1
            gaps += int((days[-1] - days[0]).days + 1 != len(days))
        rep.add("V09b", "Missingness", "no date gaps inside any imported series", "Passed" if gaps == 0 else "Failed",
                "0 series with gaps", f"{gaps} of {bulk_rows.series_id.nunique()} series", days_per_series=dict(sorted(lengths_by_series.items())))

        # --- V10 / V11 units and inventory ------------------------------------------------
        units = sorted(sales["unit_label"].unique())
        rep.add("V10a", "Units", "every sales value carries the normalised-scale label", "Passed" if units == ["normalised_sales"] else "Failed",
                "['normalised_sales']", str(units))
        rep.add("V10b", "Units", "conversion to physical order units", "Blocked", "a retailer unit contract (DEC-003)", "no retailer: the source is normalised and its multiplier is unknown")
        rep.add("V11", "Inventory", "stock count reconciliation", "Blocked", "retailer stock counts", "no retailer stock data exists (EVD-002)")

        # --- V12 / V13 targets and retrospective features --------------------------------
        runs = sorted((REPO_ROOT / "ml" / "artefacts" / "runs").glob("*/source_manifest.json"))
        if not runs:
            rep.add("V12", "Targets", "training labels are observed source values", "Not executed", "a training run", "no training run on this machine")
            rep.add("V13", "Features", "features reconstruct from data available at each decision time", "Not executed", "a training run", "no training run on this machine")
        else:
            manifest = json.loads(runs[-1].read_text())
            run_series = set(manifest["series_ids"])
            in_db = set(bulk_rows.series_id)
            missing_series = run_series - in_db
            rep.context["training_run"] = runs[-1].parent.name
            rep.add("V12", "Targets", "every series a model trained on is made of source-traced rows (no generated labels)",
                    "Passed" if not missing_series and orphans == 0 and value_diff == 0 else "Failed",
                    "all training series in DB and traced (V04, V05a)", f"{len(run_series)} training series; {len(missing_series)} not found",
                    training_run=runs[-1].parent.name)
            src_series = {}
            for (store, product), g in sources.groupby(["store", "product"]):
                src_series[id_of.get((store, product))] = pd.Series(g["sale_amount"].astype(float).round(6).to_numpy(),
                                                                     index=pd.to_datetime(g["event_date"])).sort_index()
            db_series = {k: pd.Series(g["y"].astype(float).round(6).to_numpy(), index=pd.to_datetime(g["event_date"])).sort_index()
                         for k, g in bulk_rows.groupby("series_id") if k in run_series}
            rng = random.Random(9)
            pairs = []
            for k in rng.sample(sorted(db_series), min(60, len(db_series))):
                idx = db_series[k].index
                for o in rng.sample(list(idx[28:]), min(5, len(idx) - 28)):
                    pairs.append((k, o.date()))
            same = perturbed_same = computable = 0
            for k, origin in pairs:
                a = build_lag_rolling_features(db_series[k], origin)
                b = build_lag_rolling_features(src_series[k], origin)
                future = src_series[k].copy()
                future[future.index >= pd.Timestamp(origin)] = 1e6
                c = build_lag_rolling_features(future, origin)
                computable += a is not None
                same += a == b
                perturbed_same += b == c
            ok = same == len(pairs) and perturbed_same == len(pairs)
            rep.add("V13", "Features", "features rebuilt from source rows dated before the origin equal those used; future values change nothing",
                    "Passed" if ok else "Failed", f"{len(pairs)} of {len(pairs)} equal both ways",
                    f"{same} equal to source rebuild, {perturbed_same} unchanged by future values, of {len(pairs)} sampled origins ({computable} computable)")

        # --- V14 re-import idempotency (rolled back) -----------------------------------------
        if "train.parquet" in prefixes and files["train.parquet"].sha256:
            sf = files["train.parquet"]
            b = next(x for x in batches if x.idempotency_key == f"bulk-{sf.sha256}")
            chunk = prefixes["train.parquet"].iloc[:2000][["store_id", "product_id", "dt", "sale_amount", "hours_stock_status", "stock_hour6_22_cnt"]]
            res = map_and_persist_bulk_chunk(db, organisation_id=org, source_dataset_id=sf.source_dataset_id, source_file_id=sf.entity_id,
                                             import_batch_id=b.entity_id, df=chunk)
            ok = res.accepted == 0 and res.duplicate == len(chunk) and res.rejected == 0
            rep.add("V14", "Re-import", "re-importing already-imported real rows adds nothing", "Passed" if ok else "Failed",
                    f"0 accepted, {len(chunk)} duplicate", f"{res.accepted} accepted, {res.duplicate} duplicate, {res.rejected} rejected",
                    note="run inside a transaction that is rolled back")
    finally:
        db.rollback()
        db.close()
    rep.write()


if __name__ == "__main__":
    main()
