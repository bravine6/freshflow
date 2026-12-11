"""Real auth/RBAC behaviour of the X-Demo-User dev-identity scheme (core/security.py)
and the DATA_SCIENCE_ROLES / require_admin gates it feeds. These hit real endpoints
end-to-end rather than unit-testing get_current_principal in isolation, so a change to
routing or dependency wiring would be caught here too.
"""
from __future__ import annotations


def test_no_identity_header_is_401(client):
    resp = client.get("/api/series")
    assert resp.status_code == 401
    assert "X-Demo-User" in resp.json()["detail"]


def test_unknown_demo_user_is_401(client, unknown_headers):
    resp = client.get("/api/series", headers=unknown_headers)
    assert resp.status_code == 401
    assert "Unknown or unauthorised demo user" in resp.json()["detail"]


def test_data_science_endpoint_allows_data_scientist(client, ds_headers):
    resp = client.get("/api/series", headers=ds_headers)
    assert resp.status_code == 200


def test_data_science_endpoint_allows_admin(client, admin_headers):
    resp = client.get("/api/series", headers=admin_headers)
    assert resp.status_code == 200


def test_data_science_endpoint_forbids_buyer(client, buyer_headers):
    resp = client.get("/api/series", headers=buyer_headers)
    assert resp.status_code == 403
    assert "Data Scientist" in resp.json()["detail"]


def test_audit_records_forbids_non_admin(client, ds_headers, buyer_headers):
    assert client.get("/api/audit-records", headers=buyer_headers).status_code == 403
    assert client.get("/api/audit-records", headers=ds_headers).status_code == 403


def test_audit_records_allows_admin(client, admin_headers):
    resp = client.get("/api/audit-records", headers=admin_headers)
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


def test_an_allowed_auth_resolution_is_itself_audited(client, admin_headers):
    """get_current_principal's success path flushes an "allowed" auth.resolve audit row
    and relies on get_db()'s commit-on-clean-return to persist it (core/db.py). A GET-only
    request (listing series) should still leave a durable trace of who looked. Asserted by
    timestamp rather than a before/after count, since /audit-records defaults to the 50
    most recent rows and a long-running dev DB can already be at that cap."""
    from datetime import datetime, timezone

    just_before = datetime.now(timezone.utc)
    client.get("/api/series", headers=admin_headers)
    records = client.get("/api/audit-records", headers=admin_headers, params={"limit": 500}).json()
    matches = [
        r for r in records
        if r["action_code"] == "auth.resolve" and r["decision"] == "allowed"
        and datetime.fromisoformat(r["occurred_at"]) >= just_before
    ]
    assert matches, "expected a fresh allowed auth.resolve row timestamped at/after this request"


def test_a_denied_resolution_with_no_known_org_is_logged_not_persisted(client, unknown_headers, caplog):
    """record_audit (core/audit.py) deliberately refuses to write a real audit_record row
    when organisation_id is None -- there is no tenant to scope it to under RLS, and
    writing one anyway would mean either a NOT NULL violation or a row nothing could ever
    read back. It logs a warning instead of silently dropping the event. This is exactly
    the case for an unknown X-Demo-User, where no org is ever resolved, so the denial
    must still leave *some* trace even though it can never appear in any org's own
    GET /audit-records (see test_audit_records_allows_admin for the scoped/known-org
    case, which does persist a real row)."""
    import logging

    with caplog.at_level(logging.WARNING, logger="freshflow.audit"):
        client.get("/api/series", headers=unknown_headers)
    assert any("unscoped audit event" in r.message for r in caplog.records)
