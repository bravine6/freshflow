"""Step 5 S4 "Recommendations/review" and "Exports/history": R1 only, and R1 is
structurally blocked in this deployment (BR-001/013/015/020, EVD-002 -- no retailer
recruited, zero store rows). GET returns an honestly-empty, explicitly-flagged list
(never indistinguishable from a genuine zero-row result); every mutating verb returns
409, never a silent 200 for a request that can structurally never be fulfilled.
"""
from __future__ import annotations

import pytest


@pytest.mark.parametrize("path", ["/api/recommendations", "/api/exports"])
def test_list_is_honestly_empty_and_flagged_r1_blocked(client, buyer_headers, path):
    resp = client.get(path, headers=buyer_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["items"] == []
    assert body["r1_blocked"] is True
    assert body["evidence_id"] == "EVD-002"
    assert "No retailer currently participating" in body["reason"]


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
def test_every_mutating_verb_is_409_not_a_silent_success(client, buyer_headers, method, path):
    resp = client.request(method, path, headers=buyer_headers, json={})
    assert resp.status_code == 409
    detail = resp.json()["detail"]
    assert detail["error"] == "r1_blocked"
    assert detail["evidence_id"] == "EVD-002"
