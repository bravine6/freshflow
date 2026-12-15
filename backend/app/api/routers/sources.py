"""Step 5 S4 "Sources and imports": register sources and mapping/unit versions; start/
finalise upload and import; read attempt/quality/rejected-row reports.

The real heavy path (network retrieval + up to W0_MAX_ROWS bulk ingestion) runs via
FastAPI BackgroundTasks with its own database session -- out of the request/response
cycle, per Step 5 S4's FastAPI-background-task-caveat citation -- and the endpoint
returns 202 with a job reference immediately. This is the proportionate pilot-scale
implementation of CMP-11's durable-worker responsibility (ADR-002 explicitly leaves the
full leased/fenced separate-process worker as a future step once measured concurrency
justifies it); see docs/OPERATING_INSTRUCTIONS.md "Known gaps".

The disclosed-sample path is 4 rows and completes in milliseconds, so it runs inline and
returns 200, not 202 -- there is no "heavy" work to defer.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Principal, clamp_limit, require_data_science
from app.core.config import get_settings
from app.core.db import SessionLocal, get_db, set_tenant_scope
from app.models.enums import ImportProcessingStatus
from app.models.identity import ImportBatch, ImportRejection, SourceDataset, SourceFile
from app.schemas.sources import (
    ImportBatchOut, ImportRejectionOut, SourceDatasetOut, SourceFileOut, TriggerBulkImportResponse,
)
from app.services.importer import attempt_bulk_ingest, attempt_retrieve_bulk_file, ingest_disclosed_sample_fixture

router = APIRouter(tags=["sources"])


@router.get("/source-datasets", response_model=list[SourceDatasetOut])
def list_source_datasets(principal: Principal = Depends(require_data_science), db: Session = Depends(get_db)) -> list[SourceDatasetOut]:
    rows = db.execute(select(SourceDataset).where(SourceDataset.organisation_id == principal.organisation_id)).scalars().all()
    return [SourceDatasetOut.model_validate(r) for r in rows]


@router.get("/source-files", response_model=list[SourceFileOut])
def list_source_files(principal: Principal = Depends(require_data_science), db: Session = Depends(get_db)) -> list[SourceFileOut]:
    rows = db.execute(select(SourceFile).where(SourceFile.organisation_id == principal.organisation_id)).scalars().all()
    return [SourceFileOut.model_validate(r) for r in rows]


@router.get("/import-batches", response_model=list[ImportBatchOut])
def list_import_batches(
    limit: int = 50, offset: int = 0,
    principal: Principal = Depends(require_data_science), db: Session = Depends(get_db),
) -> list[ImportBatchOut]:
    rows = db.execute(
        select(ImportBatch).where(ImportBatch.organisation_id == principal.organisation_id)
        .order_by(ImportBatch.started_at.desc()).limit(clamp_limit(limit)).offset(offset)
    ).scalars().all()
    return [ImportBatchOut.model_validate(r) for r in rows]


@router.get("/import-batches/{batch_id}", response_model=ImportBatchOut)
def get_import_batch(batch_id: uuid.UUID, principal: Principal = Depends(require_data_science), db: Session = Depends(get_db)) -> ImportBatchOut:
    row = db.execute(
        select(ImportBatch).where(ImportBatch.organisation_id == principal.organisation_id, ImportBatch.entity_id == batch_id)
    ).scalars().first()
    if row is None:
        raise HTTPException(status_code=404, detail="import_batch not found")
    return ImportBatchOut.model_validate(row)


@router.get("/import-batches/{batch_id}/rejections", response_model=list[ImportRejectionOut])
def get_import_rejections(batch_id: uuid.UUID, principal: Principal = Depends(require_data_science), db: Session = Depends(get_db)) -> list[ImportRejectionOut]:
    rows = db.execute(
        select(ImportRejection).where(ImportRejection.organisation_id == principal.organisation_id, ImportRejection.import_batch_id == batch_id)
    ).scalars().all()
    return [ImportRejectionOut.model_validate(r) for r in rows]


@router.post("/import-batches/disclosed-sample", response_model=ImportBatchOut)
def trigger_disclosed_sample_import(principal: Principal = Depends(require_data_science), db: Session = Depends(get_db)) -> ImportBatchOut:
    """The 4 real Step-6-disclosed rows (ml/pipeline/disclosed_sample.py). Tiny and
    idempotent -- runs inline, not via the background job path."""
    outcome = ingest_disclosed_sample_fixture(db, principal.organisation_id)
    batch = db.get(ImportBatch, {"entity_id": outcome.batch_id, "organisation_id": principal.organisation_id})
    return ImportBatchOut.model_validate(batch)


def _run_bulk_import_job(organisation_id: uuid.UUID, source_file_id: uuid.UUID) -> None:
    """Runs outside the request/response cycle with its own session (see module docstring).
    Mirrors scripts/run_import.py's run_bulk(): re-applies set_tenant_scope after every
    commit, since the tenant GUC is transaction-scoped (core/db.py)."""
    settings = get_settings()
    db = SessionLocal()
    try:
        set_tenant_scope(db, str(organisation_id))
        source_file = db.get(SourceFile, {"entity_id": source_file_id, "organisation_id": organisation_id})
        if source_file is None:
            return
        source_file = attempt_retrieve_bulk_file(db, source_file, settings)
        db.commit()
        set_tenant_scope(db, str(organisation_id))
        attempt_bulk_ingest(db, organisation_id, source_file, settings)
        db.commit()
    finally:
        db.close()


@router.post("/source-files/{source_file_id}/retrieve-and-import", response_model=TriggerBulkImportResponse, status_code=202)
def trigger_bulk_import(
    source_file_id: uuid.UUID, background_tasks: BackgroundTasks,
    retry: bool = False,
    principal: Principal = Depends(require_data_science), db: Session = Depends(get_db),
) -> TriggerBulkImportResponse:
    """The real bulk path (up to W0_MAX_ROWS=1,000,000 rows). Heavy (network + volume), so
    this returns 202 immediately with a job reference and the actual retrieval/ingest runs
    in the background (see _run_bulk_import_job). In this environment huggingface.co is
    network-blocked, so the honest outcome -- visible via GET /import-batches/{id} shortly
    after -- is retrieval_failed, not a fabricated success (see README "Known gaps")."""
    source_file = db.execute(
        select(SourceFile).where(SourceFile.organisation_id == principal.organisation_id, SourceFile.entity_id == source_file_id)
    ).scalars().first()
    if source_file is None:
        raise HTTPException(status_code=404, detail="source_file not found")

    idempotency_key = f"bulk-{source_file.sha256}"
    existing = db.execute(
        select(ImportBatch).where(ImportBatch.organisation_id == principal.organisation_id, ImportBatch.idempotency_key == idempotency_key)
    ).scalars().first()
    if existing is not None:
        if retry and existing.status == ImportProcessingStatus.FAILED:
            existing.status = ImportProcessingStatus.QUEUED
            existing.failure_reason = None
            existing.finished_at = None
            db.flush()
        # Real replay, not a fabricated reference: reusing exactly the idempotency key
        # attempt_bulk_ingest itself would compute, so there is only ever one job per file.
        batch_id, status = existing.entity_id, existing.status
        message = "an import_batch with this idempotency key already exists; replaying its reference rather than starting a second attempt"
    else:
        filename = source_file.filename  # capture before commit -- every attribute expires on
        # commit by default, and the next access would refresh under RLS with no GUC set
        # (transaction-scoped; see core/db.py's set_tenant_scope docstring)
        new_batch = ImportBatch(
            organisation_id=principal.organisation_id, source_file_id=source_file.entity_id,
            idempotency_key=idempotency_key, status=ImportProcessingStatus.QUEUED,
            started_at=datetime.now(timezone.utc),
        )
        db.add(new_batch)
        db.flush()
        batch_id, status = new_batch.entity_id, new_batch.status  # also captured before commit
        db.commit()  # must be visible to the background task's own session before it runs
        if get_settings().freshflow_env != "staging":
            background_tasks.add_task(_run_bulk_import_job, principal.organisation_id, source_file_id)
        message = f"retrieval+import for {filename} queued in the background; poll GET /import-batches/{{id}} for status"

    if get_settings().freshflow_env == "staging":
        message = "Import reference persisted. The localhost staging worker must be running; failed imports need an explicit retry=true request."
    elif retry and existing is not None and status == ImportProcessingStatus.QUEUED:
        background_tasks.add_task(_run_bulk_import_job, principal.organisation_id, source_file_id)
    return TriggerBulkImportResponse(import_batch_id=batch_id, status=status, message=message)
