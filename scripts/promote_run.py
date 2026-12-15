#!/usr/bin/env python3
"""Publish a reviewed candidate training run, or roll back to an earlier one.

    .venv/bin/python scripts/promote_run.py --list
    .venv/bin/python scripts/promote_run.py --run <run_id> --by "<name>" --reason "<why>"

Promotion makes the run's trained track S models the ones the app serves: eligibility,
artefact path, evaluation scores and the 7-day forecast. Promoting an OLDER run is the
model rollback. It refuses if a saved model file changed since training, and records
who promoted what, when and why (model_version.config.promotions + audit_record).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))
sys.path.insert(0, str(REPO_ROOT))

from dotenv import load_dotenv
_pre = argparse.ArgumentParser(add_help=False)
_pre.add_argument("--env-file", default=".env.staging" if (REPO_ROOT / ".env.staging").exists() else ".env")
_environment, _ = _pre.parse_known_args()
load_dotenv(REPO_ROOT / _environment.env_file, override=True)

from sqlalchemy import select  # noqa: E402

from app.core.db import SessionLocal, set_tenant_scope  # noqa: E402
from app.models.observations_forecasting import ModelVersion  # noqa: E402
from app.services.training import ARTEFACT_ROOT, PromotionError, promote_run  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--env-file", default=_environment.env_file)
    ap.add_argument("--list", action="store_true", help="list candidate runs and which one is live")
    ap.add_argument("--run")
    ap.add_argument("--by", default="")
    ap.add_argument("--reason", default="")
    args = ap.parse_args()
    org = uuid.UUID(os.environ.get("FRESHFLOW_ORGANISATION_ID") or json.loads((REPO_ROOT / "data" / "manifests" / "bootstrap_identity.json").read_text())["organisation_id"])
    db = SessionLocal()
    try:
        set_tenant_scope(db, str(org))
        live = {mv.candidate_code: mv.config.get("training_run_id") for mv in db.execute(
            select(ModelVersion).where(ModelVersion.organisation_id == org, ModelVersion.track == "S",
                                      ModelVersion.promoted_by_user_id.is_not(None))).scalars()}
        if args.list or not args.run:
            print(f"live (track S): {live}")
            for d in sorted(ARTEFACT_ROOT.glob("*")):
                summary = d / "run_summary.json"
                if summary.exists():
                    s = json.loads(summary.read_text())
                    print(f"  {d.name}: trained {s['trained']}, selected {s['selected_candidate']}, series {s['series_used']}"
                          + ("  <- live" if d.name in live.values() else ""))
                elif (d / "evaluation.json").exists():
                    print(f"  {d.name}: trained before promotion existed (no run_summary.json); cannot be promoted")
            return
        try:
            changed = promote_run(db, org, ARTEFACT_ROOT / args.run, args.by, args.reason)
        except PromotionError as exc:
            sys.exit(f"refused: {exc}")
        db.commit()
        print(f"promoted {args.run} by {args.by}: {changed}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
