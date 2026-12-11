"""GET /platform/release-status: the one place every client can check, in real terms,
that R1 (operational/retailer mode) is structurally blocked (BR-001/013/015/020,
EVD-002) rather than merely "not implemented yet"."""
from __future__ import annotations


def test_release_status_reports_r1_blocked_with_real_evidence(client, buyer_headers):
    resp = client.get("/api/platform/release-status", headers=buyer_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["release_mode"] == "R0"
    assert body["r1_blocked"] is True
    assert body["evidence_id"] == "EVD-002"
    assert "No retailer currently participating" in body["r1_blocked_reason"]
    # stores_provisioned is a real count(*) query against the Store table, not a constant --
    # it must be 0, consistent with EVD-002, but it is computed, not hardcoded.
    assert body["stores_provisioned"] == 0


def test_release_status_is_available_to_every_authenticated_role(client, ds_headers, admin_headers):
    assert client.get("/api/platform/release-status", headers=ds_headers).status_code == 200
    assert client.get("/api/platform/release-status", headers=admin_headers).status_code == 200
