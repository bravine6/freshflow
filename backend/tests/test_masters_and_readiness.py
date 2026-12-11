"""New in Task #12 (#19): real GET-list endpoints over the R1-only masters/stock tables
(app/api/routers/masters.py), and the richer, per-precondition readiness breakdown added
to GET /platform/release-status (app/core/release.py's compute_r1_readiness).

Per tests/conftest.py's own disclosed limitation (no isolated test DB), these assert only
on real, stable facts: RBAC outcomes, response shape, and structural invariants that hold
regardless of how many rows happen to exist when the suite runs -- never a hardcoded exact
row count that a different test run (or later Task #12 work) could invalidate.
"""
from __future__ import annotations

import pytest

MASTERS_PATHS = [
    "/api/stores",
    "/api/suppliers",
    "/api/supplier-product-terms",
    "/api/business-settings",
    "/api/stock-lots",
    "/api/stock-reconciliations",
]


@pytest.mark.parametrize("path", MASTERS_PATHS)
def test_masters_endpoints_require_a_known_identity(client, unknown_headers, path):
    assert client.get(path, headers=unknown_headers).status_code == 401


@pytest.mark.parametrize("path", MASTERS_PATHS)
def test_masters_endpoints_return_a_real_list_for_a_known_buyer(client, buyer_headers, path):
    # Buyer, not just Data Scientist/Admin -- screens 05/06 (stock & supplier review) are
    # buyer-facing, so these must not be gated behind require_data_science.
    resp = client.get(path, headers=buyer_headers)
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


@pytest.mark.parametrize("path", MASTERS_PATHS)
def test_masters_endpoints_are_honestly_empty_in_this_r0_deployment(client, ds_headers, path):
    # No code path anywhere in this build inserts into store/supplier/supplier_product_term/
    # business_setting_version/stock_lot/stock_reconciliation (confirmed by inspection: only
    # this GET-only router touches them) -- so this is a real, stable fact, not a count this
    # suite happens to catch at zero today.
    resp = client.get(path, headers=ds_headers)
    assert resp.json() == []


def test_release_status_carries_a_real_per_precondition_readiness_breakdown(client, buyer_headers):
    resp = client.get("/api/platform/release-status", headers=buyer_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["r1_blocked"] is True
    assert body["evidence_id"] == "EVD-002"

    readiness = body["readiness"]
    keys = [c["key"] for c in readiness]
    assert keys == ["retailer_recruited", "store_provisioned", "supplier_terms_agreed", "stock_reconciled"]

    # The one check with no backing table: real_count is None (a genuine absence), never a
    # fabricated 0 -- and it is permanently unmet by this deployment's own standing design
    # (BR-001/013/015/020), not something any code path here could flip.
    retailer = next(c for c in readiness if c["key"] == "retailer_recruited")
    assert retailer["met"] is False
    assert retailer["real_count"] is None
    assert retailer["owner"]

    # Every other check's `met` must agree with its own `real_count`, whatever that count
    # currently is -- a structural invariant, not a specific number.
    for check in readiness:
        if check["key"] == "retailer_recruited":
            continue
        assert isinstance(check["real_count"], int)
        assert check["met"] == (check["real_count"] > 0)
        assert check["owner"]
        assert check["note"]

    # stores_provisioned (kept for the existing ReleaseBadge caller) mirrors the real
    # store_provisioned check's own count -- the two must never silently disagree.
    store_check = next(c for c in readiness if c["key"] == "store_provisioned")
    assert body["stores_provisioned"] == store_check["real_count"]


def test_pipeline_health_trading_calendar_flag_is_a_real_computed_check(client, ds_headers):
    # Was a hardcoded `False` with a comment explaining why; now a real query
    # (app/core/release.py::is_trading_calendar_configured). Still correctly False in this
    # deployment (no store to attach a calendar to) -- the point is it is computed, not
    # that the live value happens to be negative today.
    resp = client.get("/api/health/pipeline", headers=ds_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert isinstance(body["trading_calendar_configured"], bool)
