"""Step 5 S4 "Experiments and model registry": inspect manifests/predictions/metrics;
register exact artefacts; grant context-specific eligibility and move a publication
pointer with audit evidence.

POST /model-versions/assess is NOT the heavy training step (CMP-06) -- it is the cheap,
bounded bookkeeping check: "is training even permitted yet, given what's actually in the
database right now." It runs inline and returns 200. Training itself (minutes, mostly
NHITS) runs from scripts/run_training.py via app.services.training, which is the only
place a version becomes ELIGIBLE -- after its saved artefact reloads and reproduces its
predictions. GET /model-evaluations returns that run's calibration and final_test scores.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Principal, require_data_science
from app.core.db import get_db
from sqlalchemy import func
from sqlalchemy.orm import aliased

from app.models.observations_forecasting import ModelEvaluation, ModelVersion
from app.schemas.registry import ModelEvaluationOut, ModelVersionOut, RegisterCandidatesResponse, TrackEligibilityOut
from app.services.forecasting import register_candidates

router = APIRouter(tags=["registry"])


@router.get("/model-versions", response_model=list[ModelVersionOut])
def list_model_versions(principal: Principal = Depends(require_data_science), db: Session = Depends(get_db)) -> list[ModelVersionOut]:
    rows = db.execute(
        select(ModelVersion).where(ModelVersion.organisation_id == principal.organisation_id)
        .order_by(ModelVersion.candidate_code, ModelVersion.track)
    ).scalars().all()
    return [ModelVersionOut.model_validate(r) for r in rows]


@router.get("/model-versions/{model_version_id}", response_model=ModelVersionOut)
def get_model_version(model_version_id: uuid.UUID, principal: Principal = Depends(require_data_science), db: Session = Depends(get_db)) -> ModelVersionOut:
    row = db.execute(
        select(ModelVersion).where(ModelVersion.organisation_id == principal.organisation_id, ModelVersion.entity_id == model_version_id)
    ).scalars().first()
    if row is None:
        raise HTTPException(status_code=404, detail="model_version not found")
    return ModelVersionOut.model_validate(row)


@router.post("/model-versions/assess", response_model=RegisterCandidatesResponse)
def assess_and_register_candidates(principal: Principal = Depends(require_data_science), db: Session = Depends(get_db)) -> RegisterCandidatesResponse:
    outcome = register_candidates(db, principal.organisation_id)
    return RegisterCandidatesResponse(
        created=outcome.created, skipped=outcome.skipped, real_series_on_file=outcome.real_series_on_file,
        track_eligibility=[TrackEligibilityOut(track=t, eligible=r.eligible, reason=r.reason) for t, r in outcome.track_outcomes.items()],
    )


@router.get("/model-evaluations", response_model=list[ModelEvaluationOut])
def list_latest_model_evaluations(principal: Principal = Depends(require_data_science), db: Session = Depends(get_db)) -> list[ModelEvaluationOut]:
    """Evaluations of the run each model version currently serves (the run its headline
    evaluation_id belongs to; a run writes all its rows with one executed_at). After a
    rollback this shows the rolled-back-to run's scores, not the newest run's."""
    headline = aliased(ModelEvaluation)
    served = (
        select(ModelVersion.entity_id.label("mv"), headline.executed_at.label("at"))
        .join(headline, headline.entity_id == ModelVersion.evaluation_id)
        .where(ModelVersion.organisation_id == principal.organisation_id)
        .subquery()
    )
    rows = db.execute(
        select(ModelEvaluation).join(
            served, (ModelEvaluation.model_version_id == served.c.mv) & (ModelEvaluation.executed_at == served.c.at)
        ).order_by(ModelEvaluation.split_name, ModelEvaluation.cohort)
    ).scalars().all()
    return [ModelEvaluationOut.model_validate(r) for r in rows]
