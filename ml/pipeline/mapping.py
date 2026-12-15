"""Real bulk row mapping: confirmed columns -> canonical sales_observation /
availability_observation rows, with validation, quarantine and idempotent upsert.

This is called by `app.services.importer.attempt_bulk_ingest` once bulk bytes are actually
retrieved and hash-verified. It is also exercised directly by
`ml/tests/test_mapping.py` against a small SYNTHETIC DataFrame built only to test this
code's arithmetic (list expansion, flag inversion, validation) — that synthetic fixture is
never written to the application database and is not presented anywhere as a trained
model or a business observation; see that test file's module docstring.
"""
from __future__ import annotations

import math
import uuid
from dataclasses import dataclass, field
from datetime import date

import pandas as pd
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models.enums import ObservationGrain
from app.models.identity import Series
from app.models.observations_forecasting import AvailabilityObservation, SalesObservation

REQUIRED_HOURLY_LENGTH = 24


@dataclass
class ChunkResult:
    total: int = 0
    accepted: int = 0
    rejected: int = 0
    duplicate: int = 0
    rejections: list[dict] = field(default_factory=list)


def _validate_row(row: pd.Series) -> str | None:
    """Return a rejection reason, or None if the row is valid. Pure validation logic —
    DQ-004 (finite decimals), DQ-007 (24-element binary stockout vector)."""
    sale_amount = row["sale_amount"]
    if sale_amount is None or (isinstance(sale_amount, float) and not math.isfinite(sale_amount)):
        return "non-finite or missing sale_amount (DQ-004)"
    if sale_amount < 0:
        return "negative sale_amount"
    hourly = row["hours_stock_status"]
    if hourly is None or len(hourly) != REQUIRED_HOURLY_LENGTH:
        return f"hours_stock_status does not have exactly {REQUIRED_HOURLY_LENGTH} elements (DQ-007)"
    if any(v not in (0, 1) for v in hourly):
        return "hours_stock_status contains a non-binary element (DQ-007)"
    try:
        _ = pd.Timestamp(row["dt"]).date()
    except Exception:
        return "dt does not parse as a date"
    return None


def _get_or_create_series(
    db: Session, organisation_id: uuid.UUID, source_dataset_id: uuid.UUID, store_refs_products: set[tuple[str, str]]
) -> dict[tuple[str, str], uuid.UUID]:
    existing = db.execute(
        select(Series.encoded_store_ref, Series.encoded_product_ref, Series.entity_id).where(
            Series.organisation_id == organisation_id, Series.source_dataset_id == source_dataset_id
        )
    ).all()
    lookup: dict[tuple[str, str], uuid.UUID] = {(r.encoded_store_ref, r.encoded_product_ref): r.entity_id for r in existing}
    for store_ref, product_ref in store_refs_products:
        if (store_ref, product_ref) in lookup:
            continue
        s = Series(
            organisation_id=organisation_id, source_dataset_id=source_dataset_id,
            encoded_store_ref=store_ref, encoded_product_ref=product_ref,
            first_observed_date=date(1970, 1, 1), last_observed_date=date(1970, 1, 1),
        )
        db.add(s)
        db.flush()
        lookup[(store_ref, product_ref)] = s.entity_id
    return lookup


def refresh_series_observed_ranges(db: Session, series_ids: list[uuid.UUID] | None = None) -> int:
    """Set each series' first/last_observed_date from its real daily sales rows. Series are
    created with a 1970-01-01 placeholder before their rows exist; without this they would
    keep it. Pass series_ids to limit the update (one import chunk), or None for all
    series visible in the current tenant scope. Returns the number of series updated."""
    where = "WHERE grain = 'DAILY'" + (" AND series_id = ANY(CAST(:ids AS uuid[]))" if series_ids is not None else "")
    params = {"ids": [str(i) for i in series_ids]} if series_ids is not None else {}
    stmt = text(
        "UPDATE series SET first_observed_date = agg.mn, last_observed_date = agg.mx "
        f"FROM (SELECT series_id, min(event_date) AS mn, max(event_date) AS mx FROM sales_observation {where} GROUP BY series_id) agg "
        "WHERE series.entity_id = agg.series_id "
        "AND (series.first_observed_date <> agg.mn OR series.last_observed_date <> agg.mx)"
    )
    result = db.execute(stmt, params)
    return result.rowcount or 0


# PostgreSQL's wire protocol allows at most 65,535 bind parameters in one statement. A
# multi-row INSERT uses one parameter per column per row, so a 50,000-row chunk (~550,000
# parameters) is rejected outright. Each chunk is therefore written in pages small enough
# to stay under that limit; this was found when the first real bulk import ran.
PG_MAX_BIND_PARAMS = 65_535


def insert_page_size(columns_per_row: int) -> int:
    """Largest row count per INSERT that keeps parameters under PG_MAX_BIND_PARAMS, with
    one spare column for the entity_id the model generates on insert."""
    return max(1, (PG_MAX_BIND_PARAMS - 1) // (columns_per_row + 1))


def _insert_ignoring_duplicates(db: Session, model, rows: list[dict], conflict_columns: list[str]) -> int:
    """INSERT ... ON CONFLICT DO NOTHING in parameter-safe pages; returns rows actually inserted."""
    page = insert_page_size(len(rows[0]))
    inserted = 0
    for start in range(0, len(rows), page):
        # Counted via RETURNING, not cursor.rowcount: through the ORM, rowcount for this
        # statement comes back as -1 (unknown), which would corrupt the quality report.
        stmt = (
            pg_insert(model).values(rows[start:start + page])
            .on_conflict_do_nothing(index_elements=conflict_columns)
            .returning(model.entity_id)
        )
        inserted += len(db.execute(stmt).all())
    return inserted


def map_and_persist_bulk_chunk(
    db: Session,
    *,
    organisation_id: uuid.UUID,
    source_dataset_id: uuid.UUID,
    source_file_id: uuid.UUID,
    import_batch_id: uuid.UUID,
    df: pd.DataFrame,
) -> ChunkResult:
    """df must have columns: store_id, product_id, dt, sale_amount, hours_stock_status,
    stock_hour6_22_cnt (stock_hour6_22_cnt is retained as a diagnostic, not re-derived)."""
    result = ChunkResult(total=len(df))

    valid_mask = df.apply(lambda r: _validate_row(r) is None, axis=1)
    for idx, row in df[~valid_mask].iterrows():
        result.rejected += 1
        result.rejections.append({"row": int(idx), "reason": _validate_row(row), "store_id": row["store_id"], "product_id": row["product_id"]})

    valid_df = df[valid_mask]
    if valid_df.empty:
        return result

    pairs = {(str(r.store_id), str(r.product_id)) for r in valid_df.itertuples()}
    series_lookup = _get_or_create_series(db, organisation_id, source_dataset_id, pairs)

    sales_rows = []
    availability_rows = []
    for row in valid_df.itertuples():
        series_id = series_lookup[(str(row.store_id), str(row.product_id))]
        event_date = pd.Timestamp(row.dt).date()
        locator = f"store={row.store_id},product={row.product_id},dt={event_date.isoformat()}"
        sales_rows.append(
            dict(
                organisation_id=organisation_id, series_id=series_id, source_file_id=source_file_id,
                import_batch_id=import_batch_id, event_date=event_date, grain=ObservationGrain.DAILY,
                hour_index=None, sale_amount_source_scale=float(row.sale_amount),
                unit_label="normalised_sales", source_row_locator=locator,
            )
        )
        # DQ-007 / Step 6 S2: the pinned loader's convention is raw 1 = stockout. Preserve
        # the raw flag verbatim; derived_available_mask is computed, never used to overwrite it.
        for hour_index, raw_flag in enumerate(row.hours_stock_status):
            availability_rows.append(
                dict(
                    organisation_id=organisation_id, series_id=series_id, source_file_id=source_file_id,
                    import_batch_id=import_batch_id, event_date=event_date, hour_index=hour_index,
                    raw_stockout_flag=int(raw_flag), derived_available_mask=1 - int(raw_flag),
                    window_note="06:22 half-open diagnostic window only, not a full-day mask",
                )
            )

    if sales_rows:
        inserted = _insert_ignoring_duplicates(
            db, SalesObservation, sales_rows,
            ["organisation_id", "source_file_id", "series_id", "event_date", "grain", "hour_index"],
        )
        result.accepted += inserted
        result.duplicate += len(sales_rows) - inserted

    if availability_rows:
        _insert_ignoring_duplicates(
            db, AvailabilityObservation, availability_rows,
            ["organisation_id", "source_file_id", "series_id", "event_date", "hour_index"],
        )

    refresh_series_observed_ranges(db, list(set(series_lookup.values())))
    db.flush()
    return result
