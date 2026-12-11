from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel

from app.models.enums import ImportProcessingStatus, ImportQualityStatus, RetrievalStatus


class SourceDatasetOut(BaseModel):
    entity_id: uuid.UUID
    namespace: str
    license: str
    pinned_revision: str
    publisher_url: str
    registered_at: datetime

    class Config:
        from_attributes = True


class SourceFileOut(BaseModel):
    entity_id: uuid.UUID
    source_dataset_id: uuid.UUID
    filename: str
    sha256: str
    byte_count: int
    row_count_published: int
    retrieval_status: RetrievalStatus
    retrieved_at: datetime | None
    retrieval_failure_reason: str | None

    class Config:
        from_attributes = True


class ImportBatchOut(BaseModel):
    entity_id: uuid.UUID
    source_file_id: uuid.UUID
    idempotency_key: str
    status: ImportProcessingStatus
    quality_status: ImportQualityStatus
    started_at: datetime
    finished_at: datetime | None
    total_source_rows: int
    accepted_rows: int
    rejected_rows: int
    duplicate_rows: int
    failure_reason: str | None

    class Config:
        from_attributes = True


class ImportRejectionOut(BaseModel):
    entity_id: uuid.UUID
    source_row_locator: str
    reason_code: str
    reason_detail: str

    class Config:
        from_attributes = True


class TriggerBulkImportResponse(BaseModel):
    import_batch_id: uuid.UUID
    status: ImportProcessingStatus
    message: str
