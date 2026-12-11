"""Step 5 S9: "Health separates process liveness from dependency readiness and business
readiness. A live API may correctly report that data/model/order inputs are blocked."

/health/live and /health/ready are deliberately unauthenticated and carry no business
details (S9: "no public business details") so an orchestrator can probe them. /health/
pipeline is the protected, scope-aware diagnostic view (data_scientist/admin only).
"""
from __future__ import annotations

from collections import Counter

from fastapi import APIRouter, Depends, Response
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.api.deps import Principal, require_data_science
from app.core.db import SessionLocal, get_db
from app.core.release import is_trading_calendar_configured
from app.models.identity import ImportBatch, SourceFile
from app.models.observations_forecasting import ForecastRun, ModelVersion
from app.schemas.health import LatestForecastRunOut, LatestImportBatchOut, LivenessOut, PipelineHealthOut, ReadinessOut

router = APIRouter(tags=["health"])


@router.get("/health/live", response_model=LivenessOut)
def liveness() -> LivenessOut:
    return LivenessOut(live=True)


@router.get("/health/ready", response_model=ReadinessOut)
def readiness(response: Response) -> ReadinessOut:
    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
        return ReadinessOut(ready=True, database="ok")
    except Exception as exc:  # noqa: BLE001 - readiness probes report real failures, not a generic 500
        response.status_code = 503
        return ReadinessOut(ready=False, database=f"{type(exc).__name__}: {exc}")
    finally:
        db.close()


@router.get("/health/pipeline", response_model=PipelineHealthOut)
def pipeline_health(principal: Principal = Depends(require_data_science), db: Session = Depends(get_db)) -> PipelineHealthOut:
    latest_batch = db.execute(
        select(ImportBatch).where(ImportBatch.organisation_id == principal.organisation_id).order_by(ImportBatch.started_at.desc())
    ).scalars().first()

    source_files = db.execute(select(SourceFile).where(SourceFile.organisation_id == principal.organisation_id)).scalars().all()

    eligibility_counts = Counter(
        mv.eligibility_status.value
        for mv in db.execute(select(ModelVersion).where(ModelVersion.organisation_id == principal.organisation_id)).scalars()
    )

    latest_run = db.execute(
        select(ForecastRun).where(ForecastRun.organisation_id == principal.organisation_id).order_by(ForecastRun.requested_at.desc())
    ).scalars().first()

    return PipelineHealthOut(
        organisation_id=principal.organisation_id,
        latest_import_batch=(
            LatestImportBatchOut(
                entity_id=latest_batch.entity_id, status=latest_batch.status.value,
                quality_status=latest_batch.quality_status.value, finished_at=latest_batch.finished_at,
            ) if latest_batch else None
        ),
        source_file_retrieval={sf.filename: sf.retrieval_status.value for sf in source_files},
        model_eligibility_counts=dict(eligibility_counts),
        latest_forecast_run=(
            LatestForecastRunOut(entity_id=latest_run.entity_id, validity=latest_run.validity.value, origin_date=latest_run.origin_date)
            if latest_run else None
        ),
        # T-01..T-10 clocks: computed via a real query (app/core/release.py), not a hardcoded
        # flag -- currently always False because no store exists to attach a calendar to,
        # but this now flips the moment a real non-draft trading_calendar setting is saved.
        trading_calendar_configured=is_trading_calendar_configured(db, principal.organisation_id),
        time_to_cutoff_note=(
            "not_configured: no trading calendar (T-01..T-10) is confirmed in R0 -- there is no retailer order "
            "cut-off to measure time against yet (EVD-002)"
        ),
    )
