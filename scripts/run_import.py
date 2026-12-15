#!/usr/bin/env python3
"""Run the importer.

    .venv/bin/python scripts/run_import.py sample     # the 4 real disclosed rows (always runnable here)
    .venv/bin/python scripts/run_import.py bulk        # the real train.parquet + eval.parquet files
                                                        # (requires them to be retrieved/hash-verified first)

Both subcommands print a real, measurable quality report (DQ-006) and are idempotent —
re-running either one does not duplicate rows.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from sqlalchemy import select  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.db import SessionLocal, set_tenant_scope  # noqa: E402
from app.models.identity import SourceFile  # noqa: E402
from app.services.importer import (  # noqa: E402
    W0_MAX_ROWS, attempt_bulk_ingest, attempt_retrieve_bulk_file, ingest_disclosed_sample_fixture, record_failed_bulk_batch,
)  # noqa: E402

MANIFEST_PATH = REPO_ROOT / "data" / "manifests" / "bootstrap_identity.json"


def _org_id():
    import uuid
    if not MANIFEST_PATH.exists():
        print("No organisation bootstrapped yet. Run scripts/seed_dev_identity.py first.", file=sys.stderr)
        sys.exit(1)
    return uuid.UUID(json.loads(MANIFEST_PATH.read_text())["organisation_id"])


def run_sample() -> None:
    org_id = _org_id()
    db = SessionLocal()
    try:
        set_tenant_scope(db, str(org_id))
        outcome = ingest_disclosed_sample_fixture(db, org_id)
        db.commit()
        print(outcome.report())
    finally:
        db.close()


def run_bulk(max_rows: int = W0_MAX_ROWS) -> None:
    settings = get_settings()
    org_id = _org_id()
    db = SessionLocal()
    try:
        set_tenant_scope(db, str(org_id))
        files = db.execute(select(SourceFile).where(SourceFile.organisation_id == org_id)).scalars().all()
        if not files:
            print("No source_file rows registered. Run scripts/seed_dev_identity.py first.", file=sys.stderr)
            sys.exit(1)
        any_failed = False
        for sf in files:
            print(f"--- {sf.filename} ---")
            sf = attempt_retrieve_bulk_file(db, sf, settings)
            db.commit()
            # Required after every commit in a reused session: SET LOCAL is transaction-
            # scoped, so it does not survive the commit above (see core/db.py docstring).
            set_tenant_scope(db, str(org_id))
            print(f"retrieval_status={sf.retrieval_status.value}"
                  + (f" reason={sf.retrieval_failure_reason}" if sf.retrieval_failure_reason else ""))
            try:
                outcome = attempt_bulk_ingest(db, org_id, sf, settings, max_rows=max_rows)
                db.commit()
            except Exception as exc:  # noqa: BLE001 - record any real failure, never leave it silent
                db.rollback()
                set_tenant_scope(db, str(org_id))
                reason = f"{type(exc).__name__}: {str(exc).splitlines()[0][:300]}"
                record_failed_bulk_batch(db, org_id, sf, reason)
                db.commit()
                print(f"import failed and was rolled back; recorded as a failed import_batch: {reason}", file=sys.stderr)
                any_failed = True
                continue
            set_tenant_scope(db, str(org_id))
            print(outcome.report())
            if outcome.status.value == "failed":
                any_failed = True
        if any_failed:
            sys.exit(2)
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["sample", "bulk"])
    parser.add_argument(
        "--max-rows", type=int, default=W0_MAX_ROWS,
        help=f"bulk only: import at most this many rows per file (default and ceiling {W0_MAX_ROWS:,}). "
             "Rows come grouped by store and product in date order, so a prefix holds whole series (one partial at the cut).",
    )
    args = parser.parse_args()
    if args.mode == "bulk":
        run_bulk(args.max_rows)
    else:
        run_sample()


if __name__ == "__main__":
    main()
