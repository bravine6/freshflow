#!/usr/bin/env python3
"""Manually select or roll back one R0 candidate's published version.
No retraining or operational promotion. Exact artefact hashes are required.
"""
import argparse
import json
import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT)]


def publish(db, org_id, version_id, actor_subject, reason):
    import hashlib
    from sqlalchemy import select, text
    from app.models.enums import ModelEligibilityStatus, RoleCode
    from app.models.observations_forecasting import ModelVersion
    from app.core.audit import record_audit
    if not reason.strip():
        raise ValueError("A reason is required, including for rollback.")
    actor = db.execute(text("SELECT * FROM resolve_principal(:subject)"), {"subject": actor_subject}).fetchone()
    if actor is None or actor.organisation_id != org_id or RoleCode[actor.role] not in {RoleCode.ADMIN, RoleCode.DATA_SCIENTIST}:
        raise ValueError("An active Data Scientist/Admin in this organisation is required.")
    version = db.execute(select(ModelVersion).where(ModelVersion.organisation_id == org_id, ModelVersion.entity_id == version_id).with_for_update()).scalars().first()
    if version is None or version.eligibility_status != ModelEligibilityStatus.ELIGIBLE or not version.artefact_uri:
        raise ValueError("Version is not an eligible, saved research model.")
    path = (ROOT / version.artefact_uri).resolve()
    runs_root = (ROOT / "ml/artefacts/runs").resolve()
    if not path.is_relative_to(runs_root):
        raise ValueError("Artefact must be under ml/artefacts/runs.")
    run_root = runs_root / path.relative_to(runs_root).parts[0]
    manifest_path = run_root / "artefact_manifest.json"
    if not manifest_path.is_file():
        raise ValueError("No artefact hash manifest: validate/seal the original run before publication.")
    manifest = json.loads(manifest_path.read_text())
    selected = [path] if path.is_file() else sorted(p for p in path.rglob("*") if p.is_file())
    if not selected:
        raise ValueError("Artefact is missing or empty.")
    for file in selected:
        expected = manifest.get(file.relative_to(run_root).as_posix())
        if expected is None or hashlib.sha256(file.read_bytes()).hexdigest() != expected:
            raise ValueError("Artefact hash mismatch; publication blocked.")
    peers = db.execute(select(ModelVersion).where(ModelVersion.organisation_id == org_id,
        ModelVersion.candidate_code == version.candidate_code, ModelVersion.track == version.track).with_for_update()).scalars().all()
    before = [str(peer.entity_id) for peer in peers if peer.promoted_by_user_id is not None]
    for peer in peers:
        peer.promoted_by_user_id = actor.user_id if peer.entity_id == version_id else None
    record_audit(db, organisation_id=org_id, actor_user_id=actor.user_id, action_code="model.publish.research",
                 target_entity_type="model_version", target_entity_id=version_id, decision="allowed",
                 before_state={"published_ids": before}, after_state={"version_id": str(version_id), "reason": reason, "release_mode": "R0"})
    db.flush()
    return {"prior": before, "published": str(version_id), "release_mode": "R0"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", default=".env.staging")
    parser.add_argument("--version", required=True, type=uuid.UUID)
    parser.add_argument("--actor", required=True)
    parser.add_argument("--reason", required=True)
    args = parser.parse_args()
    from dotenv import load_dotenv
    load_dotenv(ROOT / args.env_file, override=True)
    from app.core.db import SessionLocal, set_tenant_scope
    org = os.environ.get("FRESHFLOW_ORGANISATION_ID") or json.loads((ROOT / "data/manifests/bootstrap_identity.json").read_text())["organisation_id"]
    org_id = uuid.UUID(org)
    with SessionLocal() as db:
        set_tenant_scope(db, str(org_id))
        print(json.dumps(publish(db, org_id, args.version, args.actor, args.reason), indent=2))
        db.commit()


if __name__ == "__main__":
    main()
