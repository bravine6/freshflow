#!/usr/bin/env python3
"""Repair defect DF-12 in databases created before it was fixed: the 4 disclosed sample
rows were filed under the series labels "store0"/"product38", while the bulk import files
the same store/product pair as "0"/"38", so one pair became two series.

    .venv/bin/python scripts/repair_duplicate_series.py           (dry run: reports only)
    .venv/bin/python scripts/repair_duplicate_series.py --apply   (makes the change)

For each prefixed series:
  - if a bulk series for the same pair exists: every sample row whose bulk copy exists
    and holds the SAME value is removed (it is a duplicate); a row with no bulk copy is
    moved to the bulk series; a row whose bulk copy has a DIFFERENT value stops the
    repair for that series (nothing is changed; investigate first);
  - otherwise the series is simply relabelled to the bulk form.
Linked forecast values or availability records block an automatic merge: they require
a lineage-preserving migration, not deletion. Back up first (see docs/RUNBOOK.md).
"""
from __future__ import annotations

import argparse
import sys

from validation_common import org_id

from sqlalchemy import text  # noqa: E402

from app.core.db import SessionLocal, set_tenant_scope  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    org = org_id()
    db = SessionLocal()
    set_tenant_scope(db, str(org))
    q = lambda sql, **p: db.execute(text(sql), p)  # noqa: E731
    actions = []
    try:
        prefixed = q("SELECT entity_id, encoded_store_ref, encoded_product_ref, source_dataset_id FROM series "
                     "WHERE encoded_store_ref LIKE 'store%' OR encoded_product_ref LIKE 'product%'").all()
        if not prefixed:
            print("No prefixed series: nothing to repair.")
            return
        for sid, store, product, dataset in prefixed:
            s, p = store.removeprefix("store"), product.removeprefix("product")
            twin = q("SELECT entity_id FROM series WHERE encoded_store_ref = :s AND encoded_product_ref = :p AND source_dataset_id=:dataset", s=s, p=p, dataset=dataset).scalar()
            if twin is None:
                q("UPDATE series SET encoded_store_ref = :s, encoded_product_ref = :p WHERE entity_id = :id", s=s, p=p, id=sid)
                actions.append(f"relabel {store}/{product} -> {s}/{p}")
                continue
            if q("SELECT count(*) FROM forecast_value WHERE series_id=:sid", sid=sid).scalar() or q("SELECT count(*) FROM availability_observation WHERE series_id=:sid", sid=sid).scalar():
                actions.append(f"STOPPED {store}/{product}: linked forecasts/availability need a lineage-preserving migration; nothing changed")
                continue
            rows = q("SELECT a.entity_id, a.event_date, a.source_file_id, a.grain, a.sale_amount_source_scale AS v, "
                     "b.entity_id AS twin_row, b.sale_amount_source_scale AS tv FROM sales_observation a "
                     "LEFT JOIN sales_observation b ON b.series_id = :twin AND b.source_file_id = a.source_file_id "
                     "AND b.event_date = a.event_date AND b.grain = a.grain AND b.hour_index IS NOT DISTINCT FROM a.hour_index "
                     "WHERE a.series_id = :sid", twin=twin, sid=sid).all()
            conflicts = [r for r in rows if r.twin_row is not None and r.v != r.tv]
            if conflicts:
                actions.append(f"STOPPED {store}/{product}: {len(conflicts)} row(s) differ from the bulk copy; nothing changed")
                continue
            dup = [r.entity_id for r in rows if r.twin_row is not None]
            move = [r.entity_id for r in rows if r.twin_row is None]
            if dup:
                q("DELETE FROM sales_observation WHERE entity_id = ANY(CAST(:ids AS uuid[]))", ids=[str(i) for i in dup])
            if move:
                q("UPDATE sales_observation SET series_id = :twin WHERE entity_id = ANY(CAST(:ids AS uuid[]))", twin=twin, ids=[str(i) for i in move])
            fv = 0  # linked forecasts are never deleted by this repair
            q("DELETE FROM series WHERE entity_id = :sid", sid=sid)
            actions.append(f"merge {store}/{product} into {s}/{p}: {len(dup)} identical duplicate row(s) removed, "
                           f"{len(move)} moved, {fv} forecast value(s) removed")
        for a in actions:
            print(a)
        if args.apply and not any(a.startswith("STOPPED") for a in actions):
            db.commit()
            print("Applied.")
        else:
            db.rollback()
            print("Dry run: nothing changed." if not args.apply else "Not applied: a series was STOPPED; nothing changed.")
    finally:
        db.close()
    if any(a.startswith("STOPPED") for a in actions):
        sys.exit(1)


if __name__ == "__main__":
    main()
