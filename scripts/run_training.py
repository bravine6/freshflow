#!/usr/bin/env python3
"""EXP-001 execution entry point.

    .venv/bin/python scripts/run_training.py

1. Assessment (app.services.forecasting.register_candidates, shared with the registry
   API): for each candidate x track, is there enough contiguous real history? Untrained
   versions are (re)registered with that real reason.
2. Training (app.services.training.run_track_s_training), only if track S has enough
   history: fits M-01..M-04 on train + dev, selects on calibration, then scores the
   untouched final test; saves every artefact under ml/artefacts/runs/<run_id>/, reloads
   each and requires identical predictions. The result is a CANDIDATE run: the app keeps
   serving the previously promoted run until scripts/promote_run.py (or --promote with
   --by and --reason) publishes it.

Track A is never trained in this build (its target needs hourly sales, which are not
mapped). Re-running creates new run directories and model-version identities. Earlier
forecasts retain their original artefacts. Training does not move the manual publication
choice; scripts/publish_model.py handles reviewed R0 publication and rollback.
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
from app.services.training import promote_run, run_track_s_training  # noqa: E402
from ml.pipeline.mapping import refresh_series_observed_ranges  # noqa: E402

MANIFEST_PATH = REPO_ROOT / "data" / "manifests" / "bootstrap_identity.json"
STATUS_MANIFEST_PATH = REPO_ROOT / "ml" / "artefacts" / "manifests" / "exp001_execution_status.json"


def _org_id() -> uuid.UUID:
    if not MANIFEST_PATH.exists():
        print("No organisation bootstrapped yet. Run scripts/seed_dev_identity.py first.", file=sys.stderr)
        sys.exit(1)
    return uuid.UUID(json.loads(MANIFEST_PATH.read_text())["organisation_id"])


def main() -> None:
    import argparse

    ap = argparse.ArgumentParser(description="Assess, then train a candidate run. Promotion is a separate, reviewed step.")
    ap.add_argument("--promote", action="store_true", help="also promote this run (needs --by and --reason)")
    ap.add_argument("--by", default="", help="name of the person approving promotion")
    ap.add_argument("--reason", default="", help="why this run is being promoted")
    args = ap.parse_args()
    if args.promote and not (args.by.strip() and args.reason.strip()):
        sys.exit("--promote needs --by \"<name>\" and --reason \"<why>\"")
    org_id = _org_id()
    db = SessionLocal()
    try:
        set_tenant_scope(db, str(org_id))
        # Series imported before this was maintained per chunk still carry a 1970-01-01
        # placeholder range; set it from their real rows first.
        fixed = refresh_series_observed_ranges(db)
        if fixed:
            print(f"refreshed observed date range for {fixed} series from their imported rows")
        outcome = register_candidates(db, org_id)
        db.commit()
        set_tenant_scope(db, str(org_id))

        print(f"{outcome.real_series_on_file} real series on file for this organisation.")
        for track, result in outcome.track_outcomes.items():
            print(f"track {track}: enough history={result.eligible} ({result.reason})")

        training = None
        if outcome.track_outcomes["S"].eligible:
            print("\nTraining track S candidates M-01..M-04 (NHITS takes the longest; progress in the run's training.log)...")
            training = run_track_s_training(db, org_id)
            db.commit()
            print(f"run {training.run_id}: {training.series_used} series used; excluded {training.exclusions or 'none'}")
            if training.blocked_reason:
                print(f"blocked: {training.blocked_reason}")
            for code in ("M-01", "M-02", "M-03", "M-04"):
                if code in training.trained:
                    m = training.metrics["final_test"][code]
                    cohort = "in_stock_days" if m.get("in_stock_days", {}).get("n") else "all_days"
                    r = m[cohort]
                    print(f"  {code}: trained, reload check passed. final_test {cohort} n={r['n']} MAE={r['mae']:.4f} "
                          f"WAPE={r['wape'] if r['wape'] is None else round(r['wape'], 4)} bias={r['signed_bias']:.4f}"
                          + (f" pinball={r['pinball_loss']:.4f} 80%-coverage={r['coverage']:.3f}" if r['pinball_loss'] is not None else ""))
                else:
                    print(f"  {code}: NOT trained -- {training.failed.get(code, 'not run')}")
            print(f"selected on calibration (before final_test was scored): {training.selected_candidate}")
            print(f"artefacts: {training.run_dir}")
            if training.trained and args.promote:
                changed = promote_run(db, org_id, training.run_dir, args.by, args.reason)
                db.commit()
                print(f"PROMOTED run {training.run_id} by {args.by}: {changed}")
            elif training.trained:
                print(f"\nCandidate run {training.run_id} saved and NOT promoted; the app still serves the previous run.")
                print("Review it (scripts/evaluate_models.py --run <id>), then publish it with:")
                print(f'  scripts/promote_run.py --run {training.run_id} --by "<your name>" --reason "<why>"')
        else:
            print("\nNo training run: no series has enough contiguous real history for track S yet.")

        trained = training.trained if training else []
        status = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "organisation_id": str(org_id),
            "source_dataset": outcome.dataset_namespace,
            "real_series_on_file": outcome.real_series_on_file,
            "track_history_sufficient": {t: {"sufficient": r.eligible, "reason": r.reason} for t, r in outcome.track_outcomes.items()},
            "candidates_registered": ["M-01", "M-02", "M-03", "M-04"],
            # True only when a model was actually fitted AND its saved artefact reloaded and
            # reproduced its predictions -- never merely because enough history exists.
            "any_candidate_trained": bool(trained),
            "promoted": bool(training and training.trained and args.promote),
            "trained_candidates_track_S": trained,
            "not_trained": training.failed if training else {},
            "training_run_id": training.run_id if training else None,
            "artefact_dir": str(training.run_dir.relative_to(REPO_ROOT)) if training and training.run_dir else None,
            "selected_on_calibration": training.selected_candidate if training else None,
            "track_A": outcome.track_outcomes["A"].reason,
        }
        STATUS_MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
        STATUS_MANIFEST_PATH.write_text(json.dumps(status, indent=2) + "\n")
        print(f"Execution status written to {STATUS_MANIFEST_PATH}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
