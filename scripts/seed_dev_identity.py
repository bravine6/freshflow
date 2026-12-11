#!/usr/bin/env python3
"""Idempotent local-dev bootstrap: one organisation + one user_account/role_grant per
functional role (Step 1 stakeholder table) + the two known public source files registered
as metadata.

This is infrastructure bootstrapping, not business data: it creates the single workspace
this deployment runs as and a handful of dev login identities so the app is usable at
all (no OIDC provider has been selected — see app/core/security.py). It inserts ZERO
retailer rows (store, product_master, supplier, stock_lot, ...) — those stay empty because
no retailer has been recruited (EVD-002).

Usage:
    .venv/bin/python scripts/seed_dev_identity.py
"""
from __future__ import annotations

import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from sqlalchemy import select  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.db import SessionLocal, set_tenant_scope  # noqa: E402
from app.models.enums import RetrievalStatus, RoleCode  # noqa: E402
from app.models.identity import Organisation, RoleGrant, SourceDataset, SourceFile, UserAccount  # noqa: E402

MANIFEST_PATH = REPO_ROOT / "data" / "manifests" / "bootstrap_identity.json"

DEV_USERS = [
    ("buyer@freshflow.local", "Demo Buyer", RoleCode.BUYER),
    ("manager@freshflow.local", "Demo Manager", RoleCode.MANAGER),
    ("datascientist@freshflow.local", "Demo Data Scientist", RoleCode.DATA_SCIENTIST),
    ("admin@freshflow.local", "Demo Admin", RoleCode.ADMIN),
    ("receiving@freshflow.local", "Demo Receiving Clerk", RoleCode.RECEIVING_CLERK),
]


def load_or_create_org_id() -> uuid.UUID:
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    if MANIFEST_PATH.exists():
        data = json.loads(MANIFEST_PATH.read_text())
        return uuid.UUID(data["organisation_id"])
    org_id = uuid.uuid4()
    MANIFEST_PATH.write_text(json.dumps({"organisation_id": str(org_id)}, indent=2) + "\n")
    return org_id


def main() -> None:
    settings = get_settings()
    org_id = load_or_create_org_id()
    now = datetime.now(timezone.utc)

    db = SessionLocal()
    try:
        set_tenant_scope(db, str(org_id))

        org = db.get(Organisation, org_id)
        if org is None:
            db.add(Organisation(entity_id=org_id, name="FreshFlow (public-data research deployment)", created_at=now))
            db.flush()
            print(f"created organisation {org_id}")
        else:
            print(f"organisation {org_id} already exists")

        for external_subject, display_name, role in DEV_USERS:
            existing = db.execute(
                select(UserAccount).where(
                    UserAccount.organisation_id == org_id,
                    UserAccount.external_subject == external_subject,
                )
            ).scalar_one_or_none()
            if existing is None:
                user = UserAccount(organisation_id=org_id, external_subject=external_subject, display_name=display_name)
                db.add(user)
                db.flush()
                db.add(RoleGrant(organisation_id=org_id, user_id=user.entity_id, role=role, granted_at=now))
                print(f"created dev user {external_subject} ({role.value})")
            else:
                print(f"dev user {external_subject} already exists")

        existing_ds = db.execute(
            select(SourceDataset).where(
                SourceDataset.organisation_id == org_id,
                SourceDataset.namespace == settings.hf_dataset_repo,
                SourceDataset.pinned_revision == settings.hf_dataset_revision,
            )
        ).scalar_one_or_none()
        if existing_ds is None:
            dataset = SourceDataset(
                organisation_id=org_id,
                namespace=settings.hf_dataset_repo,
                license="CC BY 4.0",
                pinned_revision=settings.hf_dataset_revision,
                publisher_url=f"https://huggingface.co/datasets/{settings.hf_dataset_repo}/tree/{settings.hf_dataset_revision}",
                registered_at=now,
            )
            db.add(dataset)
            db.flush()
            print(f"registered source_dataset {dataset.entity_id}")
        else:
            dataset = existing_ds
            print(f"source_dataset {dataset.entity_id} already registered")

        # Real published facts (Step 6 S2) about the two files, registered as metadata
        # whether or not the bytes have been retrieved into this deployment.
        file_specs = [
            ("train.parquet", settings.hf_train_sha256, settings.hf_train_bytes, settings.hf_train_rows),
            ("eval.parquet", settings.hf_eval_sha256, settings.hf_eval_bytes, settings.hf_eval_rows),
        ]
        for filename, sha256, byte_count, row_count in file_specs:
            existing_file = db.execute(
                select(SourceFile).where(SourceFile.organisation_id == org_id, SourceFile.sha256 == sha256)
            ).scalar_one_or_none()
            if existing_file is None:
                sf = SourceFile(
                    organisation_id=org_id,
                    source_dataset_id=dataset.entity_id,
                    filename=filename,
                    sha256=sha256,
                    byte_count=byte_count,
                    row_count_published=row_count,
                    retrieval_status=RetrievalStatus.NOT_RETRIEVED,
                )
                db.add(sf)
                print(f"registered source_file {filename} (status=not_retrieved)")
            else:
                print(f"source_file {filename} already registered (status={existing_file.retrieval_status.value})")

        db.commit()
    finally:
        db.close()


if __name__ == "__main__":
    main()
