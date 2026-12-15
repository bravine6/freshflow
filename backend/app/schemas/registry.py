from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel

from app.models.enums import ModelEligibilityStatus


class ModelVersionOut(BaseModel):
    entity_id: uuid.UUID
    source_dataset_id: uuid.UUID | None
    candidate_code: str
    display_name: str
    track: str
    config: dict[str, Any]
    eligibility_status: ModelEligibilityStatus
    ineligibility_reason: str | None
    artefact_uri: str | None
    registered_at: datetime

    class Config:
        from_attributes = True


class TrackEligibilityOut(BaseModel):
    track: str
    eligible: bool
    reason: str


class RegisterCandidatesResponse(BaseModel):
    created: int
    skipped: int
    real_series_on_file: int
    track_eligibility: list[TrackEligibilityOut]


class ModelEvaluationOut(BaseModel):
    """One executed evaluation (ENT-029). Metrics are on the dataset's normalised sales
    scale; pinball_loss and coverage are null for point-only candidates (M-01, M-02)."""
    entity_id: uuid.UUID
    model_version_id: uuid.UUID
    split_name: str
    cohort: str
    mae: float | None
    wape: float | None
    signed_bias: float | None
    pinball_loss: float | None
    coverage: float | None
    executed_at: datetime

    class Config:
        from_attributes = True
