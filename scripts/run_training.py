#!/usr/bin/env python3
"""EXP-001 execution entry point (Task #9 / Step 8 completion gate).

    .venv/bin/python scripts/run_training.py

Thin CLI wrapper over app.services.forecasting (also used by the registry API router —
see backend/app/api/routers/registry.py — so both paths share one implementation).

For every real Series already in the database, this runs the REAL eligibility check
(ml.pipeline.features.assess_forecast_eligibility) against that series' REAL
sales_observation rows, for both EXP-001 tracks (S: observed sales; A: available-period
demand proxy), for all four candidates (M-01..M-04). It never trains a candidate against
data that fails that check. Instead it registers the honest outcome for each
(candidate, track) pair as a real model_version row (eligibility_status=ineligible, with
the specific real reason) plus a real forecast_run row (validity=blocked, same reason) --
so the interface has a real, reasoned blocked state to render instead of nothing, per
BR-013. Zero forecast_value rows are written, because there is nothing to forecast.

Re-running this script is idempotent.
"""
from __future__ import annotations

import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.core.db import SessionLocal, set_tenant_scope  # noqa: E402
from app.services.forecasting import register_candidates  # noqa: E402

MANIFEST_PATH = REPO_ROOT / "data" / "manifests" / "bootstrap_identity.json"
STATUS_MANIFEST_PATH = REPO_ROOT / "ml" / "artefacts" / "manifests" / "exp001_execution_status.json"


def _org_id() -> uuid.UUID:
    if not MANIFEST_PATH.exists():
        print("No organisation bootstrapped yet. Run scripts/seed_dev_identity.py first.", file=sys.stderr)
        sys.exit(1)
    return uuid.UUID(json.loads(MANIFEST_PATH.read_text())["organisation_id"])


def main() -> None:
    org_id = _org_id()
    db = SessionLocal()
    try:
        set_tenant_scope(db, str(org_id))
        outcome = register_candidates(db, org_id)
        db.commit()

        print(f"{outcome.real_series_on_file} real series on file for this organisation.")
        for track, result in outcome.track_outcomes.items():
            print(f"track {track}: eligible={result.eligible} ({result.reason})")
        print(f"\n{outcome.created} model_version/forecast_run pairs created, {outcome.skipped} already existed.")

        status = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "organisation_id": str(org_id),
            "source_dataset": outcome.dataset_namespace,
            "real_series_on_file": outcome.real_series_on_file,
            "track_eligibility": {t: {"eligible": r.eligible, "reason": r.reason} for t, r in outcome.track_outcomes.items()},
            "candidates_registered": ["M-01", "M-02", "M-03", "M-04"],
            "any_candidate_trained": any(r.eligible for r in outcome.track_outcomes.values()),
            "blocking_dependency": (
                "Bulk retrieval of train.parquet/eval.parquet from huggingface.co is network-blocked in this "
                "environment (see README 'Known gaps'). Until it (or an equivalent real extract) is available, "
                "no series can reach the 77-contiguous-day minimum and M-01..M-04 remain registered ineligible."
            ),
        }
        STATUS_MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
        STATUS_MANIFEST_PATH.write_text(json.dumps(status, indent=2) + "\n")
        print(f"Execution status written to {STATUS_MANIFEST_PATH}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
