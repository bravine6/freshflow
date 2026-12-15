"""Step 8 execution prompt: "Implement versioned review, override reasons, approval
invalidation, export audit... An exported order remains separate from supplier
acceptance." This module is the DB-aware orchestration for ENT-032..036 (recommendation_
version/line, approval, override, export_event).

Every entry point below checks the real R1 readiness gate (app/core/release.py) before
doing anything else, and that gate is always unmet in this deployment: recommendation_
version.store_id is NOT NULL and zero store rows exist (EVD-002), so zero recommendation_
version rows can ever exist here, by a real foreign-key constraint, not a hardcoded flag.
The code past that gate is real and reviewable (the actual intended state-machine
behaviour per Step 5 S4/S8), but -- unlike the pure functions in ordering_policy.py and
the pure rule functions below -- it is NOT independently exercised against the live
database in this build, because there is no real row it could ever act on and this
project will not insert a synthetic store/supplier/stock row into the shared dev database
to manufacture one (that would itself be exactly the kind of fabricated business record
Steps 1-8 have consistently refused to produce). This is disclosed here rather than
silently assumed; see docs/OPERATING_INSTRUCTIONS.md "Known gaps".
"""
from __future__ import annotations

import hashlib
import json
import math
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.release import ReadinessCheck, compute_r1_readiness
from app.models.enums import ApprovalDecision, OrderExportStatus, RecommendationReviewStatus
from app.models.purchasing_audit import Approval, ExportEvent, Override, RecommendationLine, RecommendationVersion


class StructurallyBlockedError(Exception):
    """An operational-purchasing action was attempted while R1's real preconditions are
    unmet (EVD-002). Carries the specific unmet checks -- not just a generic flag -- so a
    caller can report exactly which real fact is missing and who owns fixing it."""

    def __init__(self, unmet: list[ReadinessCheck]):
        self.unmet = unmet
        super().__init__(f"{len(unmet)} unmet R1 precondition(s): {[c.key for c in unmet]}")


class WorkflowNotFoundError(Exception):
    def __init__(self, entity_type: str, entity_id: uuid.UUID):
        self.entity_type = entity_type
        self.entity_id = entity_id
        super().__init__(f"{entity_type} {entity_id} not found for this organisation")


def require_r1_ready(db: Session, organisation_id: uuid.UUID) -> None:
    unmet = [c for c in compute_r1_readiness(db, organisation_id) if not c.met]
    if unmet:
        raise StructurallyBlockedError(unmet)


# ---- pure transition rules (no DB access; unit-testable directly with synthetic enum/
# string values -- this is what tests/test_recommendation_workflow.py actually exercises
# against, since the DB-aware functions below cannot be exercised in this deployment) ----


def validate_override_reason(reason_text: str) -> None:
    """FR-017: an override must carry a real, non-blank reason. Raises ValueError rather
    than silently accepting an empty justification."""
    if not reason_text or not reason_text.strip():
        raise ValueError("an override requires a non-empty reason_text (FR-017)")


def is_material_change(prior_quantity: float | None, new_quantity: float | None) -> bool:
    """Whether an override changed the actual ordered amount -- used to decide whether a
    prior approval on the superseded version must be invalidated. A null-to-null or
    identical-value 'override' carries no material change."""
    return prior_quantity != new_quantity


def can_approve_or_reject(review_status: RecommendationReviewStatus) -> bool:
    """Only a version genuinely awaiting review may be decided -- not one already decided
    (APPROVED/REJECTED), not one still BLOCKED, not one that has gone STALE."""
    return review_status == RecommendationReviewStatus.AWAITING_REVIEW


def can_export(review_status: RecommendationReviewStatus) -> bool:
    """Export requires an actually-approved version -- approval is the gate, never the
    export call itself re-deciding review status."""
    return review_status == RecommendationReviewStatus.APPROVED


def export_idempotency_key(recommendation_version_id: uuid.UUID, line_snapshot: list[dict]) -> str:
    """Content hash of the exact approved line snapshot. A retry with identical content
    replays the same export_event (idempotent); any change to the underlying lines -- which
    would require a new version and a new approval anyway -- produces a different key, so a
    stale export is never silently reused for genuinely different content."""
    payload = json.dumps({"version_id": str(recommendation_version_id), "lines": line_snapshot}, sort_keys=True, default=str)
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return f"export-{recommendation_version_id}-{digest[:16]}"


# ---- DB-aware orchestration (real queries against the real schema; gated by
# require_r1_ready above, which always raises in this deployment -- see module docstring) ----


def create_recommendation_version(db: Session, *, organisation_id: uuid.UUID, store_id: uuid.UUID) -> RecommendationVersion:
    """Would create planning_revision=1 for one store from real stock/supplier/forecast
    rows. Always raises StructurallyBlockedError here: store_id is a real foreign key, and
    zero store rows exist for any organisation in this deployment."""
    require_r1_ready(db, organisation_id)
    # R0 does not have an approved physical-unit DB assembler. Even if the retailer
    # gate is changed later, never persist a seemingly reviewable empty order.
    raise ValueError("recommendation_assembler_pending: physical-unit, dated stock/supplier contracts require implementation and acceptance")


def override_recommendation_line(
    db: Session, *, organisation_id: uuid.UUID, actor_user_id: uuid.UUID, prior_line_id: uuid.UUID,
    overridden_quantity: float, reason_text: str,
) -> RecommendationVersion:
    """Would look up the prior line, create a new recommendation_version (planning_
    revision + 1) carrying the override, record the Override row, and -- if the change is
    material -- invalidate any existing Approval on the prior version (FR-016/FR-017:
    approval invalidation on material change). Always raises StructurallyBlockedError
    here: see create_recommendation_version."""
    require_r1_ready(db, organisation_id)
    validate_override_reason(reason_text)  # pragma: no cover -- unreachable past require_r1_ready
    if not math.isfinite(overridden_quantity) or overridden_quantity < 0:
        raise ValueError("override quantity must be finite and non-negative")

    prior_line = db.execute(
        select(RecommendationLine).where(
            RecommendationLine.organisation_id == organisation_id, RecommendationLine.entity_id == prior_line_id
        ).with_for_update()
    ).scalars().first()
    if prior_line is None:
        raise WorkflowNotFoundError("recommendation_line", prior_line_id)

    prior_version = db.execute(
        select(RecommendationVersion).where(
            RecommendationVersion.organisation_id == organisation_id,
            RecommendationVersion.entity_id == prior_line.recommendation_version_id,
        ).with_for_update()
    ).scalars().first()
    assert prior_version is not None  # FK-guaranteed
    if prior_version.review_status in {RecommendationReviewStatus.BLOCKED, RecommendationReviewStatus.STALE}:
        raise ValueError("cannot override a blocked or stale version")

    now = datetime.now(timezone.utc)
    new_version = RecommendationVersion(
        organisation_id=organisation_id, store_id=prior_version.store_id, forecast_run_id=prior_version.forecast_run_id,
        policy_setting_id=prior_version.policy_setting_id, planning_revision=prior_version.planning_revision + 1,
        a0_delivery_date=prior_version.a0_delivery_date, a1_next_arrival_date=prior_version.a1_next_arrival_date,
        review_status=RecommendationReviewStatus.AWAITING_REVIEW, block_reason=None, created_at=now,
    )
    db.add(new_version)
    db.flush()

    for line in db.execute(select(RecommendationLine).where(
        RecommendationLine.organisation_id == organisation_id,
        RecommendationLine.recommendation_version_id == prior_version.entity_id,
    )).scalars():
        fields = {column.name: getattr(line, column.name) for column in RecommendationLine.__table__.columns
                  if column.name not in {"entity_id", "recommendation_version_id"}}
        fields["suggested_quantity"] = overridden_quantity if line.entity_id == prior_line_id else line.suggested_quantity
        db.add(RecommendationLine(**fields, recommendation_version_id=new_version.entity_id))

    db.add(Override(
        organisation_id=organisation_id, prior_line_id=prior_line_id, new_recommendation_version_id=new_version.entity_id,
        actor_user_id=actor_user_id, overridden_quantity=overridden_quantity, reason_text=reason_text, created_at=now,
    ))

    prior_version.review_status = RecommendationReviewStatus.STALE
    prior_approval = db.execute(
        select(Approval).where(
            Approval.organisation_id == organisation_id, Approval.recommendation_version_id == prior_version.entity_id,
            Approval.invalidated_at.is_(None),
        )
    ).scalars().first()
    if prior_approval is not None:
        prior_approval.invalidated_at = now
        prior_approval.invalidation_reason = f"superseded by override on line {prior_line_id} (FR-016/FR-017)"
    db.flush()
    return new_version


def decide_recommendation_version(
    db: Session, *, organisation_id: uuid.UUID, actor_user_id: uuid.UUID, recommendation_version_id: uuid.UUID,
    decision: ApprovalDecision,
) -> Approval:
    """Would record an Approval row and move review_status to APPROVED/REJECTED for a
    version genuinely awaiting review. Always raises StructurallyBlockedError here."""
    require_r1_ready(db, organisation_id)  # pragma: no cover -- unreachable past this line

    version = db.execute(
        select(RecommendationVersion).where(
            RecommendationVersion.organisation_id == organisation_id, RecommendationVersion.entity_id == recommendation_version_id
        ).with_for_update()
    ).scalars().first()
    if version is None:
        raise WorkflowNotFoundError("recommendation_version", recommendation_version_id)
    if not can_approve_or_reject(version.review_status):
        raise ValueError(f"recommendation_version {recommendation_version_id} is {version.review_status.value}, not awaiting_review")

    now = datetime.now(timezone.utc)
    approval = Approval(
        organisation_id=organisation_id, recommendation_version_id=recommendation_version_id, reviewer_user_id=actor_user_id,
        grant_id=None, decision=decision, decided_at=now, invalidated_at=None, invalidation_reason=None,
    )
    db.add(approval)
    version.review_status = (
        RecommendationReviewStatus.APPROVED if decision == ApprovalDecision.APPROVED else RecommendationReviewStatus.REJECTED
    )
    db.flush()
    return approval


def export_recommendation_version(
    db: Session, *, organisation_id: uuid.UUID, recommendation_version_id: uuid.UUID, approval_id: uuid.UUID,
) -> ExportEvent:
    """Would create an idempotent ExportEvent for an approved version, superseding any
    prior export of the same version. Export stays a distinct fact from supplier
    submission (external_order_event) -- a download never implies the supplier accepted
    it. Always raises StructurallyBlockedError here."""
    require_r1_ready(db, organisation_id)  # pragma: no cover -- unreachable past this line

    version = db.execute(
        select(RecommendationVersion).where(
            RecommendationVersion.organisation_id == organisation_id, RecommendationVersion.entity_id == recommendation_version_id
        ).with_for_update()
    ).scalars().first()
    if version is None:
        raise WorkflowNotFoundError("recommendation_version", recommendation_version_id)
    if not can_export(version.review_status):
        raise ValueError(f"recommendation_version {recommendation_version_id} is {version.review_status.value}, not approved")
    approval = db.execute(select(Approval).where(
        Approval.organisation_id == organisation_id, Approval.entity_id == approval_id,
        Approval.recommendation_version_id == recommendation_version_id,
        Approval.decision == ApprovalDecision.APPROVED, Approval.invalidated_at.is_(None),
    ).with_for_update()).scalars().first()
    if approval is None:
        raise ValueError("export requires a live approval for this exact organisation and version")

    lines = db.execute(
        select(RecommendationLine).where(RecommendationLine.organisation_id == organisation_id,
                                         RecommendationLine.recommendation_version_id == recommendation_version_id)
        .order_by(RecommendationLine.entity_id)
    ).scalars().all()
    if not lines or any(l.suggested_quantity is None or not math.isfinite(l.suggested_quantity) or l.suggested_quantity < 0 for l in lines):
        raise ValueError("cannot export an empty or blocked basket")
    snapshot = [{"line_id": str(l.entity_id), "suggested_quantity": l.suggested_quantity} for l in lines]
    key = export_idempotency_key(recommendation_version_id, snapshot)

    existing = db.execute(select(ExportEvent).where(ExportEvent.idempotency_key == key)).scalars().first()
    if existing is not None:
        return existing

    prior = db.execute(
        select(ExportEvent).where(
            ExportEvent.organisation_id == organisation_id, ExportEvent.recommendation_version_id == recommendation_version_id,
            ExportEvent.status == OrderExportStatus.EXPORTED,
        )
    ).scalars().first()

    now = datetime.now(timezone.utc)
    export_event = ExportEvent(
        organisation_id=organisation_id, recommendation_version_id=recommendation_version_id, approval_id=approval_id,
        superseded_by_export_id=None, retry_of_export_id=None, status=OrderExportStatus.EXPORTED,
        idempotency_key=key, file_sha256=hashlib.sha256(json.dumps(snapshot, sort_keys=True, default=str).encode()).hexdigest(),
        exported_at=now,
    )
    db.add(export_event)
    db.flush()
    if prior is not None:
        prior.status = OrderExportStatus.SUPERSEDED
        prior.superseded_by_export_id = export_event.entity_id
    return export_event
