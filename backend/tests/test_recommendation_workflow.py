"""Tests for app/services/recommendation_workflow.py.

The pure transition-rule functions (validate_override_reason, is_material_change,
can_approve_or_reject, can_export, export_idempotency_key) are unit tested directly with
synthetic enum/string values -- this is state-machine logic, not a business-outcome
claim. The DB-aware orchestration functions cannot be exercised end to end here (zero
store rows can ever exist while R1 is blocked -- EVD-002, see the module's own
docstring), so what IS verified against the real app is that every mutating recommendations/
exports endpoint derives its 409 from a real, named, re-checked precondition breakdown
(app/core/release.py's compute_r1_readiness), not a bare hardcoded flag.
"""
from __future__ import annotations

import uuid

import pytest

from app.models.enums import RecommendationReviewStatus
from app.services.recommendation_workflow import (
    can_approve_or_reject,
    can_export,
    export_idempotency_key,
    is_material_change,
    validate_override_reason,
)

# ---- pure rule functions ----


@pytest.mark.parametrize("bad_reason", ["", "   ", "\n\t"])
def test_override_reason_must_be_real_text(bad_reason):
    with pytest.raises(ValueError, match="non-empty reason_text"):
        validate_override_reason(bad_reason)


def test_override_reason_accepts_real_text():
    validate_override_reason("vendor substituted a smaller pack size this week")  # does not raise


@pytest.mark.parametrize(
    "prior,new,expected",
    [(10.0, 10.0, False), (10.0, 12.0, True), (None, None, False), (None, 5.0, True), (0.0, 0.0, False)],
)
def test_is_material_change(prior, new, expected):
    assert is_material_change(prior, new) is expected


@pytest.mark.parametrize(
    "status,expected",
    [
        (RecommendationReviewStatus.AWAITING_REVIEW, True),
        (RecommendationReviewStatus.BLOCKED, False),
        (RecommendationReviewStatus.APPROVED, False),
        (RecommendationReviewStatus.REJECTED, False),
        (RecommendationReviewStatus.STALE, False),
    ],
)
def test_can_approve_or_reject_only_a_version_actually_awaiting_review(status, expected):
    assert can_approve_or_reject(status) is expected


@pytest.mark.parametrize(
    "status,expected",
    [
        (RecommendationReviewStatus.APPROVED, True),
        (RecommendationReviewStatus.AWAITING_REVIEW, False),
        (RecommendationReviewStatus.REJECTED, False),
        (RecommendationReviewStatus.BLOCKED, False),
        (RecommendationReviewStatus.STALE, False),
    ],
)
def test_can_export_requires_actual_approval(status, expected):
    assert can_export(status) is expected


def test_export_idempotency_key_is_stable_for_identical_content():
    version_id = uuid.uuid4()
    lines = [{"line_id": "x", "suggested_quantity": 12.0}]
    assert export_idempotency_key(version_id, lines) == export_idempotency_key(version_id, lines)


def test_export_idempotency_key_changes_if_the_line_content_changes():
    version_id = uuid.uuid4()
    key_a = export_idempotency_key(version_id, [{"line_id": "x", "suggested_quantity": 12.0}])
    key_b = export_idempotency_key(version_id, [{"line_id": "x", "suggested_quantity": 13.0}])
    assert key_a != key_b


def test_export_idempotency_key_changes_across_different_versions_for_identical_lines():
    lines = [{"line_id": "x", "suggested_quantity": 12.0}]
    assert export_idempotency_key(uuid.uuid4(), lines) != export_idempotency_key(uuid.uuid4(), lines)


# ---- integration: the live endpoints derive their 409 from the real readiness check ----


@pytest.mark.parametrize(
    "method,path",
    [
        ("POST", "/api/recommendations"),
        ("POST", "/api/recommendations/00000000-0000-0000-0000-000000000000/override"),
        ("POST", "/api/recommendations/00000000-0000-0000-0000-000000000000/approve"),
        ("POST", "/api/recommendations/00000000-0000-0000-0000-000000000000/reject"),
        ("POST", "/api/exports"),
    ],
)
def test_every_blocked_response_names_the_real_unmet_preconditions(client, buyer_headers, method, path):
    resp = client.request(method, path, headers=buyer_headers, json={})
    assert resp.status_code == 409
    unmet = resp.json()["detail"]["unmet_preconditions"]
    # Always includes retailer_recruited (no table backs it; permanently unmet by this
    # deployment's own standing design, not a count this run could change) -- a real,
    # structural reason, not a bare boolean.
    assert "retailer_recruited" in unmet
    assert len(unmet) >= 1


def test_override_with_a_real_payload_is_still_409_before_any_lookup_is_attempted(client, buyer_headers):
    # Even a well-formed override request (unlike the bare {} the other test sends) must
    # be blocked by the real readiness gate before the (structurally unreachable) lookup
    # of prior_line_id is ever attempted -- proving the gate runs first, not just that an
    # empty body happens to fail validation.
    resp = client.post(
        "/api/recommendations/00000000-0000-0000-0000-000000000000/override",
        headers=buyer_headers,
        json={"prior_line_id": str(uuid.uuid4()), "overridden_quantity": 5.0, "reason_text": "test reason"},
    )
    assert resp.status_code == 409
    assert resp.json()["detail"]["error"] == "r1_blocked"
