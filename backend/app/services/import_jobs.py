"""Restartable R0 imports. Each job uses a dedicated connection and a session lock.
A process death releases the lock and rolls back its unfinished import transaction.
The durable QUEUED/PROCESSING batch is picked up by the next worker invocation.
"""
import hashlib
import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import engine, set_tenant_scope
from app.models.enums import ImportProcessingStatus
from app.models.identity import ImportBatch, SourceFile
from app.services.importer import attempt_bulk_ingest, attempt_retrieve_bulk_file

logger = logging.getLogger("freshflow.import_jobs")


def run_job(organisation_id: uuid.UUID, batch_id: uuid.UUID) -> str:
    key = int.from_bytes(hashlib.sha256(f"{organisation_id}:{batch_id}".encode()).digest()[:8], "big", signed=True)
    with engine.connect() as connection:
        acquired = connection.execute(text("SELECT pg_try_advisory_lock(:key)"), {"key": key}).scalar_one()
        connection.commit()
        if not acquired:
            return "busy"
        try:
            with Session(bind=connection) as db:
                set_tenant_scope(db, str(organisation_id))
                batch = db.get(ImportBatch, {"entity_id": batch_id, "organisation_id": organisation_id})
                if batch is None:
                    return "missing"
                if batch.status == ImportProcessingStatus.COMPLETED:
                    return "completed"
                source_id = batch.source_file_id
                source = db.get(SourceFile, {"entity_id": source_id, "organisation_id": organisation_id})
                if source is None:
                    raise ValueError("source file not found")
                source = attempt_retrieve_bulk_file(db, source, get_settings())
                db.commit()
                set_tenant_scope(db, str(organisation_id))
                source = db.get(SourceFile, {"entity_id": source_id, "organisation_id": organisation_id})
                result = attempt_bulk_ingest(db, organisation_id, source, get_settings(), max_rows=get_settings().freshflow_import_max_rows)
                status = result.status.value
                db.commit()
                return status
        except Exception as error:
            logger.exception("import job %s failed", batch_id)
            with Session(bind=connection) as db:
                set_tenant_scope(db, str(organisation_id))
                batch = db.get(ImportBatch, {"entity_id": batch_id, "organisation_id": organisation_id})
                if batch is not None:
                    batch.status = ImportProcessingStatus.FAILED
                    batch.failure_reason = f"{type(error).__name__}: import rolled back; inspect worker log before retry"
                    batch.finished_at = datetime.now(timezone.utc)
                    db.commit()
            return "failed"
        finally:
            connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": key})
            connection.commit()


def run_pending(organisation_id: uuid.UUID) -> list[tuple[uuid.UUID, str]]:
    with Session(bind=engine) as db:
        set_tenant_scope(db, str(organisation_id))
        ids = db.execute(select(ImportBatch.entity_id).where(
            ImportBatch.organisation_id == organisation_id,
            ImportBatch.status.in_([ImportProcessingStatus.QUEUED, ImportProcessingStatus.PROCESSING]),
        ).order_by(ImportBatch.started_at)).scalars().all()
    return [(job_id, run_job(organisation_id, job_id)) for job_id in ids]
